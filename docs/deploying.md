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

[`update.yml`](../.github/workflows/update.yml) does everything, in three
jobs, each on a machine of its own:

1. **Find packages**: ask BigQuery and PyPI what's new (see [data.md](data.md)).
2. **Read manifests**, without any keys. Almost every plugin has a wheel, which is
   only downloaded and read. About 14 have none, so theirs is built first, and
   building runs code its author wrote. Here it can't reach a key.
3. **Publish**: put the lists together, check them, save them to the data
   repository, write the API's files, and deploy those to Cloudflare.

The checks in the last one are `tests/test_output.py` (napari can read every manifest
and summary, and no more than 10% of the plugins disappeared at once) and
`tests/test_v0.py` (nothing that released napari versions rely on changed shape).
If anything fails, what comes after it doesn't run, so bad data is never published
and the last good files stay up.

You can also start it by hand from the repository's Actions page. Tick "full" to
ask BigQuery about every release. Started from any branch but `main`, it saves and
deploys nothing, so that's how to try a change to a script that gets data.

Merging a pull request doesn't deploy it: the next run does, or one you start by
hand.

## Previews of pull requests

A pull request doesn't start the job above. Its tests build all of the API's files
from the current data, which needs no keys, and then
[`preview.yml`](../.github/workflows/preview.yml) puts those on Cloudflare at an
address of their own and links it in a comment. The live API isn't touched.

If the author can write to this repository, and the branch is here or on their own
fork, that happens by itself. For anyone else, and for Dependabot, someone who can has to look first, because the pull request's
Worker will run in napari's Cloudflare account: read the changes, then add the label
`preview`. That runs the tests again, previews that commit and takes the label off, so
each new push needs another look. The repository needs a label with that name.

A preview uses the pull request's files and Worker, but `main`'s `wrangler.jsonc`.
Previews start working once the job has deployed for the first time.

## The keys

The job needs four secrets, set under Settings → Secrets and variables → Actions:

| Secret | What it allows | Where it comes from |
|---|---|---|
| `DATA_DEPLOY_KEY` | Writing to the data repository, and nothing else | An SSH key pair: the public half is a deploy key on plugin-api-data |
| `GOOGLE_CREDENTIALS` | Asking BigQuery | A service account in napari's Google project |
| `CLOUDFLARE_API_TOKEN` | Deploying, and previews | napari's Cloudflare account, from the "Edit Cloudflare Workers" template |
| `CLOUDFLARE_ACCOUNT_ID` | Saying which account | The same account's overview page |

A fifth, `CODECOV_API_TOKEN`, is optional: plugins' test coverage is public, so
it's read without the token too. GitHub's data is read with the token every run
already has.

A copy of this repository uses its owner's `plugin-api-data`, so a fork with its
own keys runs on its own data and can't touch napari's.

## When it fails

| What you see | What to do |
|---|---|
| "Could not fetch ... packages from PyPI" | Usually PyPI's trouble. Wait for the next run |
| "BigQuery no longer finds ... packages", or "... plugins are gone" | Too many plugins disappeared at once. If that's real, start the job by hand and tick "fewer". Don't leave the first one for weeks: each try asks BigQuery about everything, which would use up the free limit |
| `test_v0.py` fails | New data broke a promise to released napari versions. Find the plugin it names; don't change the test |
| `test_output.py` fails | A manifest or summary that npe2 can't read. The message names the plugin |
| "Permission denied (publickey)" | `DATA_DEPLOY_KEY` is missing, or its deploy key lost write access |
| Nothing has run for days | GitHub turns off schedules in quiet repositories. Turn it on again from the Actions page |
