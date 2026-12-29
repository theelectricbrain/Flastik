"""
Flastik - A Flask-like Tiny-framework for static websites.
(c) Copyright 2019-2026. See LICENSE for details.
"""

# Imports
import fnmatch
import itertools
import logging
import os
import re
import shutil
import sys
from functools import wraps
from typing import ClassVar
from uuid import uuid4
from xml.sax.saxutils import escape as xml_escape

from docutils.core import publish_parts
from jinja2 import Environment, FileSystemLoader

# Standard logging
log = logging.getLogger(__name__)


class FlastikError(Exception):
    """
    Raised for every error Flastik reports itself.

    Note: it derives from Exception, so code catching Exception -- as every
          Flastik release used to require -- keeps working unchanged.
    """


class Builder:
    instance: ClassVar[list] = []
    _rendering = None

    def __init__(
        self,
        template_dirs=None,
        use_package_templates=True,
        bootstrap_folder=None,
        css_style_sheet=None,
        favicon=None,
        meta=None,
        description=None,
        author=None,
        log_level="ERROR",
        **kwargs,
    ):
        """
        Tiny-framework designed to be used like the App Class of Flask.
        Defines the overall project environment as well as provides functions,
        methods and decorators for templating, routing and building static
        websites.

        Keyword Args:
            template_dirs: path to template folder (or list of paths), str.
                Your templates are added to the "base templates" provided in
                the package (see README.pdf)

            use_package_templates: boolean switch, bool.
                If True (default): "base templates" will be available in
                    the template environment.
                If False: they won't.

            bootstrap_folder: path to bootstrap folder, str.
                If None (default): a complete distribution of Bootstrap 5.3.3
                    will be used and copied in static_website_root/static at
                    built/deployment
                Otherwise: specified will be used and linked to

            css_style_sheet: path to *.css stylesheet file, str.
                If None (default): a blank stylesheet will be provided, used
                    and copied in static_website_root/static at built/deployment
                Otherwise: specified will be used and linked to

            favicon: path to web browser tab icon, str.
                if None (default): a generic python icon will be used and
                    copied in static_website_root/static at built/deployment
                Otherwise: specified will be used and copied to static

            meta: dictionary providing meta information, dict.

            description: web site's description (meta info.), str.

            author: web site's author(s) (meta info.), str.

            log_level: logging level, str. ('CRITICAL', 'ERROR', 'WARNING',
                'INFO' or 'DEBUG')
        """
        # Environment
        # - Logging scheme
        try:
            log.setLevel(log_level)
        except ValueError as err:
            msg = (
                f"{log_level} is not a valid log_level. \n Must be CRITICAL, ERROR,"
                " WARNING, INFO or DEBUG"
            )
            log.error(msg)
            raise ValueError(msg) from err
        log_handler = logging.FileHandler(f"flastik_{log_level}.log")
        log_format = logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        )
        log.addHandler(log_handler)
        if log.level <= 20:
            log.addHandler(logging.StreamHandler(sys.stdout))
        log_handler.setFormatter(log_format)
        self.web_pages = {}
        self.routes = []
        self.current_route = None
        self._robots_config = None
        self._sitemap_config = None
        # - Register as the current Builder
        Builder.instance.append(self)
        # - Backend attributes
        self.meta = dict(meta) if meta else {}
        self.favicon = favicon
        self.bootstrap_folder = bootstrap_folder
        self.copy_bootstrap = False
        self.css_style_sheet = css_style_sheet
        self.copy_css = False
        self.dest = None
        self.static_path = None
        self.package_path = os.path.dirname(os.path.abspath(__file__))
        if description:
            self.meta["description"] = description
        if author:
            self.meta["author"] = author
        # - Template loader
        loader = self._make_loader(template_dirs, use_package_templates)
        #  * sanity check
        if loader is None:
            msg = """No templates where found for this project.
            Use default option 'use_package_templates=True'
            Or/and provide a valid path to templates via the 'templates' option."""
            log.error(msg)
            raise FlastikError(msg)
        self.jinja_env = Environment(
            loader=loader,
            # Note: autoescape stops you from injecting str into template
            #       as in the html_image method for instance
            # autoescape=select_autoescape(['html', 'xml'])
        )
        # - Environment variables
        self.jinja_env.globals["meta"] = self.meta
        # - Environment methods
        self.jinja_env.globals["url_for"] = self.url_for
        # - Provide Bootstrap Yes/No
        if self.bootstrap_folder is None:
            self.copy_bootstrap = True
            self.bootstrap_folder = os.path.join(self.package_path, "bootstrap")
        # Provide Css Style Sheet Yes/No
        if self.css_style_sheet is None:
            self.copy_css = True
            self.css_style_sheet = os.path.join(
                self.package_path, "base_templates/stylesheet.css"
            )
        # Provide favicon Yes/No
        if self.favicon is None:
            self.favicon = os.path.join(
                self.package_path, "base_templates/default_icon.png"
            )

    def route(self, route, _func=None, **kwargs_deco):
        """
        Inspired by “@app.route” Flask decorator, @website.route decorator
        is an elegant way to specify which *.html file(s) will be created
        and where should it (they) go.
        This decorator is designed to decorate "view" function.

            Note: see README.pdf provided in package for more details

        Args:
            route: Url/Route pattern, str.
                Ex.: "/what/ever/route/<type:var1>/.../<type:varN>/...",
                where the different variable types available are:
                    string	accepts any text without a slash (the default)
                    int	    accepts integers
                    float	like int but for floating point values
                    path	like the default but also accepts slashes
                See README.pdf for more details.

        Keyword Args:
            _func: wrapped python func
            **kwargs_deco: list(s) of values or dict(s) of lists with keys
                corresponding to the previous variable(s) specified in the
                Route Pattern
        """
        # Note: boiler plate inspired by
        #       https://realpython.com/primer-on-python-decorators/#more-real-world-examples
        log.debug(
            f"route: {route}",
        )
        log.debug(f"deco kwargs: {kwargs_deco}")
        # Regular expression for generic <type:var>
        reg_expr = r"<\s*?(\b\w+\b)\s*?:\s*?(\b\w+\b)\s*?>"
        # Separate HTML file name from route
        html_name = "index.html"
        if ".html" in route.split("/")[-1]:
            html_name = route.split("/")[-1]
            # - making sure there is no logic in the html_name
            if re.match(reg_expr, html_name):
                msg = (
                    "Logic cannot be used in html file names in Flastik"
                    " projects.\nIt is unfortunate but it is what it is, "
                    f"please change '{html_name}'"
                )
                log.error(msg)
                raise FlastikError(msg)
            route = route.replace(html_name, "")
        # Generate routes and associated iterator
        # - base route
        route_pattern = re.sub(reg_expr, "%s", route)
        if route_pattern[0] == "/":  # remove leading '/'...collide with os.path.join
            route_pattern = route_pattern[1:]
        # - variables matches type (if any)
        found = re.findall(reg_expr, route)
        log.debug("Found Var.: %s", found)
        # - sanity checks:
        key_args = list(kwargs_deco.keys())
        if len(found) != len(key_args):
            msg = (
                "Number of key variables does not match the number of "
                f"variables specified in the route: {route}"
            )
            log.error(msg)
            raise FlastikError(msg)
        # - check if names are similar between route and kwargs_deco
        if [t[1] for t in found] != key_args:
            msg = (
                "There is a mismatch in the naming or the order between "
                f"the kwargs and the variables specify in {route}"
            )
            log.error(msg)
            raise FlastikError(msg)
        # - generate list of route variables
        route_vars = []
        if found:
            log.debug(f"Generating Route: {route_pattern} ; Vars.: {route_vars}")
            route_vars = self._generate_route_vars(found, kwargs_deco, route)
        # - check if routes already in use, if not store them
        for vv in route_vars:
            new_pattern = route_pattern % vv
            new_route = os.path.join(new_pattern, html_name)
            log.debug(new_route)
            # - check if route is url and system file friendly
            check_url_for_unsafe_characters(new_pattern)
            check_path_for_illegal_characters(new_pattern)
            if new_route not in self.routes:
                self.routes.append(new_route)
                log.info("New route: %s", new_route)
            else:
                msg = (
                    "Change route pattern and/or variables: "
                    f"{new_route} already used by another view"
                )
                log.error(msg)
                raise FlastikError(msg)

        def wrapper(func):
            @wraps(func)
            def wrapped_func(*args, **kwargs):
                if args:
                    log.debug("*args: %s", list(args))
                if kwargs:
                    log.debug("**kwargs: %s", list(kwargs))
                # Sanity checks:
                # - make sure the view is not called 'static'
                if func.__name__ == "static":
                    msg = (
                        "view function cannot be named 'static'. "
                        "This name is reserved for the jinja environment."
                    )
                    log.error(msg)
                    raise FlastikError(msg)
                # - check if corresponding amount of variables
                if len(key_args) != len(args):
                    msg = (
                        f"Number of variables in {func.__name__} does not match the number"
                        " of variables specified in the route"
                    )
                    log.error(msg)
                    raise FlastikError(msg)
                # FIXME: Check if names are matching between kwargs_deco and args
                #        Dunno how to do that !? Don't think it is possible !
                # if not key_args == list(args):
                #     raise Exception(
                #         "Variable names in %s's definition does not match the "
                #         "variable names in the route" % func.__name__)

                # Standard decorator return
                return func(*args, **kwargs)

            # Store function in Builder
            if func.__name__ in self.web_pages:
                msg = f"'{func.__name__}' is already used for another view function"
                log.error(msg)
                raise FlastikError(msg)
            self.web_pages[func.__name__] = {
                "route_pattern": route_pattern,
                "html_name": html_name,
                "key_args": key_args,
                "route_vars": route_vars,
                "view": func,
            }
            log.debug(
                "Storing %s view parameters: /n%s",
                func.__name__,
                self.web_pages[func.__name__],
            )
            return wrapped_func

        # Mechanism for handling decorator args & kwargs
        # FIXME: not sure whether I need this original block !?
        # if _func is None:
        #     return wrapper
        # else:
        #     return wrapper(_func)
        return wrapper

    def url_for(self, name, **kwargs):
        """
        Flask-lookalike templating function.
        Return relative path to requested *.html file or static file

        Args:
            name: view name or 'static', str.

        Keyword Args:
            **kwargs: view arguments as kwargs or 'filename' for static files.

        Notes:
         - order of the **kwargs needs to match the order of the view's args.
         - url_for can be used inside both templates and views

        Returns: relative path, str.
        """
        key_args = list(kwargs.keys())
        # Static
        if name == "static":
            # search for static file
            if "filename" not in key_args:
                msg = "'filename' needs to be specify when using 'static' in url_for"
                log.error(msg)
                raise FlastikError(msg)
            path = os.path.join("static", kwargs["filename"])  # for now
        # Views
        elif name in self.web_pages:
            # get url for that particular view
            # - checking key args
            orig_key_args = self.web_pages[name]["key_args"]
            if key_args != orig_key_args:
                msg = (
                    f"Error: key args need to match {name}'s original key_args."
                    f"\nOrig.: {orig_key_args}\nGiven: {key_args}"
                )
                log.error(msg)
                raise FlastikError(msg)
            path = self.web_pages[name]["route_pattern"] % tuple(kwargs.values())
            path = os.path.join(path, self.web_pages[name]["html_name"])
        else:
            log.error("'%s' does not have a url_for", name)
            # TODO: Do I wan to raise here and make it less permissive?
            return None
        # - make relative path to where it got called
        log.debug("current route: %s ", self.current_route)
        relative_path = os.path.relpath(path, self.current_route)
        log.debug("relative path: %s", relative_path)
        return relative_path

    def robots(
        self,
        user_agents=None,
        sitemap=None,
        environment=None,
    ):
        if user_agents is None:
            user_agents = {"*": {"allow": ["/"]}}

        self._robots_config = {
            "user_agents": user_agents,
            "sitemap": sitemap,
            "environment": environment,
        }

    def _generate_robots_txt(self):
        if self._robots_config is None:
            return

        config = self._robots_config
        env = config.get("environment")

        if env == "development" or env == "staging":
            lines = ["User-agent: *", "Disallow: /"]
            robots_content = "\n".join(lines) + "\n"
            robots_path = os.path.join(self.dest, "robots.txt")
            with open(robots_path, "w") as f:
                f.write(robots_content)
            os.chmod(robots_path, self.html_umask)
            log.info("Generated robots.txt (environment=%s)", env)
            return

        lines = []
        user_agents = config.get("user_agents", {})
        for ua, directives in user_agents.items():
            lines.append(f"User-agent: {ua}")
            if isinstance(directives, dict):
                if "crawl_delay" in directives:
                    lines.append(f"Crawl-delay: {directives['crawl_delay']}")
                for path in directives.get("disallow", []):
                    lines.append(f"Disallow: {path}")
                for path in directives.get("allow", []):
                    lines.append(f"Allow: {path}")
            lines.append("")

        sitemap = config.get("sitemap")
        if not sitemap and self._sitemap_config is not None:
            sitemap_env = self._sitemap_config.get("environment")
            if sitemap_env not in ("development", "staging"):
                sitemap = (
                    f"{self._sitemap_config['base_url']}/"
                    f"{self._sitemap_config['filename']}"
                )
        if sitemap:
            lines.append(f"Sitemap: {sitemap}")
            lines.append("")

        robots_content = "\n".join(lines)
        if not robots_content.endswith("\n"):
            robots_content += "\n"

        robots_path = os.path.join(self.dest, "robots.txt")
        with open(robots_path, "w") as f:
            f.write(robots_content)
        os.chmod(robots_path, self.html_umask)
        log.info("Generated robots.txt")

    def sitemap(
        self,
        base_url,
        include=None,
        exclude=None,
        priority=None,
        changefreq=None,
        environment=None,
        filename="sitemap.xml",
        max_urls=50000,
    ):
        """
        Configures automatic sitemap.xml generation at build time.

        Args:
            base_url: absolute URL of the website, str.
                Ex.: "https://example.com"

        Keyword Args:
            include: URL path patterns to include, list[str].
                If None (default): every generated HTML page is included.
                Patterns ending with "/" match a path prefix, other patterns
                are matched with fnmatch (e.g. "/posts/*").
            exclude: URL path patterns to exclude, list[str].
            priority: URL path pattern to sitemap priority mapping, dict.
                Priorities must be between 0.0 and 1.0.
            changefreq: URL path pattern to change frequency mapping, dict.
                Frequencies must be one of "always", "hourly", "daily",
                "weekly", "monthly", "yearly" or "never".
            environment: build environment, str.
                In "development" or "staging" no sitemap is generated.
            filename: name of the generated sitemap file, str.
                Default: "sitemap.xml".
            max_urls: maximum number of URLs per sitemap file, int.
                Above that limit a sitemap index and numbered sitemap files
                are generated. Default: 50000.
        """
        if not isinstance(base_url, str) or not base_url.startswith(
            ("http://", "https://")
        ):
            msg = (
                f"'{base_url}' is not a valid sitemap base URL. "
                "Use an absolute http(s) URL."
            )
            log.error(msg)
            raise FlastikError(msg)
        if (
            not filename
            or "/" in filename
            or "\\" in filename
            or not filename.endswith(".xml")
        ):
            msg = f"'{filename}' is not a valid sitemap file name."
            log.error(msg)
            raise FlastikError(msg)
        if not isinstance(max_urls, int) or max_urls < 1:
            msg = (
                f"'{max_urls}' is not a valid max_urls value. "
                "Must be a positive integer."
            )
            log.error(msg)
            raise FlastikError(msg)
        priority = dict(priority) if priority else {}
        for pattern, value in priority.items():
            try:
                priority[pattern] = float(value)
            except (TypeError, ValueError) as err:
                msg = f"'{value}' is not a valid sitemap priority for '{pattern}'."
                log.error(msg)
                raise FlastikError(msg) from err
            if not 0.0 <= priority[pattern] <= 1.0:
                msg = (
                    f"'{value}' is not a valid sitemap priority for '{pattern}'. "
                    "Must be between 0.0 and 1.0."
                )
                log.error(msg)
                raise FlastikError(msg)
        changefreq = dict(changefreq) if changefreq else {}
        allowed = {"always", "hourly", "daily", "weekly", "monthly", "yearly", "never"}
        for pattern, value in changefreq.items():
            if value not in allowed:
                msg = (
                    f"'{value}' is not a valid sitemap change frequency "
                    f"for '{pattern}'."
                )
                log.error(msg)
                raise FlastikError(msg)
        self._sitemap_config = {
            "base_url": base_url.rstrip("/"),
            "include": list(include) if include else None,
            "exclude": list(exclude) if exclude else [],
            "priority": priority,
            "changefreq": changefreq,
            "environment": environment,
            "filename": filename,
            "max_urls": max_urls,
        }

    @staticmethod
    def _sitemap_path_matches(url_path, pattern):
        if not pattern.startswith("/"):
            pattern = "/" + pattern
        if pattern.endswith("/"):
            return url_path.startswith(pattern) or url_path == pattern.rstrip("/")
        if any(char in pattern for char in "*?["):
            return fnmatch.fnmatch(url_path, pattern)
        return url_path == pattern or url_path.startswith(pattern + "/")

    @classmethod
    def _sitemap_included(cls, paths, config):
        if any(
            cls._sitemap_path_matches(path, pattern)
            for path in paths
            for pattern in config["exclude"]
        ):
            return False
        if config["include"] is None:
            return True
        return any(
            cls._sitemap_path_matches(path, pattern)
            for path in paths
            for pattern in config["include"]
        )

    @staticmethod
    def _sitemap_directive(paths, mapping):
        for pattern, value in mapping.items():
            if any(
                Builder._sitemap_path_matches(path, pattern) for path in paths
            ):
                return value
        return None

    def _write_sitemap_file(self, filename, content):
        sitemap_path = os.path.join(self.dest, filename)
        with open(sitemap_path, "w") as f:
            f.write(content)
        os.chmod(sitemap_path, self.html_umask)

    def _generate_sitemap(self, views=None):
        if self._sitemap_config is None:
            return
        config = self._sitemap_config
        env = config["environment"]
        if env in ("development", "staging"):
            log.info("Sitemap not generated (environment=%s)", env)
            return
        if views is None:
            views = list(self.web_pages.keys())
        base_url = config["base_url"]
        urls = []
        for name in views:
            page = self.web_pages[name]
            route_pattern = page["route_pattern"]
            route_vars = page["route_vars"]
            html_name = page["html_name"]
            if route_vars:
                routes = [route_pattern % vv for vv in route_vars]
            else:
                routes = [route_pattern]
            for route in routes:
                route_posix = route.replace("\\", "/").strip("/")
                rel_path = (
                    f"{route_posix}/{html_name}" if route_posix else html_name
                )
                file_path = "/" + rel_path
                if html_name == "index.html":
                    rel_path = rel_path[: -len(html_name)]
                url_path = "/" + rel_path
                paths = {url_path, file_path}
                if not self._sitemap_included(paths, config):
                    continue
                entry = [
                    "  <url>",
                    f"    <loc>{xml_escape(base_url + url_path)}</loc>",
                ]
                changefreq = self._sitemap_directive(
                    paths, config["changefreq"]
                )
                if changefreq:
                    entry.append(f"    <changefreq>{changefreq}</changefreq>")
                priority = self._sitemap_directive(paths, config["priority"])
                if priority is not None:
                    entry.append(f"    <priority>{priority}</priority>")
                entry.append("  </url>")
                urls.append("\n".join(entry))
        header = '<?xml version="1.0" encoding="UTF-8"?>\n'
        urlset_open = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        urlset_close = "</urlset>\n"
        filename = config["filename"]
        max_urls = config["max_urls"]
        if len(urls) <= max_urls:
            body = "\n".join(urls)
            content = header + urlset_open + (body + "\n" if body else "") + urlset_close
            self._write_sitemap_file(filename, content)
            log.info("Generated %s with %d URL(s)", filename, len(urls))
            return
        stem = filename[: -len(".xml")]
        index_entries = []
        for start in range(0, len(urls), max_urls):
            chunk = urls[start : start + max_urls]
            part_name = f"{stem}-{start // max_urls + 1}.xml"
            part_content = header + urlset_open + "\n".join(chunk) + "\n" + urlset_close
            self._write_sitemap_file(part_name, part_content)
            index_entries.append(
                "  <sitemap>\n"
                f"    <loc>{xml_escape(base_url + '/' + part_name)}</loc>\n"
                "  </sitemap>"
            )
        index_content = (
            header
            + '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(index_entries)
            + "\n</sitemapindex>\n"
        )
        self._write_sitemap_file(filename, index_content)
        log.info(
            "Generated sitemap index %s with %d sitemap(s)",
            filename,
            len(index_entries),
        )

    def build(
        self,
        dest=None,
        views=None,
        overwrite=True,
        static_umask=0o655,
        html_umask=0o644,
        dir_umask=0o755,
        **kwargs,
    ):
        """
        Build and deploy the static website project, that is:
         - Make web site folder tree (to destination if specified)
         - Copy Bootstrap Suite if needed (i.e. bootstrap, java scripts, css)
         - Render Templates and make *.html files
         - Apply u-masks to directories and files

        Keyword Args:
            dest: path to deployment destination, str.
                If None (default): the web site will be built in "./build"

            views: list of views to be built, [str.,...,str.]
                Note: All views are built by default.

            overwrite: boolean switch, bool.
                If True (default): pre-existing *.html files and Bootstrap
                    suite will be overwritten.

            static_umask: U-mask for Bootstrap suite, U-mask code
                Default value: 0o655, Operating-system mode bitfield.

            html_umask: U-mask for *.html files, U-mask code
                Default value: 0o644, Operating-system mode bitfield.

            dir_umask: U-mask for directories, U-mask code
                Default value: 0o755, Operating-system mode bitfield.
        """
        # New attributes...not compliant with PEP but whatever
        self.overwrite = overwrite
        if isinstance(static_umask, str):
            log.debug("static_umask as str: %s", static_umask)
            static_umask = int(static_umask, 8)
        self.static_umask = static_umask
        if isinstance(dir_umask, str):
            log.debug("dir_umask as str: %s", dir_umask)
            dir_umask = int(dir_umask, 8)
        self.dir_umask = dir_umask
        if isinstance(html_umask, str):
            log.debug("html_umask as str: %s", html_umask)
            html_umask = int(html_umask, 8)
        self.html_umask = html_umask
        # Sanity checks
        if dest is None:
            self.dest = os.path.join(os.getcwd(), "build")
        else:
            if not os.path.isdir(dest):
                os.makedirs(dest, dir_umask)
            self.dest = dest
        log.info("Website destination: %s", self.dest)
        if views is None:
            views = []
        elif not isinstance(views, list):
            views = [views]
        if not views:
            views = list(self.web_pages.keys())
        page_count = sum(
            len(self.web_pages[name]["route_vars"])
            if self.web_pages[name]["route_vars"]
            else 1
            for name in views
        )
        total = 2 * page_count
        done = 0
        # Building static website:
        # - Make website dirs
        for name in views:
            route_pattern = self.web_pages[name]["route_pattern"]
            route_vars = self.web_pages[name]["route_vars"]
            if not route_vars:
                full_paths = [os.path.join(self.dest, route_pattern)]
            else:
                full_paths = []
                for vv in route_vars:
                    full_paths.append(os.path.join(self.dest, route_pattern % vv))
            for full_path in full_paths:
                if not os.path.exists(full_path):
                    if isinstance(self.dir_umask, str):
                        self.dir_umask = int(self.dir_umask, 8)
                    os.makedirs(full_path, self.dir_umask)
                    log.debug("Making %s", full_path)
                done += 1
                self._report_progress(done, total)
        # - Make 'static' folder & move static files where they belong
        self.static_path = os.path.join(self.dest, "static")
        if not os.path.exists(self.static_path):
            os.makedirs(self.static_path)
            log.debug("Making %s", self.static_path)
        # - Copy bootstrap
        if self.copy_bootstrap:
            if not os.path.exists(self.bootstrap_folder):
                msg = f"'{self.bootstrap_folder}' does not exist."
                log.error(msg)
                raise FlastikError(msg)
            for ff in os.listdir(self.bootstrap_folder):
                orig = os.path.join(self.bootstrap_folder, ff)
                dest = os.path.join(self.static_path, ff)
                if os.path.isfile(orig):
                    if os.path.exists(dest) and not self.overwrite:
                        continue
                    else:
                        shutil.copy(orig, dest)
                        log.debug("Copying %s to %s", orig, dest)
                elif os.path.isdir(orig):
                    try:
                        shutil.copytree(orig, dest)
                    except FileExistsError:
                        if self.overwrite:  # force overwriting
                            shutil.rmtree(dest)
                            shutil.copytree(orig, dest)
                            log.debug("Copying %s to %s", orig, dest)
                        else:
                            raise
        # - Copy CSS style sheet
        if not os.path.exists(self.css_style_sheet):
            msg = f"'{self.css_style_sheet}' does not exist."
            log.error(msg)
            raise FlastikError(msg)
        dest = os.path.join(self.static_path, "stylesheet.css")
        if os.path.exists(dest) and not self.overwrite:
            pass
        else:
            try:
                shutil.copy(self.css_style_sheet, dest)
                log.info("Copying %s to %s", self.css_style_sheet, dest)
            except shutil.SameFileError:
                log.error(
                    "Excepted SameFileError: '%s' and '%s' are the same file",
                    self.css_style_sheet,
                    dest,
                )
        self.css_style_sheet = dest
        # - Copy favicon.ico
        if not os.path.exists(self.favicon):
            msg = f"'{self.favicon}' does not exist."
            log.error(msg)
            raise FlastikError(msg)
        dest = os.path.join(self.static_path, "favicon.ico")
        if os.path.exists(dest) and not self.overwrite:
            pass
        else:
            try:
                shutil.copy(self.favicon, dest)
                log.info("Copying %s to %s", self.favicon, dest)
            except shutil.SameFileError:
                log.error(
                    "Excepted SameFileError: '%s' and '%s' are the same file",
                    self.favicon,
                    dest,
                )
        self.favicon = dest

        # - Apply umasks to static
        apply_umasks(self.static_path, self.dir_umask, self.static_umask)

        # - Render Templates
        # Note: the views are about to call render_template(), which binds to
        #       the current Builder. Make that this one for the duration of
        #       the build, in case another Builder has been created since.
        previously_rendering = Builder._rendering
        Builder._rendering = self
        try:
            for name in views:
                route_pattern = self.web_pages[name]["route_pattern"]
                route_vars = self.web_pages[name]["route_vars"]
                html_name = self.web_pages[name]["html_name"]
                view = self.web_pages[name]["view"]
                if not route_vars:
                    route = route_pattern
                    self.current_route = route
                    rendered_html = view()
                    log.info("Writing %s at %s/%s", html_name, self.dest, route)
                    self._write_html_file(html_name, route, rendered_html)
                    done += 1
                    self._report_progress(done, total)
                else:
                    for vv in route_vars:
                        route = route_pattern % vv
                        self.current_route = route
                        rendered_html = view(*vv)
                        log.info("Writing %s at %s/%s", html_name, self.dest, route)
                        self._write_html_file(html_name, route, rendered_html)
                        done += 1
                        self._report_progress(done, total)
        finally:
            Builder._rendering = previously_rendering

        self._generate_sitemap(views)
        self._generate_robots_txt()

    @staticmethod
    def _report_progress(done, total, width=30):
        """
        This is the progress bar
        """
        if not total:
            return
        filled = int(width * done / total)
        bar = "#" * filled + "-" * (width - filled)
        sys.stdout.write(f"\rBuilding [{bar}] {done}/{total}")
        sys.stdout.flush()
        if done == total:
            sys.stdout.write("\n")

    @classmethod
    def current(cls):
        """
        Returns the Builder that the module level helpers and the StaticFile
        classes bind to: the one being built if a build is under way,
        otherwise the most recently created one.

        Note: projects only ever create a single Builder, in which case this
              simply returns it.

        Returns: Builder instance
        """
        if cls._rendering is not None:
            return cls._rendering
        if not cls.instance:
            msg = (
                "A flastik.Builder instance must be created beforehand "
                "in order to use this function."
            )
            log.error(msg)
            raise FlastikError(msg)
        return cls.instance[-1]

    # Static Methods
    @staticmethod
    def check_vars_vs_type(var_type, var_name, var_val, route):
        """
        Check if the variable(s) specified in @Builder.route(...) complies(y)
        to the framework's requirements. That is:
         - Is the variable a list of values or a list of lists?
         - Are the values every lists of the same type?

        Args:
            var_type: type of values, str. in ["string", "int", "float", "path"]
            var_name: variable name, str.
            var_val: list of ; list
            route: route pattern, str.

        Returns: sanitized var_val

        """
        # Checking uniformity
        types = {type(n) for n in var_val}
        if len(types) != 1:
            msg = (
                f"Error type in {var_name} list. Only list of uniform values are"
                f"supported.\nE.g. route: {route}; types: {[str(type(vv)) for vv in var_val]}"
            )
            log.error(msg)
            raise FlastikError(msg)

        if list not in types:
            if var_type == "string" and not all(isinstance(n, str) for n in var_val):
                msg = (
                    f"Error type in {type(var_type)} values. 'string' type only valid for "
                    f"list of str.\nE.g. Var.: {var_name} ; route: {route}"
                )
                log.error(msg)
                raise FlastikError(msg)
            elif var_type == "int" and not all(isinstance(n, int) for n in var_val):
                msg = (
                    f"Error type in {var_name} values. 'int' type only valid for list of int."
                    f"\nE.g. Var.: {var_name} ; route: {route}"
                )
                log.error(msg)
                raise FlastikError(msg)
            elif var_type == "float" and not all(isinstance(n, float) for n in var_val):
                msg = (
                    f"Error type in {var_name} values. 'float' type only valid for list of floats."
                    f"\nE.g. Var.: {var_name} ; route: {route}"
                )
                log.error(msg)
                raise FlastikError(msg)
            # FIXME: not sure if I need that check !?
            elif var_type == "path" and not all(os.path.exists(n) for n in var_val):
                msg = (
                    f"Error in {var_name} values. Some of those paths do not exist."
                    f"\nE.g. Var.: {var_name} ; route: {route}"
                )
                log.error(msg)
                raise FlastikError(msg)
            elif var_type not in ["string", "int", "float", "path"]:
                msg = (
                    f"'{var_type}' type in {var_name} is not supported. "
                    "Available types: string, int, float, path. "
                    f"\nE.g. Var. Type: {var_type} ; Var.: {var_name} ; route: {route}"
                )
                log.error(msg)
                raise FlastikError(msg)
            else:
                # - Trimming white spaces beforehand
                if var_type in ["string", "path"]:
                    var_val = list(map(str.strip, var_val))
        return var_val

    # Hidden Methods
    def _make_loader(self, template_dirs=None, include_package_templates=True):
        if isinstance(template_dirs, str):
            template_dirs = [template_dirs]
        template_dirs = template_dirs or []

        search_path = list(template_dirs)

        if include_package_templates:
            search_path.append(os.path.join(self.package_path, "base_templates"))

        if not search_path:
            raise RuntimeError(
                "No template directory found. Either pass template_dirs=… "
                "or set include_package_templates=True."
            )

        return FileSystemLoader(search_path)

    def _generate_route_vars(self, found, kwargs_deco, route):
        """
        Generate the variables associated with a routing pattern.
        It also check the sanity of these so generated variables, such as:
         - Do the variables have the expected type?
         - Does the number of variables corresponds to the routing pattern and
           the folder ramification?

        Args:
            found: RegEx groups
            kwargs_deco: dictionary of key arguments, dict.
            route: routing pattern, str.

        Returns: list of tuples
        """
        var_lists = []
        route_vars = []
        all_strings = True
        # Checking list of values and list of lists
        for group in found:
            values = kwargs_deco[group[1]]
            # - sanity check if first container is a list or dict
            if not isinstance(values, (list, dict)):
                msg = f"Error type: {group[1]} variable must be a list or a dict."
                log.error(msg)
                raise TypeError(msg)
            var_type = group[0]
            var_name = group[1]
            # - check if dealing with a dict of lists
            if isinstance(values, dict):
                all_strings = False
                clean_dict = {
                    key: self.check_vars_vs_type(var_type, var_name, val, route)
                    for key, val in values.items()
                }
                var_lists.append(clean_dict)
            else:
                var_val = self.check_vars_vs_type(var_type, var_name, values, route)
                var_lists.append(var_val)
        log.debug(f"Var list: {var_lists}")
        # Generate list of route variables
        # - if dealing with a list of strings only
        if all_strings:
            route_vars = list(itertools.product(*var_lists))
        # - otherwise
        else:
            required_keys = []
            for key_list, group in zip(var_lists, found, strict=False):
                var_name = group[1]
                #  * first time around
                if not route_vars:
                    if isinstance(key_list, dict):  # Dict of list
                        msg = f"'{var_name}' dict requires {key_list.keys()} to be defined just before in the url."
                        log.error(msg)
                        raise FlastikError(msg)
                    else:  # List of values
                        route_vars = [[vv] for vv in key_list]
                    required_keys = key_list
                #  * next time around
                else:
                    old_route_vars = route_vars.copy()
                    route_vars = []
                    if isinstance(key_list, dict):  # Dict of list
                        # Dict keys must match previous ramification
                        if set(key_list.keys()) != set(required_keys):  # Sanity check
                            msg = f"'{var_name}' dict. requires {required_keys} as keys and not {key_list.keys()}."
                            log.error(msg)
                            raise FlastikError(msg)
                        for rr in old_route_vars:
                            lv = key_list[rr[-1]]
                            for vv in lv:
                                route_vars.append([*rr, vv])
                        # - resets requirement
                        required_keys = []
                    else:  # List of values
                        for rr in old_route_vars:
                            for vv in key_list:
                                route_vars.append([*rr, vv])
                        # - defines ramification requirement for dict.
                        required_keys = key_list
            #  * turn inside lists into tuples
            route_vars = [tuple(lv) for lv in route_vars]

        return route_vars

    def _write_html_file(self, html_name, route, rendered_html):
        """
        Write rendered html to file

        Args:
            html_name: file name, str.
            route: path to file, str.
            rendered_html: rendered html, str.
        """
        # Put path together
        html_path = os.path.join(self.dest, route, html_name)
        # Overwrite check
        if os.path.exists(html_path) and not self.overwrite:
            return
        # Write html file
        with open(html_path, "w") as f:
            f.write(rendered_html)
        #  * change permission
        os.chmod(html_path, self.html_umask)


# Misc library
def check_url_for_unsafe_characters(url):
    unsafe = {'"', "<", ">", "#", "%", "{", "}", "|", "^", "~", "[", "]", "`", " "}
    found = unsafe.intersection(set(url))
    if found:
        msg = "{} is an unsafe url.\n'{}' should not be used.".format(
            url, ", ".join(found)
        )
        log.error(msg)
        raise FlastikError(msg)


def check_path_for_illegal_characters(path):
    unsafe = {".", '"', "[", "]", ":", ";", "|", "=", " ", "?", "$"}
    found = unsafe.intersection(set(path))
    if found:
        msg = "{} is an illegal path.\n'{}' should not be used.".format(
            path,
            ", ".join(found),
        )
        log.error(msg)
        raise FlastikError(msg)


def apply_umasks(path, dir_umask, file_umask):
    """
    Applies both dir. and file umasks recursively all the way to destination path

    Args:
        path: destination path, str.
        dir_umask: directory umask, Operating-system mode bitfield
        file_umask: file umask, Operating-system mode bitfield
    """
    for root, dirs, files in os.walk(path):
        os.chmod(root, dir_umask)
        for d in dirs:
            os.chmod(os.path.join(root, d), dir_umask)
        for f in files:
            os.chmod(os.path.join(root, f), file_umask)


def add_Builder_arguments(arg_parser):
    """
    Adds all arguments related to the 'Builder' class to a given ArgumentParser instance
    Returns an extended ArgumentParser instance

    Args:
        arg_parser: ArgumentParser instance

    Returns: ArgumentParser instance
    """
    arg_parser.add_argument(
        "--log_level",
        dest="log_level",
        type=str,
        nargs="?",
        default="ERROR",
        help="Defines the logging level, str."
        " Choose from 'CRITICAL', 'ERROR',"
        "'WARNING', 'INFO' or 'DEBUG')",
    )
    arg_parser.add_argument(
        "--templates",
        dest="template_dirs",
        type=str,
        nargs="?",
        help="path to template folder, str. "
        "Your templates are added to the"
        '"base templates" provided in the package'
        "(see README.pdf)",
    )
    arg_parser.add_argument(
        "--do_not_use_package_templates",
        dest="use_package_templates",
        default=True,
        action="store_false",
        help='By default, "base templates"'
        " will be available in the template environment."
        "\nIf one use this option: they won't.",
    )
    arg_parser.add_argument(
        "--bootstrap_folder",
        dest="bootstrap_folder",
        type=str,
        nargs="?",
        help="""path to bootstrap folder, str.
                If None (default): a complete distribution of Bootstrap 5.3.3
                    will be used and copied in static_website_root/static at
                    built/deployment
                Otherwise: specified will be used and linked to""",
    )
    arg_parser.add_argument(
        "--css_style_sheet",
        dest="css_style_sheet",
        type=str,
        nargs="?",
        help="""path to *.css stylesheet file, str.
                If None (default): a blank stylesheet will be provided, used
                    and copied in static_website_root/static at built/deployment
                Otherwise: specified will be used and linked to""",
    )
    arg_parser.add_argument(
        "--favicon",
        dest="favicon",
        type=str,
        nargs="?",
        help="""path to web browser tab icon, str.
                if None (default): a generic python icon will be used and
                    copied in static_website_root/static at built/deployment
                Otherwise: specified will be used and copied to static""",
    )
    arg_parser.add_argument(
        "--description",
        dest="description",
        type=str,
        nargs="?",
        help="""web site's description (meta info.), str.""",
    )
    arg_parser.add_argument(
        "--author",
        dest="author",
        type=str,
        nargs="?",
        help=""" web site's author (meta info.), str.""",
    )

    return arg_parser


def add_build_arguments(arg_parser):
    """
    Adds all arguments related to the 'build' method to a given ArgumentParser instance
    Returns an extended ArgumentParser instance

    Args:
        arg_parser: ArgumentParser instance

    Returns: ArgumentParser instance
    """
    arg_parser.add_argument(
        "--dest",
        dest="dest",
        type=str,
        nargs="?",
        help="path to deployment destination, str. "
        "If None (default): the web site will be "
        "built in ./build",
    )
    arg_parser.add_argument(
        "--views",
        dest="views",
        type=str,
        nargs="+",
        default=[],
        help="list of views to be built, [str.,...,str.] "
        "Note: All views are built by default.",
    )
    arg_parser.add_argument(
        "--do_not_overwrite",
        dest="overwrite",
        default=True,
        action="store_false",
        help="By default, pre-existing *.html "
        "files and Bootstrap suite will be "
        "overwritten. They won't if one uses this "
        "option",
    )
    arg_parser.add_argument(
        "--static_umask",
        dest="static_umask",
        type=str,
        nargs="?",
        default=0o655,
        help="U-mask for Bootstrap suite, U-mask code. "
        "Default value: 0o655, Operating-system "
        "mode bitfield.",
    )
    arg_parser.add_argument(
        "--html_umask",
        dest="html_umask",
        type=str,
        nargs="?",
        default=0o644,
        help="U-mask for *.html files, U-mask code. "
        "Default value: 0o644, Operating-system "
        "mode bitfield.",
    )
    arg_parser.add_argument(
        "--dir_umask",
        dest="dir_umask",
        type=str,
        nargs="?",
        default=0o755,
        help="U-mask for directories, U-mask code. "
        "Default value: 0o755, Operating-system "
        "mode bitfield.",
    )
    return arg_parser


def rst2html(rst_file, **context):
    """
    Converts RestructuredText templates to HTML.

    Note: the RST template can include all Jinja variables and logic
          except for {% include ... %} and {% extends ... %} tags
          (To be developed in the next version of Flastik)

    Args:
        rst_file: name of the *.rst template, str.
        **context: dictionary of contextual information, dict.

    Returns: rendered HTML, str.
    """
    with open(rst_file) as f:
        rst_string = f.read()
    # Convert rst to html5
    html_string = publish_parts(rst_string, writer="html5")["html_body"]
    # Restore Jinja injections
    html_string = html_string.replace("<p>{{", "{{").replace("}}</p>", "}}")
    html_string = html_string.replace("<p>{%", "{%").replace("%}</p>", "%}")
    # Use Jinja variables and logics
    jinja_env = Builder.current().jinja_env
    str_template = jinja_env.from_string(html_string)

    return str_template.render(**context)


# Flask-lookalikes Library
def render_template(template_name, **context):
    """
    Flask-lookalike templating function.
    Renders give template.

    Args:
        template_name: template name, str
        **context: dictionary of templating variables, dict.
          Ex.: context = {'var_name_1': var_val_1,...,'var_name_N': var_val_N}
    """
    jinja_env = Builder.current().jinja_env
    # Get template through jinja template env/loader
    template = jinja_env.get_template(template_name)
    return template.render(**context)


# Library for "static files"...as in other files than html and bootstrap related
class StaticFile:
    # Storage container for aggregating static file info
    # Note: 'builder' records the web site each file belongs to, so that two
    #       Builders neither collide with nor collect each other's statics.
    #       It is None for files created before any Builder existed.
    storage: ClassVar[dict] = {
        "name": [],
        "type": [],
        "source": [],
        "destination": [],
        "builder": [],
    }
    # Sub-folder of the web site root this kind of static file is deployed to.
    # Note: subclasses override it, which is what keeps their destinations in
    #       separate namespaces (see the duplicate check in __init__).
    type = "files"

    def __init__(self, name, source, dest=None, handle_duplicate=False):
        """
        Dedicated Python class for static files
          Note: this class keeps track of of all of its instances.

        Args:
            name: display name, str.
            source: path to source, str.

        Keyword Args:
            dest: path to destination, str.
              File will be copied to os.path.join('website_root/files/', dest)
            handle_duplicate: boolean switch, bool.
              If True: the class will automatically take care of duplicated
                destinations.
              If False (default): file destination must be unique or it will
                raise an error
        """
        # Sanity check
        source = os.path.abspath(source)
        if not os.path.isfile(source):
            msg = f"{source} either does not exist or is not a file."
            log.error(msg)
            raise FlastikError(msg)
        # Attributes
        self.name = name
        self.source = source
        self.builder = Builder.current() if Builder.instance else None
        # File Management Strategy
        # - define destination
        if not dest:
            filename = os.path.basename(source)
        elif os.path.splitext(dest)[-1]:  # is the file name specified in dest?
            # sanity check
            if os.path.splitext(dest)[-1] != os.path.splitext(source)[-1]:
                msg = f"Source and destination must have the same extension: {source} ~= {dest}"
                log.error(msg)
                raise FlastikError(msg)
            filename = dest
        else:
            filename = os.path.join(dest, os.path.basename(source))
        # - some formatting
        if filename[0] == "/":
            filename = filename[1:]
        # - checking for duplicates
        # Note: each web site gets its own root, and each type its own folder
        #       underneath, so two files only clash when both match. E.g. an
        #       Image and a Download may both be named 'logo.png', and so may
        #       the Images of two different Builders.
        taken = set(
            zip(
                self.storage["builder"],
                self.storage["type"],
                self.storage["destination"],
                strict=False,
            )
        )
        if (self.builder, self.type, filename) not in taken:
            self.destination = filename
        else:
            if handle_duplicate:  # define unique subfolder
                self.destination = os.path.join(str(uuid4()), filename)
            else:
                msg = f"{os.path.join(self.type, filename)} is already in use. Change source name or destination using the 'dest' option"
                log.error(msg)
                raise FlastikError(msg)
        log.info("File Name & Destination: %s & %s", filename, self.destination)
        # - aggregating static file info
        self.storage["name"].append(name)
        self.storage["source"].append(source)
        self.storage["destination"].append(self.destination)
        self.storage["type"].append(self.type)
        self.storage["builder"].append(self.builder)

    @property
    def url(self):
        """
        Return relative path to file during template rendering

        Returns: relative path, str.
        """
        if not self.builder:
            msg = (
                "A flastik.Builder instance must be created beforehand in "
                "order to use any Static class."
            )
            log.error(msg)
            raise FlastikError(msg)
        # - make relative path to where it got called
        dest = os.path.join(self.type, self.destination)
        relative_path = os.path.relpath(dest, self.builder.current_route)
        log.debug("staticfile relative path: %s", relative_path)
        return relative_path


class Image(StaticFile):
    type = "images"

    def __init__(self, name, source, dest=None, handle_duplicate=False):
        """
        Dedicated Python class for image static files
          Note: this class keeps track of of all of its instances.

        Args:
            name: display name, str.
            source: path to source, str.

        Keyword Args:
            dest: path to destination, str.
              File will be copied to os.path.join('website_root/images/', dest)
            handle_duplicate: boolean switch, bool.
              If True: the class will automatically take care of duplicated
                destinations.
              If False (default): file destination must be unique or it will
                raise an error
        """
        super().__init__(name, source, dest=dest, handle_duplicate=handle_duplicate)

    @property
    def html_image(self):
        """
        Returns html formatted image block
        """
        img = f'<img src="{self.url}" class="img-fluid" alt="{self.name}">'
        return img

    # TODO: add similar templating methods specific to images below


class Download(StaticFile):
    type = "downloads"

    def __init__(self, name, source, dest=None, handle_duplicate=False):
        """
        Dedicated Python class for downloadable static files
          Note: this class keeps track of of all of its instances.

        Args:
            name: display name, str.
            source: path to source, str.

        Keyword Args:
            dest: path to destination, str.
              File will be copied to os.path.join('website_root/downloads/', dest)
            handle_duplicate: boolean switch, bool.
              If True: the class will automatically take care of duplicated
                destinations.
              If False (default): file destination must be unique or it will
                raise an error
        """
        super().__init__(name, source, dest=dest, handle_duplicate=handle_duplicate)

    @property
    def html_download(self):
        """
        Returns html formatted downloadable block
        """
        d_link = f"<a href='{self.url}' download>{self.name}</a>"
        return d_link

    # TODO: add test for that method
    @property
    def size(self):
        """Return a humanized string representation of a given file"""
        precision = 1
        bytes_size = os.path.getsize(self.source)
        suffixes = ["B", "KB", "MB", "GB", "TB"]
        suffixIndex = 0
        while bytes_size > 1024 and suffixIndex < len(suffixes) - 1:
            suffixIndex += 1  # increment the index of the suffix
            bytes_size = bytes_size / 1024.0  # apply the division
        return f"{bytes_size:.{precision}f} {suffixes[suffixIndex]}"

    # TODO: add similar templating methods specific to downloads below


def collect_static_files(
    static_root=None,
    overwrite_static=True,
    copy_locally=False,
    file_umask=0o644,
    folder_umask=0o755,
    builder=None,
    **kwargs,
):
    """
    Collects the StaticFile's (and Child classes') instances belonging to one
    web site and deploys them at its root directory

    Keyword Args:
        static_root: path to site root directory, str.
        overwrite_static: boolean switch, bool.
          If True (default): existing static files will be overwritten
          If False: they won't
        copy_locally: boolean switch, bool.
          If True: static files will copied locally
          If False (default): symlinks will be used instead
        file_umask: u-mask for files, Operating-system mode bitfield.
        folder_umask: u-mask for static folders, Operating-system mode bitfield.
        builder: the Builder whose static files should be collected, Builder.
          If None (default): the current Builder is used (see Builder.current).
          Only relevant to projects building several web sites in one go, which
          should collect each site's statics right after building it.
    """
    # Sanity check
    if isinstance(file_umask, str):
        log.debug("file_umask as str: %s", file_umask)
        file_umask = int(file_umask, 8)
    if isinstance(folder_umask, str):
        log.debug("folder_umask as str: %s", folder_umask)
        folder_umask = int(folder_umask, 8)

    # Fetch existing Builder instance
    if not Builder.instance and not static_root:
        msg = (
            "In order to use this function, one needs to either create a "
            "flastik.Builder instance beforehand or specify a deployment "
            "destination via the 'dest' option."
        )
        log.error(msg)
        raise FlastikError(msg)
    elif not static_root:  # Note: user specified dest takes over
        static_root = Builder.current().dest

    if builder is None and Builder.instance:
        builder = Builder.current()
    selected = [
        (src, dst, tp)
        for src, dst, tp, owner in zip(
            StaticFile.storage["source"],
            StaticFile.storage["destination"],
            StaticFile.storage["type"],
            StaticFile.storage["builder"],
            strict=False,
        )
        if owner is builder or owner is None
    ]
    if not selected:
        print("There is no static files to collect")
        return
    # File Management Strategy
    # - Make folder architecture
    for src, dst, tp in selected:
        # - making separated folder for Image, Download and StaticFile instances
        dst = os.path.join(static_root, tp, dst)
        dir_name = os.path.dirname(dst)
        if dir_name and not os.path.exists(dir_name):
            os.makedirs(dir_name, folder_umask)
        # - Make symlink to (or copy) source files in their dest. location
        #     Note: symlinks require a certain server/file system set-up
        if os.path.exists(dst) and not overwrite_static:
            continue
        elif os.path.exists(dst) and overwrite_static:
            os.remove(dst)
        if not copy_locally:
            log.info("Creating Symlink from %s to %s", src, dst)
            os.symlink(src, dst)
        else:
            log.info("Copying from %s to %s", src, dst)
            shutil.copy(src, dst)
            log.info("Applying '%s' umask to %s", file_umask, dst)
            os.chmod(dst, file_umask)


def add_collect_static_files_arguments(arg_parser):
    """
    Adds all arguments related to the 'collect_static_files' function
    to a given ArgumentParser instance
    Returns an extended ArgumentParser instance

    Args:
        arg_parser: ArgumentParser instance

    Returns: ArgumentParser instance
    """
    arg_parser.add_argument(
        "--static_root",
        dest="static_root",
        type=str,
        nargs="?",
        help="""path to site root directory, str.""",
    )
    arg_parser.add_argument(
        "--do_not_overwrite_static",
        dest="overwrite_static",
        default=True,
        action="store_false",
        help="By default, existing static files "
        "will be overwritten.\nIf one uses this option: "
        "they won't",
    )
    arg_parser.add_argument(
        "--copy_locally",
        dest="copy_locally",
        default=False,
        action="store_true",
        help="If one uses this option, static files "
        "will copied locally. By default, symlinks "
        "are used instead",
    )
    arg_parser.add_argument(
        "--file_umask",
        dest="file_umask",
        type=str,
        nargs="?",
        default=0o644,
        help="""u-mask for files, Operating-system mode bitfield.
                            \nDefault value = 0o644""",
    )
    arg_parser.add_argument(
        "--folder_umask",
        dest="folder_umask",
        type=str,
        nargs="?",
        default=0o755,
        help="""u-mask for static folders, Operating-system mode bitfield.
                            \nDefault value = 0o755""",
    )
    return arg_parser
