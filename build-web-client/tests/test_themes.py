"""build.py --theme: a theme (theme.json, theme.css, assets/) chosen by name (themes/<name>/) or folder.

No theme: the generated project is the one built before themes existed, but for the empty src/styles/theme.css and
its import. A theme: index.html carries its layout choices as data-* attributes on <html> and its font links,
src/styles/theme.css is the theme's, assets/ go to public/theme/. A bad theme.json is refused (exit 1,
THEME_INVALID lines, nothing written).
"""
import json
import re
import shutil
import subprocess
import sys

import pytest

import build
from conftest import DESIGNS, SKILL

REPO = SKILL.parent
TEMPLATE = SKILL / "templates" / "react"


def run(argv, capsys):
    capsys.readouterr()
    code = build.main(argv)
    return code, capsys.readouterr().out.splitlines()


def make_theme(folder, theme=None, css=":root { --accent: #27cbb9; }\n", assets=None):
    folder.mkdir(parents=True)
    t = {"name": "test", "labels": "above", "columns": 2, "form": "full", "button": "outline"}
    t.update(theme or {})
    (folder / "theme.json").write_text(json.dumps(t))
    if css is not None:
        (folder / "theme.css").write_text(css)
    for rel, data in (assets or {}).items():
        p = folder / "assets" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return folder


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and p.name != ".build-web-client.json"}


# --------------------------------------------------------------------------- no theme

# the template files the theme support changed: the variables and data-* rules (CSS), the wide field, the logo
CHANGED = {"src/main.tsx", "src/styles/global.css", "src/styles/theme.css", "src/components/Fields.tsx",
           "src/components/Fields.module.css", "src/components/FormPage.module.css", "src/components/Layout.tsx",
           "src/components/Layout.module.css"}


def _main_build(tmp_path):
    """The client main's build.py writes (before themes): build-web-client and design-web-app from git's main."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    ok = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--verify", "-q", "main"], capture_output=True)
    if ok.returncode:
        pytest.skip("no main branch to compare with")
    old = tmp_path / "main"
    old.mkdir()
    arch = subprocess.run(["git", "-C", str(REPO), "archive", "main", "build-web-client", "design-web-app"],
                          capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(old)], input=arch, check=True)
    if (old / "build-web-client" / "templates" / "react" / "src" / "styles" / "theme.css").exists():
        pytest.skip("main already has themes")
    out = tmp_path / "old-client"
    p = subprocess.run([sys.executable, str(old / "build-web-client" / "scripts" / "build.py"),
                        "--design", str(DESIGNS["carddemo"]), "--out", str(out)], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    return out


def test_no_theme_builds_what_it_built_before(tmp_path, capsys):
    old = _main_build(tmp_path)
    code, out = run(["--design", str(DESIGNS["carddemo"]), "--out", str(tmp_path / "client")], capsys)
    assert code == 0, out
    before, after = tree(old), tree(tmp_path / "client")
    assert set(after) - set(before) == {"src/styles/theme.css"}
    assert set(before) - set(after) == set()
    differ = {k for k in before if before[k] != after[k]}
    assert differ <= CHANGED, differ - CHANGED
    assert after["index.html"] == before["index.html"]
    assert after["src/styles/theme.css"] == b""
    main_old = before["src/main.tsx"].decode()
    main_new = after["src/main.tsx"].decode()
    assert main_new == main_old.replace("import './styles/global.css';\n",
                                        "import './styles/global.css';\nimport './styles/theme.css';\n")
    assert not (tmp_path / "client" / "public").exists()


def test_the_default_variables_keep_todays_values():
    """The new variables default to what the rules said before (the no-theme app looks as before)."""
    g = (TEMPLATE / "src" / "styles" / "global.css").read_text()
    root = g.split("}", 1)[0]
    for var, value in {"--font": "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
                       "--radius": "6px", "--field-border": "1px solid var(--line)", "--field-bg": "var(--surface)",
                       "--form-max": "none", "--field-gap": "0.6rem 1.5rem", "--button-radius": "6px",
                       "--button-height": "auto"}.items():
        assert f"{var}: {value};" in root, var
    assert "--font-heading:" in root
    assert "font-family: var(--font);" in root


# --------------------------------------------------------------------------- a theme


def test_a_theme_folder_with_its_assets(tmp_path, capsys):
    theme = make_theme(tmp_path / "themes" / "mine",
                       {"fonts": ["https://fonts.googleapis.com/css2?family=Figtree:wght@400;600&display=swap"],
                        "logo": "assets/logo.svg"},
                       assets={"logo.svg": b"<svg/>", "img/band.png": b"\x89PNG"})
    out = tmp_path / "client"
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(out), "--theme", str(theme)], capsys)
    assert code == 0, lines
    html = (out / "index.html").read_text()
    tag = re.search(r"<html[^>]*>", html).group(0)
    for attr in ('data-labels="above"', 'data-columns="2"', 'data-form="full"', 'data-button="outline"',
                 'data-logo="theme/logo.svg"'):
        assert attr in tag, (attr, tag)
    assert ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;600&amp;'
            'display=swap" />') in html
    assert (out / "src" / "styles" / "theme.css").read_bytes() == (theme / "theme.css").read_bytes()
    assert (out / "public" / "theme" / "logo.svg").read_bytes() == b"<svg/>"
    assert (out / "public" / "theme" / "img" / "band.png").read_bytes() == b"\x89PNG"
    # a rebuild without the theme takes its files away again
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(out)], capsys)
    assert code == 0, lines
    assert not (out / "public" / "theme").exists()
    assert (out / "src" / "styles" / "theme.css").read_bytes() == b""
    assert "data-" not in re.search(r"<html[^>]*>", (out / "index.html").read_text()).group(0)


def test_a_theme_without_css_or_assets(tmp_path, capsys):
    theme = make_theme(tmp_path / "plain", {"labels": "beside", "columns": 1, "form": "card", "button": "pill"},
                       css=None)
    out = tmp_path / "client"
    code, lines = run(["--design", str(DESIGNS["orders-list"]), "--out", str(out), "--theme", str(theme)], capsys)
    assert code == 0, lines
    assert (out / "src" / "styles" / "theme.css").read_bytes() == b""
    assert not (out / "public").exists()
    tag = re.search(r"<html[^>]*>", (out / "index.html").read_text()).group(0)
    assert 'data-button="pill"' in tag and "data-logo" not in tag


@pytest.mark.parametrize("change, line", [
    ({"button": "round"}, "THEME_INVALID: theme.json/button: 'round' is not one of ['filled', 'outline', 'pill']"),
    ({"columns": 3}, "THEME_INVALID: theme.json/columns: 3 is not one of [1, 2]"),
    ({"colour": "red"}, "THEME_INVALID: theme.json: Additional properties are not allowed ('colour' was unexpected)"),
    ({"fonts": ["http://fonts.example/x.css"]}, "THEME_INVALID: theme.json/fonts/0: "),
    ({"logo": "../secret.png"}, "THEME_INVALID: theme.json/logo: "),
    ({"logo": "assets/missing.png"}, "THEME_INVALID: theme.json/logo: assets/missing.png is not a file of the theme"),
])
def test_a_bad_theme_is_refused_and_nothing_written(tmp_path, capsys, change, line):
    theme = make_theme(tmp_path / "bad", change)
    out = tmp_path / "client"
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(out), "--theme", str(theme)], capsys)
    assert code == 1, lines
    assert any(ln.startswith(line) for ln in lines), lines
    assert not out.exists()


def test_a_theme_that_is_not_json_or_missing(tmp_path, capsys):
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "theme.json").write_text("{nope")
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(tmp_path / "c"), "--theme", str(bad)],
                      capsys)
    assert code == 1 and lines[0].startswith("THEME_INVALID: theme.json: not JSON")
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(tmp_path / "c"), "--theme",
                       str(tmp_path / "nowhere")], capsys)
    assert code == 2 and lines == [f"theme: {tmp_path / 'nowhere'} has no theme.json"]
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(tmp_path / "c"), "--theme", "no-such"],
                      capsys)
    assert code == 2 and lines[0].startswith("theme: no-such is not a theme of build-web-client (themes/")
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(tmp_path / "c"), "--theme", "Bad_Name"],
                      capsys)
    assert code == 2 and lines[0].startswith("theme: Bad_Name ")
    assert not (tmp_path / "c").exists()


def test_an_asset_outside_the_theme_is_refused(tmp_path, capsys):
    secret = tmp_path / "secret.txt"
    secret.write_text("x")
    theme = make_theme(tmp_path / "t", assets={"ok.png": b"x"})
    (theme / "assets" / "link.txt").symlink_to(secret)
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(tmp_path / "c"), "--theme", str(theme)],
                      capsys)
    assert code == 1 and lines == ["THEME_INVALID: assets/link.txt: outside the theme folder"]
    assert not (tmp_path / "c").exists()


# --------------------------------------------------------------------------- the template's rules


def test_two_columns_a_long_field_spans_both():
    fields = (TEMPLATE / "src" / "components" / "Fields.tsx").read_text()
    assert "f.length > 30" in fields and "css.wide" in fields
    rules = (TEMPLATE / "src" / "components" / "Fields.module.css").read_text()
    assert re.search(r":global\(html\[data-columns='2'\]\) \.grid \{[^}]*repeat\(2, minmax\(0, 1fr\)\)", rules)
    assert re.search(r":global\(html\[data-columns='2'\]\) \.wide \{ grid-column: 1 / -1; \}", rules)
    assert ":global(html[data-columns='1']) .grid" in rules
    assert ":global(html[data-labels='above']) .row" in rules
    phone = rules.split("@media (max-width: 600px)", 1)[1]
    assert ":global(html[data-columns='2']) .grid { grid-template-columns: 1fr; }" in phone


def test_form_and_button_rules():
    rules = (TEMPLATE / "src" / "components" / "FormPage.module.css").read_text()
    assert ":global(html[data-form='full']) .page" in rules
    for b in ("outline", "pill"):
        assert f":global(html[data-button='{b}']) .primary" in rules
    assert "var(--button-radius)" in rules and "var(--button-height)" in rules
    assert "import './styles/theme.css';" in (TEMPLATE / "src" / "main.tsx").read_text()
    assert (TEMPLATE / "src" / "styles" / "theme.css").read_text() == ""
    assert "dataset.logo" in (TEMPLATE / "src" / "components" / "Layout.tsx").read_text()


# --------------------------------------------------------------------------- the dark-band theme


def test_the_dark_band_theme(tmp_path, capsys):
    """Dark band, Figtree, underline fields, two columns, a teal outline pill button (the Spec's values)."""
    theme = SKILL / "themes" / "dark-band"
    out = tmp_path / "client"
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(out), "--theme", "dark-band"], capsys)
    assert code == 0, lines
    t = json.loads((theme / "theme.json").read_text())
    assert t == {"name": "dark-band", "labels": "above", "columns": 2, "form": "full", "button": "pill",
                 "fonts": ["https://fonts.googleapis.com/css2?family=Figtree:wght@400;600&display=swap"]}
    html = (out / "index.html").read_text()
    tag = re.search(r"<html[^>]*>", html).group(0)
    for attr in ('data-labels="above"', 'data-columns="2"', 'data-form="full"', 'data-button="pill"'):
        assert attr in tag
    assert "family=Figtree" in html
    css = (out / "src" / "styles" / "theme.css").read_text()
    assert css == (theme / "theme.css").read_text()
    for decl in ("--bg: #242524;", "--band: #000000;", "--text: #ffffff;", "--muted: rgba(207, 207, 207, 0.75);",
                 "--accent: #27cbb9;", "--font: 'Figtree', sans-serif;", "--radius: 0;", "--field-border: 0;",
                 "--field-border-bottom: 1px solid var(--text);", "--field-bg: transparent;",
                 "--field-padding: 0 0 10px;", "--form-max: 490px;", "--button-radius: 40px;",
                 "--button-height: 60px;", "--button-padding: 0 44px;", "font-size: 19px;", "font-weight: 600;"):
        assert decl in css, decl
    assert "color-scheme: dark;" in css       # one dark look, whatever the browser's scheme


# --------------------------------------------------------------------------- review fixes

COLOURS = ["--bg", "--surface", "--text", "--muted", "--line", "--accent", "--accent-text", "--ok-bg", "--ok-line",
           "--bad", "--bad-bg"]


def test_the_colour_variables_are_the_templates():
    """The list the builder warns with is every colour the template's dark-scheme block sets."""
    g = (TEMPLATE / "src" / "styles" / "global.css").read_text()
    dark = g.split("@media (prefers-color-scheme: dark)", 1)[1].split("}", 1)[0]
    assert sorted(re.findall(r"(--[a-z-]+):", dark)) == sorted(COLOURS) == sorted(build.THEME_COLOURS)


def test_a_theme_setting_some_colours_only_is_warned(tmp_path, capsys):
    some = make_theme(tmp_path / "some", css=":root { --accent: #27cbb9; --bg: #000; }\n")
    code, lines = run(["--design", str(DESIGNS["orders-list"]), "--out", str(tmp_path / "a"), "--theme", str(some)],
                      capsys)
    assert code == 0 and lines[0].startswith("THEME_WARNING: theme.css sets --bg, --accent but not --surface, ")
    assert lines[1].startswith("BUILT: ")
    every = make_theme(tmp_path / "every", css=":root {\n" + "".join(f"  {c}: #000;\n" for c in COLOURS) + "}\n")
    none = make_theme(tmp_path / "none", css="h1 { font-weight: 600; }\n")
    for theme, app in ((every, "b"), (none, "c"), (SKILL / "themes" / "dark-band", "d")):
        code, lines = run(["--design", str(DESIGNS["orders-list"]), "--out", str(tmp_path / app), "--theme",
                           str(theme)], capsys)
        assert code == 0 and len(lines) == 1 and lines[0].startswith("BUILT: "), lines


def test_the_pill_size_is_the_main_buttons_only():
    rules = (TEMPLATE / "src" / "components" / "FormPage.module.css").read_text()
    both = re.search(r"\n\.key, \.primary \{([^}]*)\}", rules).group(1)
    assert "var(--button-height)" not in both and "var(--button-padding)" not in both
    assert "padding: 0.45rem 0.9rem;" in both
    main = re.search(r"\n\.primary \{([^}]*)\}", rules).group(1)
    assert "height: var(--button-height);" in main and "padding: var(--button-padding);" in main
    assert re.search(r"\n\.keys \{[^}]*align-items: center;", rules)     # a tall main button does not stretch keys


@pytest.mark.parametrize("change, where", [
    ({"fonts": ["https://fonts.example/x.css\n"]}, "theme.json/fonts/0"),
    ({"logo": "assets/logo.svg\n"}, "theme.json/logo"),
])
def test_a_trailing_newline_is_refused(tmp_path, capsys, change, where):
    theme = make_theme(tmp_path / "t", change, assets={"logo.svg": b"<svg/>"})
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(tmp_path / "c"), "--theme", str(theme)],
                      capsys)
    assert code == 1 and lines[0].startswith(f"THEME_INVALID: {where}: "), lines
    assert not (tmp_path / "c").exists()


def test_a_theme_json_outside_the_theme_is_refused(tmp_path, capsys):
    real = make_theme(tmp_path / "real")
    theme = tmp_path / "linked"
    theme.mkdir()
    (theme / "theme.json").symlink_to(real / "theme.json")
    code, lines = run(["--design", str(DESIGNS["carddemo"]), "--out", str(tmp_path / "c"), "--theme", str(theme)],
                      capsys)
    assert code == 1 and lines == ["THEME_INVALID: theme.json: outside the theme folder"], lines
    assert not (tmp_path / "c").exists()
