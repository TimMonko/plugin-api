# Contributing to plugin-api

Thank you for helping! [docs/index.md](docs/index.md) explains what this
repository does; this page is about working on it.

## Set up

You need Python 3.13 and git.

```bash
git clone https://github.com/YOUR_USERNAME/plugin-api.git
cd plugin-api
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt ruff
```

Then get the data. Most tests don't need it, but building the API does:

```bash
git clone --depth 1 https://github.com/napari/plugin-api-data public
```

## Build the API

```bash
python scripts/build_site.py     # writes site/
```

Every address is a file in `site/`: `/api/plugins` is `site/api/plugins`.

To serve it as Cloudflare would, you also need Node.js 22 or newer:

```bash
cd worker
npm ci
npx wrangler dev                 # http://localhost:8787
```

## Check your change

```bash
ruff check .
ruff format .
pytest
```

and, if you changed the Worker, `npm test` in `worker/`.

## Getting data yourself

You rarely need to: the data repository has it. To try a change to a script that
gets data, run them in this order:

```bash
python scripts/bigquery.py           # needs Google Cloud credentials
python scripts/fetch_manifests.py
python scripts/reindex.py
```

## Pull requests

- Keep a pull request to one question a reviewer can answer.
- If you change what the API says or how it's made, change the page in `docs/`
  that describes it in the same pull request.

## Questions

Open an issue, or ask on [napari's Zulip](https://napari.zulipchat.com).
