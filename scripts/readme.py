"""A plugin's README as safe HTML, rendered once for every site.

Moved from hub-lite (napari/hub-lite#204 and the fixes stacked on it), so the
hub and anything else showing a README get the same HTML:

- code blocks are highlighted by Pygments, escaped once, as one ``<pre>``;
- relative links and images point at the plugin's repository (its folder in a
  monorepo too), or are dropped when none is known;
- headings get GitHub's ids, so a README's ``#section`` links work and can't
  clash with the page's own ids;
- links are ``rel="nofollow"``, as on PyPI: a plugin page is no use for pushing
  another site up in search results;
- the HTML is sanitized with nh3, because a README is whatever a plugin's
  author uploaded to PyPI.

The highlighting uses Pygments' short class names; a site styles them.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from html import escape
from urllib.parse import urlsplit

import nh3
from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer, get_lexer_by_name
from pygments.token import STANDARD_TYPES
from pygments.util import ClassNotFound
from repository import Repository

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

# One README mustn't hold up the rest: some lexers take minutes on a large block,
# and so does very deep nesting. The longest README today is under 100,000.
MAX_CODE = 20_000
MAX_README = 200_000

# GitHub's prefix for the ids in a README.
ID_PREFIX = "user-content-"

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
    # nowrap: only the highlighted spans; the <pre> is written here.
    spans = (
        escape(code)
        if len(code) > MAX_CODE
        else highlight(code, _lexer_for(lang_name), HtmlFormatter(nowrap=True))
    )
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


# GitHub's page about a file; /raw/ is the file.
_GITHUB_BLOB = re.compile(r"(https://github\.com/[^/]+/[^/]+)/blob/")
_SAFE_SCHEMES = {"http", "https", "mailto", "tel"}


def resolve_readme_url(
    url: str, repository: Repository | None, kind: str
) -> str | None:
    """A README URL as it should be on another site, or None to drop it.

    On GitHub and PyPI a README link like docs/usage.md resolves next to
    the README; on the hub it would point into the hub and 404. So a
    relative URL points at the file in the plugin's repository, and when
    no repository is known (or the URL is empty) it is dropped: a link
    becomes its text, an image goes. Absolute URLs are left alone, but an
    image linked by its page on GitHub gets the file. A link to a heading gets
    the prefix that nh3 puts on the heading's id; "#top" is the page's top.

    nh3 checks an address before this changes it, not after. So whatever
    comes out is checked here again: no javascript:, however it was hidden.
    """
    url = url.strip()
    try:
        if not url.startswith(("#", "//")) and not urlsplit(url).scheme:
            if not url or repository is None:
                return None
            url = repository.url(url, kind)
        if url in ("#", "#top"):
            return url
        if url.startswith("#"):
            return f"#{ID_PREFIX}{url[1:].removeprefix(ID_PREFIX)}"
        if urlsplit(url, scheme="https").scheme not in _SAFE_SCHEMES:
            return None
    except ValueError:  # not an address: "http://[bad"
        return None
    return _GITHUB_BLOB.sub(r"\1/raw/", url) if kind == "raw" else url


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
# Only what is written as an address is a link: README.md and widget.py aren't.
md.linkify.set({"fuzzy_link": False})


# Headings that are a section even when they are the only one of their size.
_SECTIONS = {
    "about",
    "description",
    "installation",
    "introduction",
    "overview",
    "usage",
}


def _letters(text: str) -> str:
    return re.sub(r"[\W_]+|napari", "", text.lower())


def _title(tokens: list, names: Iterable[str]) -> int | None:
    """Where the README's title is in its tokens: the first heading, if it's a
    top-level one that says the plugin's name or is the only one of its kind.
    Badges and a logo may come before it. A README that starts with
    "# Installation" and has more like it has no title."""
    headings = [i for i, token in enumerate(tokens) if token.type == "heading_open"]
    if not headings or tokens[headings[0]].tag != "h1":
        return None
    text = _letters(tokens[headings[0] + 1].content)
    named = any(_letters(name) and _letters(name) in text for name in names)
    alone = sum(tokens[i].tag == "h1" for i in headings) == 1 and text not in _SECTIONS
    return headings[0] if named or alone else None


def render_readme(
    markdown: str, repository: Repository | None, names: Iterable[str] = ()
) -> str:
    """A plugin's README as HTML, without its title.

    The page already shows the plugin's name, which is what the title says;
    names are the plugin's. Relative links and images point into the
    repository (see resolve_readme_url). A README that can't be rendered is
    shown as it was written, as plain text.
    """
    try:
        return _render(markdown, repository, names)
    except Exception as error:  # whatever it is, it's one plugin's README
        logger.warning(f"README of {list(names)} shown as plain text: {error!r}")
        return f"<pre>{escape(markdown[:MAX_README])}</pre>\n"


def _render(markdown: str, repository: Repository | None, names: Iterable[str]) -> str:
    env: dict = {}
    tokens = md.parse(markdown[:MAX_README], env)
    title = _title(tokens, names)
    if title is not None:
        del tokens[title : title + 3]  # its start, text and end
    return sanitize_readme_html(md.renderer.render(tokens, md.options, env), repository)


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
    "code": {"class"},  # only language-<name>: see resolve() below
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
# The classes that survive: the ones we write ourselves, for GitHub's alerts and for
# highlighted code. A README can contain HTML with any class, and must not be able to
# borrow one the page uses for something else, such as a button. Pygments has a short
# class per kind of token ("k", a keyword).
_ALERT_KINDS = ("note", "tip", "important", "warning", "caution")
_README_CLASSES = {
    "div": {"markdown-alert", *(f"markdown-alert-{kind}" for kind in _ALERT_KINDS)},
    "p": {"markdown-alert-title"},
    "pre": {"highlight"},
    "span": {name for name in STANDARD_TYPES.values() if name},
}
_CODE_LANGUAGE = re.compile(r"language-\S+$")
# What nh3 leaves of a class attribute none of whose classes is allowed.
# Only inside a tag: the same text can be in a README's code.
_EMPTY_CLASS = re.compile(r'(<[^<>]*?) class=""')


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
    and refuses javascript: URLs. Links get rel="noopener noreferrer nofollow".

    Every URL attribute, from Markdown or raw HTML alike, goes through
    resolve_readme_url: relative ones point into the repository, or are
    dropped when there is none; an image left without an address goes.
    """

    def resolve(tag: str, attribute: str, value: str) -> str | None:
        if attribute == "srcset":
            return _resolve_srcset(value, repository)
        if attribute in _URL_ATTRIBUTES:
            return resolve_readme_url(value, repository, _URL_ATTRIBUTES[attribute])
        if tag == "code" and attribute == "class" and not _CODE_LANGUAGE.match(value):
            return None
        return value

    html = nh3.clean(
        html,
        tags=_README_TAGS,
        attributes=_README_ATTRIBUTES,
        filter_style_properties=_README_STYLES,
        allowed_classes=_README_CLASSES,
        attribute_filter=resolve,
        id_prefix=ID_PREFIX,
        link_rel="noopener noreferrer nofollow",
    )
    return _EMPTY_CLASS.sub(r"\1", _EMPTY_MEDIA.sub("", html))
