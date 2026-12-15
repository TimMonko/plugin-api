"""A plugin's README as safe HTML, rendered once for every site.

Moved from hub-lite (napari/hub-lite#204 and the fixes stacked on it), so the
hub and anything else showing a README get the same HTML:

- code blocks are highlighted by Pygments, escaped once, as one ``<pre>``;
- relative links and images point at the plugin's GitHub repository;
- headings get GitHub-style ids, so a README's ``#section`` links work;
- the HTML is sanitized with nh3, because a README is whatever a plugin's
  author uploaded to PyPI.

The highlighting uses Pygments' short class names; a site styles them.
"""

from __future__ import annotations

import logging
import re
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


def github_repo_url(url: str | None) -> str | None:
    """https://github.com/<user>/<repo> for a GitHub URL, else None."""
    match = re.search(r"github\.com/([^/#?]+)/([^/#?]+)", url or "")
    if not match:
        return None
    user, repo = match.groups()
    return f"https://github.com/{user}/{repo.removesuffix('.git')}"


def resolve_readme_url(url: str, repo_url: str, kind: str) -> str:
    """Point a relative README URL at the file in the plugin's repository.

    On GitHub and PyPI a README link like docs/usage.md resolves next to
    the README; on the hub it would point into the hub and 404. kind is
    "blob" for links (GitHub's page for the file) or "raw" for images.
    Absolute URLs, in-page anchors and data: URLs are left alone.

    A README in a subfolder of a monorepo resolves from the repository's
    root, which may be wrong; the metadata doesn't say where it lives.
    """
    if not url or url.startswith(("#", "//")) or urlsplit(url).scheme:
        return url
    return urljoin(f"{repo_url}/{kind}/HEAD/", url.lstrip("/"))


# src="..." and href="..." in raw HTML that a README embeds (<img>, <a>).
_HTML_URL = re.compile(r"""\b(src|href)=(["'])(.*?)\2""", re.IGNORECASE)


def _repo_links_plugin(md):
    """Rewrite a README's relative links and images to its repository.

    The repository comes from env["repo_url"], passed to md.render.
    """

    def rewrite_html(html, repo_url):
        def replace(match):
            attr, quote, url = match.groups()
            kind = "raw" if attr.lower() == "src" else "blob"
            new_url = resolve_readme_url(url, repo_url, kind)
            return f"{attr}={quote}{new_url}{quote}"

        return _HTML_URL.sub(replace, html)

    def rewrite(state):
        repo_url = state.env.get("repo_url")
        if not repo_url:
            return
        for block in state.tokens:
            for token in [block, *(block.children or [])]:
                if token.type == "link_open":
                    href = str(token.attrGet("href") or "")
                    token.attrSet("href", resolve_readme_url(href, repo_url, "blob"))
                elif token.type == "image":
                    src = str(token.attrGet("src") or "")
                    token.attrSet("src", resolve_readme_url(src, repo_url, "raw"))
                elif token.type in ("html_block", "html_inline"):
                    token.content = rewrite_html(token.content, repo_url)

    md.core.ruler.push("repo_links", rewrite)


md = (
    MarkdownIt("gfm-like", {"highlight": _highlight_code})
    .use(_code_block_plugin)
    .use(_repo_links_plugin)
    # GitHub-style heading ids, so a README's own #section links work.
    .use(anchors_plugin, max_level=6)
)


def render_readme(markdown: str, home_github: str | None) -> str:
    """A plugin's README as HTML, without its first heading.

    The page already shows the plugin's name, which is what a README's
    first "# heading" usually says.
    """
    lines = markdown.split("\n")
    if lines and lines[0].startswith("#"):
        lines = lines[1:]
    html = md.render("\n".join(lines), {"repo_url": github_repo_url(home_github)})
    return sanitize_readme_html(html)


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


def sanitize_readme_html(html: str) -> str:
    """Keep a README's formatting and drop anything that could run code.

    A README is whatever a plugin's author uploaded to PyPI, and markdown-it
    passes its raw HTML through. Without this, a <script> tag or an onerror=
    attribute in a README would run on its hub page. nh3 (the Rust ammonia
    sanitizer, which PyPI's readme_renderer also uses) keeps an allow-list of
    tags and attributes, removes scripts, event handlers, styles and iframes,
    and refuses javascript: URLs. Links get rel="noopener noreferrer".
    """
    return nh3.clean(
        html,
        tags=_README_TAGS,
        attributes=_README_ATTRIBUTES,
        filter_style_properties=_README_STYLES,
    )
