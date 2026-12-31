"""A README can't run code on its hub page, and keeps its formatting."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from readme import render_readme
from repository import Repository

REPO = Repository("https://github.com/someone/plugin")


@pytest.mark.parametrize(
    ("markdown", "forbidden"),
    [
        ("<script>alert(1)</script>\n", "<script"),
        ('<img src="x.png" onerror="alert(1)">\n', "onerror"),
        ('<a href="https://example.org" onclick="alert(1)">x</a>\n', "onclick"),
        ('<iframe src="https://example.org"></iframe>\n', "<iframe"),
        ('<a href="javascript:alert(1)">x</a>\n', "javascript:"),
        ("[x](javascript:alert(1))\n", 'href="javascript:'),
        ("<svg><script>alert(1)</script></svg>\n", "<script"),
        ('<p style="position:fixed;inset:0">cover the page</p>\n', "style="),
        (
            '<form action="https://example.org"><input name="password"></form>\n',
            "<form",
        ),
        ('<object data="x.swf"></object>\n', "<object"),
        ('<meta http-equiv="refresh" content="0;url=https://example.org">\n', "<meta"),
    ],
)
def test_code_and_tricks_are_removed(markdown, forbidden):
    assert forbidden not in render_readme(markdown, REPO)


@pytest.mark.parametrize("kind", ["NOTE", "TIP", "IMPORTANT", "WARNING", "CAUTION"])
def test_github_alerts_render_as_github_does(kind):
    html = render_readme(f"> [!{kind}]\n> Read **this**.\n", REPO)
    assert html == (
        f'<div class="markdown-alert markdown-alert-{kind.lower()}">\n'
        f'<p class="markdown-alert-title">{kind.title()}</p>\n'
        "<p>Read <strong>this</strong>.</p>\n"
        "</div>\n"
    )


def test_a_plain_quote_stays_a_quote():
    assert render_readme("> [!SOMETHING]\n> text\n", REPO).startswith("<blockquote>")


def test_raw_html_keeps_only_the_alert_classes():
    html = render_readme(
        '<div class="markdown-alert site-header" align="center">'
        '<p class="markdown-alert-title hidden">x</p><p class="big">y</p></div>\n',
        REPO,
    )
    assert 'class="markdown-alert"' in html
    assert 'class="markdown-alert-title"' in html
    assert "site-header" not in html
    assert "hidden" not in html
    assert 'class=""' not in html


def test_an_empty_class_in_code_is_kept():
    assert 'class=""' in render_readme('`<div class="">`\n', REPO)


def test_raw_html_code_cannot_borrow_the_pages_classes():
    html = render_readme(
        '<pre class="highlight card"><code class="button">'
        '<span class="k site-header">def</span> <span class="hidden">x</span>'
        "</code></pre>\n",
        REPO,
    )
    assert '<pre class="highlight"><code><span class="k">def</span> <span>x' in html


def test_highlighted_code_keeps_its_classes():
    html = render_readme("```python\nimport napari\n```\n", REPO)
    assert '<pre class="highlight"><code class="language-python">' in html
    assert '<span class="kn">import</span>' in html


def test_heading_anchors_survive():
    html = render_readme("# name\n\n## Usage\n\n[go](#usage)\n", REPO)
    assert '<h2 id="user-content-usage">' in html
    assert 'href="#user-content-usage"' in html


@pytest.mark.parametrize(
    ("markdown", "kept"),
    [
        (
            '<p align="center"><img src="https://x.org/logo.png" width="200" alt="logo"></p>\n',  # noqa: E501
            ['<p align="center">', 'width="200"', 'alt="logo"'],
        ),
        (
            '<picture><source media="(prefers-color-scheme: dark)" srcset="https://x.org/d.png">'
            '<img src="https://x.org/l.png" alt="logo"></picture>\n',
            [
                "<picture>",
                'media="(prefers-color-scheme: dark)"',
                'srcset="https://x.org/d.png"',
            ],
        ),
        (
            "<details><summary>More</summary>\n\nHidden text\n\n</details>\n",
            ["<details>", "<summary>More</summary>"],
        ),
        ("| a | b |\n|---|---|\n| 1 | 2 |\n", ["<table>", "<td>1</td>"]),
        ("[docs](https://example.org)\n", ['href="https://example.org"']),
    ],
)
def test_readme_formatting_is_kept(markdown, kept):
    html = render_readme(markdown, REPO)
    for fragment in kept:
        assert fragment in html


def test_table_alignment_is_kept():
    html = render_readme("| a |\n|--:|\n| 1 |\n", REPO)
    assert '<td style="text-align:right">1</td>' in html


def test_only_harmless_style_properties_survive():
    html = render_readme(
        '<img src="https://x.org/a.png" style="max-width:100%;position:fixed;'
        'background:url(https://example.org/track)">\n',
        REPO,
    )
    assert 'style="max-width:100%"' in html
    assert "position" not in html
    assert "url(" not in html


def test_videos_play_but_cannot_run_code():
    html = render_readme(
        '<video src="https://github.com/user-attachments/assets/x.mp4" controls '
        'onplay="alert(1)"></video>\n',
        REPO,
    )
    assert '<video src="https://github.com/user-attachments/assets/x.mp4"' in html
    assert "onplay" not in html


def test_links_open_without_giving_the_page_away():
    html = render_readme("[docs](https://example.org)\n", REPO)
    assert 'rel="noopener noreferrer nofollow"' in html


def test_a_readme_cannot_set_its_own_rel():
    html = render_readme('<a href="https://example.org" rel="follow">x</a>\n', REPO)
    assert html.count("rel=") == 1
    assert 'rel="noopener noreferrer nofollow"' in html


def test_heading_ids_cannot_clash_with_the_pages_own():
    html = render_readme("## About\n\n## About\n\n[a](#about) [b](#about-1)\n", REPO)
    assert '<h2 id="user-content-about">' in html
    assert '<h2 id="user-content-about-1">' in html
    assert 'href="#user-content-about-1"' in html


def test_a_readme_that_cannot_be_rendered_is_plain_text(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("no")

    monkeypatch.setattr("readme.md.parse", fail)
    html = render_readme("# Foo\n<script>alert(1)</script>\n", REPO)
    assert html == "<pre># Foo\n&lt;script&gt;alert(1)&lt;/script&gt;\n</pre>\n"


@pytest.mark.parametrize(
    "markdown",
    [
        "[x](/javascript:alert(1))\n",
        "[x](/data:text/html,hello)\n",
        '<a href="/ javascript:alert(1)">x</a>\n',
        '<a href="/&#10;java&#10;script:alert(1)">x</a>\n',
        '<a href="&nbsp;javascript:alert(1)">x</a>\n',
        '<a href="&#8195;javascript:alert(1)">x</a>\n',
        '<video poster="/javascript:alert(1)"></video>\n',
    ],
)
@pytest.mark.parametrize("repository", [REPO, None])
def test_a_rewritten_link_is_still_safe(markdown, repository):
    html = render_readme(markdown, repository)
    for address in re.findall(r'(?:href|poster)="([^"]*)"', html):
        assert address.startswith("https://github.com/someone/plugin/")


def test_an_address_that_cannot_be_read_is_dropped():
    assert "href" not in render_readme('<a href="http://[bad">x</a>\n', REPO)


def test_a_huge_code_block_is_not_highlighted():
    html = render_readme(f"```python\n{'x = 1  # <b>' * 3000}\n```\n", REPO)
    assert "<span" not in html
    assert "&lt;b&gt;" in html
