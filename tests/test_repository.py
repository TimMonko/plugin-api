"""Which repository a plugin's URLs name, and the links a record gets from it."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
from repository import (  # noqa: E402
    Repository,
    find_repository,
    links,
    plugin_repository,
)

NDEVIO = Repository("https://github.com/ndev-kit/ndevio")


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
            Repository("https://gitlab.com/someone/plugin", host="gitlab"),
        ),
        (
            "https://gitlab.pasteur.fr/gletort/napari-3dtimereg/issues",
            Repository(
                "https://gitlab.pasteur.fr/gletort/napari-3dtimereg", host="gitlab"
            ),
        ),
        (
            "https://gitlab.cs.fau.de/xo04syge/mclabel/-/blob/main/README.md",
            Repository(
                "https://gitlab.cs.fau.de/xo04syge/mclabel", "main", host="gitlab"
            ),
        ),
        # Codeberg says whether a ref is a branch; Bitbucket doesn't.
        (
            "https://codeberg.org/dhaase-de/napari-npifile/src/branch/main/README.md",
            Repository(
                "https://codeberg.org/dhaase-de/napari-npifile",
                "branch/main",
                host="codeberg",
            ),
        ),
        (
            "https://codeberg.org/FaureEmmanuel/MorphoDeep/issues",
            Repository(
                "https://codeberg.org/FaureEmmanuel/MorphoDeep", host="codeberg"
            ),
        ),
        (
            "https://bitbucket.org/koopa31/napari_svetlana/src/main/",
            Repository(
                "https://bitbucket.org/koopa31/napari_svetlana",
                "main",
                host="bitbucket",
            ),
        ),
        (
            "https://bitbucket.org/koopa31/napari-sketchpose/issues?status=new",
            Repository(
                "https://bitbucket.org/koopa31/napari-sketchpose", host="bitbucket"
            ),
        ),
        ("https://faureemmanuel.codeberg.page/MorphoDeep/", None),
        ("https://plugin.example.org/docs", None),
        (None, None),
    ],
)
def test_find_repository(url, expected):
    assert find_repository([url]) == expected


def test_find_repository_takes_the_first_that_names_one():
    urls = ["https://docs.example.org", None, "https://github.com/o/r/issues"]
    assert find_repository(urls) == Repository("https://github.com/o/r")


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
    gitlab = Repository("https://gitlab.com/g/p", host="gitlab")
    assert (
        gitlab.url("img/a.png", "raw") == "https://gitlab.com/g/p/-/raw/HEAD/img/a.png"
    )
    assert gitlab.url("LICENSE", "blob") == "https://gitlab.com/g/p/-/blob/HEAD/LICENSE"


@pytest.mark.parametrize(
    ("url", "file", "image"),
    [
        # Both take HEAD for the default branch, as GitHub does.
        ("https://codeberg.org/o/r", "src/HEAD/a.md", "raw/HEAD/a.png"),
        (
            "https://codeberg.org/o/r/src/branch/main/pkg",
            "src/branch/main/pkg/a.md",
            "raw/branch/main/pkg/a.png",
        ),
        ("https://bitbucket.org/o/r", "src/HEAD/a.md", "raw/HEAD/a.png"),
        (
            "https://bitbucket.org/o/r/src/main/pkg/",
            "src/main/pkg/a.md",
            "raw/main/pkg/a.png",
        ),
    ],
)
def test_codeberg_and_bitbucket_urls(url, file, image):
    repository = find_repository([url])
    assert repository.url("a.md", "blob") == f"{repository.root}/{file}"
    assert repository.url("a.png", "raw") == f"{repository.root}/{image}"


@pytest.mark.parametrize(
    ("project_urls", "home_page", "expected"),
    [
        # Source first, though the bug tracker names a repository too.
        (
            {
                "Bug Tracker": "https://github.com/x/old/issues",
                "Source": "https://github.com/x/new",
            },
            None,
            ("https://github.com/x/new", ""),
        ),
        # Only a bug tracker names it.
        (
            {"Bug Tracker": "https://github.com/x/y/issues"},
            None,
            ("https://github.com/x/y", ""),
        ),
        # A monorepo package.
        (
            {"Source Code": "https://github.com/x/mono/tree/main/pkg"},
            None,
            ("https://github.com/x/mono", "pkg/"),
        ),
        (None, "https://gitlab.com/x/y", ("https://gitlab.com/x/y", "")),
        (None, None, None),
    ],
)
def test_repository_from_any_project_url(project_urls, home_page, expected):
    info = {"project_urls": project_urls, "home_page": home_page}
    repository = plugin_repository(info, {})
    found = repository and (repository.root, repository.folder)
    assert found == expected


def test_repository_from_npe2s_project_url_list():
    meta = {"project_url": ["Bug Tracker, https://github.com/x/y/issues"]}
    assert plugin_repository({}, meta).root == "https://github.com/x/y"


@pytest.mark.parametrize(
    ("project_urls", "expected"),
    [
        # Named only by the bug tracker.
        (
            {"Bug Tracker": "https://github.com/x/y/issues"},
            ("x/y", "https://github.com/x/y"),
        ),
        # A monorepo package links to its folder.
        (
            {"Source Code": "https://github.com/x/mono/tree/main/pkg"},
            ("x/mono", "https://github.com/x/mono/tree/main/pkg/"),
        ),
        # Its homepage is the repository: no separate Website link.
        (
            {
                "Homepage": "https://github.com/x/mono",
                "Source Code": "https://github.com/x/mono/tree/main/pkg",
            },
            ("x/mono", "https://github.com/x/mono/tree/main/pkg/"),
        ),
        # GitLab: a gitlab link, not a github one.
        ({"Source Code": "https://gitlab.com/x/y"}, None),
    ],
)
def test_github_link_from_any_project_url(project_urls, expected):
    info = {"project_urls": project_urls}
    found = links("napari-foo", info, plugin_repository(info, {}))
    github = [(link.label, link.url) for link in found if link.kind == "github"]
    assert github == ([expected] if expected else [])
    assert not any(
        link.url.startswith("https://github.com/x/")
        for link in found
        if link.kind == "website"
    )


@pytest.mark.parametrize(
    "project_urls",
    [
        {"Homepage": "https://gitlab.pasteur.fr/group/sub/plugin"},
        {
            "Homepage": "https://gitlab.pasteur.fr/group/sub/plugin",
            "Source Code": "https://gitlab.pasteur.fr/group/sub/plugin",
            "Bug Tracker": "https://gitlab.pasteur.fr/group/sub/plugin/issues",
        },
    ],
)
def test_a_gitlab_repository_is_a_gitlab_link(project_urls):
    info = {"project_urls": project_urls}
    found = links("napari-foo", info, plugin_repository(info, {}))
    # The homepage is the repository: no separate Website link.
    assert [(link.kind, link.label, link.url) for link in found[1:]] == [
        ("gitlab", "group/sub/plugin", "https://gitlab.pasteur.fr/group/sub/plugin")
    ]


def test_links_prefer_the_source_and_keep_a_separate_website():
    info = {
        "project_urls": {
            "Bug Tracker": "https://github.com/ada/napari-foo/issues",
            "Documentation": "https://github.com/ada/napari-foo#README.md",
            "Source Code": "https://github.com/ada/napari-foo.git",
            "Homepage": "https://foo.example.org",
        }
    }
    found = links("napari-foo", info, plugin_repository(info, {}))
    assert [(link.kind, link.label, link.url) for link in found] == [
        ("pypi", "PyPI", "https://pypi.org/project/napari-foo/"),
        ("github", "ada/napari-foo", "https://github.com/ada/napari-foo"),
        ("website", "Website", "https://foo.example.org"),
    ]


def test_a_path_never_becomes_another_address():
    root = "https://github.com/o/r"
    for repository in (Repository(root), Repository(root, "main", "packages/foo/")):
        for path in (
            "/javascript:alert(1)",
            "/https://example.org",
            "/data:text/html,",
        ):
            assert repository.url(path, "blob").startswith(f"{root}/blob/")


@pytest.mark.parametrize(
    "homepage",
    [
        "https://github.com/Ada/Foo",
        "https://GitHub.com/ada/foo/",
        "https://github.com/ada/foo#readme",
    ],
)
def test_the_repository_is_not_listed_again_as_the_website(homepage):
    info = {
        "project_urls": {"Source": "https://github.com/ada/foo", "Homepage": homepage}
    }
    found = links("foo", info, plugin_repository(info, {}))
    assert [link.kind for link in found] == ["pypi", "github"]


@pytest.mark.parametrize(
    "homepage",
    ["www.foo.org", "javascript:alert(1)", "https://", "https://[foo", "UNKNOWN"],
)
def test_a_homepage_that_is_no_web_address_is_left_out(homepage):
    info = {"project_urls": {"Homepage": homepage}}
    assert [link.kind for link in links("foo", info, None)] == ["pypi"]


def test_websites_and_groups_on_gitlab_are_not_repositories():
    assert find_repository(["https://ada.gitlab.io/plugin/docs"]) is None
    assert find_repository(["https://gitlab.com/groups/foo/bar"]) is None
