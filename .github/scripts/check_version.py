"""
Flastik - A Flask-like Tiny-framework for static websites.
(c) Copyright 2019-2027. See LICENSE for details.

Validates the package version in pyproject.toml for pull requests and releases.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Iterable

from packaging.version import InvalidVersion, Version

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PYPROJECT_PATH = os.path.join(REPO_ROOT, "pyproject.toml")


def parse_pyproject_version(toml_text: str) -> str | None:
    """Extract [project].version from pyproject.toml text."""
    try:
        import tomllib
    except ModuleNotFoundError:
        tomllib = None

    if tomllib is not None:
        data = tomllib.loads(toml_text)
        version = data.get("project", {}).get("version")
        return version if isinstance(version, str) and version else None

    in_project = False
    for line in toml_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            in_project = stripped == "[project]"
            continue
        if in_project:
            match = re.match(r'^version\s*=\s*["\']([^"\']+)["\']', stripped)
            if match:
                return match.group(1)
    return None


def parse_init_version(py_text: str) -> str | None:
    """Fallback parser for legacy __version__ assignments in flastik/__init__.py."""
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', py_text, re.MULTILINE)
    return match.group(1) if match else None


def validate_version(raw: str | None) -> Version:
    """Validate that raw is a canonical, non-local PEP 440 version string."""
    if not raw or not isinstance(raw, str):
        raise ValueError("Missing [project].version in pyproject.toml.")

    if raw != raw.strip():
        raise ValueError(f"Version {raw!r} must not have leading or trailing spaces.")

    if raw.startswith(("v", "V")):
        raise ValueError(
            f"Version {raw!r} must not start with 'v' (use {raw[1:]!r} instead)."
        )

    try:
        parsed = Version(raw)
    except InvalidVersion as err:
        raise ValueError(f"Invalid PEP 440 version {raw!r}: {err}") from err

    if parsed.local is not None:
        raise ValueError(f"Local version {raw!r} is not allowed for releases.")

    if str(parsed) != raw:
        raise ValueError(
            f"Version {raw!r} is not in canonical PEP 440 form (expected {str(parsed)!r})."
        )

    return parsed


def latest_version_tag(tags: Iterable[str]) -> tuple[Version, str] | None:
    """Return (Version, tag_name) for the highest valid v* tag, or None."""
    parsed_tags: list[tuple[Version, str]] = []
    for tag in tags:
        name = tag.strip()
        if not name.startswith("v"):
            continue
        try:
            ver = Version(name[1:])
        except InvalidVersion:
            continue
        parsed_tags.append((ver, name))

    if not parsed_tags:
        return None
    return max(parsed_tags, key=lambda item: item[0])


def check_version_bump(
    head_raw: str | None,
    base_raw: str | None,
    tags: Iterable[str],
) -> tuple[bool, str]:
    """Validate a PR's pyproject.toml version against base and existing v* tags."""
    try:
        head_ver = validate_version(head_raw)
    except ValueError as err:
        return False, str(err)

    if base_raw is not None and head_raw == base_raw:
        return True, f"Version unchanged ({head_raw}); skipping tag comparison."

    latest = latest_version_tag(tags)
    if latest is None:
        return (
            True,
            f"Version {head_raw} is valid (no existing v* tags to compare against).",
        )

    latest_ver, latest_tag = latest
    if head_ver <= latest_ver:
        return (
            False,
            f"Version {head_raw} must be higher than the latest tag {latest_tag}.",
        )

    origin = f"{base_raw} -> " if base_raw else ""
    return (
        True,
        f"Version bump {origin}{head_raw} is valid (higher than latest tag {latest_tag}).",
    )


def _git_show(ref: str, path: str, repo_root: str) -> str | None:
    result = subprocess.run(
        ["git", "show", f"{ref}:{path}"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout


def _git_tags(repo_root: str) -> list[str]:
    result = subprocess.run(
        ["git", "tag", "--list", "v*"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def read_base_version(base_ref: str, repo_root: str = REPO_ROOT) -> str | None:
    """Read the version at base_ref, supporting legacy dynamic __version__."""
    base_pyproject = _git_show(base_ref, "pyproject.toml", repo_root)
    if base_pyproject is not None:
        version = parse_pyproject_version(base_pyproject)
        if version is not None:
            return version

    base_init = _git_show(base_ref, "flastik/__init__.py", repo_root)
    if base_init is not None:
        return parse_init_version(base_init)

    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Flastik's version in pyproject.toml."
    )
    parser.add_argument(
        "--pyproject",
        default=PYPROJECT_PATH,
        help="Path to pyproject.toml (default: repository root).",
    )
    parser.add_argument(
        "--print-version",
        action="store_true",
        help="Validate and print the version from pyproject.toml.",
    )
    parser.add_argument(
        "--base-ref",
        default=None,
        help="Git ref of the PR base commit to detect whether the version changed.",
    )
    args = parser.parse_args(argv)

    with open(args.pyproject, encoding="utf-8") as f:
        head_raw = parse_pyproject_version(f.read())

    if args.print_version:
        try:
            ver = validate_version(head_raw)
        except ValueError as err:
            print(err, file=sys.stderr)
            return 1
        print(ver)
        return 0

    repo_root = os.path.dirname(os.path.abspath(args.pyproject))
    base_raw = read_base_version(args.base_ref, repo_root) if args.base_ref else None
    tags = _git_tags(repo_root)
    ok, message = check_version_bump(head_raw, base_raw, tags)
    print(message, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
