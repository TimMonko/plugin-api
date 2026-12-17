"""Relative links and images in a README point at the plugin's repository,
or are dropped when no repository is known."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from readme import Repository, find_repository, render_readme, resolve_readme_url

REPO = "https://github.com/ndev-kit/ndevio"
NDEVIO = Repository(REPO)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/ndev-kit/ndevio", NDEVIO),
        ("https://github.com/ndev-kit/ndevio/", NDEVIO),
        ("https://github.com/ndev-kit/ndevio.git", NDEVIO),
        ("https://github.com/ndev-kit/ndevio#readme", NDEVIO),
        ("https://github.com/ndev-kit/ndevio/issues", NDEVIO),
        # A monorepo package: its README is in the folder.
        (
            "https://github.com/biopb/biopb/tree/main/biopb-mcp",
            Repository("https://github.com/biopb/biopb", "main", "biopb-mcp/"),
        ),
        (
            "https://github.com/o/r/blob/main/pkg/README.md",
            Repository("https://github.com/o/r", "main", "pkg/"),
        ),
        ("https://github.com/sponsors/someone", None),
        (
            "https://gitlab.com/someone/plugin",
            Repository("https://gitlab.com/someone/plugin", gitlab=True),
        ),
        (
            "https://gitlab.pasteur.fr/gletort/napari-3dtimereg/issues",
            Repository(
                "https://gitlab.pasteur.fr/gletort/napari-3dtimereg", gitlab=True
            ),
        ),
        (
            "https://gitlab.cs.fau.de/xo04syge/mclabel/-/blob/main/README.md",
            Repository(
                "https://gitlab.cs.fau.de/xo04syge/mclabel", "main", gitlab=True
            ),
        ),
        ("https://plugin.example.org/docs", None),
        (None, None),
    ],
)
def test_find_repository(url, expected):
    assert find_repository([url]) == expected


def test_find_repository_takes_the_first_that_names_one():
    urls = ["https://docs.example.org", None, "https://github.com/o/r/issues"]
    assert find_repository(urls) == Repository("https://github.com/o/r")


@pytest.mark.parametrize(
    ("url", "kind", "expected"),
    [
        ("CONTRIBUTING.md", "blob", f"{REPO}/blob/HEAD/CONTRIBUTING.md"),
        ("./docs/usage.md", "blob", f"{REPO}/blob/HEAD/docs/usage.md"),
        ("/docs/usage.md", "blob", f"{REPO}/blob/HEAD/docs/usage.md"),
        ("resources/shot.png", "raw", f"{REPO}/raw/HEAD/resources/shot.png"),
        ("https://example.org/x.png", "raw", "https://example.org/x.png"),
        ("//example.org/x.png", "raw", "//example.org/x.png"),
        ("#usage", "blob", "#usage"),
        ("mailto:someone@example.org", "blob", "mailto:someone@example.org"),
        ("data:image/png;base64,AAAA", "raw", "data:image/png;base64,AAAA"),
        ("", "blob", None),
    ],
)
def test_resolve_readme_url(url, kind, expected):
    assert resolve_readme_url(url, NDEVIO, kind) == expected


def test_a_folder_resolves_next_to_the_readme():
    package = Repository("https://github.com/o/r", "main", "pkg/")
    assert (
        package.url("docs/a.md", "blob")
        == "https://github.com/o/r/blob/main/pkg/docs/a.md"
    )
    assert (
        package.url("../LICENSE", "blob") == "https://github.com/o/r/blob/main/LICENSE"
    )
    # From the repository's root, as GitHub resolves it.
    assert (
        package.url("/demo/x.ipynb", "blob")
        == "https://github.com/o/r/blob/main/demo/x.ipynb"
    )


def test_gitlab_urls():
    gitlab = Repository("https://gitlab.com/g/p", gitlab=True)
    assert (
        gitlab.url("img/a.png", "raw") == "https://gitlab.com/g/p/-/raw/HEAD/img/a.png"
    )
    assert gitlab.url("LICENSE", "blob") == "https://gitlab.com/g/p/-/blob/HEAD/LICENSE"


def test_markdown_links_and_images_point_at_the_repo():
    html = render_readme(
        "See [Contributing](CONTRIBUTING.md).\n\n![A screenshot](docs/shot.png)\n",
        NDEVIO,
    )
    assert f'href="{REPO}/blob/HEAD/CONTRIBUTING.md"' in html
    assert f'src="{REPO}/raw/HEAD/docs/shot.png"' in html


def test_html_in_a_readme_points_at_the_repo():
    html = render_readme(
        '<p align="center"><img src="docs/logo.png" width="200"></p>\n\n'
        'Text with <a href="LICENSE">a license</a> inline.\n\n'
        '<picture><source media="(prefers-color-scheme: dark)" '
        'srcset="logo-dark.svg 1x, logo-dark@2x.svg 2x">'
        '<img src="logo.svg" alt="logo"></picture>\n\n'
        '<video src="demo.mp4" poster="demo.png" controls></video>\n',
        NDEVIO,
    )
    raw = f"{REPO}/raw/HEAD"
    assert f'src="{raw}/docs/logo.png"' in html
    assert f'href="{REPO}/blob/HEAD/LICENSE"' in html
    assert f'srcset="{raw}/logo-dark.svg 1x, {raw}/logo-dark@2x.svg 2x"' in html
    assert f'src="{raw}/demo.mp4"' in html
    assert f'poster="{raw}/demo.png"' in html


def test_without_a_repo_relative_links_become_text_and_images_go():
    html = render_readme(
        "[Contributing](CONTRIBUTING.md) and [the docs](https://example.org).\n\n"
        "![A screenshot](docs/shot.png)\n\n"
        '<p><img src="logo.png" alt="logo"> <a href="/demo/x.ipynb">demo</a></p>\n',
        None,
    )
    assert "CONTRIBUTING.md" not in html
    assert ">Contributing</a>" in html  # the text stays, with no href
    assert 'href="https://example.org"' in html
    assert "<img" not in html
    assert "x.ipynb" not in html
    assert ">demo</a>" in html


def test_empty_addresses_are_dropped():
    html = render_readme('<img src="" alt="nothing"> <a href="">here</a>\n', NDEVIO)
    assert "<img" not in html
    assert 'href=""' not in html


def test_headings_have_ids_for_in_page_links():
    html = render_readme(
        "# ndevio\n\n## How ndevio handles images\n\n[jump](#how-ndevio-handles-images)\n",  # noqa: E501
        NDEVIO,
    )
    assert '<h2 id="how-ndevio-handles-images">' in html
    assert 'href="#how-ndevio-handles-images"' in html
    # The first heading is dropped: the page already shows the name.
    assert "<h1" not in html
