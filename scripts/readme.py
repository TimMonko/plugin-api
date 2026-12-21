"""A plugin's README as safe HTML, rendered once for every site.

Moved from hub-lite (napari/hub-lite#204 and the fixes stacked on it), so the
hub and anything else showing a README get the same HTML:

- code blocks are highlighted by Pygments, escaped once, as one ``<pre>``;
- relative links and images point at the plugin's repository (GitHub or
  GitLab, a monorepo package's folder too), or are dropped when none is known;
- headings get GitHub-style ids, so a README's ``#section`` links work;
- the HTML is sanitized with nh3, because a README is whatever a plugin's
  author uploaded to PyPI.

The highlighting uses Pygments' short class names; a site styles them.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from html import escape
from urllib.parse import urljoin, urlsplit

import nh3
from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer, get_lexer_by_name
from pygments.util import ClassNotFound

FALLBACK_LEXER = PythonLexer()
MISSING_LEXERS = [
    "",
    "angular2",
    "bitex",
    "bibtex",
    "csv",
    "commandline",
    "env",
    "math",
    "mermaid",
    "{important}",
    "{note}",
    "{warning}",
]

logger = logging.getLogger(__name__)


def _lexer_for(lang_name):
    """The Pygments lexer for a code block's language, or the fallback."""
    if lang_name in MISSING_LEXERS:
        return FALLBACK_LEXER
    try:
        return get_lexer_by_name(lang_name)
    except ClassNotFound:
        logger.warning(f"No Pygments lexer for {lang_name!r}; using the fallback")
        return FALLBACK_LEXER


def _highlight_code(code, lang_name, lang_attrs):
    """Highlight a block of code with Pygments, as one <pre> element.

    This is the signature markdown-it uses to call the highlight function.
    lang_attrs (extra attributes in the fence's info string) are ignored.

    The result must start with "<pre": otherwise markdown-it wraps it in its
    own <pre><code>, and Pygments' <div><pre> ended up inside that, giving
    every code block two backgrounds and two sets of padding.
    """
    lexer = _lexer_for(lang_name)
    # nowrap: only the highlighted spans; the <pre> is written here.
    spans = highlight(code, lexer, HtmlFormatter(nowrap=True))
    lang_class = f' class="language-{escape(lang_name)}"' if lang_name else ""
    return f'<pre class="highlight"><code{lang_class}>{spans}</code></pre>\n'


def _code_block_plugin(md):
    """Plugin to render code blocks (with indentation) the same as fenced code blocks.
    So we can use the same highlight function for both.
    """

    def _render_code_block(tokens, idx, options, env):
        """Render a code block with indentation.

        This function was mostly just copied from the default code block renderer.
        https://github.com/executablebooks/markdown-it-py
            /blob/36a9d146af52265420de634cc2e25d1d40cfcdb7/markdown_it/renderer.py#L224
        """
        # Pygments escapes the code itself; escaping it here too
        # showed &quot; on the page (hub-lite#107).
        return _highlight_code(tokens[idx].content, "", {})

    md.renderer.rules["code_block"] = _render_code_block


@dataclass(frozen=True)
class Repository:
    """Where a README's relative URLs point: a repository, a ref, and the
    folder the README is in (a monorepo's package, or the root)."""

    root: str
    ref: str = "HEAD"
    folder: str = ""
    gitlab: bool = False

    @property
    def page(self) -> str:
        """The repository's web page: its root, or the README's folder."""
        if not self.folder:
            return self.root
        return f"{self.root}{'/-' if self.gitlab else ''}/tree/{self.ref}/{self.folder}"

    def url(self, path: str, kind: str) -> str:
        """The repository's URL for a README path; kind is "blob" (GitHub's
        page for a file, for links) or "raw" (the file itself, for images).
        A path starting with "/" is from the repository's root, as on GitHub."""
        base = f"{self.root}{'/-' if self.gitlab else ''}/{kind}/{self.ref}/"
        if path.startswith("/"):
            return urljoin(base, path.lstrip("/"))
        return urljoin(base + self.folder, path)


# github.com/<owner>/<repo>, then nothing, a page of the repository
# (issues, ...), or a file or folder (/tree/<ref>/<path>, /blob/<ref>/<path>).
_GITHUB = re.compile(
    r"https?://(?:www\.)?github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?"
    r"(?:/(?P<kind>tree|blob)/(?P<ref>[^/?#]+)(?P<path>/[^?#]*)?"
    r"|/(?:issues|pulls|wiki|discussions|releases)\b[^?#]*)?/?(?:[?#].*)?$"
)
# Any GitLab (gitlab.com or an institute's own): <host>/<group>/.../<project>.
_GITLAB = re.compile(
    r"https?://(?P<host>[^/]*gitlab[^/]*)/(?P<project>(?:[\w.-]+/)+?[\w.-]+?)(?:\.git)?"
    r"(?:/-/(?P<kind>tree|blob)/(?P<ref>[^/?#]+)(?P<path>/[^?#]*)?"
    r"|/(?:-/)?issues\b[^?#]*)?/?(?:[?#].*)?$"
)
# github.com/<these>/... are GitHub's own pages, not repositories.
_GITHUB_PAGES = {
    "orgs",
    "sponsors",
    "apps",
    "marketplace",
    "topics",
    "features",
    "settings",
}


def _folder(kind: str | None, path: str | None) -> str:
    """The folder a /tree/ or /blob/ URL points into, ending in "/" (or "")."""
    parts = [p for p in (path or "").split("/") if p]
    if kind == "blob":
        parts = parts[:-1]  # a file: its folder
    return "".join(f"{p}/" for p in parts)


def find_repository(urls: Iterable[str | None]) -> Repository | None:
    """The first URL that names a GitHub or GitLab repository, as a Repository.

    A URL into a folder (github.com/o/r/tree/main/pkg) keeps its ref and
    folder, so a monorepo package's README resolves next to itself.
    """
    for url in urls:
        url = (url or "").strip()
        if (m := _GITHUB.match(url)) and m["owner"] not in _GITHUB_PAGES:
            root = f"https://github.com/{m['owner']}/{m['repo']}"
            return Repository(root, m["ref"] or "HEAD", _folder(m["kind"], m["path"]))
        if m := _GITLAB.match(url):
            root = f"https://{m['host']}/{m['project']}"
            folder = _folder(m["kind"], m["path"])
            return Repository(root, m["ref"] or "HEAD", folder, gitlab=True)
    return None


def resolve_readme_url(
    url: str, repository: Repository | None, kind: str
) -> str | None:
    """A README URL as it should be on another site, or None to drop it.

    On GitHub and PyPI a README link like docs/usage.md resolves next to
    the README; on the hub it would point into the hub and 404. So a
    relative URL points at the file in the plugin's repository, and when
    no repository is known (or the URL is empty) it is dropped: a link
    becomes its text, an image goes. Absolute URLs, in-page anchors and
    data: URLs are left alone.
    """
    url = url.strip()
    if url.startswith(("#", "//")) or urlsplit(url).scheme:
        return url
    if not url or repository is None:
        return None
    return repository.url(url, kind)


def _resolve_srcset(srcset: str, repository: Repository | None) -> str | None:
    """Each candidate of a srcset ("logo.svg 1x, logo@2x.svg 2x") resolved."""
    candidates = []
    for candidate in srcset.split(","):
        url, _, size = candidate.strip().partition(" ")
        if url and (resolved := resolve_readme_url(url, repository, "raw")):
            candidates.append(f"{resolved} {size}".strip())
    return ", ".join(candidates) or None


md = (
    # alerts: GitHub's "> [!NOTE]" quotes become
    # <div class="markdown-alert markdown-alert-note"> with a
    # <p class="markdown-alert-title">, as github.com renders them.
    MarkdownIt("gfm-like", {"highlight": _highlight_code, "alerts": True})
    .use(_code_block_plugin)
    # GitHub-style heading ids, so a README's own #section links work.
    .use(anchors_plugin, max_level=6)
)


def render_readme(markdown: str, repository: Repository | None) -> str:
    """A plugin's README as HTML, without its first heading.

    The page already shows the plugin's name, which is what a README's
    first "# heading" usually says. Relative links and images point into
    the repository (see resolve_readme_url).
    """
    lines = markdown.split("\n")
    if lines and lines[0].startswith("#"):
        lines = lines[1:]
    return sanitize_readme_html(md.render("\n".join(lines)), repository)


# What a README may keep, on top of nh3's defaults (the common formatting
# tags; img with src, alt, width and height; links with href).
_README_TAGS = nh3.ALLOWED_TAGS | {"picture", "source", "video"}
_README_ATTRIBUTES = {
    **nh3.ALLOWED_ATTRIBUTES,
    # markdown-it writes a table column's alignment as style="text-align:...";
    # READMEs size images with style too. Only the properties in
    # _README_STYLES survive, so a style can't cover or restyle the page.
    "td": nh3.ALLOWED_ATTRIBUTES["td"] | {"style", "width"},
    "th": nh3.ALLOWED_ATTRIBUTES["th"] | {"style", "width"},
    "img": nh3.ALLOWED_ATTRIBUTES["img"] | {"style"},
    # Demo videos (GitHub user attachments); video can't run script.
    "video": {
        "src",
        "poster",
        "controls",
        "width",
        "height",
        "muted",
        "loop",
        "playsinline",
    },
    # Pygments marks tokens with classes; the code block is <pre class="highlight">.
    "pre": {"class"},
    "code": {"class"},
    "span": {"class"},
    # Heading anchors, so a README's #section links work.
    **{f"h{level}": {"id", "align"} for level in range(1, 7)},
    # Centred logos and badges: <p align="center">, <div align="center">.
    "p": {"align"},
    "div": {"align"},
    # Light and dark logos: <picture><source media="..." srcset="..."></picture>.
    "source": {"src", "media", "srcset", "type", "width", "height"},
    "details": {"open"},
}
_README_STYLES = {"text-align", "width", "height", "max-width"}
# GitHub's alert kinds; a page styles these classes, and no others survive
# on div and p, so raw HTML in a README can't borrow the page's classes.
_ALERT_KINDS = ("note", "tip", "important", "warning", "caution")
_README_CLASSES = {
    "div": {"markdown-alert", *(f"markdown-alert-{kind}" for kind in _ALERT_KINDS)},
    "p": {"markdown-alert-title"},
}
# What nh3 leaves of a class attribute none of whose classes is allowed.
_EMPTY_CLASS = re.compile(r' class=""')


# Attributes that hold a URL, and whether it is a page (blob) or a file (raw).
_URL_ATTRIBUTES = {"href": "blob", "src": "raw", "poster": "raw"}
# After cleaning, an image (or picture source) left with no address.
_EMPTY_MEDIA = re.compile(r"<(?:img|source)\b(?![^>]*\s(?:src|srcset)=)[^>]*>")


def sanitize_readme_html(html: str, repository: Repository | None = None) -> str:
    """Keep a README's formatting and drop anything that could run code.

    A README is whatever a plugin's author uploaded to PyPI, and markdown-it
    passes its raw HTML through. Without this, a <script> tag or an onerror=
    attribute in a README would run on its hub page. nh3 (the Rust ammonia
    sanitizer, which PyPI's readme_renderer also uses) keeps an allow-list of
    tags and attributes, removes scripts, event handlers, styles and iframes,
    and refuses javascript: URLs. Links get rel="noopener noreferrer".

    Every URL attribute, from Markdown or raw HTML alike, goes through
    resolve_readme_url: relative ones point into the repository, or are
    dropped when there is none; an image left without an address goes.
    """

    def resolve(tag: str, attribute: str, value: str) -> str | None:
        if attribute == "srcset":
            return _resolve_srcset(value, repository)
        if attribute in _URL_ATTRIBUTES:
            return resolve_readme_url(value, repository, _URL_ATTRIBUTES[attribute])
        return value

    html = nh3.clean(
        html,
        tags=_README_TAGS,
        attributes=_README_ATTRIBUTES,
        filter_style_properties=_README_STYLES,
        allowed_classes=_README_CLASSES,
        attribute_filter=resolve,
    )
    return _EMPTY_CLASS.sub("", _EMPTY_MEDIA.sub("", html))
