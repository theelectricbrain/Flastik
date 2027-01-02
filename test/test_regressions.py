"""
Flastik - A Flask-like Tiny-framework for static websites.
(c) Copyright 2019-2027. See LICENSE for details.

Focused regression tests for behaviour the end-to-end build in
test_flastik.py does not exercise. Each test here stands on its own: the
'clean_state' fixture below resets the process-wide class state that
Builder and StaticFile keep, so these can be run individually and in any
order.
"""

import logging
import os
import sys

import pytest

import flastik
from flastik import (
    Builder,
    Download,
    FlastikError,
    Image,
    cli,
    collect_static_files,
    render_template,
)
from flastik.flastik import StaticFile

PACKAGE_PATH = os.path.dirname(os.path.abspath(flastik.__file__))
ICON = os.path.join(PACKAGE_PATH, "base_templates", "default_icon.png")


def reset_state():
    """
    Views and routes live on the Builder instance, but the registry of
    Builders and the static file storage are still process wide. Put both
    back to their as-imported state.
    """
    Builder.instance.clear()
    Builder._rendering = None
    for values in StaticFile.storage.values():
        values.clear()
    log = logging.getLogger("flastik.flastik")
    for handler in list(log.handlers):
        log.removeHandler(handler)
        handler.close()


@pytest.fixture(autouse=True)
def clean_state():
    reset_state()
    yield
    reset_state()


# Builder
def test_meta_default_is_not_shared_between_instances():
    """The 'description'/'author' shorthands must not leak into the next
    Builder via a mutable default argument."""
    first = Builder(description="first site", author="somebody")
    second = Builder()

    assert first.meta["description"] == "first site"
    assert second.meta == {}


def test_meta_argument_is_not_mutated_by_caller():
    """A caller's dict must survive being passed as 'meta'."""
    caller_meta = {"generator": "flastik"}
    Builder(meta=caller_meta, description="a description")
    assert caller_meta == {"generator": "flastik"}


def test_two_builders_can_coexist():
    """Regression: Builder used to refuse a second instance, because its
    views and routes were shared class-wide."""
    first = Builder()
    second = Builder()
    assert first is not second


def test_views_do_not_leak_between_builders():
    first = Builder()
    second = Builder()

    @first.route("/only_on_first.html")
    def only_on_first():
        return "first"

    @second.route("/only_on_second.html")
    def only_on_second():
        return "second"

    assert list(first.web_pages) == ["only_on_first"]
    assert list(second.web_pages) == ["only_on_second"]


def test_routes_do_not_leak_between_builders():
    first = Builder()
    second = Builder()

    @first.route("/<string:ship>/index.html", ship=["ariel"])
    def first_pages(ship):
        return ship

    @second.route("/<string:ship>/index.html", ship=["bounty"])
    def second_pages(ship):
        return ship

    assert first.routes == [os.path.join("ariel", "index.html")]
    assert second.routes == [os.path.join("bounty", "index.html")]


def test_same_route_may_be_used_by_two_builders():
    """Two web sites are free to have a page at the same url: the routes of
    one used to collide with the routes of the other."""
    first = Builder()
    second = Builder()

    @first.route("/<string:ship>/index.html", ship=["ariel"])
    def home_of_first(ship):
        return "first"

    # Would previously raise "already used by another view"
    @second.route("/<string:ship>/index.html", ship=["ariel"])
    def home_of_second(ship):
        return "second"

    assert first.routes == second.routes == [os.path.join("ariel", "index.html")]


def test_route_collision_within_one_builder_still_raises():
    website = Builder()

    @website.route("/<string:ship>/index.html", ship=["ariel"])
    def a_view(ship):
        return ""

    with pytest.raises(Exception, match="already used by another view"):

        @website.route("/<string:ship>/index.html", ship=["ariel"])
        def another_view(ship):
            return ""


def test_url_for_is_resolved_against_its_own_builder():
    first = Builder()
    second = Builder()

    @first.route("/deep/page.html")
    def a_page():
        return ""

    assert first.url_for("a_page") == os.path.join("deep", "page.html")
    assert second.url_for("a_page") is None


def test_current_returns_the_most_recent_builder():
    first = Builder()
    assert Builder.current() is first
    second = Builder()
    assert Builder.current() is second


def test_current_raises_when_no_builder_exists():
    with pytest.raises(Exception, match="must be created beforehand"):
        Builder.current()


def test_each_builder_renders_with_its_own_templates(tmp_path):
    """A view must render through the Builder being built, even though a
    more recent Builder is the current one."""
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "page.html").write_text("from the first builder")

    first = Builder(template_dirs=str(templates))

    @first.route("/index.html")
    def home():
        return render_template("page.html")

    # A second Builder, which cannot see that template, becomes current
    Builder()
    assert Builder.current() is not first

    first.build(dest=str(tmp_path / "site"))
    assert (tmp_path / "site" / "index.html").read_text() == "from the first builder"
    # ...and the current Builder is restored once the build is over
    assert Builder._rendering is None


def test_builds_only_write_their_own_pages(tmp_path):
    first = Builder()
    second = Builder()

    @first.route("/from_first.html")
    def from_first():
        return "first"

    @second.route("/from_second.html")
    def from_second():
        return "second"

    first.build(dest=str(tmp_path / "first_site"))
    assert (tmp_path / "first_site" / "from_first.html").is_file()
    assert not (tmp_path / "first_site" / "from_second.html").exists()


def test_route_rejects_mismatched_variable_count():
    website = Builder()
    with pytest.raises(Exception, match="Number of key variables"):
        website.route("/<string:ship>/<int:cruise_id>/", ship=["a"])


def test_image_and_download_may_share_a_name():
    """Separate deployment folders mean the destinations do not clash."""
    Builder()
    image = Image("logo", ICON, dest="logo.png")
    download = Download("logo", ICON, dest="logo.png")
    plain = StaticFile("logo", ICON, dest="logo.png")

    assert (image.type, image.destination) == ("images", "logo.png")
    assert (download.type, download.destination) == ("downloads", "logo.png")
    assert (plain.type, plain.destination) == ("files", "logo.png")


def test_same_type_duplicate_still_raises():
    Builder()
    Image("logo", ICON, dest="logo.png")
    with pytest.raises(Exception, match=r"images/logo\.png is already in use"):
        Image("logo again", ICON, dest="logo.png")


def test_handle_duplicate_puts_the_second_file_in_its_own_folder():
    """Regression: this used to raise TypeError by joining a UUID object."""
    Builder()
    first = Image("logo", ICON, dest="logo.png")
    second = Image("logo again", ICON, dest="logo.png", handle_duplicate=True)

    assert first.destination == "logo.png"
    assert second.destination != first.destination
    assert os.path.basename(second.destination) == "logo.png"
    assert len(os.path.dirname(second.destination)) == 36


def test_statics_do_not_leak_between_sites(tmp_path):
    """Regression: collect_static_files() used to deploy every static file
    ever created, so each site shipped the previous sites' assets."""
    Builder()
    Image("first", ICON, dest="first.png")
    collect_static_files(static_root=str(tmp_path / "first_site"), copy_locally=True)

    Builder()
    Image("second", ICON, dest="second.png")
    collect_static_files(static_root=str(tmp_path / "second_site"), copy_locally=True)

    assert os.listdir(tmp_path / "first_site" / "images") == ["first.png"]
    assert os.listdir(tmp_path / "second_site" / "images") == ["second.png"]


def test_each_site_may_reuse_a_file_name():
    """Regression: two web sites could not each have an images/logo.png."""
    Builder()
    first = Image("logo", ICON, dest="logo.png")
    Builder()
    second = Image("logo", ICON, dest="logo.png")

    assert first.destination == second.destination == "logo.png"
    assert first.builder is not second.builder


def test_collect_static_files_accepts_an_explicit_builder(tmp_path):
    """A site may be collected once it is no longer the current one."""
    first = Builder()
    Image("first", ICON, dest="first.png")
    Builder()  # becomes the current Builder
    Image("second", ICON, dest="second.png")

    collect_static_files(
        static_root=str(tmp_path / "site"), copy_locally=True, builder=first
    )

    assert os.listdir(tmp_path / "site" / "images") == ["first.png"]


def test_statics_created_before_any_builder_are_still_collected(tmp_path):
    """StaticFile does not require a Builder; those files have no site of
    their own and go wherever they are collected."""
    StaticFile("early", ICON, dest="early.png")
    assert StaticFile.storage["builder"] == [None]

    collect_static_files(static_root=str(tmp_path / "site"), copy_locally=True)
    assert (tmp_path / "site" / "files" / "early.png").is_file()


def test_collect_static_files_reports_when_there_is_nothing(tmp_path, capsys):
    """Regression: the guard tested the storage dict, which is never empty,
    so this branch was unreachable."""
    collect_static_files(static_root=str(tmp_path))
    assert "no static files to collect" in capsys.readouterr().out


def test_download_size_is_humanized(tmp_path):
    target = tmp_path / "payload.bin"
    target.write_bytes(b"\0" * 2048)
    assert Download("payload", str(target)).size == "2.0 KB"


def test_download_size_stops_at_the_largest_suffix(tmp_path, monkeypatch):
    """Regression: the loop used to run off the end of the suffix list."""
    target = tmp_path / "huge.bin"
    target.write_bytes(b"\0")
    download = Download("huge", str(target))
    monkeypatch.setattr(os.path, "getsize", lambda _: 1024**6)
    assert download.size.endswith(" TB")


def test_main_uses_its_argument_rather_than_sys_argv(tmp_path, monkeypatch):
    """Regression: main() accepted 'args' but then re-read sys.argv."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["flastik"])  # deliberately empty
    cli.main(["--create_project", "demo"])
    assert (tmp_path / "demo" / "demo.py").is_file()


def test_escape_doc_handles_undocumented_objects():
    """Regression: build_doc crashed on any member without a docstring."""

    class Sample:
        def documented(self):
            """Takes a <list> of things."""

        def undocumented(self):
            pass

    assert cli.escape_doc(Sample.documented) == "Takes a &lt;list&gt; of things."
    assert cli.escape_doc(Sample.undocumented) == ""


def test_robots_txt_default(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    website.robots()
    website.build(dest=str(tmp_path / "site"))

    robots_path = tmp_path / "site" / "robots.txt"
    assert robots_path.is_file()
    content = robots_path.read_text()
    assert "User-agent: *" in content
    assert "Allow: /" in content


def test_robots_txt_custom_directives(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    website.robots(
        user_agents={
            "googlebot": {
                "disallow": ["/private/", "/tmp/"],
                "crawl_delay": 10,
            },
            "*": {
                "allow": ["/"],
                "disallow": ["/admin/"],
            },
        },
        sitemap="https://example.com/sitemap.xml",
    )
    website.build(dest=str(tmp_path / "site"))

    content = (tmp_path / "site" / "robots.txt").read_text()
    assert "User-agent: googlebot" in content
    assert "Disallow: /private/" in content
    assert "Disallow: /tmp/" in content
    assert "Crawl-delay: 10" in content
    assert "User-agent: *" in content
    assert "Allow: /" in content
    assert "Disallow: /admin/" in content
    assert "Sitemap: https://example.com/sitemap.xml" in content


def test_robots_txt_staging_environment(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    website.robots(environment="staging")
    website.build(dest=str(tmp_path / "site"))

    content = (tmp_path / "site" / "robots.txt").read_text()
    assert content == "User-agent: *\nDisallow: /\n"


def test_robots_txt_development_environment(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    website.robots(environment="development")
    website.build(dest=str(tmp_path / "site"))

    content = (tmp_path / "site" / "robots.txt").read_text()
    assert content == "User-agent: *\nDisallow: /\n"


def test_no_robots_txt_without_calling_robots(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    website.build(dest=str(tmp_path / "site"))

    assert not (tmp_path / "site" / "robots.txt").exists()


def test_robots_txt_with_sitemap_only(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    website.robots(sitemap="https://example.com/sitemap.xml")
    website.build(dest=str(tmp_path / "site"))

    content = (tmp_path / "site" / "robots.txt").read_text()
    assert "User-agent: *" in content
    assert "Sitemap: https://example.com/sitemap.xml" in content


# Sitemap generation (issue #4)
SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def _sitemap_locations(path, kind="url"):
    from xml.etree import ElementTree

    root = ElementTree.parse(path).getroot()
    return [element.text for element in root.findall(f"sm:{kind}/sm:loc", SITEMAP_NS)]


def test_sitemap_lists_regular_and_generated_pages_and_updates_robots(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    @website.route("/posts/<string:slug>/", slug=["one", "two"])
    def post(slug):
        return slug

    @website.route("/notindex.html")
    def not_index():
        return "not an index"

    website.sitemap("https://example.com/project")
    website.robots()
    dest = tmp_path / "site"
    website.build(dest=str(dest))
    assert _sitemap_locations(dest / "sitemap.xml") == [
        "https://example.com/project/",
        "https://example.com/project/notindex.html",
        "https://example.com/project/posts/one/",
        "https://example.com/project/posts/two/",
    ]
    assert (
        "Sitemap: https://example.com/project/sitemap.xml"
        in (dest / "robots.txt").read_text()
    )


def test_sitemap_filters_metadata_and_url_transform(tmp_path):
    from xml.etree import ElementTree

    website = Builder()

    @website.route("/posts/<string:slug>/", slug=["public", "draft"])
    def post(slug):
        return slug

    @website.route("/about.html")
    def about():
        return "about"

    seen = []

    def transform(path):
        seen.append(path)
        return "/café/?a=1&b=2" if path.startswith("/posts/") else None

    website.sitemap(
        "https://example.com",
        include=["/posts/public/index.html", "/posts/draft/", "/about.html"],
        exclude=["/posts/draft/"],
        priority={"/posts/": 0.5, "/posts/public/index.html": 0.8},
        changefreq={"/posts/": "weekly"},
        url_transform=transform,
    )
    dest = tmp_path / "site"
    website.build(dest=str(dest))
    root = ElementTree.parse(dest / "sitemap.xml").getroot()
    assert _sitemap_locations(dest / "sitemap.xml") == [
        "https://example.com/caf%C3%A9/?a=1&b=2"
    ]
    assert seen == ["/about.html", "/posts/public/index.html"]
    entry = root.find("sm:url", SITEMAP_NS)
    assert entry.findtext("sm:priority", namespaces=SITEMAP_NS) == "0.8"
    assert entry.findtext("sm:changefreq", namespaces=SITEMAP_NS) == "weekly"
    assert "&amp;" in (dest / "sitemap.xml").read_text()


def test_sitemap_is_opt_in_and_respects_environment(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    dest = tmp_path / "site"
    website.build(dest=str(dest))
    assert not (dest / "sitemap.xml").exists()

    website.sitemap("https://example.com")
    website.build(dest=str(dest))
    assert (dest / "sitemap.xml").exists()

    website.robots(environment="staging")
    website.build(dest=str(dest))
    assert not (dest / "sitemap.xml").exists()
    assert (dest / "robots.txt").read_text() == "User-agent: *\nDisallow: /\n"

    website.sitemap("https://staging.example.com", environment="staging", enabled=True)
    website.build(dest=str(dest))
    assert _sitemap_locations(dest / "sitemap.xml") == ["https://staging.example.com/"]


def test_sitemap_partial_build_excludes_unbuilt_and_stale_pages(tmp_path):
    website = Builder()

    @website.route("/a.html")
    def a():
        return "a"

    @website.route("/b.html")
    def b():
        return "b"

    dest = tmp_path / "site"
    dest.mkdir()
    (dest / "removed.html").write_text("no longer registered")
    website.sitemap("https://example.com")
    website.build(dest=str(dest), views=["a"])
    assert _sitemap_locations(dest / "sitemap.xml") == ["https://example.com/a.html"]
    website.build(dest=str(dest), views=["b"])
    assert _sitemap_locations(dest / "sitemap.xml") == [
        "https://example.com/a.html",
        "https://example.com/b.html",
    ]


def test_sitemap_index_and_cleanup_when_the_site_shrinks(tmp_path, monkeypatch):
    import flastik.sitemap as sitemap_module

    monkeypatch.setattr(sitemap_module, "MAX_URLS", 2)
    website = Builder()

    @website.route("/<string:slug>/", slug=["a", "b", "c"])
    def page(slug):
        return slug

    website.sitemap("https://example.com")
    dest = tmp_path / "site"
    website.build(dest=str(dest))
    assert _sitemap_locations(dest / "sitemap.xml", "sitemap") == [
        "https://example.com/sitemap-1.xml",
        "https://example.com/sitemap-2.xml",
    ]
    assert len(_sitemap_locations(dest / "sitemap-1.xml")) == 2
    assert len(_sitemap_locations(dest / "sitemap-2.xml")) == 1
    (dest / "sitemap-99.xml").write_text("manual file")

    smaller = Builder()

    @smaller.route("/a/")
    def one_page():
        return "a"

    smaller.sitemap("https://example.com")
    smaller.build(dest=str(dest))
    assert _sitemap_locations(dest / "sitemap.xml") == ["https://example.com/a/"]
    assert not (dest / "sitemap-1.xml").exists()
    assert not (dest / "sitemap-2.xml").exists()
    assert (dest / "sitemap-99.xml").read_text() == "manual file"


def test_sitemap_protocol_url_and_byte_limits(monkeypatch):
    from itertools import repeat
    from xml.etree import ElementTree

    import flastik.sitemap as sitemap_module

    entry = sitemap_module._entry("url", "https://example.com/index.html")
    documents = list(sitemap_module._documents("urlset", repeat(entry, 50_001)))
    assert [len(ElementTree.fromstring(document)) for document in documents] == [
        50_000,
        1,
    ]

    monkeypatch.setattr(sitemap_module, "MAX_BYTES", 220)
    documents = list(sitemap_module._documents("urlset", repeat(entry, 3)))
    assert len(documents) > 1
    assert all(len(document) <= 220 for document in documents)
    assert sum(len(ElementTree.fromstring(document)) for document in documents) == 3


@pytest.mark.parametrize(
    "base_url",
    [
        "/relative",
        "ftp://example.com",
        "https://example.com/?q=x",
        42,
        "https://[broken",
        "https://example.com:abc",
    ],
)
def test_sitemap_rejects_invalid_base_urls(base_url):
    with pytest.raises(FlastikError, match="base_url"):
        Builder().sitemap(base_url)


@pytest.mark.parametrize(
    "options",
    [
        {"priority": {"/": 1.1}},
        {"priority": []},
        {"changefreq": {"/": "sometimes"}},
        {"changefreq": {"/": []}},
        {"include": 0},
        {"exclude": [3]},
        {"url_transform": False},
        {"enabled": "false"},
        {"environment": []},
    ],
)
def test_sitemap_rejects_invalid_metadata(options):
    with pytest.raises(FlastikError):
        Builder().sitemap("https://example.com", **options)


def test_sitemap_does_not_overwrite_manual_xml(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    website.sitemap("https://example.com")
    dest = tmp_path / "site"
    dest.mkdir()
    (dest / "sitemap.xml").write_text("manual")
    (dest / "index.html").write_text("old html")
    (dest / "static").mkdir()
    (dest / "static" / "stylesheet.css").write_text("old css")
    (dest / "robots.txt").write_text("old robots")
    website.robots()
    before = {
        p.relative_to(dest): p.read_bytes() for p in dest.rglob("*") if p.is_file()
    }
    with pytest.raises(FlastikError, match="unmanaged sitemap"):
        website.build(dest=str(dest))
    after = {
        p.relative_to(dest): p.read_bytes() for p in dest.rglob("*") if p.is_file()
    }
    assert before == after

    # Disabled generation (including inherited staging) allows handmade XML.
    website.robots(environment="staging")
    website.build(dest=str(dest))
    assert (dest / "sitemap.xml").read_text() == "manual"
    assert (dest / "index.html").read_text() == "hello"


def test_sitemap_cannot_emit_offsite_urls(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    website.sitemap(
        "https://example.com", url_transform=lambda path: "//another.example"
    )
    with pytest.raises(FlastikError, match="site-relative"):
        website.build(dest=str(tmp_path / "site"))


def test_sitemap_without_eligible_pages_removes_only_previous_generated_xml(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    website.sitemap("https://example.com")
    website.robots()
    dest = tmp_path / "site"
    website.build(dest=str(dest))
    assert (dest / "sitemap.xml").is_file()

    website.sitemap("https://example.com", exclude=["/"])
    website.build(dest=str(dest))
    assert not (dest / "sitemap.xml").exists()
    assert "Sitemap:" not in (dest / "robots.txt").read_text()


def test_sitemap_preserves_explicit_robots_override_and_encodes_base_path(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    website.sitemap("https://exämple.net/目录/")
    website.robots(sitemap="https://example.com/custom.xml")
    dest = tmp_path / "site"
    website.build(dest=str(dest))
    assert _sitemap_locations(dest / "sitemap.xml") == [
        "https://xn--exmple-cua.net/%E7%9B%AE%E5%BD%95/"
    ]
    assert (
        "Sitemap: https://example.com/custom.xml" in (dest / "robots.txt").read_text()
    )


def test_flastik_error_imports_are_compatible():
    from flastik.errors import FlastikError as SharedError
    from flastik.flastik import FlastikError as LegacyError

    assert FlastikError is SharedError is LegacyError


def test_sitemap_keeps_custom_transform_exception(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "hello"

    def transform(path):
        raise ValueError("custom callback error")

    website.sitemap("https://example.com", url_transform=transform)
    with pytest.raises(ValueError, match="custom callback error"):
        website.build(dest=str(tmp_path / "site"))


def test_sitemap_late_numbered_conflict_preserves_xml(tmp_path, monkeypatch):
    import flastik.sitemap as sitemap_module

    monkeypatch.setattr(sitemap_module, "MAX_URLS", 2)
    website = Builder()

    @website.route("/<string:slug>/", slug=["a", "b", "c"])
    def page(slug):
        return slug

    website.sitemap("https://example.com")
    dest = tmp_path / "site"
    dest.mkdir()
    (dest / "sitemap-2.xml").write_text("manual")
    with pytest.raises(FlastikError, match=r"unmanaged sitemap: sitemap-2.xml"):
        website.build(dest=str(dest))
    assert (dest / "sitemap-2.xml").read_text() == "manual"
    assert not (dest / "sitemap-1.xml").exists()
    assert not (dest / "sitemap.xml").exists()


@pytest.mark.parametrize("directory_filter", ["/drafts", "/drafts/"])
def test_sitemap_directory_filters_match_path_boundaries(tmp_path, directory_filter):
    website = Builder()

    @website.route("/drafts/")
    def drafts():
        return "drafts"

    @website.route("/drafts/nested/")
    def nested():
        return "nested"

    @website.route("/draftsmanship/")
    def draftsmanship():
        return "draftsmanship"

    @website.route("/drafts.html")
    def drafts_file():
        return "drafts file"

    dest = tmp_path / "site"
    website.sitemap("https://example.com", exclude=[directory_filter])
    website.build(dest=str(dest))
    assert _sitemap_locations(dest / "sitemap.xml") == [
        "https://example.com/drafts.html",
        "https://example.com/draftsmanship/",
    ]

    website.sitemap("https://example.com", include=[directory_filter])
    website.build(dest=str(dest))
    assert _sitemap_locations(dest / "sitemap.xml") == [
        "https://example.com/drafts/",
        "https://example.com/drafts/nested/",
    ]

    # Exclusions still take precedence, and exact file rules still work.
    website.sitemap(
        "https://example.com",
        include=[directory_filter],
        exclude=["/drafts/index.html"],
    )
    website.build(dest=str(dest))
    assert _sitemap_locations(dest / "sitemap.xml") == [
        "https://example.com/drafts/nested/"
    ]


@pytest.mark.parametrize("directory", ["/posts", "/posts/"])
def test_sitemap_metadata_rules_match_directories(tmp_path, directory):
    from xml.etree import ElementTree

    website = Builder()

    @website.route("/posts/<string:slug>/", slug=["one", "two"])
    def post(slug):
        return slug

    @website.route("/posts/news/today/")
    def news():
        return "news"

    @website.route("/posts.html")
    def posts_file():
        return "posts file"

    @website.route("/postscript/")
    def postscript():
        return "postscript"

    website.sitemap(
        "https://example.com",
        priority={directory: 0.5, "/posts/news": 0.7, "/posts/two/index.html": 0.9},
        changefreq={directory: "weekly"},
    )
    dest = tmp_path / "site"
    website.build(dest=str(dest))
    root = ElementTree.parse(dest / "sitemap.xml").getroot()
    metadata = {
        entry.findtext("sm:loc", namespaces=SITEMAP_NS): (
            entry.findtext("sm:priority", namespaces=SITEMAP_NS),
            entry.findtext("sm:changefreq", namespaces=SITEMAP_NS),
        )
        for entry in root.findall("sm:url", SITEMAP_NS)
    }
    assert metadata == {
        "https://example.com/posts.html": (None, None),
        "https://example.com/posts/news/today/": ("0.7", "weekly"),
        "https://example.com/posts/one/": ("0.5", "weekly"),
        "https://example.com/posts/two/": ("0.9", "weekly"),
        "https://example.com/postscript/": (None, None),
    }


def test_sitemap_empty_include_differs_from_none(tmp_path):
    website = Builder()

    @website.route("/index.html")
    def home():
        return "home"

    website.robots()
    dest = tmp_path / "site"
    website.sitemap("https://example.com", include=None, exclude=[])
    website.build(dest=str(dest))
    assert _sitemap_locations(dest / "sitemap.xml") == ["https://example.com/"]
    (dest / "sitemap-99.xml").write_text("manual")

    website.sitemap("https://example.com", include=[])
    website.build(dest=str(dest))
    assert not (dest / "sitemap.xml").exists()
    assert (dest / "sitemap-99.xml").read_text() == "manual"
    assert "Sitemap:" not in (dest / "robots.txt").read_text()
    assert (dest / "index.html").read_text() == "home"
