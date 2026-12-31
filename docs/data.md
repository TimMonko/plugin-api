# The data

The data has its own repository,
[napari/plugin-api-data](https://github.com/napari/plugin-api-data): one commit
each time something changed, back to 2022. Keeping it apart means this
repository's history is only about code.

The scripts here expect it in a folder called `public/`:

```bash
git clone --depth 1 https://github.com/napari/plugin-api-data public
```

`public/` is ignored by git here, so data can't be committed to this repository
by accident.

## What's in it

| File | What it says | Written by |
|---|---|---|
| `classifiers.json` | Which packages are plugins, and which used to be | `scripts/bigquery.py` |
| `pypi/<name>.json` | PyPI's own data about a package, untouched | `scripts/bigquery.py` |
| `manifest/<name>.json` | The plugin's npe2 manifest | `scripts/fetch_manifests.py` |
| `errors.json` | Plugins whose manifest couldn't be read, and why | `scripts/fetch_manifests.py` |
| `index.json`, `extended_summary.json`, `readers.json` | Lists put together from the files above | `scripts/reindex.py` |
| `conda.json`, `conda/<name>.json` | The plugin's conda-forge package | `scripts/reindex.py` |
| `github/<name>.json` | Activity in the plugin's GitHub repository | `lib/pyapi/github.py` |

`<name>` is the plugin's normalized name: lower case, with `-` for `_` and `.`,
so `Napari_Foo` is `napari-foo`.

Files of plugins that have since been withdrawn stay, so a file existing doesn't
mean the plugin is still listed. `index.json` says what is.

## PyPI: what a package is

For every package that might be a plugin, `scripts/bigquery.py` reads
`https://pypi.org/pypi/<name>/json` and saves it. PyPI has the last word on
three things: whether the package still exists, which versions were yanked, and
whether its newest release still has the napari classifier. The answer sorts
packages in `classifiers.json` into `active`, `withdrawn`, `deleted` and
`denied`.

**Most packages haven't changed since the last run.** PyPI gives each answer a
tag (an ETag), kept in `etags.json`. We send it back, and PyPI answers "not
modified" instead of sending the same data again.

**One bad request doesn't stop the run.** A package that can't be reached after
a few tries keeps its copy from last time. If more than 5% can't be reached,
the run fails instead, because a stale list would look like a good one.

**Spam is kept out by hand.** [`denylist.toml`](../denylist.toml) names PyPI
users whose packages are never listed, each with a reason.

## BigQuery: which packages are plugins

PyPI can't be searched by classifier, but Google hosts a public copy of PyPI's
metadata in BigQuery, which can. `scripts/bigquery.py` asks it one question:
which packages, in which versions, have `Framework :: napari`? That's all it's
used for.

Google charges by how much of the table a question reads. Asking about every
release reads about 8 GB; asking only about files uploaded recently reads about
0.04 GB. So a run normally asks from two days before the last run, and adds the
answer to `bigquery.json`. Once a week it asks about everything, in case
something was missed. That comes to roughly 50 GB a month, and the first
1,000 GB are free.

The answer to that weekly question replaces the list. If more than 5% of the
packages are missing from it, the run fails and the old list stays, because
packages don't normally disappear from BigQuery. To accept the shorter list, run
it with `ALLOW_FEWER_PLUGINS=1`.

To ask about everything now, run it with `BIGQUERY_FULL=1`.

## conda-forge: can it be installed with conda?

`scripts/conda_forge.py` finds each plugin's conda-forge package. The two names
can differ, so it tries the PyPI name as spelled, then lower case with `-`, then
with `_`.

conda-forge publishes a small index that gives every package a fingerprint.
Reading it (about 3 MB) shows which packages changed since the last run, kept in
`conda-shards.json`, and only those are looked up on anaconda.org. All of them
are looked up once a week.

conda-forge sometimes marks a release as broken. Such a version is listed on
anaconda.org but can't be installed, so it's left out of `conda_versions`.

## GitHub: is it active?

`lib/pyapi/github.py` reads each plugin's repository: stars, forks, watchers,
open issues and pull requests, whether it's archived, its default branch and
last commit. Test coverage comes from Codecov, for the plugins that use it.

It's a side fetch: nothing else depends on it, and we don't know of anyone
reading it. It's here for anyone studying the plugin ecosystem.

Two things to know:

- Files exist only for plugins whose metadata names a GitHub repository.
- `open_runtime_vulnerability_alerts` is always 0, most likely because GitHub
  shows alerts only to a repository's own maintainers. Don't read it as "no
  known problems".

## How fresh is it?

The job is set to run every four hours. GitHub starts scheduled jobs when it has
room, so a run can be late, or be skipped.

| Data | Asked for |
|---|---|
| New releases, PyPI's data, manifests | every run |
| conda-forge packages that changed | every run |
| GitHub, for a new plugin | the run that finds it |
| GitHub, for every plugin | once a day |
| BigQuery and anaconda.org, everything | once a week |

A run that finds nothing new usually commits nothing.

## Feedstocks: who maintains the conda-forge package?

anaconda.org doesn't say who maintains a package. `scripts/feedstocks.py` reads
conda-forge's own data for that: which feedstock builds the package, and the
people and teams listed in its recipe. It's kept in `feedstocks.json`, refreshed
once a day, and used only by v1.

## Python: when did each version come out?

v1 uses this to work out which Pythons a plugin could have been tried with.
`scripts/python_releases.py` reads the dates from
[Python's own release calendar](https://peps.python.org/api/release-cycle.json) on
every run, so a new Python shows up by itself. They're kept in
`python-releases.json`; if the calendar can't be read, the last dates stay.
