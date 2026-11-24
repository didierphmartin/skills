"""Alternate-index paths in the data layer: a path store (entities.json `paths[]`) reads the base table's rows in the
order of its index; it has no table and no rows of its own.

The design here is the login application's (tests/fixtures/design/carddemo) with a hand-written path over the user
table's last-name column: `file:USRLNAM` (not unique) and, for one test, `file:USRFNAM` (unique). The records are the
converted package's real codecs (tests/fixtures/project/conv_data). SQLite always; the DATABASE_URL database too when
it is set (the `database` fixture).
"""
import json
import shutil
import subprocess

import pytest

import build
from conftest import DESIGNS, data_package, drive

PATH = "file:USRLNAM"
UNIQUE = "file:USRFNAM"


def path_design(root):
    """The approved login design plus two paths over usrsec (its approval hash renewed)."""
    design = root / "design"
    shutil.copytree(DESIGNS["carddemo"], design)
    p = design / "entities.json"
    E = json.loads(p.read_text())
    e = E["entities"][0]
    cite = {"model_ids": ["file:USRSEC"], "evidence": e["evidence"][:1], "decided_by": "review"}
    e["indexes"] = [{"name": "usrsec_usrlnam", "columns": ["sec_usr_lname"], "unique": False},
                    {"name": "usrsec_usrfnam", "columns": ["sec_usr_fname"], "unique": True}]
    e["paths"] = [{"store": PATH, "index": "usrsec_usrlnam", "unique": False, **cite},
                  {"store": UNIQUE, "index": "usrsec_usrfnam", "unique": True, **cite}]
    p.write_text(json.dumps(E))
    D = json.loads((design / "decisions.json").read_text())
    D["approved_hash"]["entities.json"] = build.document_hash(E)
    (design / "decisions.json").write_text(json.dumps(D))
    return design


@pytest.fixture(scope="session")
def path_built(tmp_path_factory):
    out = {}
    for profile, collation in (("zos", "cp037"), ("aix", None)):
        root = tmp_path_factory.mktemp(f"paths-{profile}")
        pkg = data_package(root / "src", collation)
        code = build.main(["--design", str(path_design(root)), "--project", str(pkg), "--out",
                           str(root / "backend")])
        assert code == 0
        out[profile] = root / "backend"
    return out


PRELUDE = """
import sqlalchemy as sa
from sqlalchemy.orm import Session
from data import schema
from data.keyed_store import SqlKeyedStore, open_store
ENTS = schema.entities()
E = ENTS['file:USRSEC']
R = E.codec
def fresh(url):
    eng = schema.engine(url)
    md = schema.metadata()
    md.drop_all(eng)
    with eng.begin() as c:
        c.execute(sa.text('DROP TABLE IF EXISTS alembic_version'))
    md.create_all(eng)
    return eng
def user(uid, lname, fname=None):
    return R.to_bytes({'SEC-USR-ID': uid, 'SEC-USR-FNAME': fname or 'F' + uid, 'SEC-USR-LNAME': lname,
                       'SEC-USR-PWD': 'PASSWORD', 'SEC-USR-TYPE': 'U'})
def k(uid):
    return uid.encode('latin-1').ljust(8, b' ')
def ln(name):
    return name.encode('latin-1').ljust(20, b' ')
def who(res):
    if not res.normal:
        return res.resp.name
    return R.value(res.record, 'SEC-USR-ID').rstrip()
def step(res):
    if not res.normal:
        return res.resp.name
    return [res.key.decode('latin-1').rstrip(), R.value(res.record, 'SEC-USR-ID').rstrip()]
"""


def run(venv, project, body, url):
    return drive(venv, project, PRELUDE + body, env={"DATABASE_URL": url})


# written in this order: within one last name, the records come back in the order they were written
WRITE = """
eng = fresh(None)
with Session(eng) as s:
    base = SqlKeyedStore(s, E)
    for uid, lname in [('USER0003', 'DOE'), ('USER0005', 'ADA'), ('USER0001', 'DOE'), ('USER0004', 'ZED'),
                       ('USER0002', 'DOE')]:
        assert base.write(k(uid), user(uid, lname)).normal
    s.commit()
"""


def test_paths_are_stores_without_tables(venv, path_built, tmp_path):
    got = run(venv, path_built["zos"], """
md = schema.metadata()
out['tables'] = sorted(md.tables)
out['cols'] = sorted(md.tables['usrsec'].c.keys())
out['kind'] = {s: type(e).__name__ for s, e in ENTS.items()}
out['base'] = ENTS['file:USRLNAM'].base.store
""", f"sqlite:///{tmp_path / 'x.db'}")
    assert got["tables"] == ["usrsec"]                              # a path has no table
    assert {"usrsec_usrlnam_key", "usrsec_usrlnam_seq", "usrsec_usrfnam_key"} <= set(got["cols"])
    assert "usrsec_usrfnam_seq" not in got["cols"]                  # a unique path needs no write order
    assert got["kind"] == {"file:USRSEC": "Entity", PATH: "PathEntity", UNIQUE: "PathEntity"}
    assert got["base"] == "file:USRSEC"


def test_path_read_finds_the_base_record(venv, path_built, database):
    got = run(venv, path_built["zos"], WRITE + """
with Session(eng) as s:
    p = open_store(s, ENTS['file:USRLNAM'], schema.config.COLLATION)
    r = p.read(ln('ZED'))
    out['zed'] = [r.resp.name, r.record == SqlKeyedStore(s, E).read(k('USER0004')).record]
    out['none'] = who(p.read(ln('NOBODY')))
    out['base'] = type(open_store(s, E)).__name__
""", database)
    assert got["zed"] == ["NORMAL", True]          # the base table's record, as the base store reads it
    assert got["none"] == "NOT_FOUND"
    assert got["base"] == "SqlKeyedStore"


def test_path_read_with_duplicate_alternate_keys(venv, path_built, database):
    """READ through a non-unique path: the first record written with that key (IBM: the order the records were
    written). The converted runtime's store protocol has no duplicate-key condition (its Resp has no DUPKEY; Cics
    maps none): the READ is NORMAL."""
    got = run(venv, path_built["zos"], WRITE + """
from importlib import import_module
Resp = import_module(schema.config.PACKAGE + '.support.keyed_store').Resp
out['protocol'] = sorted(Resp.__members__)
with Session(eng) as s:
    p = open_store(s, ENTS['file:USRLNAM'])
    r = p.read(ln('DOE'))
    out['first'] = [r.resp.name, who(r)]
    base = SqlKeyedStore(s, E)
    # a rewrite that keeps the last name keeps the record's place; one that changes it moves the record to the end
    base.read_for_update(k('USER0003'))
    base.rewrite(k('USER0003'), user('USER0003', 'DOE', fname='Changed'))
    out['kept'] = who(p.read(ln('DOE')))
    base.read_for_update(k('USER0003'))
    base.rewrite(k('USER0003'), user('USER0003', 'ZED'))
    base.read_for_update(k('USER0003'))
    base.rewrite(k('USER0003'), user('USER0003', 'DOE'))
    out['moved'] = who(p.read(ln('DOE')))
    p.startbr(ln('DOE'), False)
    out['group'] = [step(p.readnext()) for _ in range(3)]
    p.endbr()
""", database)
    assert "DUPKEY" not in got["protocol"] and "DUPLICATE" in got["protocol"]
    assert got["first"] == ["NORMAL", "USER0003"]          # first written, not the lowest base key (USER0001)
    assert got["kept"] == "USER0003"
    assert got["moved"] == "USER0001"
    assert got["group"] == [["DOE", "USER0001"], ["DOE", "USER0002"], ["DOE", "USER0003"]]


BROWSE = WRITE + """
with Session(eng) as s:
    p = open_store(s, ENTS['file:USRLNAM'])
    out['fwd'] = [p.startbr(b'', True).resp.name] + [step(p.readnext()) for _ in range(6)]
    p.endbr()
    out['bwd'] = [p.startbr(b'\\xff' * 20, True).resp.name] + [step(p.readprev()) for _ in range(6)]
    p.endbr()
    p.startbr(ln('DOE'), True)
    out['turn'] = [step(p.readnext()), step(p.readnext()), step(p.readprev()), step(p.readprev()),
                   step(p.readprev()), step(p.readprev())]
    p.endbr()
    out['gteq'] = [p.startbr(ln('B'), True).resp.name, step(p.readnext())]
    p.endbr()
    out['equal'] = [p.startbr(ln('B'), False).resp.name, p.startbr(ln('DOE'), False).resp.name]
    out['second'] = p.startbr(ln('DOE'), True).resp.name
    p.endbr()
    out['past'] = p.startbr(ln('ZZZ'), True).resp.name
"""


def test_path_browse_follows_the_alternate_key_order(venv, path_built, database):
    """Alternate-key order (the profile's collation), records sharing a key in the order written, in both
    directions (IBM: "you cannot retrieve records with the same alternate key in reverse order"); RIDFLD gets the
    alternate key."""
    got = run(venv, path_built["zos"], BROWSE, database)
    order = [["ADA", "USER0005"], ["DOE", "USER0003"], ["DOE", "USER0001"], ["DOE", "USER0002"],
             ["ZED", "USER0004"]]
    assert got["fwd"] == ["NORMAL"] + order + ["ENDFILE"]
    assert got["bwd"] == ["NORMAL", ["ZED", "USER0004"], ["DOE", "USER0003"], ["DOE", "USER0001"],
                          ["DOE", "USER0002"], ["ADA", "USER0005"], "ENDFILE"]
    # a change of direction returns the record just returned again; backward, a key's records still go as written
    assert got["turn"] == [["DOE", "USER0003"], ["DOE", "USER0001"], ["DOE", "USER0001"], ["DOE", "USER0002"],
                           ["ADA", "USER0005"], "ENDFILE"]
    assert got["gteq"] == ["NORMAL", ["DOE", "USER0003"]]
    assert got["equal"] == ["NOT_FOUND", "NORMAL"]
    assert got["second"] == "INVREQ"                    # one browse at a time
    assert got["past"] == "NOT_FOUND"


def test_path_order_is_the_collations(venv, path_built, tmp_path):
    body = WRITE.replace("'ADA'", "'ada'").replace("'ZED'", "'9ZED'") + """
with Session(eng) as s:
    p = open_store(s, ENTS['file:USRLNAM'])
    p.startbr(b'', True)
    out['keys'] = [step(p.readnext())[0] for _ in range(5)]
"""
    zos = run(venv, path_built["zos"], body, f"sqlite:///{tmp_path / 'z.db'}")
    aix = run(venv, path_built["aix"], body, f"sqlite:///{tmp_path / 'a.db'}")
    assert zos["keys"] == ["ada", "DOE", "DOE", "DOE", "9ZED"]      # cp037: lower, upper, digits
    assert aix["keys"] == ["9ZED", "DOE", "DOE", "DOE", "ada"]      # byte order


def test_write_through_a_path_is_refused(venv, path_built, database):
    got = run(venv, path_built["zos"], WRITE + """
with Session(eng) as s:
    p = open_store(s, ENTS['file:USRLNAM'])
    out['refused'] = {}
    for name, call in [('write', lambda: p.write(ln('NEW'), user('USER0009', 'NEW'))),
                       ('rewrite', lambda: p.rewrite(ln('DOE'), user('USER0003', 'DOE'))),
                       ('delete', lambda: p.delete(ln('DOE'))),
                       ('read_for_update', lambda: p.read_for_update(ln('DOE')))]:
        try:
            call()
            out['refused'][name] = None
        except schema.RuntimeRefusal as e:
            out['refused'][name] = [type(e).__name__, str(e)]
    out['rows'] = s.execute(sa.select(sa.func.count()).select_from(E.table)).scalar()
""", database)
    verbs = {"write": "WRITE", "rewrite": "REWRITE", "delete": "DELETE", "read_for_update": "READ UPDATE"}
    for name, (kind, msg) in got["refused"].items():
        assert kind == "RefusedPathUpdate", name
        assert msg == (f"file:USRLNAM: {verbs[name]} through the alternate-index path over file:USRSEC is not in "
                       "this slice (the records are changed through file:USRSEC)"), msg
    assert set(got["refused"]) == {"write", "rewrite", "delete", "read_for_update"}
    assert got["rows"] == 5


def test_a_unique_path_refuses_a_second_record_with_its_key(venv, path_built, database):
    got = run(venv, path_built["zos"], """
eng = fresh(None)
with Session(eng) as s:
    base = SqlKeyedStore(s, E)
    out['first'] = base.write(k('USER0001'), user('USER0001', 'DOE', fname='Ada')).resp.name
    out['second'] = base.write(k('USER0002'), user('USER0002', 'DOE', fname='Ada')).resp.name
    base.write(k('USER0003'), user('USER0003', 'DOE', fname='Alan'))
    base.read_for_update(k('USER0003'))
    out['rewrite'] = base.rewrite(k('USER0003'), user('USER0003', 'DOE', fname='Ada')).resp.name
    out['read'] = who(open_store(s, ENTS['file:USRFNAM']).read(b'Ada'.ljust(20)))
    s.commit()
""", database)
    assert got == {"first": "NORMAL", "second": "DUPLICATE", "rewrite": "DUPLICATE", "read": "USER0001"}


def test_migration_makes_the_path_columns(venv, path_built, database):
    project = path_built["zos"]
    run(venv, project, """
eng = schema.engine()
schema.metadata().drop_all(eng)
with eng.begin() as c:
    c.execute(sa.text('DROP TABLE IF EXISTS alembic_version'))
""", database)
    p = subprocess.run([str(venv.parent / "alembic"), "upgrade", "head"], cwd=project, capture_output=True,
                       text=True, env={"DATABASE_URL": database, "PATH": "/usr/bin:/bin"})
    assert p.returncode == 0, p.stderr
    got = run(venv, project, """
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
with schema.engine().connect() as c:
    out['diff'] = [str(d) for d in compare_metadata(MigrationContext.configure(c), schema.metadata())]
    out['tables'] = sorted(sa.inspect(c).get_table_names())
""", database)
    assert got["tables"] == ["alembic_version", "usrsec"]
    assert got["diff"] == [], got["diff"]


def test_path_rows_that_disagree_with_the_base_are_refused(venv, path_built, database, tmp_path):
    """The loader gives a path store no rows: a file of path records is checked against the base table."""
    project = path_built["zos"]
    good, bad = tmp_path / "good.dat", tmp_path / "bad.dat"
    run(venv, project, WRITE + f"""
open({str(good)!r}, 'wb').write(user('USER0003', 'DOE') + user('USER0004', 'ZED'))
open({str(bad)!r}, 'wb').write(user('USER0003', 'DOE') + user('USER0004', 'DOE') + user('USER0009', 'NEW'))
""", database)
    env = {"DATABASE_URL": database, "PATH": "/usr/bin:/bin"}

    def load(f):
        p = subprocess.run([str(venv), "scripts/load.py", "load", "--store", PATH, "--file", str(f)], cwd=project,
                           capture_output=True, text=True, env=env)
        return p.returncode, p.stdout.strip().splitlines()

    assert load(good) == (0, ["CHECKED: file:USRLNAM 2 records agree with file:USRSEC (an alternate-index path: "
                              "its rows are the base table's, nothing loaded)"])
    code, lines = load(bad)
    assert code == 1
    assert lines == ["record 2: key 'USER0004': differs from file:USRSEC's record (an alternate-index path reads "
                     "the base table's rows: load the base store)",
                     "record 3: key 'USER0009': not in file:USRSEC (an alternate-index path reads the base table's "
                     "rows: load the base store)"]
    got = run(venv, project, """
with Session(schema.engine()) as s:
    out['n'] = s.execute(sa.select(sa.func.count()).select_from(E.table)).scalar()
""", database)
    assert got["n"] == 5                                       # nothing loaded either way


def test_case_path_rows_are_checked_not_seeded(venv, path_built, tmp_path):
    """The backend tests' `seed_case`: a case's rows for a path store are checked against its base rows."""
    from conftest import SEED
    body = SEED.replace("api = TestClient(main.create_app(), raise_server_exceptions=False)\n", "") + """
ok = {'file:USRLNAM': {'key': 'SEC-USR-LNAME', 'before': [{'SEC-USR-ID': 'USER0001', 'SEC-USR-LNAME': 'DOE',
                                                          'SEC-USR-FNAME': 'Ada', 'SEC-USR-PWD': 'X'}]},
      'file:USRSEC': {'key': 'SEC-USR-ID', 'before': [{'SEC-USR-ID': 'USER0001', 'SEC-USR-LNAME': 'DOE',
                                                       'SEC-USR-FNAME': 'Ada', 'SEC-USR-PWD': 'X'}]}}
seed_case(ok)
out['rows'] = [r['SEC-USR-ID'] for r in rows('file:USRSEC')]
bad = {'file:USRLNAM': {'key': 'SEC-USR-LNAME', 'before': [{'SEC-USR-ID': 'USER0001', 'SEC-USR-LNAME': 'ZED'}]}}
try:
    seed_case(bad)
    out['bad'] = None
except AssertionError as e:
    out['bad'] = str(e)
"""
    got = drive(venv, path_built["aix"], body, env={"DATABASE_URL": f"sqlite:///{tmp_path / 'c.db'}"})
    assert got["rows"] == ["USER0001"]
    assert got["bad"].startswith("file:USRLNAM: record 1: key 'USER0001': differs from file:USRSEC's record"), \
        got["bad"]
