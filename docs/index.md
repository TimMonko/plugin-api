# How plugin-api works

A napari plugin is a Python package on PyPI with the classifier
`Framework :: napari`. Nobody registers a plugin with napari, so the list of
plugins has to be found, and kept up to date, by looking.

plugin-api does that in three steps:

```
 1. get the data            2. turn it into files         3. serve them
 ─────────────────          ─────────────────────         ───────────────
 BigQuery: which            v0: the routes napari         Cloudflare
   packages?                    already uses        ───►  api.napari.org
 PyPI: versions,      ───►  v1: one record per
   owners, README               plugin, facts
 the package: manifest          worked out
 conda-forge, GitHub
```

Everything is done ahead of time. When napari asks for the list of plugins, it
gets a file that was written earlier; no code runs. That makes the API fast,
nearly free, and hard to break: if a run fails, the last good files stay up.

## Words used here

- **Manifest**: what a plugin says about itself (its readers, widgets and so
  on), in the format defined by [npe2](https://github.com/napari/npe2).
- **v0**: the addresses without a version, such as `/api/extended_summary`.
  Released napari versions have them built in, so they can never change shape.
- **v1**: the addresses under `/api/v1/`, for everything new.
- **Record**: all of v1's facts about one plugin. A **card** is the short form,
  used in the list of every plugin.

## Where to read next

- [data.md](data.md): what data there is, where it comes from, and how fresh it is
- [v0.md](v0.md): the addresses napari uses today, and why they're frozen
- [deploying.md](deploying.md): the job that publishes, its keys, and what to
  do when it fails
- [v1.md](v1.md): using v1, how each fact is worked out, and how it may change
