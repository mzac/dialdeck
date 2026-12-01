"""tools/licenses.py (batch S1): SPDX expression checks, the allowlist gate and the requirements parser."""

import importlib.util
from pathlib import Path

_path = Path(__file__).resolve().parents[1] / "tools" / "licenses.py"
_spec = importlib.util.spec_from_file_location("licenses_tool", _path)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_licence_expressions():
    ok = m.PERMISSIVE
    assert m.expr_ok("MIT", ok)
    assert m.expr_ok("Apache-2.0 OR GPL-3.0-only", ok)  # one side is enough
    assert not m.expr_ok("MIT AND GPL-3.0-only", ok)  # both are needed
    assert m.expr_ok("(MIT OR GPL-2.0-only) AND BSD-3-Clause", ok)
    assert not m.expr_ok("", ok) and not m.expr_ok("Proprietary", ok) and not m.expr_ok("(MIT", ok)
    assert m.expr_ok("GPL-2.0-only", m.ALLOWED["os"]) and not m.expr_ok("GPL-2.0-only", m.ALLOWED["server"])


def test_check_flags_unknown_and_disallowed():
    comps = [
        {"type": "server", "name": "a", "version": "1", "license": "MIT", "texts": []},
        {"type": "server", "name": "b", "version": "1", "license": "", "texts": []},
        {"type": "web", "name": "c", "version": "1", "license": "AGPL-3.0-only", "texts": []},
    ]
    _, _, problems, _ = m.finish(comps)
    assert len(problems) == 2 and "no detectable" in problems[0] and "allowlist" in problems[1]


def test_requirements_parser_skips_windows_only_and_keeps_hashes(tmp_path):
    f = tmp_path / "r.txt"
    h = "a" * 64
    f.write_text(
        f"x==1.0 \\\n    --hash=sha256:{h}\n    # via y\n"
        f"colorama==0.4.6 ; sys_platform == 'win32' \\\n    --hash=sha256:{h}\n"
    )
    assert m.parse_requirements(f) == [{"name": "x", "version": "1.0", "hashes": [h]}]


def test_the_repo_requirements_all_have_licences():
    """Same gate as CI: every runtime requirement is installed in the test image and has an allowlisted licence."""
    root = _path.parents[1]
    comps = m.python_components(root / "requirements.txt") + m.npm_components(
        root / "frontend" / "package-lock.json", None
    )
    _, _, problems, _ = m.finish(comps)
    assert problems == []


def test_os_problems_are_warnings_not_failures():
    comps = [{"type": "os", "name": "gsm", "version": "1", "license": "Brand-New-1.0", "texts": []}]
    _, _, problems, warnings = m.finish(comps)
    assert problems == [] and len(warnings) == 1
    assert m.expr_ok("TU-Berlin-2.0", m.ALLOWED["os"])


def test_os_components_get_standard_texts():
    texts = _path.parent / "license-texts"
    assert m.spdx_text_files("GPL-2.0-only WITH OpenSSL-Exception AND MIT", texts)
    assert len(m.spdx_text_files("MIT", texts)) == 1
    assert m.spdx_text_files("MIT", None) == []


def test_read_texts_skips_tests_and_nested_node_modules(tmp_path):
    (tmp_path / "LICENSE").write_text("top")
    (tmp_path / "node_modules" / "dep").mkdir(parents=True)
    (tmp_path / "node_modules" / "dep" / "LICENSE").write_text("nested")
    (tmp_path / "test").mkdir()
    (tmp_path / "test" / "LICENSE").write_text("test")
    assert m.read_texts(tmp_path) == ["top"]


def test_nested_npm_copies_at_other_versions_are_kept(tmp_path):
    import json

    lock = tmp_path / "package-lock.json"
    pk = lambda v: {"version": v, "license": "MIT"}  # noqa: E731
    pkgs = {
        "": {},
        "node_modules/a": pk("1.0.0"),
        "node_modules/b": pk("1.0.0"),
        "node_modules/a/node_modules/b": pk("2.0.0"),
    }
    lock.write_text(json.dumps({"packages": pkgs}))
    out, _, problems, _ = m.finish(m.npm_components(lock, None))
    assert problems == []
    assert sorted((c["name"], c["version"]) for c in out) == [("a", "1.0.0"), ("b", "1.0.0"), ("b", "2.0.0")]
    assert {c["purl"] for c in out if c["name"] == "b"} == {"pkg:npm/b@1.0.0", "pkg:npm/b@2.0.0"}


def test_ofl_is_allowed_only_for_bundled_app_assets():
    """The bundled Arabic font is OFL-1.1: fine as an app asset, but not as a server or web-app dependency."""
    assert m.expr_ok("OFL-1.1", m.ALLOWED["app"])
    assert not m.expr_ok("OFL-1.1", m.ALLOWED["server"])
    assert not m.expr_ok("OFL-1.1", m.ALLOWED["web"])
