# Deploying

## Comparing two deployments

Before anything replaces the live API, check that it gives the same answers:

```bash
python scripts/check_parity.py --candidate http://localhost:8787
```

It asks both for the same addresses, compares the answers, and lists what
differs. If the only plugins that differ have another version on the other side,
it says "newer": one of the two just has newer data. An unknown plugin giving a 404
instead of a 500 is "expected". Anything else is a failure to look at, with the
plugins and what differs about them. One is known: `conda_versions` leaves out
releases conda-forge has marked as broken (`domb-napari`).

## The job

[`update.yml`](../.github/workflows/update.yml) does everything:

1. check out the data repository into `public/`;
2. get new data (see [data.md](data.md));
3. check it with `tests/test_output.py` and `tests/test_v0.py`;
4. commit it to the data repository, if anything changed;
5. build the site and deploy it to Cloudflare.

If a step fails, the ones after it don't run, so bad data is never published
and the last good files stay up.

You can also start it by hand from the repository's Actions page. Tick "full" to
ask BigQuery about every release.

On a pull request it doesn't commit or deploy. It uploads a preview to
Cloudflare instead, if the pull request comes from this repository. Pull
requests from forks, and Dependabot's, get no keys, so for them the job stops at
Google's sign-in.

Merging a pull request doesn't deploy it: the next run does, or one you start by
hand.

## The keys

The job needs four secrets, set under Settings → Secrets and variables → Actions:

| Secret | What it allows | Where it comes from |
|---|---|---|
| `DATA_DEPLOY_KEY` | Writing to the data repository, and nothing else | An SSH key pair: the public half is a deploy key on plugin-api-data |
| `GOOGLE_CREDENTIALS` | Asking BigQuery | A service account in napari's Google project |
| `CLOUDFLARE_API_TOKEN` | Deploying | napari's Cloudflare account, from the "Edit Cloudflare Workers" template |
| `CLOUDFLARE_ACCOUNT_ID` | Saying which account | The same account's overview page |

GitHub's data is read with the token every run already has.

A copy of this repository uses its owner's `plugin-api-data`, so a fork with its
own keys runs on its own data and can't touch napari's.

## When it fails

| What you see | What to do |
|---|---|
| "Could not fetch ... packages from PyPI" | Usually PyPI's trouble. Wait for the next run |
| `test_v0.py` fails | New data broke a promise to released napari versions. Find the plugin it names; don't change the test |
| `test_output.py` fails | A manifest or summary that npe2 can't read. The message names the plugin |
| "Permission denied (publickey)" | `DATA_DEPLOY_KEY` is missing, or its deploy key lost write access |
| Nothing has run for days | GitHub turns off schedules in quiet repositories. Turn it on again from the Actions page |
