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
