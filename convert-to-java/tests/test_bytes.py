"""Records and unit storage generated as byte views (phase 2 brief §2) on the CardDemo export: no "Not generated"
line for a phase 4 item, the whole project compiles, and the views read and write the bytes as the original does."""
import subprocess

import pytest

import helpers  # noqa: F401  (puts scripts/ on the path)
from helpers import run
import core_common as common
import phase4
import target_lang as T

pytestmark = pytest.mark.skipif(not phase4.CARDDEMO.is_dir(), reason="no CardDemo export")


@pytest.fixture(scope="module")
def planned(tmp_path_factory):
    repo = tmp_path_factory.mktemp("cd") / "repo"
    p = run("plan.py", "--model", phase4.CARDDEMO, "--repo", repo, "--mode", "chat", "--start", "none", check=0)
    return repo, p.stdout


def test_no_not_generated_line_for_a_phase4_item(planned):
    _, out = planned
    m = common.load_model(str(phase4.CARDDEMO))
    ids = phase4.scope(m)
    lines = [x for x in out.splitlines() if x.startswith("Not generated")]
    assert [x for x in lines if phase4.in_scope(x, ids)] == []


@pytest.mark.skipif(not common.which("mvn"), reason="no Maven")
def test_the_generated_project_compiles(planned):
    repo, _ = planned
    assert T.compile_check(repo) == ("ok", [])


VIEWS = """package converted.%(pkg)s;

import static org.junit.jupiter.api.Assertions.*;

import converted.%(pkg)s.app.Cbact01cStorage;
import converted.%(pkg)s.types.AccountRecord;
import java.math.BigDecimal;
import java.util.HexFormat;
import org.junit.jupiter.api.Test;

class BytesViewTest {
    @Test
    void anOverlayReadsTheBytesItsBaseWrote() {
        Cbact01cStorage s = new Cbact01cStorage();
        s.setTwoBytesBinary(0x4142);
        assertEquals("A", s.getTwoBytesAlpha().getTwoBytesLeft());
        assertEquals("B", s.getTwoBytesAlpha().getTwoBytesRight());
        s.setWsReissueDate("2022-07-18");
        assertEquals("2022-07-18", s.getWsAcctReissueDate().area().string());
    }

    @Test
    void storageStartsAsX00ThenTheInitialValues() {
        Cbact01cStorage s = new Cbact01cStorage();
        assertEquals("N", s.getEndOfFile());
        assertEquals(0, s.getTwoBytesBinary());
        AccountRecord a = new AccountRecord();
        assertArrayEquals(new byte[AccountRecord.LENGTH], a.toBytes());
    }

    @Test
    void recordFieldsAreStoredAsTheOriginalStoresThem() {
        AccountRecord a = new AccountRecord();
        a.setAcctCurrBal(new BigDecimal("-1234567.89"));
        assertEquals("00012345678R", a.area().slice(12, 12).string());
        AccountRecord b = new AccountRecord();
        b.fromBytes(a.toBytes());
        assertEquals(new BigDecimal("-1234567.89"), b.getAcctCurrBal());
        AccountRecord c = a.copy();
        c.setAcctCurrBal(BigDecimal.ONE);
        assertEquals(new BigDecimal("-1234567.89"), a.getAcctCurrBal());
    }
}
"""


@pytest.mark.skipif(not common.which("mvn"), reason="no Maven")
def test_views_behave_as_the_original_storage(planned):
    repo, _ = planned
    pkg = common.load_state(repo)[0]["package"].split(".", 1)[1]
    t = repo / "src/test/java/converted" / pkg / "BytesViewTest.java"
    t.parent.mkdir(parents=True, exist_ok=True)
    t.write_text(VIEWS % {"pkg": pkg})
    try:
        p = subprocess.run(["mvn", "-o", "-q", "-B", "test", "-Dtest=BytesViewTest", "-Dsurefire.failIfNoSpecifiedTests=false"],
                           cwd=repo, capture_output=True, text=True)
        assert p.returncode == 0, "\n".join(x for x in (p.stdout + p.stderr).splitlines()
                                            if "ERROR" in x or "expected" in x)[:4000]
        report = next((repo / "target/surefire-reports").glob("*BytesViewTest.xml")).read_text()
        assert 'tests="3"' in report and 'failures="0"' in report
    finally:
        t.unlink()


def test_project_has_a_dockerfile_and_ci_without_host_paths_or_keys(planned):
    repo, _ = planned
    for rel in ("Dockerfile", ".dockerignore", ".github/workflows/build.yml"):
        text = (repo / rel).read_text()
        assert "/Users/" not in text and "/home/" not in text and "KEY" not in text.upper()
        assert "TOKEN" not in text.upper() and "SECRET" not in text.upper()
    assert "mvn" in (repo / "Dockerfile").read_text()
