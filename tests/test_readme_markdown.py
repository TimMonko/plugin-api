"""README rendering on plugin pages."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from readme import md, render_readme

CODE = 'print("hi") & <b>'


@pytest.mark.parametrize(
    "markdown",
    [
        f"Text\n\n    {CODE}\n",  # indented code block (hub-lite#107)
        f"```python\n{CODE}\n```\n",  # fenced code block
    ],
)
def test_code_is_escaped_once(markdown):
    html = md.render(markdown)
    assert "&amp;quot;" not in html
    assert "&amp;lt;" not in html
    assert "&amp;amp;" not in html
    # The text still reads the same once the browser unescapes it.
    assert '"hi"' in html or "&quot;hi&quot;" in html


@pytest.mark.parametrize(
    "markdown",
    [
        f"Text\n\n    {CODE}\n",
        f"```python\n{CODE}\n```\n",
        f"```not-a-language\n{CODE}\n```\n",
        f"```\n{CODE}\n```\n",
    ],
)
def test_code_block_is_one_pre(markdown):
    html = md.render(markdown)
    assert html.count("<pre") == 1
    assert "<div" not in html
    assert '<pre class="highlight">' in html


def test_code_block_keeps_its_language():
    html = md.render("```python\nx = 1\n```\n")
    assert '<code class="language-python">' in html
    assert '<span class="n">x</span>' in html


@pytest.mark.parametrize(
    ("markdown", "title_goes"),
    [
        ("# napari-foo\n\ntext\n", True),
        ("[![badge](https://b.org/b.svg)](https://b.org)\n\n# Foo\n\n# Use\n", True),
        ("napari foo\n==========\n\n# Use\n", True),
        ("# A great plugin\n\n## Use\n", True),  # the only one: a title
        ("# Description\n\ntext\n\n# Use\n", False),  # sections
        ("# Installation\n\ntext\n", False),
        ("## Description\n\ntext\n", False),
    ],
)
def test_only_the_title_is_dropped(markdown, title_goes):
    html = render_readme(markdown, None, names=("napari-foo", "Foo"))
    before = md.render(markdown)
    assert html.count("<h") == before.count("<h") - title_goes


def test_file_names_are_not_links():
    assert "<a" not in render_readme("See README.md and widget.py\n", None)
    assert "<a" in render_readme("See https://example.org\n", None)


def test_an_image_linked_by_its_github_page_is_the_file():
    html = render_readme("![a](https://github.com/o/r/blob/main/a.png)\n", None)
    assert 'src="https://github.com/o/r/raw/main/a.png"' in html
