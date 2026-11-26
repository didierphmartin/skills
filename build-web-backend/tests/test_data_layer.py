"""The generated data layer: the tables of entities.json, the KeyedStore on SQLAlchemy, the migration, the loader.

The converted package here has real record codecs (tests/fixtures/project/conv_data + convert-to-python's runtime),
so records go to rows and back exactly as the converted programs hold them. SQLite gives the unit semantics; the
`database` fixture adds the DATABASE_URL database (MySQL 8, see templates/python/compose.yaml) when it is set.
"""
import json
import subprocess

import pytest

import build
from conftest import DESIGNS, drive

PRELUDE = """
import sqlalchemy as sa
from sqlalchemy.orm import Session
from data import schema, columns, passwords
from data.keyed_store import SqlKeyedStore
import importlib
pkg = importlib.import_module(schema.config.PACKAGE)
from conv_data.support.keyed_store import InMemoryKeyedStore
E = schema.entities()['file:USRSEC']
R = E.codec
def fresh(url):
    eng = schema.engine(url)
    md = schema.metadata()
    md.drop_all(eng)
    with eng.begin() as c:
        c.execute(sa.text('DROP TABLE IF EXISTS alembic_version'))
    md.create_all(eng)
    return eng
def user(uid, pwd='PASSWORD', fname='Ada', typ='U'):
    return R.to_bytes({'SEC-USR-ID': uid, 'SEC-USR-FNAME': fname, 'SEC-USR-LNAME': 'L', 'SEC-USR-PWD': pwd,
                       'SEC-USR-TYPE': typ})
def k(uid):
    return uid.encode('latin-1').ljust(8, b' ')
def show(res):
    return [res.resp.name, None if res.key is None else res.key.decode('latin-1'),
            None if res.record is None else res.record.decode('latin-1')]
"""


def run(venv, project, body, url):
    return drive(venv, project, PRELUDE + body, env={"DATABASE_URL": url})


# --------------------------------------------------------------------------- tables and migration


def test_tables_follow_the_storage_rules(venv, data_built, tmp_path):
    got = run(venv, data_built["zos"], """
t = schema.metadata().tables['usrsec']
out['cols'] = {c.name: [type(c.type).__name__, getattr(c.type, 'length', None), c.primary_key, c.nullable]
               for c in t.columns}
out['ddl'] = {d: str(sa.schema.CreateTable(t).compile(dialect=importlib.import_module(
    f'sqlalchemy.dialects.{d}').dialect())) for d in ('mysql', 'postgresql')}
""", f"sqlite:///{tmp_path / 'x.db'}")
    cols = got["cols"]
    assert cols["sec_usr_id"] == ["LargeBinary", 8, True, False]        # the key's bytes
    assert cols["sec_usr_id_sort"][0:2] == ["LargeBinary", 8]           # cp037 order differs from bytes
    assert cols["sec_usr_pwd"] == ["String", 255, False, False]          # an Argon2id hash
    assert cols["sec_usr_fname"] == ["CHAR", 20, False, False]
    assert "sec_usr_id VARBINARY(8) NOT NULL" in got["ddl"]["mysql"]
    assert "sec_usr_id BYTEA NOT NULL" in got["ddl"]["postgresql"]
    aix = run(venv, data_built["aix"], "out['cols'] = sorted(schema.metadata().tables['usrsec'].c.keys())",
              f"sqlite:///{tmp_path / 'y.db'}")
    assert "sec_usr_id_sort" not in aix["cols"]                       # byte order: no sort key


def test_migration_creates_the_tables(venv, data_built, database):
    project = data_built["zos"]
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
eng = schema.engine()
with eng.connect() as c:
    out['diff'] = [str(d) for d in compare_metadata(MigrationContext.configure(c), schema.metadata())]
    out['tables'] = sorted(sa.inspect(c).get_table_names())
""", database)
    assert got["tables"] == ["acctdat", "alembic_version", "carddat", "ccxref", "custdat", "transact", "usrsec"]
    assert got["diff"] == [], got["diff"]                       # the migration and data/schema.py agree


def test_build_refuses_a_password_column_that_is_not_the_logins(tmp_path, capsys):
    import shutil
    from conftest import make_package
    design = tmp_path / "design"
    shutil.copytree(DESIGNS["carddemo"], design)
    p = design / "entities.json"
    E = json.loads(p.read_text())
    for c in next(x for x in E["entities"] if x["store"] == "file:USRSEC")["columns"]:
        c.pop("role", None)
    p.write_text(json.dumps(E))
    D = json.loads((design / "decisions.json").read_text())
    D["approved_hash"]["entities.json"] = build.document_hash(E)
    (design / "decisions.json").write_text(json.dumps(D))
    pkg = make_package(tmp_path / "src", "conv_app")
    capsys.readouterr()
    code = build.main(["--design", str(design), "--project", str(pkg), "--out", str(tmp_path / "out")])
    out = capsys.readouterr().out
    assert code == 1 and out.startswith("entities.json: no password_hash column, but auth.json has a login"), out


# --------------------------------------------------------------------------- the KeyedStore


def test_crud_and_resp_codes(venv, data_built, database):
    got = run(venv, data_built["zos"], """
eng = fresh(None)
with Session(eng) as s:
    st = SqlKeyedStore(s, E, 'cp037')
    out['write'] = st.write(k('USER0001'), user('USER0001')).resp.name
    out['dup'] = st.write(k('USER0001'), user('USER0001', fname='Other')).resp.name
    r = st.read(k('USER0001'))
    out['read'] = [r.resp.name, R.value(r.record, 'SEC-USR-FNAME').rstrip(), R.value(r.record, 'SEC-USR-ID')]
    out['notfnd'] = [st.read(k('NOBODY')).resp.name, st.read_for_update(k('NOBODY')).resp.name,
                     st.delete(k('NOBODY')).resp.name]
    out['rewrite_unlocked'] = st.rewrite(k('USER0001'), user('USER0001', fname='Bob')).resp.name
    out['rfu'] = st.read_for_update(k('USER0001')).resp.name
    out['locked'] = st.read_for_update(k('USER0001')).resp.name
    out['rewrite'] = st.rewrite(k('USER0001'), user('USER0001', fname='Bob')).resp.name
    out['after'] = R.value(st.read(k('USER0001')).record, 'SEC-USR-FNAME').rstrip()
    out['rewrite_again'] = st.rewrite(k('USER0001'), user('USER0001')).resp.name   # the rewrite released it
    st.read_for_update(k('USER0001')); st.unlock(k('USER0001'))
    out['unlocked'] = st.rewrite(k('USER0001'), user('USER0001')).resp.name
    out['delete'] = st.delete(k('USER0001')).resp.name
    out['gone'] = st.read(k('USER0001')).resp.name
    st.write(k('USER0002'), user('USER0002'))
    s.commit()
with Session(eng) as s:
    out['committed'] = SqlKeyedStore(s, E).read(k('USER0002')).resp.name
    try:
        SqlKeyedStore(s, E, None)
    except ValueError as e:
        out['collation'] = str(e)
""", database)
    assert got["write"] == "NORMAL" and got["dup"] == "DUPLICATE"
    assert got["read"] == ["NORMAL", "Ada", "USER0001"]
    assert got["notfnd"] == ["NOT_FOUND"] * 3
    assert got["rewrite_unlocked"] == "NOT_LOCKED"
    assert (got["rfu"], got["locked"], got["rewrite"], got["after"]) == ("NORMAL", "LOCKED", "NORMAL", "Bob")
    assert got["rewrite_again"] == "NOT_LOCKED" and got["unlocked"] == "NOT_LOCKED"
    assert (got["delete"], got["gone"], got["committed"]) == ("NORMAL", "NOT_FOUND", "NORMAL")
    assert "ordered for collation 'cp037'" in got["collation"]


BROWSE = """
keys = ['USER0001', 'USER0002', 'ADMIN001', 'admin002', '00000001', 'Z9999999', 'a0000000', '9ZZZZZZZ', 'B  ']
HIGH = b'\\xff' * 8
LOW = b'\\x00' * 8
script = [
    [('startbr', LOW, True)] + [('next',)] * 10 + [('prev',)] * 3 + [('next',)] * 2 + [('end',)],
    [('startbr', k('USER0001'), True), ('prev',), ('prev',), ('next',), ('next',), ('next',), ('end',)],
    [('startbr', k('USER0003'), True), ('next',), ('prev',), ('end',)],
    [('startbr', k('USER0003'), False), ('next',)],
    [('startbr', HIGH, True), ('prev',), ('prev',), ('next',), ('next',), ('end',)],
    [('startbr', k('99999999'), True), ('startbr', LOW, True), ('startbr', LOW, True), ('end',)],
    [('startbr', k('ADMIN001'), False), ('next',), ('delete', k('USER0002')), ('next',), ('next',), ('next',),
     ('prev',), ('end',)],
    [('startbr', LOW, True)] + [('prev',)] * 2 + [('next',)] + [('end',)],
    # a record deleted at the position: READPREV gives the one before it, never the one after (in either order)
    [('startbr', k('USER0001'), True), ('delete', k('USER0001')), ('prev',), ('prev',), ('next',), ('end',)],
    [('startbr', k('ADMIN001'), True), ('next',), ('delete', k('B')), ('prev',), ('next',), ('next',), ('end',)],
    [('startbr', k('ADMIN001'), True), ('next',), ('next',), ('delete', k('USER0002')), ('delete', k('B')),
     ('prev',), ('prev',), ('end',)],
    [('startbr', k('Z9999999'), True), ('prev',), ('delete', k('Z9999999')), ('next',), ('end',)],
    [('rfu', k('ADMIN001')), ('rfu', k('ADMIN001')), ('rewrite', k('a0000000')), ('rewrite', k('ADMIN001'))],
]
def play(st):
    trace = []
    for seq in script:
        for op in seq:
            if op[0] == 'startbr':
                trace.append(show(st.startbr(op[1], op[2])))
            elif op[0] == 'next':
                trace.append(show(st.readnext()))
            elif op[0] == 'prev':
                trace.append(show(st.readprev()))
            elif op[0] == 'end':
                st.endbr()
            elif op[0] == 'delete':
                trace.append(show(st.delete(op[1])))
            elif op[0] == 'rfu':
                trace.append(show(st.read_for_update(op[1])))
            elif op[0] == 'rewrite':
                trace.append(show(st.rewrite(op[1], user(op[1].decode('latin-1')))))
        st.endbr()
    return trace
eng = fresh(None)
mem = InMemoryKeyedStore(copy=bytes, collation=schema.config.COLLATION)
with Session(eng) as s:
    st = SqlKeyedStore(s, E)
    for u in keys:
        # the placeholder as password: the SQL store shows it back, so both give the same records
        st.write(k(u), user(u, pwd=st.placeholder))
        mem.put(k(u), user(u, pwd=st.placeholder))
    st.startbr(LOW, True)
    order = []
    while (r := st.readnext()).normal:
        order.append(r.key.decode('latin-1').rstrip())
    st.endbr()
    out['order'] = order
    out['sql'] = play(st)
    out['mem'] = play(mem)
"""


def test_browse_follows_the_zos_collation(venv, data_built, database):
    got = run(venv, data_built["zos"], BROWSE, database)
    # cp037: lower case, then upper case, then digits (letters before digits); space first
    assert got["order"] == ["admin002", "a0000000", "ADMIN001", "B", "USER0001", "USER0002", "Z9999999",
                            "00000001", "9ZZZZZZZ"]
    assert got["sql"] == got["mem"]                # step for step the converted runtime's in-memory store
    assert ["ENDFILE", None, None] in got["sql"] and ["INVREQ", None, None] in got["sql"]
    assert ["NOT_FOUND", None, None] in got["sql"]


def test_browse_in_byte_order_under_aix(venv, data_built, database):
    got = run(venv, data_built["aix"], BROWSE, database)
    assert got["order"] == ["00000001", "9ZZZZZZZ", "ADMIN001", "B", "USER0001", "USER0002", "Z9999999",
                            "a0000000", "admin002"]
    assert got["sql"] == got["mem"]


def test_read_for_update_locks_the_row(venv, data_built, database):
    if database.startswith("sqlite"):
        pytest.skip("SQLite has no SELECT ... FOR UPDATE (one writer at a time): the row lock is checked on the "
                    "DATABASE_URL database")
    got = run(venv, data_built["zos"], """
eng = fresh(None)
with Session(eng) as s:
    SqlKeyedStore(s, E).write(k('USER0001'), user('USER0001')); s.commit()
a, b = Session(eng), Session(eng)
out['a'] = SqlKeyedStore(a, E).read_for_update(k('USER0001')).resp.name
b.execute(sa.text('SET SESSION innodb_lock_wait_timeout = 1') if eng.dialect.name == 'mysql'
          else sa.text("SET lock_timeout = '1s'"))
out['b_read'] = SqlKeyedStore(b, E).read(k('USER0001')).resp.name      # a plain read does not wait
try:
    SqlKeyedStore(b, E).read_for_update(k('USER0001'))
    out['b'] = 'not blocked'
except sa.exc.OperationalError:
    out['b'] = 'waited'
b.rollback(); a.rollback()
out['b_after'] = SqlKeyedStore(b, E).read_for_update(k('USER0001')).resp.name
b.rollback(); a.close(); b.close()
""", database)
    assert (got["a"], got["b_read"], got["b"], got["b_after"]) == ("NORMAL", "NORMAL", "waited", "NORMAL")


def test_passwords_are_hashed_and_shown_only_after_sign_on(venv, data_built, database):
    got = run(venv, data_built["zos"], """
eng = fresh(None)
with Session(eng) as s:
    st = SqlKeyedStore(s, E)
    st.write(k('USER0001'), user('USER0001', pwd='SECRET1'))
    stored = s.execute(sa.select(E.table.c.sec_usr_pwd)).scalar_one()
    out['stored'] = [stored.startswith('$argon2id$'), 'SECRET1' in stored]
    pwd = lambda st: R.value(st.read(k('USER0001')).record, 'SEC-USR-PWD')
    out['placeholder'] = [pwd(st) == st.placeholder, st.placeholder == '\\xff' * 8]
    out['wrong'] = [st.sign_on(k('USER0001'), 'WRONG'), pwd(st) not in ('WRONG   ', 'SECRET1 ')]
    out['typed_placeholder'] = [st.sign_on(k('USER0001'), st.placeholder), pwd(st) != st.placeholder]
    out['right'] = [st.sign_on(k('USER0001'), 'SECRET1'), pwd(st)]
    out['nobody'] = SqlKeyedStore(s, E).sign_on(k('NOBODY'), 'SECRET1')
    other = SqlKeyedStore(s, E)                                # another task: the placeholder again
    out['other'] = R.value(other.read(k('USER0001')).record, 'SEC-USR-PWD') == other.placeholder
    # a rewrite that leaves the placeholder keeps the hash; a new value replaces it
    other.read_for_update(k('USER0001'))
    other.rewrite(k('USER0001'), user('USER0001', pwd=other.placeholder, fname='Bob'))
    out['kept'] = s.execute(sa.select(E.table.c.sec_usr_pwd)).scalar_one() == stored
    out['still'] = SqlKeyedStore(s, E).sign_on(k('USER0001'), 'SECRET1')
    other.read_for_update(k('USER0001'))
    other.rewrite(k('USER0001'), user('USER0001', pwd='NEWPASS'))
    out['new'] = [SqlKeyedStore(s, E).sign_on(k('USER0001'), 'SECRET1'),
                  SqlKeyedStore(s, E).sign_on(k('USER0001'), 'NEWPASS')]
    other.write(k('USER0002'), user('USER0002', pwd=other.placeholder))
    out['none'] = [SqlKeyedStore(s, E).sign_on(k('USER0002'), other.placeholder),
                   SqlKeyedStore(s, E).sign_on(k('USER0002'), '!')]
""", database)
    assert got["stored"] == [True, False]
    assert got["placeholder"] == [True, True]
    assert got["wrong"] == [False, True] and got["typed_placeholder"] == [False, True]
    assert got["right"] == [True, "SECRET1 "]
    assert got["nobody"] is False and got["other"] is True
    assert got["kept"] is True and got["still"] is True
    assert got["new"] == [False, True]
    assert got["none"] == [False, False]


def test_a_failed_sign_on_value_is_never_hashed_as_a_new_password(venv, data_built, database):
    got = run(venv, data_built["zos"], """
eng = fresh(None)
with Session(eng) as s:
    SqlKeyedStore(s, E).write(k('USER0001'), user('USER0001', pwd='SECRET1'))
    st = SqlKeyedStore(s, E)
    st.sign_on(k('USER0001'), st.placeholder)                   # shows a variant of the placeholder
    shown = st.read_for_update(k('USER0001')).record
    out['variant'] = R.value(shown, 'SEC-USR-PWD') != st.placeholder
    st.rewrite(k('USER0001'), shown)                             # the program writes back what it read
    out['still'] = SqlKeyedStore(s, E).sign_on(k('USER0001'), 'SECRET1')
""", database)
    assert got == {"variant": True, "still": True}


def test_a_concurrent_insert_of_the_same_key_is_duplicate(venv, data_built, database):
    got = run(venv, data_built["zos"], """
eng = fresh(None)
with Session(eng) as s:
    st = SqlKeyedStore(s, E)
    st.write(k('USER0001'), user('USER0001'))
    st._row = lambda key, lock=False: None                     # another request inserted it after the check
    out['dup'] = st.write(k('USER0001'), user('USER0001', fname='Other')).resp.name
    del st._row
    out['after'] = [st.write(k('USER0002'), user('USER0002')).resp.name,
                    R.value(st.read(k('USER0001')).record, 'SEC-USR-FNAME').rstrip()]
    s.commit()
""", database)
    assert got == {"dup": "DUPLICATE", "after": ["NORMAL", "Ada"]}


def test_a_text_field_holding_nul_is_refused_on_every_database(venv, data_built, database):
    """Postgres cannot hold X'00' in text: the record is refused everywhere (R23), a 422 online (a runtime
    refusal by its class ancestry), unless entities.json stores the field as bytes."""
    got = run(venv, data_built["zos"], """
eng = fresh(None)
bad = user('USER0001')[:8] + b'Ad\\x00' + user('USER0001')[11:]
with Session(eng) as s:
    st = SqlKeyedStore(s, E)
    try:
        st.write(k('USER0001'), bad)
        out['write'] = 'stored'
    except Exception as e:
        out['write'] = [type(e).__name__, [c.__name__ for c in type(e).__mro__], str(e)]
    out['nothing'] = st.read(k('USER0001')).resp.name
    import json as _j
    doc = schema.entities_doc()
    for c in next(e for e in doc['entities'] if e['store'] == 'file:USRSEC')['columns']:
        if c['name'] == 'sec_usr_fname':
            c['type'] = {'sql': 'bytes', 'length': 20}
    B = schema.entities(doc)['file:USRSEC']
    s.rollback()                                             # its read holds the table: let the drop through
    md = sa.MetaData(); schema._table(md, B.plan); md.drop_all(eng); md.create_all(eng)
    sb = SqlKeyedStore(s, B)
    sb.write(k('USER0001'), bad)
    back = sb.read(k('USER0001')).record
    out['bytes'] = back[:48] == bad[:48]
""", database)
    name, mro, msg = got["write"]
    assert name == "RefusedStore" and "RuntimeRefusal" in mro
    assert "sec_usr_fname" in msg and "X'00'" in msg and "bytes" in msg
    assert got["nothing"] == "NOT_FOUND" and got["bytes"] is True


def test_numbers_and_text_go_through_the_record_codec(venv, data_built, tmp_path):
    """A record with zoned signed decimals and a numeric key: row values as the program sees them, and back to
    the same bytes."""
    got = run(venv, data_built["zos"], """
doc = {'entities': [{'table': 'acct', 'store': 'file:ACCTDAT', 'record': 'cpy:REC', 'recoverable': True,
    'primary_key': ['acct_id'], 'columns': [
    {'name': 'acct_id', 'type': {'sql': 'decimal', 'precision': 11, 'scale': 0}, 'nullable': False,
     'field': 'cpy:REC#ACCT-ID'},
    {'name': 'status', 'type': {'sql': 'char', 'length': 1}, 'nullable': False, 'field': 'cpy:REC#ACCT-ACTIVE-STATUS'},
    {'name': 'bal', 'type': {'sql': 'decimal', 'precision': 12, 'scale': 2}, 'nullable': False,
     'field': 'cpy:REC#ACCT-CURR-BAL'},
    {'name': 'lim', 'type': {'sql': 'decimal', 'precision': 12, 'scale': 2}, 'nullable': False,
     'field': 'cpy:REC#ACCT-CREDIT-LIMIT'},
    {'name': 'opened', 'type': {'sql': 'char', 'length': 10}, 'nullable': False, 'field': 'cpy:REC#ACCT-OPEN-DATE'},
    {'name': 'filler', 'type': {'sql': 'char', 'length': 178}, 'nullable': False, 'field': 'cpy:REC#FILLER'}]}]}
A = schema.entities(doc)['file:ACCTDAT']
C = A.codec
rec = C.to_bytes({'ACCT-ID': '00000000042', 'ACCT-ACTIVE-STATUS': 'Y', 'ACCT-CURR-BAL': '-1234.56',
                  'ACCT-CREDIT-LIMIT': '5000.00', 'ACCT-OPEN-DATE': '2014-11-20'})
key = C.key({'ACCT-ID': '42'}, 'ACCT-ID')
row = A.row(key, rec)
out['row'] = {k: (v.decode('latin-1') if isinstance(v, bytes) else str(v)) for k, v in row.items()}
eng = schema.engine()
md = sa.MetaData(); schema._table(md, A.plan); md.create_all(eng)
with Session(eng) as s:
    st = SqlKeyedStore(s, A)
    st.write(key, rec)
    back = st.read(key).record
out['same'] = back == rec
out['back'] = back.decode('latin-1')[:40]
""", f"sqlite:///{tmp_path / 'n.db'}")
    row = got["row"]
    assert row["acct_id"] == "00000000042" and row["bal"] == "-1234.56" and row["lim"] == "5000.00"
    assert row["status"] == "Y" and row["opened"] == "2014-11-20"
    assert got["same"] is True, got["back"]


# --------------------------------------------------------------------------- the loader


def test_loader_round_trip(venv, data_built, database, tmp_path):
    """Records loaded from a fixed-length file and exported again are byte-identical, the password field aside
    (the clear passwords are not kept); a second load of the same keys loads nothing."""
    project = data_built["zos"]
    src, back = tmp_path / "users.dat", tmp_path / "back.dat"
    got = run(venv, project, f"""
fresh(None)
recs = [user(u, pwd=p, fname=f) for u, p, f in [('USER0002', 'PASS2', 'Grace'), ('ADMIN001', 'PASSWORD', 'Ada'),
        ('user0003', 'x', 'Émile'), ('00000009', 'PASS9', '')]]
open({str(src)!r}, 'wb').write(b''.join(recs))
out['n'] = len(recs)
""", database)
    loader = [str(venv), "scripts/load.py"]
    env = {"DATABASE_URL": database, "PATH": "/usr/bin:/bin"}
    p = subprocess.run(loader + ["load", "--store", "file:USRSEC", "--file", str(src)], cwd=project,
                       capture_output=True, text=True, env=env)
    assert p.returncode == 0 and p.stdout.strip() == "LOADED: file:USRSEC 4 records into usrsec", p.stdout + p.stderr
    p = subprocess.run(loader + ["load", "--store", "file:USRSEC", "--file", str(src)], cwd=project,
                       capture_output=True, text=True, env=env)
    assert p.returncode == 1 and p.stdout.splitlines()[0] == "record 1: key 'USER0002': DUPLICATE", p.stdout
    p = subprocess.run(loader + ["export", "--store", "file:USRSEC", "--file", str(back)], cwd=project,
                       capture_output=True, text=True, env=env)
    assert p.returncode == 0 and p.stdout.strip() == f"EXPORTED: file:USRSEC 4 records to {back}", p.stdout
    a, b = src.read_bytes(), back.read_bytes()
    recs_a = sorted([a[i:i + 80] for i in range(0, len(a), 80)], key=lambda r: r[:8].decode("latin-1")
                    .encode("cp037"))
    recs_b = [b[i:i + 80] for i in range(0, len(b), 80)]
    assert len(recs_b) == got["n"]
    assert [r[:48] + r[56:] for r in recs_b] == [r[:48] + r[56:] for r in recs_a]      # all but the password
    assert all(r[48:56] == b"\xff" * 8 for r in recs_b)                              # the placeholder
    got = run(venv, project, """
with Session(schema.engine()) as s:
    st = SqlKeyedStore(s, E)
    out['ok'] = [st.sign_on(k('USER0002'), 'PASS2'), st.sign_on(k('ADMIN001'), 'PASS2')]
""", database)
    assert got["ok"] == [True, False]                                                   # hashed on load


def test_loader_forms_and_refusals(venv, data_built, tmp_path):
    project = data_built["aix"]
    url = f"sqlite:///{tmp_path / 'l.db'}"
    run(venv, project, f"""
fresh(None)
open({str(tmp_path / 'lines.txt')!r}, 'wb').write(b'USER0001Ada\\r\\nUSER0002Alan\\n')
open({str(tmp_path / 'short.dat')!r}, 'wb').write(user('USER0001')[:79])
""", url)
    env = {"DATABASE_URL": url, "PATH": "/usr/bin:/bin"}
    loader = [str(venv), "scripts/load.py"]

    def load(*args):
        p = subprocess.run(loader + list(args), cwd=project, capture_output=True, text=True, env=env)
        return p.returncode, p.stdout.strip()

    assert load("load", "--store", "file:USRSEC", "--file", str(tmp_path / "lines.txt"), "--form", "lines") == \
        (0, "LOADED: file:USRSEC 2 records into usrsec")
    code, out = load("load", "--store", "file:USRSEC", "--file", str(tmp_path / "short.dat"))
    assert code == 1 and "79 bytes is not a whole number of 80-byte records" in out
    (tmp_path / "nul.dat").write_bytes(b"USER0009Ad\x00" + b" " * 69)
    code, out = load("load", "--store", "file:USRSEC", "--file", str(tmp_path / "nul.dat"))
    assert code == 1 and out.startswith("record 1: key 'USER0009': ") and "X'00'" in out
    assert load("load", "--store", "file:NOPE", "--file", "x")[0] == 2
    assert load("load", "--file", "x") == (2, "NEED_SETTINGS: --store")
    code, _ = load("export", "--store", "file:USRSEC", "--file", str(tmp_path / "u.txt"), "--form", "unloaded")
    data = (tmp_path / "u.txt").read_bytes()
    assert code == 0 and len(data) == 2 * 81 and data[:11] == b"USER0001Ada" and data[80:81] == b"\n"


def test_a_numbered_filler_is_the_codecs_filler():
    """codemap ids a record's FILLER as FILLER-1 (ids are unique); the converted project's record codec names it
    FILLER, as the source does (a record with a FILLER column, e.g. the account record, maps onto its codec)."""
    from conftest import SKILL
    columns = {}                    # the template's source, run without writing bytecode into the skill's folder
    exec(compile((SKILL / "templates/python/data/columns.py").read_text(), "columns.py", "exec"), columns)
    columns = type("columns", (), {"field_name": staticmethod(columns["field_name"])})
    assert columns.field_name("cpy:CVACT01Y#FILLER-1") == "FILLER"
    assert columns.field_name("cpy:CSUSR01Y#SEC-USR-FILLER") == "SEC-USR-FILLER"
    assert columns.field_name("cpy:REC#FILLER-OF-X") == "FILLER-OF-X"


def test_two_columns_on_one_codec_field_are_refused(venv, data_built, database):
    """S15: a second FILLER item (FILLER-2) resolves to the codec's FILLER as the first does: the data plan refuses
    it, naming the record and both columns, instead of binding two columns to one field."""
    got = run(venv, data_built["zos"], """
doc = schema.entities_doc()
acct = next(e for e in doc['entities'] if e['store'] == 'file:ACCTDAT')
filler = next(c for c in acct['columns'] if c['field'].endswith('#FILLER-1'))
acct['columns'].append({**filler, 'name': 'filler_2', 'field': filler['field'][:-1] + '2'})
try:
    schema.entities(doc)
    out['got'] = 'built'
except ValueError as e:
    out['got'] = str(e)
""", database)
    assert "acctdat" in got["got"] and "filler" in got["got"] and "filler_2" in got["got"], got
    assert "FILLER" in got["got"] and "file:ACCTDAT" in got["got"]
