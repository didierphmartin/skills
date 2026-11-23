"""The Java 21 + Spring Boot 3 target: everything the core asks of a target language.

The core (core_*.py, identical in every convert-to-<target> skill) calls only the names below.
"""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import sys
from pathlib import Path

import core_common as common
import core_layout
import javabytes
import javagen
import javanames

NAME = "java"
COMMENT = "//"
SKILL = "convert-to-java"
BUILD_NAME = "mvn test"
TEST_ROOT = "src/test/java"
TEST_SUFFIX = ".java"
CASES_DIR = "src/test/resources/equivalence"
STORES_FILE = "Stores.java"
check_package = javanames.check_package
BUILD_DIRS = {"target"}   # build output, never passed on as the node output
TEMPLATES = Path(__file__).resolve().parent / "templates"

CONTRACT = (
    "Fill answer_template and write it to /scratch/answer.json, then run place.py. Rules: use only this bundle; "
    "write no provenance comment (the script adds it); for a whole item put one file per target unit in `code` "
    "(path and package as given); for a part put only class members in `members` (methods, nested classes) "
    "and the imports they need: the script owns the class, its storage and its constructor, and names the "
    "collaborators in target.skeleton; every obligation gets `how` and `where`, or goes to `reported` with `why`; "
    "every obligation with test_required has a JUnit 5 test containing `// covers: <id>` (test helpers that are "
    "not tests go in `support`, under the same test folder); when the unit's observable has inputs and this item "
    "covers its entry, write `equivalence` (see answer_template); list in `signatures` "
    "every public or package method later items may call, exactly as written in the code; for each `binding` "
    "obligation set `bindings[<store>] = {record: <type id>, key: <Java type>}`.")

ident = javanames.java_ident
type_name = javanames.java_class
default_package = javanames.default_package
skeleton = javagen.skeleton

DECL = r"(?:public\s+|protected\s+|abstract\s+|final\s+|sealed\s+|non-sealed\s+|static\s+)*" \
       r"(?:class|interface|enum|record|@interface)\s+{name}\b"


def make_ctx(package, model):
    return javagen.TypeCtx(package, model)


def unit_file(fq: str) -> str:
    return "src/main/java/" + fq.replace(".", "/") + ".java"


def test_dir(package: str) -> str:
    return "src/test/java/" + package.replace(".", "/")


def key_type(model, record_id: str, key_field: str):
    """The Java type of a store's key field (boxed: it is a type argument), or None when the field is not found."""
    fields = (model.types.get(record_id) or model.units.get(record_id) or {}).get("fields", [])

    def find(fs):
        for f in fs:
            if f.get("id") == key_field:
                return f
            inner = (f.get("type") or {}).get("fields")
            hit = find(inner) if inner else None
            if hit:
                return hit
        return None
    f = find(fields)
    if not f:
        return None
    try:
        return javagen.java_type(f["type"], make_ctx("x", model), boxed=True)
    except javagen.Unmapped:
        return None


def storage_fqn(ctx, uid: str) -> str:
    return ctx.fqn(uid) + "Storage"


# --------------------------------------------------------------------------- answers


def code_template(u) -> str:
    return f"package {u['package']};\n\n... class {u['name']} ..."


def test_file(tgt) -> str:
    part = tgt["part"]
    name = tgt["units"][0]["name"] + (f"Part{part['n']}" if part and part["of"] > 1 else "")
    return f"{tgt['test_dir']}/{name}Test.java"


def check_members(mem: str, name: str, sk=None) -> list:
    errs = []
    if re.search(r"^\s*package\s", mem, re.M):
        errs.append("no package line (the script writes the class)")
    if re.search(DECL.format(name=re.escape(name)), mem):
        errs.append(f"no declaration of class {name} (the script writes the class)")
    return errs


def check_imports(imports) -> list:
    return [f"imports: {imp!r} is not an import name (write e.g. java.util.Objects)" for imp in imports or []
            if not re.fullmatch(r"(static\s+)?[A-Za-z_][\w.]*(\.\*)?", str(imp))]


def check_code(path: str, text: str, u) -> list:
    errs = []
    if not re.search(rf"^\s*package\s+{re.escape(u['package'])}\s*;", text, re.M):
        errs.append(f"{path}: first line must be `package {u['package']};`")
    if not re.search(r"\b" + DECL.format(name=re.escape(u["name"])), text):
        errs.append(f"{path}: must declare {u['name']}")
    return errs


def test_path_rule(p: str, tdir: str):
    if not p.startswith(tdir + "/") or not p.endswith("Test.java"):
        return f"tests: {p} must be {tdir}/<Name>Test.java"
    return None


def support_path_rule(p: str, tdir: str):
    if not p.startswith(tdir + "/") or not p.endswith(".java"):
        return f"support: {p} must be {tdir}/<Name>.java (test helpers only)"
    return None


def equivalence_answer(name: str, tdir: str, base: str) -> dict:
    """The adapter an item writes when the unit's observable has inputs: path, required text, template text."""
    cls = name + "Equivalence"
    return {"path": f"{tdir}/{cls}.java",
            "required": "public static EquivalenceResult run(EquivalenceCase c)",
            "template": f"public final class {cls} {{ public static EquivalenceResult run(EquivalenceCase c) {{ ... }} "
                        f"}}  (EquivalenceCase and EquivalenceResult are in {base}.support; the inputs and outputs "
                        f"are keyed by the names in the unit's observable)"}


def support_api(base):
    """The generated support package, as the signatures an answer may use."""
    return {"package": base + ".support", "api": [
        "Decimals.rounding(String modelName) -> RoundingMode",
        "Decimals.fit(BigDecimal v, int precision, int scale, RoundingMode m) -> Decimals.Fit "
        "(record: BigDecimal value(), boolean sizeError(), boolean ok())",
        "Decimals.truncateHigh(BigDecimal v, int precision, int scale, RoundingMode m) -> BigDecimal",
        "Decimals.exact(BigDecimal v, int precision, int scale, RoundingMode m) -> BigDecimal (throws ArithmeticException)",
        "FixedText.fit(String v, int length, String padding) -> String; FixedText.spaces(int length) -> String",
        "Ref<T>(T value): T get(), void set(T value)  (out / inout parameters)",
        "KeyedStore<K, R>: StoreResult<R> read(K), readForUpdate(K) (locks), rewrite(K, R) (needs and releases the "
        "lock), write(K, R), delete(K); void unlock(K)",
        "StoreResult<R>(Resp resp, R record): boolean normal()",
        "enum Resp { NORMAL, NOT_FOUND, DUPLICATE, LOCKED, NOT_LOCKED, ERROR }",
        "Commit: void commit(), void rollback()  (SpringCommit in production)",
        "BlockerException(String blocker, String evidence)",
        "EquivalenceCase(String name, Map<String,Object> inputs, Map<String,Object> outputs, "
        "Map<String, Map<String, List<Map<String,Object>>>> stores, String raises)  "
        "(stores: store id -> {\"before\": rows, \"after\": rows}; a row maps field names as in the model to values)",
        "EquivalenceResult(Map<String,Object> outputs, Map<String, List<Map<String,Object>>> storesAfter, String raised)",
        "tests only: InMemoryKeyedStore<K, R>(UnaryOperator<R> copy): put(K, R), R get(K), boolean isLocked(K), "
        "boolean anyLocked(), void endOfTask(); InMemoryCommit: List<String> points, onEnd(Runnable)",
        "tests only, per blocker: Recording<Name> implements <Name> (List<List<Object>> calls)"]}


# --------------------------------------------------------------------------- plan: project and generated classes


def write(repo: Path, rel: str, text: str):
    p = repo / (TEST_ROOT + "/" + rel[5:] if rel.startswith("test:") else "src/main/java/" + rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


RUNTIMES = Path(__file__).resolve().parent.parent / "runtimes"


def runtime_languages(model) -> list:
    """Source languages of the model that have a runtime pack in this skill."""
    langs = list(model.model.get("languages") or [])
    return [x for x in langs if (RUNTIMES / str(x) / "java").is_dir()]


def runtime_package(base: str, lang: str) -> str:
    return f"{base}.runtime.{lang}"


CI_FILES = {"Dockerfile": "Dockerfile", ".dockerignore": "dockerignore", ".github/workflows/build.yml": "build.yml"}


def scaffold_ci(repo: Path):
    """A Dockerfile that builds and tests the project from a clean checkout, and a CI workflow; written once (the
    user may edit them), with no host path and no key."""
    for rel, name in CI_FILES.items():
        f = repo / rel
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text((TEMPLATES / "ci" / name).read_text())


def runtime_info(base: str, model) -> list:
    """The runtime packs the converted code calls: their package and the API reference to read (relative to the
    skill folder)."""
    return [{"package": runtime_package(base, lang), "api": f"runtimes/{lang}/java/API.md"}
            for lang in runtime_languages(model)]


def scaffold(repo: Path, st, model):
    scaffold_ci(Path(repo))
    pkg = st["package"]
    pkg_path = pkg.replace(".", "/")
    for lang in runtime_languages(model):
        rp = runtime_package(pkg, lang)
        for f in sorted((RUNTIMES / lang / "java").glob("*.java")):
            write(repo, f"{rp.replace('.', '/')}/{f.name}", f.read_text().replace("@PKG@", pkg))
    pom = repo / "pom.xml"
    if not pom.exists():
        txt = (TEMPLATES / "pom.xml").read_text()
        txt = (txt.replace("@PKG@", pkg).replace("@ARTIFACT@", f"{common.safe(st['index_id'])}-java")
               .replace("@INDEX_ID@", st["index_id"]).replace("@INDEX_VERSION@", st["index_version"]))
        pom.write_text(txt)
    gi = repo / ".gitignore"
    have = gi.read_text().splitlines() if gi.exists() else []
    add = [x for x in (TEMPLATES / "gitignore").read_text().splitlines() if x and x not in have]
    if add:
        gi.write_text("\n".join(have + add) + "\n")
    for f in sorted((TEMPLATES / "support").glob("*.java")):
        write(repo, f"{pkg_path}/support/{f.name}", f.read_text().replace("@PKG@", pkg))


def scaffold_paths(repo, st) -> list:
    return list(CI_FILES) + _scaffold_paths(repo, st)


def _scaffold_paths(repo, st) -> list:
    pkg = "src/main/java/" + st["package"].replace(".", "/")
    return ["pom.xml", f"{pkg}/support", f"{pkg}/runtime"]


def generate(repo: Path, m, st, header) -> tuple:
    """Shared record types, unit storage classes, blocker stubs. Returns (generated entries, notes)."""
    ctx = javagen.TypeCtx(st["package"], m)
    gen, notes = {}, []
    langs = set(runtime_languages(m))

    def bytes_for(owner, fields):
        lang = core_layout.language_of(owner)
        return runtime_package(st["package"], lang) if lang in langs and core_layout.has_layout(fields) else None
    for tid, t in m.types.items():
        fq = ctx.fqn(tid)
        pkg, name = fq.rsplit(".", 1)
        rt = bytes_for(t, t["fields"])
        if rt:
            src, api, n = javabytes.record_class(name, t, pkg, header([tid], common.all_evidence(t)), ctx, rt)
        else:
            src, api, n = javagen.record_class(name, t["fields"], pkg, header([tid], common.all_evidence(t)), ctx)
        rel = fq.replace(".", "/") + ".java"
        write(repo, rel, src)
        gen[fq] = {"kind": "type", "source_ids": [tid], "api": api, "files": ["src/main/java/" + rel]}
        notes += n
    for uid, u in m.units.items():
        if u.get("kind") == "module" and u.get("fields"):
            fq = storage_fqn(ctx, uid)
            pkg, name = fq.rsplit(".", 1)
            rt = bytes_for(u, u["fields"])
            if rt:
                src, api, n = javabytes.storage_class(name, u["fields"], pkg,
                                                      header([uid], common.all_evidence(u["fields"])), ctx, rt)
            else:
                src, api, n = javagen.record_class(name, u["fields"], pkg,
                                                   header([uid], common.all_evidence(u["fields"])), ctx)
            rel = fq.replace(".", "/") + ".java"
            write(repo, rel, src)
            gen[fq] = {"kind": "storage", "source_ids": [uid], "api": api, "files": ["src/main/java/" + rel]}
            notes += n
    for bid in m.blockers():
        files, api, n = javagen.blocker_files(m, bid, ctx, header([bid], m.blockers()[bid].get("evidence", [])))
        notes += n
        paths = []
        for rel, src in files.items():
            write(repo, rel, src)
            paths.append((TEST_ROOT + "/" + rel[5:]) if rel.startswith("test:") else "src/main/java/" + rel)
        bq = ctx.blocker_fqn(bid)
        gen[bq] = {"kind": "blocker", "source_ids": [bid], "api": api, "files": paths, "stub": bq + "Stub",
                   "fake": bq.rsplit(".", 1)[0] + ".Recording" + bq.rsplit(".", 1)[1]}
        if javagen.provided_args(m, bid, ctx) is not None:
            gen[bq]["provided"] = bq + "Provided"
    return gen, notes


# --------------------------------------------------------------------------- place: assembling a split unit


def assemble_text(model, st, unit, ctx, parts, sk, order) -> tuple:
    """(path, source without provenance) of a unit written in parts, part 1 first."""
    fq = sk["class_fqn"]
    pkg, name = fq.rsplit(".", 1)
    imports = list(dict.fromkeys(javagen.IMPORTS + [f"{st['package']}.support.*"]
                                 + [i for p in parts for i in p.get("imports", [])]))
    lines = [f"package {pkg};", ""] + [f"import {i};" for i in imports] + [""]
    lines.append(f"/** Converted unit {unit['id']} ({unit.get('lang_kind') or unit.get('kind')}), assembled from "
                 f"{', '.join(order)}, part 1 first. */")
    decl = sk.get("declaration")
    lines.append((decl["header"] if decl else f"public class {name}") + " {")
    if sk.get("storage_fqn"):
        lines += ["    /** The unit's data (one instance per run). */",
                  f"    final {sk['storage_fqn']} {sk['storage_field']} = new {sk['storage_fqn']}();"]
    for c in sk["collaborators"]:
        lines.append(f"    private final {c['type']} {c['name']};")
    if sk.get("constructor") and sk["collaborators"]:
        lines.append(f"    {sk['constructor']} {{")
        lines += [f"        this.{c['name']} = {c['name']};" for c in sk["collaborators"]]
        lines.append("    }")
    if sk.get("storage_fqn"):
        lines.append(f"    public {sk['storage_fqn']} storage() {{ return {sk['storage_field']}; }}")
    for n, p in enumerate(parts, 1):
        lines += ["", f"    // ---- part {n}/{len(parts)}: {p['item']} ({', '.join(p['routines'])})"]
        lines += ["    " + x if x.strip() else "" for x in p["members"].strip("\n").splitlines()]
    lines.append("}")
    return unit_file(fq), "\n".join(lines)


# --------------------------------------------------------------------------- finish


def equivalence_test(st, u, uid, cases_name) -> tuple:
    """(path, source) of the generated test replaying <unit>.cases.json."""
    src = ((TEMPLATES / "EquivalenceTest.java.tmpl").read_text().replace("@PKG@", u["package"])
           .replace("@BASE@", st["package"]).replace("@NAME@", u["name"]).replace("@UNIT_ID@", uid)
           .replace("@CASES@", f"/equivalence/{cases_name}"))
    return f"{test_dir(u['package'])}/{u['name']}EquivalenceTest.java", src


START_DEPS = {
    "none": [("com.fasterxml.jackson.core", "jackson-databind", "test")],
    "cli": [("com.fasterxml.jackson.core", "jackson-databind", None)],
    "rest": [("org.springframework.boot", "spring-boot-starter-web", None)],
    "both": [("org.springframework.boot", "spring-boot-starter-web", None)],
}
ENTRY_SIGNATURE = "public Map<String, Object> start(Map<String, String> inputs)"
BATCH_SIGNATURE = "public int run(String parm)"


def unit_key(name: str) -> str:
    """The name a start point uses for a unit: `intcalc`, `transfer-service`."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", name).lower()


def _pom_start_deps(repo, start):
    pom = repo / "pom.xml"
    txt = pom.read_text()
    a, b = "<!-- convert-to-java:start-deps", "<!-- /convert-to-java:start-deps -->"
    if a not in txt or b not in txt:
        return
    deps = "".join(f"    <dependency>\n      <groupId>{g}</groupId>\n      <artifactId>{x}</artifactId>\n"
                   + (f"      <scope>{sc}</scope>\n" if sc else "") + "    </dependency>\n"
                   for g, x, sc in START_DEPS[start])
    i = txt.index(a)
    i = txt.index("\n", i) + 1
    j = txt.index(b)
    j = txt.rindex("\n", 0, j) + 1
    pom.write_text(txt[:i] + deps + txt[j:])


def start_points(repo, st, model, ctx, starts, header) -> dict:
    """Application, command line runner and REST controller for --start (the wiring comes in finish)."""
    start = st.get("start") or "none"
    _pom_start_deps(repo, start)
    if start == "none" or not starts:
        return {}
    pkg = st["package"]
    tables = any(x["store"].startswith("table:") for u in model.units.values() for x in u.get("stores", []))
    app = (TEMPLATES / "Application.java").read_text().replace("@PKG@", pkg)
    if not tables:
        app = app.replace("@SpringBootApplication", "@SpringBootApplication(exclude = "
                          "org.springframework.boot.autoconfigure.jdbc.DataSourceAutoConfiguration.class)")
    if start in ("cli", "both"):
        app = app.replace("import org.springframework.boot.SpringApplication;",
                          "import org.springframework.boot.SpringApplication;\nimport org.springframework.boot.WebApplicationType;"
                          "\nimport org.springframework.boot.builder.SpringApplicationBuilder;")
        app = app.replace("        SpringApplication.run(Application.class, args);",
                          "        if (args.length > 0) {   // a command: run it without the web server, then exit\n"
                          "            System.exit(SpringApplication.exit(new SpringApplicationBuilder(Application.class)\n"
                          "                    .web(WebApplicationType.NONE).run(args)));\n"
                          "        }\n"
                          "        SpringApplication.run(Application.class, args);")
    files = {f"{pkg.replace('.', '/')}/Application.java": app}
    h = header([x["unit"] for x in starts], [])
    sp = f"{pkg}.start"
    if start in ("cli", "both"):
        files[f"{sp.replace('.', '/')}/CliRunner.java"] = h + "\n" + f"""package {sp};

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.boot.CommandLineRunner;
import org.springframework.stereotype.Component;

/** Command line: `<unit> --<input> <value> ...` (units: Wiring.UNITS); prints the outputs as JSON. */
@Component
public class CliRunner implements CommandLineRunner {{
    @Override
    public void run(String... args) throws Exception {{
        if (args.length > 0) {{
            System.out.println(line(args[0], java.util.Arrays.copyOfRange(args, 1, args.length)));
        }}
    }}

    public static String line(String unit, String... args) throws Exception {{
        Map<String, String> names = Wiring.inputNames(unit);
        Map<String, String> in = new LinkedHashMap<>();
        for (int i = 0; i + 1 < args.length; i += 2) {{
            String key = args[i].replaceFirst("^--", "");
            in.put(names.getOrDefault(key, key), args[i + 1]);
        }}
        return new ObjectMapper().writeValueAsString(Wiring.start(unit, in));
    }}
}}
"""
    if start in ("rest", "both"):
        files[f"{sp.replace('.', '/')}/StartController.java"] = h + "\n" + f"""package {sp};

import java.util.Map;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/** HTTP: POST /<unit> with the inputs as a JSON object (units: Wiring.UNITS); answers the outputs. */
@RestController
public class StartController {{
    @PostMapping("/{{unit}}")
    public Map<String, Object> start(@PathVariable String unit, @RequestBody Map<String, String> inputs) {{
        return Wiring.start(unit, inputs);
    }}
}}
"""
    wrel = f"{sp.replace('.', '/')}/Wiring.java"
    if not (repo / "src/main/java" / wrel).exists():   # finish.py replaces it; until then the project compiles
        files[wrel] = h + "\n" + f"""package {sp};

import java.util.List;
import java.util.Map;

/** Placeholder until finish.py wires the started units: every call says so. */
public final class Wiring {{
    public static final List<String> UNITS = List.of();

    private Wiring() {{ }}

    public static Map<String, Object> start(String unit, Map<String, String> inputs) {{
        throw new IllegalStateException("not wired yet: finish.py writes this class");
    }}

    public static Map<String, String> inputNames(String unit) {{ return Map.of(); }}

    public static List<String> inputs(String unit) {{ return List.of(); }}

    public static List<String> outputs(String unit) {{ return List.of(); }}
}}
"""
    paths = []
    for rel, src in files.items():
        write(repo, rel, src)
        paths.append("src/main/java/" + rel)
    return {f"{sp}.(start)": {"kind": "start", "source_ids": [x["unit"] for x in starts], "api": [], "files": paths}}


def _jstr(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


class _Wiring:
    def __init__(self, model, ctx, done, bindings):
        self.model, self.ctx, self.done, self.bindings = model, ctx, done, bindings
        self.stores = {}           # method name -> (return type, body)
        self.problems = []

    def store(self, name, rtype, body):
        self.stores.setdefault(name, (rtype, body))
        return f"Stores.{name}()"

    def missing(self, what, rtype):
        name = javanames.java_ident(what.rsplit(".", 1)[-1])
        self.problems.append(f"{what}: not built in memory — plug it in Stores.{name}()")
        return self.store(name, rtype, f'throw new IllegalStateException("{what}: plug it in Stores.{name}()");')

    def unit_ctor(self, uid):
        name = self.ctx.fqn(uid).rsplit(".", 1)[1]
        for led in self.done.values():
            for s in (led.get("signatures") or {}).get(uid, []):
                m = re.match(rf"\s*public\s+{re.escape(name)}\s*\((.*)\)\s*$", s)
                if m:
                    return [p.strip() for p in m.group(1).split(",") if p.strip()]
        return []

    def by_type(self, t):
        simple = re.sub(r"<.*>", "", t).strip().rsplit(".", 1)[-1]
        for uid in self.model.units:
            if self.ctx.fqn(uid).rsplit(".", 1)[-1] == simple and uid not in (self.model.model.get("tests") or []):
                return uid
        return None

    def build(self, uid, depth=0):
        if depth > 8:
            return self.missing(self.ctx.fqn(uid), self.ctx.fqn(uid))
        unit = self.model.units[uid]
        fq = self.ctx.fqn(uid)
        if (unit.get("type_info") or {}).get("category") == "interface":
            impl = [u for u, x in self.model.units.items() if uid in ((x.get("type_info") or {}).get("implements") or [])]
            if len(impl) == 1:
                return self.build(impl[0], depth + 1)
            return self.missing(fq, fq)
        sk = javagen.skeleton(self.model, unit, self.ctx, self.bindings)
        args = []
        if sk:
            for c in sk["collaborators"]:
                if c.get("store") and c["type"].startswith("KeyedStore<") and "?" not in c["type"]:
                    rec = c["type"][len("KeyedStore<"):-1].split(",", 1)[1].strip()
                    args.append(self.store(c["name"], c["type"], f"return new InMemoryKeyedStore<>({rec}::copy);"))
                elif c.get("store") and c["type"].startswith("KeyedStore<"):
                    args.append(self.store(c["name"], "KeyedStore<Object, Object>",
                                           "return new InMemoryKeyedStore<>(r -> r);"))
                elif c.get("transactions"):
                    args.append(self.store("commit", "Commit", "return new InMemoryCommit();"))
                elif c.get("blocker"):
                    kind = "Provided" if javagen.provided_args(self.model, c["blocker"], self.ctx) is not None else "Stub"
                    args.append(f"new {self.ctx.blocker_fqn(c['blocker'])}{kind}()")
                elif c.get("unit"):
                    args.append(self.build(c["unit"], depth + 1))
                else:
                    args.append(self.missing(c["type"], c["type"]))
        else:
            for p in self.unit_ctor(uid):
                t = p.rsplit(" ", 1)[0].strip()
                dep = self.by_type(t)
                args.append(self.build(dep, depth + 1) if dep else self.missing(t, t))
        return f"new {fq}({', '.join(args)})"


def wiring(repo, st, model, done, ctx, starts, header) -> tuple:
    """Wiring.java (regenerated), Stores.java (written once: the place to plug real data in), StartSmokeTest."""
    if not starts:
        return [], []
    pkg = st["package"]
    sp = f"{pkg}.start"
    w = _Wiring(model, ctx, done, common.bindings(repo, model, sys.modules[__name__]))
    cases, builders, inames, ins, outs = [], [], [], [], []
    keys = []
    for x in starts:
        uid = x["unit"]
        fq = ctx.fqn(uid)
        name = fq.rsplit(".", 1)[1]
        key = unit_key(name)
        keys.append(key)
        expr = w.build(uid)
        builders.append(f"    /** {uid}, started at {x['routine']}. */\n    public static {fq} build{name}() {{\n"
                        f"        return {expr};\n    }}")
        cases.append(f"            case {_jstr(key)}: return build{name}().start(inputs);")
        pairs = ", ".join(f"{_jstr(i.lower().replace('_', '-'))}, {_jstr(i)}" for i in x["inputs"])
        inames.append(f"            case {_jstr(key)}: return Map.of({pairs});")
        ins.append(f"            case {_jstr(key)}: return List.of({', '.join(_jstr(i) for i in x['inputs'])});")
        outs.append(f"            case {_jstr(key)}: return List.of({', '.join(_jstr(o) for o in x['outputs'])});")
    unknown = '            default: throw new IllegalArgumentException("unknown unit " + unit + "; known: " + UNITS);'
    wsrc = f"""{header}
package {sp};

import java.util.List;
import java.util.Map;

/** Builds each started unit with its collaborators (one instance per start) and starts it. Regenerated by
 * finish.py: change Stores.java, not this file. */
public final class Wiring {{
    private Wiring() {{
    }}

    public static final List<String> UNITS = List.of({', '.join(_jstr(k) for k in keys)});

    public static Map<String, Object> start(String unit, Map<String, String> inputs) {{
        switch (unit) {{
{chr(10).join(cases)}
{unknown}
        }}
    }}

    /** Command-line option name (lower case, `-`) to the input name in the model. */
    public static Map<String, String> inputNames(String unit) {{
        switch (unit) {{
{chr(10).join(inames)}
{unknown}
        }}
    }}

    public static List<String> inputs(String unit) {{
        switch (unit) {{
{chr(10).join(ins)}
{unknown}
        }}
    }}

    public static List<String> outputs(String unit) {{
        switch (unit) {{
{chr(10).join(outs)}
{unknown}
        }}
    }}

{chr(10).join(builders)}
}}
"""
    written, notes = [], list(w.problems)
    write(repo, f"{sp.replace('.', '/')}/Wiring.java", wsrc)
    written.append(f"src/main/java/{sp.replace('.', '/')}/Wiring.java")
    stores_rel = f"{sp.replace('.', '/')}/Stores.java"
    stores_path = repo / "src/main/java" / stores_rel
    methods = "\n\n".join(f"    public static {t} {n}() {{\n        {b}\n    }}" for n, (t, b) in w.stores.items())
    if not stores_path.exists():
        write(repo, stores_rel, f"""{header}
package {sp};

import {pkg}.support.*;

/** The one place to plug real data in: each method gives a started unit what it reads and writes. In memory by
 * default (empty at each start). Written once by finish.py and never overwritten: edit it freely. */
public final class Stores {{
    private Stores() {{
    }}

{methods}
}}
""")
        written.append("src/main/java/" + stores_rel)
    else:
        have = stores_path.read_text()
        for n in w.stores:
            if not re.search(rf"\b{n}\s*\(", have):
                notes.append(f"Stores.java has no {n}(): add `public static {w.stores[n][0]} {n}()`")
    tests = []
    start = st.get("start")
    for x, key in zip(starts, keys):
        nm = javanames.java_class(key)
        inputs = "\n".join(f"        in.put({_jstr(i)}, \"\");" for i in x["inputs"])
        checks = [f"            assertTrue(Wiring.start({_jstr(key)}, in).keySet().containsAll(Wiring.outputs({_jstr(key)})));"]
        if start in ("cli", "both"):
            checks.append(f"            assertTrue(CliRunner.line({_jstr(key)}).startsWith(\"{{\"));")
        if start in ("rest", "both"):
            checks.append(f"            assertTrue(new StartController().start({_jstr(key)}, in).keySet()"
                          f".containsAll(Wiring.outputs({_jstr(key)})));")
        tests.append(f"""    @Test
    void starts{nm}() throws Exception {{
        Map<String, String> in = new HashMap<>();
{inputs}
        try {{
{chr(10).join(checks)}
        }} catch (IllegalStateException e) {{
            assertTrue(e.getMessage().contains("Stores."), e.getMessage());   // reported: plug it in Stores
        }}
    }}""")
    tsrc = f"""{header}
package {sp};

import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.HashMap;
import java.util.Map;
import org.junit.jupiter.api.Test;

/** Each start point runs through the wiring on in-memory data. */
class StartSmokeTest {{
{chr(10).join(tests)}
}}
"""
    trel = f"{TEST_ROOT}/{sp.replace('.', '/')}/StartSmokeTest.java"
    (repo / trel).parent.mkdir(parents=True, exist_ok=True)
    (repo / trel).write_text(tsrc, encoding="utf-8")
    written.append(trel)
    return written, notes


def _no_batch_entry(model) -> list:
    """Names of the model's units that are not batch entry points (their oracle cases are skipped with that reason)."""
    batch = {x["unit"] for x in model.starts()[0] if "batch" in x["kinds"]}
    return sorted(u["name"] for uid, u in model.units.items() if uid not in batch)


def batch(repo, st, model, done, ctx, starts, header, with_cases) -> tuple:
    """start/Batch.java (the batch programs: run(program, parm) as a run unit, and main), and, with oracle cases,
    OracleCasesTest.java (one test per recorded case of each program). Returns (written paths, notes)."""
    langs = runtime_languages(model)
    if not langs:
        return [], [f"{', '.join(x['unit'] for x in starts)}: no runtime pack for {model.model.get('languages')}: "
                    f"no batch launcher"]
    pkg = st["package"]
    sp = f"{pkg}.start"
    rt = runtime_package(pkg, langs[0])
    w = _Wiring(model, ctx, done, common.bindings(repo, model, sys.modules[__name__]))
    names = [model.units[x["unit"]]["name"] for x in starts]
    cases = "\n".join(f'            case {_jstr(n)} -> {w.build(x["unit"])}.run(parm);' for n, x in zip(names, starts))
    src = f"""{header}
package {sp};

import {rt}.Program;
import {rt}.ReturnCode;
import java.util.List;

/** The batch programs: each runs as a run unit (RETURN-CODE from 0, STOP RUN ends it, files closed at the end). */
public final class Batch {{
    public static final List<String> PROGRAMS = List.of({", ".join(_jstr(n) for n in names)});

    private Batch() {{ }}

    /** Runs `program` with the run's parameter text; returns RETURN-CODE (the exit status is its low byte). */
    public static int run(String program, String parm) {{
        return Program.run(() -> ReturnCode.set(switch (program) {{
{cases}
            default -> throw new IllegalArgumentException("unknown program " + program + "; known: " + PROGRAMS);
        }}));
    }}

    /** `java ... Batch <program> [parm]`: the exit status is RETURN-CODE modulo 256. */
    public static void main(String[] args) {{
        System.exit(Program.exitStatus(run(args.length > 0 ? args[0] : "", args.length > 1 ? args[1] : "")));
    }}
}}
"""
    rel = f"{sp.replace('.', '/')}/Batch.java"
    write(repo, rel, src)
    paths = ["src/main/java/" + rel]
    no_entry = ", ".join(_jstr(n) for n in _no_batch_entry(model))
    if with_cases:
        test = f"""{header}
package {sp};

import static org.junit.jupiter.api.Assertions.assertEquals;

import {rt}.OracleCase;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Assumptions;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.TestFactory;

/** Every recorded case of the original programs (ORACLE_CASES: one folder per program, one per case): rc, stdout,
 *  stderr and each output file must be identical. Skipped when ORACLE_CASES is not set. */
class OracleCasesTest {{
    /** Programs of the model with no batch entry point: their cases cannot run until the model gives one. */
    static final List<String> NO_ENTRY = List.of({no_entry});

    @TestFactory
    List<DynamicTest> oracleCases() throws Exception {{
        String root = System.getenv("ORACLE_CASES");
        Assumptions.assumeTrue(root != null && !root.isEmpty(), "ORACLE_CASES is not set: no oracle case runs");
        List<DynamicTest> out = new ArrayList<>();
        List<Path> programs;
        try (var s = Files.list(Paths.get(root))) {{
            programs = s.filter(Files::isDirectory).sorted().toList();
        }}
        for (Path dir : programs) {{
            String program = dir.getFileName().toString();
            try (var s = Files.list(dir)) {{
                for (Path c : s.sorted().toList()) {{
                    if (!Files.exists(c.resolve("case.json"))) continue;
                    out.add(DynamicTest.dynamicTest(program + "/" + c.getFileName(), () -> {{
                        Assumptions.assumeTrue(Batch.PROGRAMS.contains(program), program + ": " + (NO_ENTRY.contains(program)
                                ? "no batch entry in the model" : "not converted yet"));
                        assertEquals(List.of(), OracleCase.compare(c, OracleCase.run(c, parm -> Batch.run(program, parm))));
                    }}));
                }}
            }}
        }}
        return out;
    }}
}}
"""
        trel = f"{TEST_ROOT}/{sp.replace('.', '/')}/OracleCasesTest.java"
        (repo / trel).parent.mkdir(parents=True, exist_ok=True)
        (repo / trel).write_text(test, encoding="utf-8")
        paths.append(trel)
    return paths, list(w.problems)


def build(repo, skip=False, env=None) -> tuple:
    """(state ok|failed|skipped, report line, output tail)."""
    if skip:
        return "skipped", "build: skipped (--no-build); run `mvn test` in the repository", []
    if not common.which("mvn"):
        return "skipped", "build: not run (no Maven here); run `mvn test` in the repository", []
    p = subprocess.run(["mvn", "-q", "-B", "test"], cwd=repo, capture_output=True, text=True,
                       env=dict(os.environ, **(env or {})))
    tail = (p.stdout + p.stderr).strip().splitlines()[-40:]
    if p.returncode == 0:
        return "ok", "build: mvn test passed", tail
    return "failed", "build: mvn test FAILED", tail


def _javac():
    home = os.environ.get("JAVA_HOME")
    if home and (Path(home) / "bin" / "javac").exists():
        return str(Path(home) / "bin" / "javac")
    return common.which("javac")


def _classpath(repo: Path):
    """The project's test classpath, resolved once by Maven and cached per pom.xml; None when it cannot be."""
    pom = repo / "pom.xml"
    digest = hashlib.sha256(pom.read_bytes()).hexdigest()
    cache, stamp = common.state_dir(repo) / "cache" / "classpath.txt", common.state_dir(repo) / "cache" / "classpath.pom"
    cache.parent.mkdir(parents=True, exist_ok=True)
    if cache.exists() and stamp.exists() and stamp.read_text() == digest:
        return cache.read_text().strip()
    if not common.which("mvn"):
        return None
    for offline in (["-o"], []):
        p = subprocess.run(["mvn", "-q", "-B", *offline, "dependency:build-classpath", "-Dmdep.includeScope=test",
                            f"-Dmdep.outputFile={cache}"], cwd=repo, capture_output=True, text=True)
        if p.returncode == 0 and cache.exists():
            stamp.write_text(digest)
            return cache.read_text().strip()
    return None


_ERROR = re.compile(r"^(.*?\.java):(\d+): error: (.*)$")


def compile_check(repo) -> tuple:
    """("ok" | "failed" | "skipped", errors): javac over src/main/java and src/test/java as they are on disk."""
    repo = Path(repo)
    javac = _javac()
    if not javac:
        return "skipped", ["no javac here"]
    cp = _classpath(repo)
    if cp is None:
        return "skipped", ["the classpath could not be resolved (no Maven, or it failed)"]
    srcs = [str(p) for d in ("src/main/java", "src/test/java") for p in sorted((repo / d).rglob("*.java"))]
    if not srcs:
        return "ok", []
    out = Path(tempfile.mkdtemp(prefix="convert-javac-"))
    try:
        args = out / "args.txt"
        args.write_text("\n".join(f'"{s}"' for s in srcs))
        p = subprocess.run([javac, "-d", str(out / "classes"), "-cp", cp, "-proc:none", "-encoding", "UTF-8",
                            "-Xmaxerrs", "100", "-nowarn", f"@{args}"], capture_output=True, text=True)
    finally:
        shutil.rmtree(out, ignore_errors=True)
    if p.returncode == 0:
        return "ok", []
    errs, lines = [], (p.stdout + p.stderr).splitlines()
    for i, line in enumerate(lines):
        m = _ERROR.match(line)
        if not m:
            continue
        path = Path(m.group(1))
        rel = path.relative_to(repo) if path.is_relative_to(repo) else path
        detail = [x.strip() for x in lines[i + 1:i + 5] if x.strip().startswith(("symbol:", "location:"))]
        try:
            shift = 1 if path.read_text(encoding="utf-8").startswith(f"{COMMENT} {SKILL}:") else 0
        except OSError:
            shift = 0
        line_no = int(m.group(2)) - shift
        errs.append(f"{rel}:{line_no}: {m.group(3)}" + (f" ({'; '.join(detail)})" if detail else ""))
    return "failed", errs or [x for x in lines if x.strip()][:20]


_JAVA_TOKEN = re.compile(r"""
    //[^\n]*|/\*.*?(?:\*/|\Z)                      # comments
  | (?P<text>\"\"\".*?(?:\"\"\"|\Z))                # text block
  | (?P<str>\"(?:\\.|[^\"\\\n])*(?:\"|$))           # string
  | (?P<chr>'(?:\\.|[^'\\\n])*(?:'|$))               # char
  | (?P<word>[A-Za-z_$][\w$]*|\d[\w.]*)
  | (?P<op>->|::|==|!=|<=|>=|&&|\|\||\+\+|--|[-+*/%&|^]=|\S)
""", re.X | re.S | re.M)


def code_tokens(text: str, stop: list | None = None) -> list:
    """The code's tokens without comments and layout; a string, a text block or a char literal is one token, and a
    comma right before `)` is dropped. A fragment that stops early (an unclosed block comment or text block, which
    runs to the end) gives the tokens read so far, and appends to `stop` (when given) the line where it opens."""
    out = []
    for m in _JAVA_TOKEN.finditer(text):
        t = m.group()
        if stop is not None and ((t.startswith("/*") and (len(t) < 4 or not t.endswith("*/")))
                                 or (m.lastgroup == "text" and (len(t) < 6 or not t.endswith('"""')))):
            stop.append(text.count("\n", 0, m.start()) + 1)
        if m.lastgroup is None:
            continue
        if t == ")" and out and out[-1] == ",":
            out.pop()
        out.append(t)
    return out
