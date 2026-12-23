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
