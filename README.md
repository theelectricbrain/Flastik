[![Pytest](https://github.com/theelectricbrain/Flastik/actions/workflows/pytest.yml/badge.svg)](https://github.com/theelectricbrain/Flastik/actions/workflows/pytest.yml)

<p align="center">
   <img align="middle" src='https://raw.githubusercontent.com/theelectricbrain/Flastik/master/flastik/base_templates/default_icon.png' width='250' height='250'>
</p>

# Flastik
Flastik is a tiny-framework for static website design inspired 
by [Flask micro-framework](https://palletsprojects.com/p/flask/).
It provides tools for designing simple static website project 
using Flask-like syntax and project architecture as well as leveraging 
[Jinja2](https://jinja.palletsprojects.com/en/2.10.x/) templating 
system and [Bootstrap](https://getbootstrap.com) "beautyfying" capability. 
Additionally, Flastik aims to ease the porting to Flask if extra 
functionality becomes needed further down your website life cycle. 

In addition, classes and functions have been designed in order to 
ease the management and templating of images, downloads and other 
static files (see StaticFile, Image and Download classes as well as 
collect_static_files function).

## Installation
In order to install Flastik:
 * Change directory to the Flastik code base
 * Run `pip install .` to install the package (or `sudo pip install .` 
   if root permission is required)
 * Finally run `pip install ".[test]"` followed by `pytest` to test the 
   sanity of the package installation

## Usage
Once Flastik installed, run `flastik --create_doc` from a command
line in order to have access to more detailed documentation.

Similarly, to start up a new flastik project, run `flastik 
--create_project ${PROJECT_NAME}` from a command line.

## Releasing
Releases are automated via `.github/workflows/release.yml` whenever `version`
in `pyproject.toml` is bumped on `master`:

1. Update `version` in `pyproject.toml` to a valid PEP 440 version higher than
   the latest `v*` tag (for example `1.1.5`).
2. Rebuild the bundled PDF manual so its cover matches the new version:
   ```bash
   pip install ".[docs]"
   python docs/build_manual.py
   ```
3. Commit `pyproject.toml` and `flastik/README.pdf` and open a pull request
   against `master`. Pull request checks verify that any version bump is valid
   and higher than the latest tag, and that `flastik/README.pdf` is up to date.
4. Once the pull request is merged into `master`, the Release workflow runs the
   full test matrix, builds the sdist and wheel, validates them with
   `twine check` and a wheel smoke test, creates tag `v<version>`, and publishes
   a GitHub Release with generated release notes and the built distribution
   files attached.

Merges that do not change `version` (or where tag `v<version>` already exists)
do not create a release.

## License
Flastik is distributed under the GNU GPLv3 License (see LICENSE) and
Bootstrap under the MIT License (see [Bootstrap License](./flastik/bootstrap/BOOTSTRAP_LICENSE)).

