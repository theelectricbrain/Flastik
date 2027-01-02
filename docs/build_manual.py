"""
Flastik - A Flask-like Tiny-framework for static websites.
(c) Copyright 2019-2027. See LICENSE for details.

Renders docs/manual.md into flastik/README.pdf, the manual shipped inside
the package and linked from the generated documentation website.

The Markdown subset understood here is deliberately small -- headings
(# / ##), bullet lists (- ), fenced code blocks (```) and paragraphs --
because that is all manual.md uses. Run it with:

    pip install ".[docs]"
    python docs/build_manual.py
    python docs/build_manual.py --check
"""

import argparse
import base64
import contextlib
import os
import re
import sys
import tempfile
import zlib

from reportlab import rl_config
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
)
from reportlab.platypus.tableofcontents import TableOfContents

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PYPROJECT = os.path.join(REPO, "pyproject.toml")
SOURCE = os.path.join(HERE, "manual.md")
TARGET = os.path.join(REPO, "flastik", "README.pdf")

COPYRIGHT = "Flastik - Copyright 2019-2027"


def get_version(pyproject_path=PYPROJECT):
    """Reads [project].version out of pyproject.toml without importing flastik."""
    try:
        import tomllib
    except ModuleNotFoundError:
        tomllib = None

    version = None
    if tomllib is not None:
        with open(pyproject_path, "rb") as f:
            data = tomllib.load(f)
        candidate = data.get("project", {}).get("version")
        if isinstance(candidate, str) and candidate:
            version = candidate
    else:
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
                        version = match.group(1)
                        break

    if not version:
        raise RuntimeError(f"Could not find project.version in {pyproject_path}")
    return version


def normalize_pdf(data):
    """Normalizes a ReportLab PDF for cross-platform up-to-date comparison.

    With rl_config.invariant = 1, all PDF metadata, document IDs, and
    uncompressed page streams are deterministic. Only zlib FlateDecode byte
    lengths (and therefore xref offsets) can vary across OS zlib builds, so
    streams are decompressed and xref offsets stripped before comparison.
    """
    body = re.split(rb"\nxref\n", data, maxsplit=1)[0]
    trailer_match = re.search(rb"\ntrailer\n<<(.*?)>>\nstartxref", data, re.S)
    trailer = trailer_match.group(1) if trailer_match else b""

    def _expand_stream(match):
        header, stream_bytes = match.group(1), match.group(2)
        header = re.sub(rb"/Length\s+\d+\s*", b"", header)
        raw = stream_bytes.strip()
        if raw.endswith(b"~>"):
            raw = base64.a85decode(b"<~" + raw, adobe=True)
        with contextlib.suppress(zlib.error):
            raw = zlib.decompress(raw)
        return header + b"stream\n" + raw + b"\nendstream"

    body = re.sub(
        rb"(<<[^>]*?>>\s*)stream\n(.*?)endstream",
        _expand_stream,
        body,
        flags=re.S,
    )
    return body + b"\n---TRAILER---\n" + trailer


def make_styles():
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="CoverTitle",
            parent=styles["Title"],
            fontSize=24,
            leading=30,
            spaceAfter=36,
        )
    )
    styles.add(
        ParagraphStyle(
            name="CoverSubTitle",
            parent=styles["Normal"],
            fontSize=14,
            leading=20,
            alignment=TA_CENTER,
        )
    )
    styles.add(
        ParagraphStyle(
            name="H1",
            parent=styles["Heading1"],
            fontSize=16,
            leading=20,
            spaceBefore=18,
            spaceAfter=10,
        )
    )
    styles.add(
        ParagraphStyle(
            name="H2",
            parent=styles["Heading2"],
            fontSize=13,
            leading=17,
            spaceBefore=14,
            spaceAfter=8,
        )
    )
    styles.add(
        ParagraphStyle(
            name="TOCTitle",
            parent=styles["Heading1"],
            fontSize=16,
            leading=20,
            spaceBefore=18,
            spaceAfter=10,
        )
    )
    styles.add(
        ParagraphStyle(
            name="Body",
            parent=styles["BodyText"],
            fontSize=10.5,
            leading=14,
            spaceAfter=8,
        )
    )
    styles.add(
        ParagraphStyle(
            name="ListItem",
            parent=styles["BodyText"],
            fontSize=10.5,
            leading=14,
            leftIndent=18,
            bulletIndent=6,
            spaceAfter=4,
        )
    )
    styles.add(
        ParagraphStyle(
            name="CodeBlock",
            parent=styles["Code"],
            fontSize=8.5,
            leading=10.5,
            leftIndent=12,
            spaceBefore=6,
            spaceAfter=10,
        )
    )
    return styles


def escape(text):
    """Escapes the handful of characters ReportLab treats as markup."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"`([^`]+)`", r'<font face="Courier">\1</font>', text)


def parse(markdown, styles):
    """Turns the Markdown subset into a list of platypus flowables."""
    story = []
    lines = markdown.splitlines()
    index = 0
    paragraph = []
    bullet = []

    def flush():
        """Emits any pending paragraph/bullet text."""
        if paragraph:
            story.append(Paragraph(escape(" ".join(paragraph)), styles["Body"]))
            del paragraph[:]
        if bullet:
            story.append(
                Paragraph(escape(" ".join(bullet)), styles["ListItem"], bulletText="•")
            )
            del bullet[:]

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if stripped.startswith("```"):
            flush()
            index += 1
            block = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                block.append(lines[index])
                index += 1
            story.append(Preformatted("\n".join(block), styles["CodeBlock"]))
        elif stripped.startswith("## "):
            flush()
            story.append(Paragraph(escape(stripped[3:]), styles["H2"]))
        elif stripped.startswith("# "):
            flush()
            story.append(Paragraph(escape(stripped[2:]), styles["H1"]))
        elif stripped.startswith("- "):
            flush()
            bullet.append(stripped[2:])
        elif not stripped:
            flush()
        elif bullet:
            bullet.append(stripped)
        else:
            paragraph.append(stripped)
        index += 1

    flush()
    return story


class ManualTemplate(BaseDocTemplate):
    """Adds heading -> table-of-contents notifications and page furniture."""

    def afterFlowable(self, flowable):
        if not isinstance(flowable, Paragraph):
            return
        style = flowable.style.name
        if style == "H1":
            self.notify("TOCEntry", (0, flowable.getPlainText(), self.page))
        elif style == "H2":
            self.notify("TOCEntry", (1, flowable.getPlainText(), self.page))


def decorate(canvas, doc):
    """Draws the page number and copyright footer."""
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.drawCentredString(letter[0] / 2.0, 0.5 * inch, str(canvas.getPageNumber()))
    canvas.drawRightString(letter[0] - inch, 0.5 * inch, COPYRIGHT)
    canvas.restoreState()


def build(target=TARGET, pyproject_path=PYPROJECT, source=SOURCE):
    # Suppresses the embedded timestamp and random document id, so that
    # rebuilding unchanged sources produces a deterministic PDF instead of
    # a spurious binary diff in git.
    rl_config.invariant = 1

    with open(source, encoding="utf-8") as f:
        markdown = f.read()

    version = get_version(pyproject_path)
    styles = make_styles()

    doc = ManualTemplate(
        target,
        pagesize=letter,
        leftMargin=inch,
        rightMargin=inch,
        topMargin=inch,
        bottomMargin=inch,
        title=f"Flastik {version} - Specifications, Syntax & Patterns",
        author="Dr. Thomas Roc",
    )

    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="normal")
    doc.addPageTemplates(
        [
            PageTemplate(id="cover", frames=[frame]),
            PageTemplate(id="body", frames=[frame], onPage=decorate),
        ]
    )

    story = [
        Spacer(1, 2 * inch),
        Paragraph(f"Flastik {version}", styles["CoverTitle"]),
        Paragraph("Specifications, Syntax &amp; Patterns", styles["CoverSubTitle"]),
        Spacer(1, 0.4 * inch),
        Paragraph(
            "A tiny-framework for static website design", styles["CoverSubTitle"]
        ),
        Spacer(1, 2 * inch),
        Paragraph(COPYRIGHT, styles["CoverSubTitle"]),
        NextPageTemplate("body"),
        PageBreak(),
        Paragraph("Table of Contents", styles["TOCTitle"]),
    ]

    toc = TableOfContents()
    toc.levelStyles = [
        ParagraphStyle(name="TOC1", fontSize=11, leading=16),
        ParagraphStyle(name="TOC2", fontSize=10, leading=14, leftIndent=20),
    ]
    story.append(toc)
    story.append(PageBreak())
    story.extend(parse(markdown, styles))

    doc.multiBuild(story)
    return version


def check(target=TARGET, pyproject_path=PYPROJECT, source=SOURCE):
    """Checks whether target matches a fresh build of the manual."""
    if not os.path.isfile(target):
        print(
            f"{target} is missing. Run 'python docs/build_manual.py' to generate it.",
            file=sys.stderr,
        )
        return 1

    with tempfile.TemporaryDirectory() as tmpdir:
        fresh_path = os.path.join(tmpdir, "README.pdf")
        version = build(target=fresh_path, pyproject_path=pyproject_path, source=source)
        with open(fresh_path, "rb") as f:
            fresh_bytes = f.read()

    with open(target, "rb") as f:
        existing_bytes = f.read()

    if normalize_pdf(existing_bytes) != normalize_pdf(fresh_bytes):
        print(
            f"{target} is out of date. Run 'python docs/build_manual.py' "
            "and commit the updated file.",
            file=sys.stderr,
        )
        return 1

    print(f"{target} is up to date (version {version})")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build or verify flastik/README.pdf from docs/manual.md."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify that flastik/README.pdf matches a fresh build without modifying it.",
    )
    args = parser.parse_args(argv)

    if args.check:
        return check()

    version = build()
    print(f"Wrote {TARGET} (version {version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
