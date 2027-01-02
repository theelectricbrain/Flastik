"""
Flastik - A Flask-like Tiny-framework for static websites.
(c) Copyright 2019-2027. See LICENSE for details.

Unit tests for single-source versioning, release version validation, and
deterministic manual PDF generation.
"""

import builtins
import importlib.util
import os
from importlib.metadata import PackageNotFoundError

import pytest

import flastik

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECK_VERSION_PATH = os.path.join(REPO_ROOT, ".github", "scripts", "check_version.py")
BUILD_MANUAL_PATH = os.path.join(REPO_ROOT, "docs", "build_manual.py")


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- Package __version__ resolution ---


def test_version_matches_pyproject():
    check_version = _load_module("check_version", CHECK_VERSION_PATH)
    with open(os.path.join(REPO_ROOT, "pyproject.toml"), encoding="utf-8") as f:
        expected = check_version.parse_pyproject_version(f.read())
    assert expected is not None
    assert flastik.__version__ == expected


def test_resolve_version_uses_metadata_when_installed(monkeypatch):
    monkeypatch.setattr(flastik, "_metadata_version", lambda name: "9.8.7")
    assert flastik._resolve_version() == "9.8.7"


def test_resolve_version_falls_back_to_pyproject_when_uninstalled(monkeypatch):
    def _missing(_name):
        raise PackageNotFoundError("flastik")

    monkeypatch.setattr(flastik, "_metadata_version", _missing)
    expected = flastik._read_pyproject_version(
        os.path.join(REPO_ROOT, "pyproject.toml")
    )
    assert expected is not None
    assert flastik._resolve_version() == expected


def test_resolve_version_returns_unknown_without_metadata_or_pyproject(
    tmp_path, monkeypatch
):
    def _missing(_name):
        raise PackageNotFoundError("flastik")

    fake_pkg = tmp_path / "pkg"
    fake_pkg.mkdir()
    monkeypatch.setattr(flastik, "_metadata_version", _missing)
    monkeypatch.setattr(flastik, "__file__", str(fake_pkg / "__init__.py"))
    assert flastik._resolve_version() == "0.0.0+unknown"


def test_read_pyproject_version_without_tomllib(tmp_path, monkeypatch):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        '[build-system]\nrequires = ["setuptools"]\n\n'
        '[project]\nname = "flastik"\nversion = "2.3.4" # inline comment\n\n'
        '[tool.other]\nversion = "9.9.9"\n',
        encoding="utf-8",
    )

    real_import = builtins.__import__

    def _no_tomllib(name, *args, **kwargs):
        if name == "tomllib":
            raise ModuleNotFoundError("No module named 'tomllib'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_tomllib)
    assert flastik._read_pyproject_version(str(pyproject)) == "2.3.4"


def test_read_pyproject_version_handles_invalid_toml(tmp_path):
    broken = tmp_path / "pyproject.toml"
    broken.write_text("[project\nversion = ", encoding="utf-8")
    assert flastik._read_pyproject_version(str(broken)) is None


# --- Release version check script ---


def test_check_version_unchanged_passes():
    cv = _load_module("check_version", CHECK_VERSION_PATH)
    ok, msg = cv.check_version_bump("1.1.4", "1.1.4", ["v1.0", "v1.1.4"])
    assert ok is True
    assert "unchanged" in msg.lower()


@pytest.mark.parametrize(
    ("head", "base", "tags"),
    [
        ("1.1.5", "1.1.4", ["v1.0", "v1.0.2", "v1.1.4"]),
        ("1.1.10", "1.1.9", ["v1.1.2", "v1.1.9"]),
        ("1.2.0rc1", "1.1.4", ["v1.1.4"]),
        ("1.2.0", "1.2.0rc1", ["v1.1.4", "v1.2.0rc1"]),
        ("1.0.0", "0.9.0", []),
        ("1.1.5", "1.1.4", ["v1.1.4", "non-version-tag", "v-not-a-ver"]),
    ],
)
def test_check_version_valid_bumps_pass(head, base, tags):
    cv = _load_module("check_version", CHECK_VERSION_PATH)
    ok, _msg = cv.check_version_bump(head, base, tags)
    assert ok is True


@pytest.mark.parametrize(
    ("head", "base", "tags", "expected_fragment"),
    [
        ("1.1.4", "1.1.3", ["v1.1.4"], "higher than"),
        ("1.1.3", "1.1.4", ["v1.1.4"], "higher than"),
        ("1.1.4", "1.1.5", ["v1.1.4"], "higher than"),
        ("v1.1.5", "1.1.4", ["v1.1.4"], "must not start with 'v'"),
        ("not-a-version", "1.1.4", ["v1.1.4"], "Invalid PEP 440"),
        ("1.1.5+local", "1.1.4", ["v1.1.4"], "Local version"),
        ("01.2.0", "1.1.4", ["v1.1.4"], "canonical PEP 440"),
        ("", "1.1.4", ["v1.1.4"], "Missing"),
    ],
)
def test_check_version_invalid_or_stale_bumps_fail(head, base, tags, expected_fragment):
    cv = _load_module("check_version", CHECK_VERSION_PATH)
    ok, msg = cv.check_version_bump(head, base, tags)
    assert ok is False
    assert expected_fragment in msg


def test_check_version_cli_print_version(tmp_path, capsys):
    cv = _load_module("check_version", CHECK_VERSION_PATH)
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "flastik"\nversion = "1.2.3"\n')
    rc = cv.main(["--pyproject", str(pyproject), "--print-version"])
    assert rc == 0
    assert capsys.readouterr().out.strip() == "1.2.3"


def test_check_version_cli_rejects_bad_version(tmp_path, capsys):
    cv = _load_module("check_version", CHECK_VERSION_PATH)
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "flastik"\nversion = "v1.2.3"\n')
    rc = cv.main(["--pyproject", str(pyproject), "--print-version"])
    assert rc == 1
    assert "must not start with 'v'" in capsys.readouterr().err


def test_check_version_read_base_falls_back_to_legacy_init(monkeypatch):
    cv = _load_module("check_version", CHECK_VERSION_PATH)

    def _fake_git_show(_ref, path, _repo_root):
        if path == "pyproject.toml":
            return '[project]\nname = "flastik"\ndynamic = ["version"]\n'
        if path == "flastik/__init__.py":
            return '__version__ = "1.1.4"\n'
        return None

    monkeypatch.setattr(cv, "_git_show", _fake_git_show)
    assert cv.read_base_version("base-sha") == "1.1.4"


def test_check_version_parse_pyproject_without_tomllib(monkeypatch):
    cv = _load_module("check_version", CHECK_VERSION_PATH)
    real_import = builtins.__import__

    def _no_tomllib(name, *args, **kwargs):
        if name == "tomllib":
            raise ModuleNotFoundError("No module named 'tomllib'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_tomllib)
    toml_text = (
        '[project]\nname = "flastik"\nversion = "1.2.3"\n'
        '[tool.other]\nversion = "9.9.9"\n'
    )
    assert cv.parse_pyproject_version(toml_text) == "1.2.3"


# --- Manual PDF builder ---


def test_build_manual_reads_pyproject_and_is_deterministic(tmp_path):
    pytest.importorskip("reportlab")
    bm = _load_module("build_manual", BUILD_MANUAL_PATH)

    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "flastik"\nversion = "2.5.0"\n')
    assert bm.get_version(str(pyproject)) == "2.5.0"

    pdf_a = tmp_path / "a.pdf"
    pdf_b = tmp_path / "b.pdf"
    bm.build(target=str(pdf_a), pyproject_path=str(pyproject))
    bm.build(target=str(pdf_b), pyproject_path=str(pyproject))
    assert pdf_a.read_bytes() == pdf_b.read_bytes()
    assert b"Flastik 2.5.0" in pdf_a.read_bytes()

    assert bm.check(target=str(pdf_a), pyproject_path=str(pyproject)) == 0

    pyproject.write_text('[project]\nname = "flastik"\nversion = "2.6.0"\n')
    assert bm.check(target=str(pdf_a), pyproject_path=str(pyproject)) == 1
    assert (
        bm.check(target=str(tmp_path / "missing.pdf"), pyproject_path=str(pyproject))
        == 1
    )


def test_build_manual_get_version_without_tomllib(tmp_path, monkeypatch):
    pytest.importorskip("reportlab")
    bm = _load_module("build_manual", BUILD_MANUAL_PATH)
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "flastik"\nversion = "3.4.5"\n')

    real_import = builtins.__import__

    def _no_tomllib(name, *args, **kwargs):
        if name == "tomllib":
            raise ModuleNotFoundError("No module named 'tomllib'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_tomllib)
    assert bm.get_version(str(pyproject)) == "3.4.5"


def test_committed_manual_is_up_to_date():
    pytest.importorskip("reportlab")
    bm = _load_module("build_manual", BUILD_MANUAL_PATH)
    assert bm.check() == 0
