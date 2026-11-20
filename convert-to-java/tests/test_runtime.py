"""The runtime pack (runtimes/<language>/java) replays its vectors in a scratch Maven project (JUnit 5)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import SKILL
import core_common as common

RUNTIMES = SKILL / "runtimes"
POM = """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <parent><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-parent</artifactId>
    <version>3.3.5</version><relativePath/></parent>
  <groupId>rt</groupId><artifactId>rt</artifactId><version>0</version>
  <properties><java.version>21</java.version></properties>
  <dependencies>
    <dependency><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-test</artifactId>
      <scope>test</scope></dependency>
    <dependency><groupId>com.fasterxml.jackson.core</groupId><artifactId>jackson-databind</artifactId>
      <scope>test</scope></dependency>
    <dependency><groupId>com.h2database</groupId><artifactId>h2</artifactId><scope>test</scope></dependency>
  </dependencies>
</project>
"""


def scratch(lang: str, root: Path) -> Path:
    src = RUNTIMES / lang
    pkg = "rt"
    main = root / "src/main/java/rt/runtime" / lang
    test = root / "src/test/java/rt/runtime" / lang
    for d, files in ((main, (src / "java").glob("*.java")), (test, (src / "java-test").glob("*.java"))):
        d.mkdir(parents=True, exist_ok=True)
        for f in files:
            (d / f.name).write_text(f.read_text().replace("@PKG@", pkg))
    shutil.copytree(src / "vectors", root / "src/test/resources/vectors")
    (root / "pom.xml").write_text(POM)
    return root


@pytest.mark.skipif(not common.which("mvn"), reason="no Maven")
@pytest.mark.parametrize("lang", sorted(p.name for p in RUNTIMES.iterdir() if p.is_dir()))
def test_runtime_replays_its_vectors(lang, tmp_path):
    root = scratch(lang, tmp_path / "rt")
    oracle = os.environ.get("ORACLE_ROOT", "/Applications/XAMPP/xamppfiles/htdocs/codemap-java/oracle")
    p = subprocess.run(["mvn", "-o", "-q", "-B", "test", f"-Doracle.root={oracle}"], cwd=root, capture_output=True,
                       env=dict(os.environ, ORACLE_ROOT=oracle),
                       text=True)
    out = p.stdout + p.stderr
    assert p.returncode == 0, "\n".join(x for x in out.splitlines() if "FAIL" in x or "expected" in x or "Exception" in x or ".java:" in x)[:8000]


def test_runtime_api_reference_is_current():
    p = subprocess.run([sys.executable, str(SKILL / "tools" / "runtime_api.py"), "--check"], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + " — run tools/runtime_api.py"
