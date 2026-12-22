# plugin-api

The REST API used by napari, the napari plugin manager and
[napari-hub.org](https://napari-hub.org) to query plugins.

The endpoint for the API is: <https://api.napari.org>

It is a static site served from Cloudflare. Every two hours a GitHub Action
fetches plugin data, commits it to
[napari/plugin-api-data](https://github.com/napari/plugin-api-data), and deploys it; see
[CONTRIBUTING.md](./CONTRIBUTING.md#how-this-repo-works).

## Endpoints

| Type             | Endpoint                                                             | Note                                             |
|------------------|----------------------------------------------------------------------|--------------------------------------------------|
| Plugin index     | [/api/plugins](https://api.napari.org/api/plugins)                   |                                                  |
| Summary info     | [/api/extended_summary](https://api.napari.org/api/extended_summary) |                                                  |
| PyPI information |                                                                      | For an individual plugin: /api/pypi/{pypi_name}  |
| Conda index      | [/api/conda-map](https://api.napari.org/api/conda-map)               | For an individual plugin: /api/conda/{pypi_name}. `/api/conda` is the deprecated name. |
| Readers          | [/api/readers](https://api.napari.org/api/readers)                   | Filename pattern to reader                       |
| Fetch errors     | [/errors.json](https://api.napari.org/errors.json)                   |                                                  |
| Manifests        | For an individual manifest: /api/manifest/{plugin_name}              |                                                  |
| Badge            | For a shields.io badge: /api/shields/{plugin_name}                   | `https://img.shields.io/endpoint?url=https://api.napari-hub.org/shields/{plugin_name}` |

Plugin names may be given in any spelling (`Napari_Foo` finds `napari-foo`).
An unknown plugin is a 404 with a JSON `error`.

## Versions

The routes above have no version in their path; they are v0, kept as they
are for the clients that use them: their data stays current, their shape is
frozen ([tests/test_v0.py](tests/test_v0.py) checks it before every publish).
New facts go to `/api/v1/`, which serves one record per plugin with its
facts worked out, for napari-hub, the plugin manager and scripts alike:

| Endpoint | What |
|---|---|
| /api/v1/plugins.json | A card for every plugin: names, versions, PyPI and conda-forge facts, extras |
| /api/v1/plugins/{name}.json | The full record of one plugin: also its manifest, README, and every PyPI and conda-forge release with its upload time |
| /api/v1/schema.json | JSON Schema of the record |

**A plugin's repository.** Many plugins don't declare a clean "Source"
URL, so the record looks at every project URL in the package metadata:
source-like labels first ("Source", "Repository", "Code", "Homepage"...),
then the others (a bug tracker's `github.com/<owner>/<repo>/issues` counts),
then the `home_page` field. The first URL that names a GitHub or GitLab
repository wins (`find_repository` in `scripts/readme.py`, `_repository` in
`scripts/records.py`). A monorepo folder (`.../tree/main/<package>`) keeps
its folder. That one answer gives:

- the record's repository link (`links`, kind `github` or `gitlab`,
  labelled with the repository's path), to the folder for a monorepo
  package; the homepage is listed as a separate `website` link only when it
  isn't that repository;
- where the README's relative links and images point (`readme_html`). When
  no repository is known, relative links become plain text and relative
  images are left out, since they would otherwise point into the site
  showing the README.

v1 may still change shape until a released client depends on it. After
that, a change that breaks clients gets a new version (`/api/v2/`) beside
it; versions are never redirected to each other.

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

## Contributing

If you are interested in contributing to this repo, see the [CONTRIBUTING.md](./CONTRIBUTING.md) page.

## Code of conduct

`plugin-api` is maintained by the [napari](https://napari.org/) community. The `napari` community has a [Code of Conduct](https://napari.org/dev/community/code_of_conduct.html) that should be honored by everyone who participates in the `napari` community.
