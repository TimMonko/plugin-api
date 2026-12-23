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
