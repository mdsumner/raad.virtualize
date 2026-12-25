---
title: "Production jobs"
---

Status 2026-11-29: the republish queue in `STATUS.md` is through (steps 1
to 7), increments 1 and 2 are in place, and increment 3 runs weekly with
its first dataset (OISST). This page
records the plan for the jobs that keep each published store current and up
to standard. The production team takes over a store once it passes the four
criteria on the [Datasets](published.md#freshness) page.

## What a job keeps

- **Current:** *index to* equals *upstream to*, and nothing referenced is
  stale (the freshness table on the [Datasets](published.md#freshness)
  page).
- **Up to standard:** `verify` and `verify-published` agree, the assertion
  cards pass (`py/assertion_cards.py`), and the viewer draws the collection
  ([Viewer strategy](viewer-strategy.md)).

## One job per update model

| Update model | Datasets | Job |
|---|---|---|
| `fixed` | Bedmap3, BedMachine, IBCSO, GEBCO, ACCESS-ESM1.6 | No rebuild. A periodic check: `verify-published`, cards, viewer. A new release is a new dataset |
| `append` | OISST, G02202, ASI, Bluelink, ESA CCI | Listing, then the `stale` step, then a rebuild and publish when the upstream extends |
| `append-rewrite` | GHRSST MUR | As `append`, with the dataset config's hold-back of the newest days |
| `rewrite` | IMOS MEOP | Listing, then a rebuild on any change |

The listing comes from the aad-filelist corpus (weekly), or from an in-situ
listing where the files are on a filesystem the job can read
(`hpc/nci/standing.pbs` for `/g/data`).

## Where jobs run

- **Nectar VM** (`hpc/vm/docker-run.sh`): sources on source.coop and other
  public HTTP hosts.
- **NCI Gadi**: `/g/data` sources (Bluelink). `hpc/nci/standing.pbs` with
  `standing.tsv` already lists, checks staleness and submits builds. Its
  publish runs on copyq.
- **Pawsey** (`hpc/pawsey/`): the ESA CCI COGs, updated weekly by a
  scrontab job (`hpc/pawsey/scrontab.txt`; [ESA CCI](esacci-oc.md)).
- **GitHub Actions**: jobs that need no mount and no credentials: the
  assertion cards and the published check (increment 2). Actions cannot
  read `/g/data`, so a check reads a plan's sources through the store's own
  `gdal` remap rules (THREDDS for `/g/data`, the NSIDC and Bremen servers
  for the raad mirror, the public COG URLs for a build's local copy).

## Credentials

- **Now: the source-coop CLI on the VM** (0.3.0, signed in 2026-11-27).
  - Sign in once per account, over an SSH tunnel from the laptop:

    ```sh
    ssh -i <key>.pem -N -L 8400:127.0.0.1:8400 ubuntu@<VM>   # laptop, left running
    source-coop login --port 8400 --duration 12h              # VM, as the account that publishes
    ```

    The session belongs to the account that ran `login`, so sign in as the
    account that runs the publishes.
  - Each publish starts with `eval "$(source-coop creds --format env)"`, or
    uses an AWS profile with `credential_process = source-coop creds`.
    `creds` renews the credentials from the refresh token, and each renewal
    restarts that token's lifetime (about 30 days), so a daily job keeps the
    sign-in alive.
  - The CLI stores the `--duration` of the login and asks for it again at
    each renewal. A login without it gives credentials of one hour (CLI
    0.4.1, 2026-12-24). An upgrade from 0.3 to 0.4 needs a new login: repeat
    `--duration 12h`.
  - These credentials write and delete. Deletes must be signed in their
    headers (`aws s3 rm`, boto3, `s3_sync.py --delete`); the proxy refuses
    a presigned DELETE.
- **Before: a dashboard key per publish run.** It lasts one hour.
- **Later: service accounts** (CLI `next` build).
  - A GitHub OIDC trust for Actions workflows, with no stored secret.
  - An API key with an expiry (30 days to one year) for VM and HPC cron jobs.
  - One service account per job, with write access only to the products it
    publishes.
  - source.coop must first enable service accounts for the ausantarctic
    account.

## Icechunk republish without old objects

Each build creates a new local Icechunk repository, so a republish uploads
new object names and the previous build's objects stay (LEDGER,
2026-11-26). Two ways for an unattended job:

- **Upload, then delete** (available): `s3_sync.py --delete` on the
  `icechunk/` prefix, with CLI credentials. The `repo` file goes up after
  every other file and the delete runs last, so a reader never finds a
  branch whose snapshot is missing.
- **Commit into the published repository** in place of creating a new one,
  so a republish adds a commit. Expiring old snapshots still deletes
  objects, through Icechunk's own S3 client (untested against the proxy).

## Increments

1. CLI credentials on the VM for the manual publishes of the republish
   queue, in place of dashboard keys. In place since 2026-11-27.
2. A scheduled check job with no writes. In place 2026-11-29:
   - `.github/workflows/published-check.yml` (Tuesdays): for each dataset in
     `products/*/datasets.tsv`, `py/check_published.py` fetches the
     published plan, store and flat refs and runs `py/verify.py --published`
     on the published forms, read anonymously, with the plan's sources read
     through the store's `gdal` remap rules. The report (run summary and
     artifact) lists per dataset the verify result, the applied assertions,
     the build commit, the viewer link and any source path that names a
     private directory. A window whose sources the run cannot read is
     counted as unchecked, not as a difference (status `partial`).
   - `assertion-cards.yml` runs on the same day as well as on pull requests.
   - A full run on main uploads `report.json` and `report.md` to the
     `published-check` release; the site workflow rebuilds after each run
     and the Datasets page shows the result per dataset.
   - Not yet: the viewer check (`upstream/portolan/browser-check.mjs`
     against each collection).
3. Rebuild jobs for the `append` datasets, one at a time, each with its
   staleness check. The job is `hpc/vm/standing.sh` on the VM, over the
   datasets of `hpc/vm/standing.tsv`:
   - `check`: `run.sh <config> sources` lists the sources as a build would
     now (the corpus or the mirror, as the config does), and
     `py/behind.py` compares them with the published store's `sources`
     table, both as public URLs: new, gone, or changed in size. `current`
     stops there.
   - `build`: every default step with the publish config, in a fresh work
     directory of a plain clone; the verify step must pass.
   - `publish`: CLI credentials with at least 30 minutes left
     (`STANDING_MIN_MINUTES`; with less, the job waits for them to expire
     and renews them, so one-hour credentials suffice), `publish` and
     `verify-published`, the delete pass on `icechunk/` (and
     `browser/icechunk/`), then the group catalog.
   - `run`: check, then build and publish when the check says `rebuild`.

   The schedule is a crontab entry of the publishing account on the VM,
   Mondays at 04:00 UTC, after the aad-filelist corpus run (02:01 UTC on
   2026-11-23). It runs in a plain clone kept for the job,
   `~/Git/rv-standing`, which pulls `main` first:

   ```sh
   0 4 * * 1 cd "$HOME/Git/rv-standing" && PATH=/perm_storage/home/data/cargo/bin:/usr/bin:/bin flock -n work/standing.lock sh -c "date -u; git pull -q --ff-only origin main && bash hpc/vm/standing.sh run all" >> work/standing-cron.log 2>&1
   ```

   - `PATH` adds the directory of `source-coop`, which is outside cron's
     default `/usr/bin:/bin`.
   - `flock -n` skips a run while the previous one holds the lock.
   - cron does not repeat a run missed while the VM is down. The run of
     2026-12-07 did not start (Nectar outage, 2026-12-06 23:29 to
     2026-12-11 05:40 UTC); the run of 2026-12-14 added both weeks. To
     catch up sooner, run the command above by hand.
   - Results: one line per dataset in `work/standing.log`, the full output
     in `work/standing-cron.log`. The published check on Tuesdays reads
     each store the job published the day before.
   - A publish renews the CLI credentials (they last 12 hours at
     most, so a weekly publish finds them expired), and each renewal restarts the refresh
     token's lifetime of about 30 days. A run that finds every dataset
     current does not renew them.

   Setting up the clone:

   ```sh
   git clone https://github.com/mdsumner/raad.virtualize.git ~/Git/rv-standing
   cd ~/Git/rv-standing
   mkdir work   # before any container run, which would create it root-owned
   bash hpc/vm/docker-run.sh run.sh config/oisst.sh deps
   ```

   A dataset joins `standing.tsv` after one rebuild and publish through the
   job by hand. OISST is first: rebuilt and published through the job on
   2026-11-29, then on the schedule from 2026-11-30. G02202 daily south
   and north and ASI daily south follow (rebuilt and published
   2026-11-29), then GHRSST MUR (2026-12-17). MUR's harvest reads all
   8,958 COGs again on each rebuild (56 min on 2026-12-17). The twelve ESA
   CCI datasets (rebuilt and published 2026-12-25) are built from the
   public COGs on Acacia (`ESACCI_COG_ROOT=public`), which the Setonix job
   adds on Sundays 00:47 AWST (Saturday 16:47 UTC), so an upstream file is
   in its index by the Monday run after it.
4. Service accounts once source.coop offers them, one per job.
