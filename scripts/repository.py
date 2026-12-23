"""Which GitHub or GitLab repository a plugin comes from.

Many plugins don't declare a clean "Source" URL, so every URL in the package
metadata is tried. The one answer gives the record's repository link and the
place its README's relative links point (readme.py).
"""

from __future__ import annotations

import re
import string
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from models import Link

# Project URL labels (normalized) that name the source, most telling first.
SOURCE_LABELS = ("source", "sourcecode", "repository", "code", "github", "homepage")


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
        # "./" first, or "/javascript:alert(1)" would be read as an address
        if path.startswith("/"):
            return urljoin(base, "./" + path.lstrip("/"))
        return urljoin(base + self.folder, "./" + path)


# github.com/<owner>/<repo>, then nothing, a page of the repository
# (issues, ...), or a file or folder (/tree/<ref>/<path>, /blob/<ref>/<path>).
_GITHUB = re.compile(
    r"(?i:https?://(?:www\.)?github\.com)/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?"
    r"(?:/(?P<kind>tree|blob)/(?P<ref>[^/?#]+)(?P<path>/[^?#]*)?"
    r"|/(?:issues|pulls|wiki|discussions|releases)\b[^?#]*)?/?(?:[?#].*)?$"
)
# Any GitLab (gitlab.com or an institute's own): <host>/<group>/.../<project>,
# but not a website it hosts (*.gitlab.io) or a group's page (/groups/...).
_GITLAB = re.compile(
    r"https?://(?![^/]*\.gitlab\.io/)(?P<host>[^/]*gitlab[^/]*)/(?!groups/)(?P<project>(?:[\w.-]+/)+?[\w.-]+?)(?:\.git)?"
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


def _normalize_label(label: str) -> str:
    # https://packaging.python.org/en/latest/specifications/well-known-project-urls/
    return label.translate(
        str.maketrans("", "", string.punctuation + string.whitespace)
    ).lower()


def plugin_repository(info: dict, meta: dict) -> Repository | None:
    """The plugin's repository, from any of its project URLs.

    Many plugins don't declare a clean "Source" URL: some name their
    repository only in a bug tracker's /issues URL, some are a folder of a
    monorepo (github.com/<owner>/<repo>/tree/main/<package>), some live on
    GitLab. So every project URL is tried (PyPI's dict and npe2's
    "Label, url" list): source-like labels first (SOURCE_LABELS), then the
    other labels, then home_page. find_repository says which URLs name one.
    """
    urls = dict(info.get("project_urls") or {})
    for entry in meta.get("project_url") or []:  # "Label, https://..."
        label, _, url = entry.partition(",")
        urls.setdefault(label.strip(), url.strip())

    def rank(label: str) -> int:
        normalized = _normalize_label(label)
        if normalized in SOURCE_LABELS:
            return SOURCE_LABELS.index(normalized)
        return len(SOURCE_LABELS)

    ordered = [urls[label] for label in sorted(urls, key=rank)]
    return find_repository([*ordered, info.get("home_page"), meta.get("home_page")])


def _plain(url: str) -> str:
    """An address for comparing: GitHub ignores case, and "#readme" is the page."""
    return url.partition("#")[0].rstrip("/").removesuffix(".git").lower()


def links(name: str, info: dict, repository: Repository | None) -> list[Link]:
    """PyPI, the repository on GitHub or GitLab, and the homepage."""
    found = [Link(label="PyPI", url=f"https://pypi.org/project/{name}/", kind="pypi")]
    same: set[str] = set()
    if repository:
        # The label is the repository's path: owner/repo, group/.../project.
        label = urlsplit(repository.root).path.strip("/")
        kind = "gitlab" if repository.gitlab else "github"
        found.append(Link(label=label, url=repository.page, kind=kind))
        same = {_plain(repository.page), _plain(repository.root)}
    urls = dict(info.get("project_urls") or {})
    if not urls and info.get("home_page"):
        urls = {"homepage": info["home_page"]}
    website = next(
        (u for label, u in urls.items() if _normalize_label(label) == "homepage"),
        None,
    )
    # Not when it is the repository (a monorepo package links to its folder,
    # and its homepage is often the repository's root).
    if website and _plain(website) not in same:
        found.append(Link(label="Website", url=website, kind="website"))
    return found
