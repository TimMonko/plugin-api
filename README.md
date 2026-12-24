# plugin-api

The API that tells napari which plugins exist. napari's plugin manager and
[napari-hub.org](https://napari-hub.org) read it, and so can you: it's plain
JSON over HTTPS, with no key.

It collects what PyPI, conda-forge, GitHub and each plugin's own manifest say,
and publishes it as files. There's no database and no server to look after.

> **Not live yet.** <https://api.napari.org> is still served by
> [napari/npe2api](https://github.com/napari/npe2api). This repository will
> replace it, with the same addresses and the same answers.

- **How it works, and where to look next:** [docs/index.md](docs/index.md)
- **Working on it:** [CONTRIBUTING.md](CONTRIBUTING.md)

## History

This repository continues [napari/npe2api](https://github.com/napari/npe2api),
which kept its code and its generated API data in one history. That history
was split in two with [git-filter-repo](https://github.com/newren/git-filter-repo)
by [tools/rewrite-history.sh](tools/rewrite-history.sh), from npe2api `main`
at `883af17feb` (2026-11-19):

- this repository: every commit without the generated data (`public/`).
  Commits that only updated data were dropped (62,585 → 80 commits);
- [napari/plugin-api-data](https://github.com/napari/plugin-api-data): the
  data alone, with all 62,515 snapshots since 2022.

In both, `#N` in commit messages was rewritten to `napari/npe2api#N`. Authors,
dates and messages are otherwise unchanged. Running the script on the same
npe2api commit gives the same commit IDs. npe2api stays available, archived.

## Code of conduct

plugin-api is maintained by the [napari](https://napari.org/) community. The napari community has a [Code of Conduct](https://napari.org/dev/community/code_of_conduct.html) that should be honored by everyone who participates in the `napari` community.

A line to test the pull request previews.
