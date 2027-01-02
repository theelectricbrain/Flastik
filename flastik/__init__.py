"""
Flastik - A Flask-like Tiny-framework for static websites.
(c) Copyright 2019-2027. See LICENSE for details.
"""

import os
import re
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _metadata_version

from .flastik import (
    Builder,
    Download,
    FlastikError,
    Image,
    StaticFile,
    add_build_arguments,
    add_Builder_arguments,
    add_collect_static_files_arguments,
    apply_umasks,
    check_path_for_illegal_characters,
    check_url_for_unsafe_characters,
    collect_static_files,
    render_template,
    rst2html,
)


def _read_pyproject_version(pyproject_path):
    """Read [project].version from pyproject.toml without external dependencies."""
    try:
        import tomllib
    except ModuleNotFoundError:
        tomllib = None

    try:
        if tomllib is not None:
            with open(pyproject_path, "rb") as f:
                data = tomllib.load(f)
            version = data.get("project", {}).get("version")
            return version if isinstance(version, str) and version else None

        in_project = False
        with open(pyproject_path, encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if stripped.startswith("["):
                    in_project = stripped == "[project]"
                    continue
                if in_project:
                    match = re.match(r'^version\s*=\s*["\']([^"\']+)["\']', stripped)
                    if match:
                        return match.group(1)
    except (OSError, ValueError):
        return None
    return None


def _resolve_version():
    """Return the installed package version, falling back to pyproject.toml."""
    try:
        return _metadata_version("flastik")
    except PackageNotFoundError:
        pyproject = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "pyproject.toml",
        )
        if os.path.isfile(pyproject):
            version = _read_pyproject_version(pyproject)
            if version:
                return version
        return "0.0.0+unknown"


# Meta
__version__ = _resolve_version()
__description__ = "A Flask-like Tiny-framework for static websites"
__author__ = "Dr. Thomas Roc"
__author_email__ = "info@electricbrain.fr"
__license__ = "GNU GPLv3"

__all__ = [
    "Builder",
    "Download",
    "FlastikError",
    "Image",
    "StaticFile",
    "add_Builder_arguments",
    "add_build_arguments",
    "add_collect_static_files_arguments",
    "apply_umasks",
    "check_path_for_illegal_characters",
    "check_url_for_unsafe_characters",
    "collect_static_files",
    "render_template",
    "rst2html",
]
