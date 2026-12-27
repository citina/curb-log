# Curb Log — USC street parking study

Whether there's a space near the office depends on the hour and the day, and the
only way to learn that by hand is to keep looking. LADOT has a sensor in every
metered space on these blocks and publishes what they report, so this project
reads that record instead, and keeps reading it.

**Live: [citina.github.io/curb-log](https://citina.github.io/curb-log/)**

![The fall-term grids for 36th St and Vermont Ave, "If I go at" Thursday 11:30, then the summer grid](readme/demo.gif)
*Each grid is the average number of spaces free by weekday and half hour; on Vermont, Wednesdays and Thursdays around
noon are the hardest. "If I go at…" answers one day and time. Summer is no guide to term time: midday vacancy ran about
49% in summer and 6% once classes began.*

Finding out when street parking is available on the stretch actually walkable
from an office near USC DPS, using LADOT's open sensor data rather than manual
observation.

**Scope (picked on a map, 11 Sep 2026): 76 sensored spaces in two places.**

| Place | Spaces | Where |
|---|---:|---|
| `vermont` | 65 | Vermont Ave, West 36th St down to 37th Dr, both sides |
| `36th-st` | 11 | West 36th St just west of Vermont, by the park |

**`tools/places.json` is the one definition of what is studied.** Collection is
wider: all 248 sensored spaces within 800 m of the office are polled, and the
archive extracts keep all of them too. So a place can grow or shrink without
touching the pollers, and a space added later already has its history. To
change one, pick the spaces on the page's Basis map (tap one, or drag a box
around several) and paste the block it gives you into a chat with Claude.

**`tools/no_parking.json` lists the posted hours when spaces can't be parked
in.** On 36th St that is street cleaning, 12–2 pm on the 1st and 3rd Wednesday
of the month for the north side (6 spaces) and the 1st and 3rd Thursday for the
south side (5 spaces). During those hours the build counts the spaces as not
free whatever their sensors say, and the page's "free right now" does the same.
The Vermont blocks have no sweeping schedule in USC Street Parking's data, so
none is listed for them.

Places used to be LADOT hundred-blocks. That cut six sensored spaces between
37th St and 37th Pl out of the middle of the Vermont stretch, because their
block face (3700/3701) runs on south of 37th Pl, which was then out of scope.
All 21 spaces of those block faces joined Vermont on 11 Sep. Block-face numbers
are unreadable as geography, which is why places are picked on a map. Beyond
these places the fallback is free (unmetered) street parking, which has no
sensors — so "how often is this stretch empty" matters as much as "how many
spaces are free".

Polling covered only the original 44 Vermont spaces from 10 to 15 September,
below the 80% of a place that must be known for its time to count. Rather than
leave those half hours blank, the page shows them as stand-ins over the 44,
marked with a corner dot and a note; the page is for personal use, and an
approximate figure that says so beats a blank. Each stand-in gives way as soon
as its half hour has polls for all 65, and the September archive (~early
November) replaces them all exactly. 36th St is unaffected throughout.

## Data sources (data.lacity.org)

| Dataset | What it is |
|---|---|
| `e7h6-4a3e` | **Live** occupancy — last known VACANT/OCCUPIED per space, fresh to the second |
| `cj8s-ivry` | Archive — monthly CSVs of sensor transitions, published ~2 months in arrears |
| `s49e-q6j2` | Inventory — space ID, block face, coordinates, rate, time limit |

`epux-nymu` is only a meter location map despite the name; it is not live.

**The USC gap:** USC's spaces use a bare `C` prefix and are absent from the
archive before mid-May 2026. April has zero USC rows, May has 19 days, June is
complete. So the archive holds only finals week and summer for USC — no
term-time history exists. That is why `poll_live.py` exists.

## Tools

```
./find_spaces.py --near 34.0206,-118.2890 --radius 800     # which spaces, and which are sensored
./fetch_history.py --ids sensored_ids.txt --months 2026-08 # stream a monthly archive, keep all 248 nearby
./build_data.py --report                                   # the page's data, for places.json; grids in the terminal
./map_spaces.py --bare --out ../docs/basemap.png --overview ../docs/basemap-overview.png --json ../docs/map.json
./poll_live.py --ids sensored_ids.txt --collector laptop   # one snapshot
```

### How "spaces free" is computed

**[docs/METHOD.md](docs/METHOD.md) is the one full account**, plain language
first. In short: LADOT logs an event only when a space changes state, so every
space's state is known at every second, and each half-hour cell is an exact
average over that record, not a sample. Mean free = the share of *known*
sensor-time that was vacant × the spaces in the stretch, so a space we can't see
is never counted as occupied. A sensor silent for 72 hours drops out, a stretch
of time counts only while 80% of a cluster's sensors are known, and USC holidays
and non-teaching days are left out. Polls stand in, held forward at most 10
minutes, until the archive covers a day.

### Why snapshots, not an event log

The feed reports each space's last transition, so storing transitions and
rebuilding a step function looks like the richer choice. Measured against the
June 2026 archive it isn't: a 10-minute poller sees only **59%** of real
transitions, and the ones it misses are short episodes, so any dwell-time
answer would be biased long. Sampling the state instead is provably adequate —
5-minute sampling recovers hourly vacancy to **0.33pp** (mean bias -0.002pp):

| cadence | max hourly error | mean bias |
|---|---|---|
| 5 min | 0.33 pp | -0.002 pp |
| 10 min | 0.72 pp | -0.027 pp |
| 15 min | 0.99 pp | -0.024 pp |
| 30 min | 2.49 pp | -0.122 pp |
| 60 min | 5.09 pp | -0.227 pp |

So the poller appends one line per poll — `polled_at_utc,states`, one character
per space — and the event log was dropped rather than shipped with a known bias.

Every sensored space nearby gets a column (`tools/sensored_ids.txt`), in the
order pinned by `tools/data/space_order.txt`. That order only ever grows at the
end: an older, shorter line has no column for a newer space, which the build
reads as unknown, whereas reordering or dropping a space would shift every
column after it, so `poll_live.py` refuses to.

### Collection

Polling runs weekdays **8:00am–4:30pm Los Angeles**, the same window as the grid
(`--only-hours 8-16:30`, `--window 8-16:30`; the end is exclusive, so the last
poll of the day is at 4:25).

**GitHub polls, started from outside.** `.github/workflows/poll.yml` has no
schedule of its own: GitHub's cron fired three times in this repo's first
nineteen hours, and only three times inside the window on the first full day.
Scheduled workflows are best-effort and throttled hard on new repositories;
`workflow_dispatch` runs are not. So cron-job.org calls the dispatch API every
five minutes, and each run appends one line to `tools/data/ci/`:

| cron-job.org setting | value |
|---|---|
| URL | `https://api.github.com/repos/citina/curb-log/actions/workflows/poll.yml/dispatches` |
| Method | `POST` |
| Headers | `Accept: application/vnd.github+json` · `Authorization: Bearer <token>` · `X-GitHub-Api-Version: 2022-11-28` |
| Body | `{"ref":"main"}` |
| Schedule | every 5 minutes, hours 8–16, Monday–Friday, time zone America/Los_Angeles |
| Success | HTTP 204 |
| Notifications | e-mail on a failed run, on recovery, and on auto-disable |

The token is a fine-grained one limited to this repository with Actions: read and
write, and it lives only in cron-job.org. **The current token expires on 3 May
2027**, the Monday after spring classes end. The fall token was set to expire on
9 December 2026, and polling stopped that day: the last poll is 3:20 pm, five
days after classes ended, so the fall grid lost nothing. A new term needs a new
token: make it on GitHub (Settings → Developer settings → Personal access tokens
→ Fine-grained tokens), put it in the job's `Authorization` header, re-enable
the job if cron-job.org disabled it after the failures, and record the new
expiry date here. An expired
token answers 401 rather than 204, which the
job's failure e-mail surfaces instead of the polling just going quiet. The
dispatches after 4:30 poll nothing (`poll_live.py` applies the exact window), but
the 4:30 one still publishes the day's last half hour.

**One writer.** `tools/publisher.txt` names the only thing that rebuilds
`docs/data.json`; it has said `ci` since 15 September, so the :00 and :30 poll
runs rebuild it and `archive.yml` obeys the same file. `data_through` is
stamped from the newest data rather than the clock, so a rebuild with nothing
new produces no commit.

**The laptop, retired 15 September.** Until then a launchd poller (every 5
minutes, into `tools/data/laptop/`) and a 30-minute publisher pushed
`docs/data.json` from the Mac. Both ran only while the Mac was awake: on 10
September that took 65 of 108 five-minute polls, and on 15 September it took
none — the page sat a day stale on yesterday's data while CI held that morning
complete, which is what `publisher.txt` was flipped to `ci` to end. The
criterion it had to meet first was a full weekday of CI polls at about 12 an
hour (`cut -c12-13 tools/data/ci/<day>.csv | sort | uniq -c` counts them per
UTC hour; 8am–4:30pm PDT is 15:00–23:30 UTC), which 14 September met exactly.
The launchd jobs are gone, and `tools/install_poller.sh`/`tools/publish.py`
were removed with them; nothing now depends on the Mac.

**The page deploys from `.github/workflows/pages.yml`**, not GitHub's branch
build, so only a change under `docs/` publishes it; under the branch build every
5-minute poll commit rebuilt the site, past Pages' soft limit of 10 builds an
hour. Pushes made with `GITHUB_TOKEN` don't trigger other workflows, so
`poll.yml` and `archive.yml` start the deploy themselves when they change
`docs/data.json`.

Gaps in polling (a sleeping Mac, a dropped dispatch) are not random — they
track the working day. Every cell therefore carries the number of days behind
it, and unobserved time is shown as unmeasured, never as quiet. None of this is
permanent: LADOT's archive backfills every day exactly, about two months later.

### Periods are never blended

`build_data.py` combines the archive and the polls into one grid of weekday x
half-hour cells from 8am to 4:30pm, segmented by period:

| Period | From | Source |
|---|---|---|
| Summer 2026 | 12 May (sensors installed) – 23 Aug | archive |
| Fall 2026 | 24 Aug (classes began) – 4 Dec (classes ended) | polls, then archive as it publishes |
| Spring 2027 | 11 Jan (classes begin) – 30 Apr (classes end) | polls, then archive as it publishes |

They are aggregated separately and never averaged together. On these exact
spaces midday vacancy ran ~49% in summer and ~6% in term; a blended figure is
worse than either. The page shows one period at a time and labels summer as a
contrast, not a forecast. USC holidays and non-teaching days are left out of
all of them ([list](docs/METHOD.md#days-left-out)). A term with nothing collected
yet is still published, empty, and the page shows it as an upcoming tab; the
page opens on the newest term that has five weekdays of data.

The archive contribution is cached per extract file in `tools/archive_cells.json`,
so a run holding only some extracts (a new month arriving alone) recomputes what
it has and keeps the rest. `.github/workflows/archive.yml` checks daily for
newly published months, streams each into `tools/usc_YYYY_MM.csv` with
`fetch_history.py`, and commits the updated cache; the next build folds it in.

The cache is stamped with the window and slot its cells were cut to, the
method they were swept with (`--stale-hours`, `--min-known`), the places they
were swept over and the posted no-parking hours. Changing any of them needs
every extract in the cache present
to recompute — `build_data.py` stops with a message rather than leave columns
empty, mix two methods or credit a place with spaces it no longer has. In CI, a
push that changes `tools/places.json` or `tools/no_parking.json` starts
`archive.yml`, which re-fetches the
months whose extracts aren't committed (`build_data.py --stale-extracts` names
them); a poll's rebuild that fails meanwhile still commits its snapshot.
Holidays and periods are applied when days are summed, so editing those needs
no recompute.
`usc_may_jun.csv` (12 May – 30 June, every event for all 248 sensored spaces
nearby) is committed; later months' extracts stay out of git, and
`fetch_history.py` re-streams any month.

**Each term is closed at its last day of classes** in `PERIODS` (Fall 2026 at
4 December, Spring 2027 at 30 April), and `archive.yml` folds in no month after
2027-04, the last period's last month. Through 30 October the fall grid is the
archive; 2 November – 4 December (21 of 68 teaching days) stays on polls until
LADOT publishes November (due about early January 2027) and December (about
early February), which `archive.yml` folds in on its daily check with no one
touching anything. Spring fills the same way: polls first, each month's archive
about two months later.

**Polls validated against the archive, December 2026.** On the 31 teaching days
both cover (16 September – 30 October), the polls read **+1.3 spaces high on
Vermont** per half hour (+0.15 on 36th St). The cause is the live feed, not the
cadence: it misses some changes and shows a stale state until the space's next
one, and on 26 October it lagged for a whole morning. Detail and numbers are in
[METHOD.md](docs/METHOD.md#how-close-the-checks-come).

## Caveats found the hard way

- **A launchd job that exits 78 with an empty log couldn't open its log file.**
  The publisher failed this way twice, and the cause was self-inflicted: its log
  had been created from a sandboxed shell, which tags files
  `com.apple.provenance`, and launchd could not open it for the job. Logs launchd
  creates itself carry `com.apple.macl` and work; deleting the file fixed it at
  once. An earlier diagnosis blamed `/bin/bash` lacking Desktop access and ported
  the publisher to Python — that was wrong, though the port is harmless. Never
  pre-create or truncate a job's log by hand.
- **A cron is not a clock on GitHub.** The 5-minute schedule fired three times in
  nineteen hours; the laptop, dismissed as redundant, had been doing the work.
- **Summer data does not transfer.** 3601 Vermont read 49% free at midday in
  June; on a September teaching day it read 6%. Only term-time data can answer
  the question.
- **LADOT block faces are not decision units.** Vermont between 36th and 38th is
  six separate block faces (77 metered spaces, 65 sensored) that the parking app
  shows as one location, and that you drive as one stretch. Nor are they
  bounded by cross streets: the 3700 block face starts north of 37th Pl, so
  clustering by hundred-block silently cut six spaces out of the middle of the
  stretch. Places are therefore sets of spaces picked on a map.

## Who made this

Citina Liang, a PhD candidate in Industrial & Systems Engineering at USC
Viterbi, who models how people behave and how diseases spread to help public health make
better decisions, with Claude Code. Curb Log is the first of
three pages about parking in Los Angeles; the others are
[USC Street Parking](https://citina.github.io/la-streets/) and
[LA Street Rules](https://citina.github.io/la-streets/streets/).
