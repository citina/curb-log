#!/usr/bin/env python3
"""Build the page's data.json: exact time-weighted occupancy, in 30-minute cells.

HOW "SPACES FREE" IS COMPUTED  (docs/METHOD.md says it in plain language)
The LADOT archive is an event log: each row says a space became VACANT or
OCCUPIED at an exact second. Between two events nothing changed, so every
space's state is known at every second. For each cluster we sweep its events in
time order, keeping a running count of known and vacant spaces. Each stretch of
constant state is split at 30-minute cell boundaries and credited to its cell,
day by day, as:

    observed seconds       (duration)
    vacant space-seconds   (vacant count x duration)
    empty seconds          (duration, when no known space is vacant)
    known space-seconds    (known count x duration)

so a cell's share free = vacant space-seconds / known space-seconds, its mean
spaces free = that share x the cluster's size, and "found nothing" = empty
seconds / observed seconds. That is the exact average over the half hour, not an
estimate from samples. Dividing by known space-seconds rather than by time is
what keeps a space we can't see from being counted as occupied.

A space silent for more than --stale-hours (72) drops out of the known count.
Silence normally just means nothing changed — a space can sit vacant all
weekend — but a dead or stuck sensor would otherwise assert its last state for
weeks (C127 and C145 on 3601 Vermont did, in summer). Before its first event a
space is unknown too. A stretch counts only while at least --min-known (80%) of
the cluster's spaces are known.

Holidays and non-teaching days (EXCLUDED below) are left out of every pattern.

POSTED NO-PARKING HOURS (no_parking.json: street cleaning on 36th St) make a
space unusable whatever its sensor says, so during them it is counted as known
and not free: an empty space you may not park in is not a free space. The
place's free count is then the open spaces' share free x the open spaces.

Our own polls are not an event log — they are snapshots — so each snapshot is
held forward until the next one, capped at --hold minutes so a dropped run or a
sleeping laptop becomes unobserved time rather than being papered over. A
lowercase state (over 24 hours old) or '?' counts as unknown.

PRECEDENCE: where the archive covers a day, it is used and polls for that day are
ignored — the archive is the complete record; polls are a stand-in until it is
published. PERIODS ARE NEVER BLENDED: summer and term are aggregated separately
(midday vacancy on these spaces ran ~49% in summer, ~6% in term).

WHAT IS STUDIED comes from places.json: each place is a named set of spaces
(its "cluster" below), picked on the page's Basis map. Collection covers every
sensored space nearby, so changing a place needs no change to the pollers.

  ./build_data.py --out ../docs/data.json
  ./build_data.py --report            # print the grids in the terminal
"""
import argparse, collections, csv, datetime as dt, glob, json, os, sys
from zoneinfo import ZoneInfo

LA = ZoneInfo("America/Los_Angeles")

# The terms studied, from usc.edu/academic-calendar: Fall 2026 classes ran Monday
# 24 August to Friday 4 December 2026, Spring 2027 runs Monday 11 January to
# Friday 30 April 2027. Sensors on these blocks came online 12 May 2026; nothing
# exists before that. Each term is closed at its last day of classes, so polls
# or archive months from in between (finals, recess) belong to no period and are
# never summed into one. "term" separates the terms from the summer contrast.
# Fall stays first: a page cached from before Spring was added takes the first
# period as its default.
PERIODS = [
    {"id": "fall-2026",   "label": "Fall 2026",   "start": "2026-08-24", "end": "2026-12-04", "term": True},
    {"id": "summer-2026", "label": "Summer 2026", "start": "2026-05-12", "end": "2026-08-23", "term": False},
    {"id": "spring-2027", "label": "Spring 2027", "start": "2027-01-11", "end": "2027-04-30", "term": True},
]
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# Left out of every pattern: USC holidays and non-teaching days, which aren't a
# normal day at these curbs. Term dates are from usc.edu/academic-calendar;
# Citina confirmed the 2026 list, summer holidays included, 2026-09-11. The
# spring 2027 days were read from the same calendar on 2026-12-26.
# Inclusive ranges; only weekdays are kept, since the grid is weekdays.
NOT_NORMAL = [
    ("2026-05-25", "2026-05-25", "Memorial Day"),
    ("2026-06-19", "2026-06-19", "Juneteenth"),
    ("2026-07-03", "2026-07-03", "Independence Day (observed)"),
    ("2026-09-07", "2026-09-07", "Labor Day"),
    ("2026-10-08", "2026-10-09", "Fall recess"),
    ("2026-11-11", "2026-11-11", "Veterans Day"),
    ("2026-11-25", "2026-11-29", "Thanksgiving"),
    ("2026-12-05", "2026-12-08", "Study days"),
    ("2026-12-09", "2026-12-16", "Final exams"),
    ("2026-12-17", "2027-01-10", "Winter recess"),
    ("2027-01-18", "2027-01-18", "Martin Luther King Jr. Day"),
    ("2027-02-15", "2027-02-15", "Presidents' Day"),
    ("2027-03-14", "2027-03-21", "Spring recess"),
]


def _weekdays(ranges):
    out = {}
    for first, last, label in ranges:
        d = dt.date.fromisoformat(first)
        while d <= dt.date.fromisoformat(last):
            if d.weekday() < 5:
                out[d.isoformat()] = label
            d += dt.timedelta(days=1)
    return out


EXCLUDED = _weekdays(NOT_NORMAL)


def period_of(d):
    iso = d.isoformat()
    for p in PERIODS:
        if iso >= p["start"] and (p["end"] is None or iso <= p["end"]):
            return p["id"]
    return None


def parse_window(s):
    """'8-16:30' -> (480, 990): minutes after local midnight, end exclusive."""
    def mins(x):
        h, _, m = x.partition(":")
        return int(h) * 60 + int(m or 0)
    lo, hi = s.split("-")
    return mins(lo), mins(hi)


def load_rules(path):
    """no_parking.json -> [{'spaces': set, 'dow', 'weeks', 'start', 'end' (minutes), ...}]."""
    if not os.path.exists(path):
        return []
    out = []
    for r in json.load(open(path))["rules"]:
        lo, hi = parse_window(f"{r['from']}-{r['to']}")
        out.append(dict(r, spaces=sorted(r["spaces"]), start=lo, end=hi))
    return out


def windows(rules, first, last):
    """Each rule's posted windows between two dates: [(start, end, spaces)]."""
    out = []
    d = first
    while d <= last:
        for r in rules:
            if d.weekday() == r["dow"] and (d.day - 1) // 7 + 1 in r["weeks"]:
                day = dt.datetime.combine(d, dt.time())
                out.append((day + dt.timedelta(minutes=r["start"]), day + dt.timedelta(minutes=r["end"]),
                            r["spaces"]))
        d += dt.timedelta(days=1)
    return out


def while_closed(vacant, known, n_closed, n):
    """(vacant, known) to credit while n_closed of a place's n spaces are closed.

    vacant and known count the open spaces only. A closed space is known and
    not free, so known grows by n_closed. An open space we can't see is taken to
    be like the open ones we can, not like the closed ones, so vacant is scaled
    to make vacant / known x n come out at vacant / known x (open spaces)."""
    if not n_closed:
        return vacant, known
    n_open = n - n_closed
    if n_open <= 0:
        return 0, n
    if known <= 0:
        return 0, 0                      # no open space seen: nothing to say
    k = known + n_closed
    return vacant * (n_open / known) * (k / n), k


class Acc:
    """(cluster, date, slot) -> [observed_s, vacant_space_s, empty_s, known_space_s]

    Kept per date, so holidays and periods are applied when cells are summed
    rather than baked in during the sweep. The window is in minutes after local
    midnight; sizes is each cluster's number of spaces."""

    def __init__(self, win_start, win_end, slot_min, sizes, min_known):
        self.ws, self.we, self.slot = win_start, win_end, slot_min
        self.sizes, self.min_known = sizes, min_known
        self.cells = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
        self.sources = collections.defaultdict(set)      # date -> {"archive", "poll"}
        self.latest_poll = None

    def add(self, a, b, cluster, vacant, known, source):
        """Credit a stretch [a, b) of constant state to the cells it overlaps."""
        if b <= a or known <= 0 or known < self.min_known * self.sizes[cluster]:
            return
        t = a
        while t < b:
            mins = t.hour * 60 + t.minute
            # jump straight to the window when outside it
            if t.weekday() >= 5 or mins >= self.we:
                t = (t + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                continue
            if mins < self.ws:
                t = t.replace(hour=self.ws // 60, minute=self.ws % 60, second=0, microsecond=0)
                continue
            k = (mins - self.ws) // self.slot
            edge = t.replace(hour=0, minute=0, second=0, microsecond=0) + \
                dt.timedelta(minutes=self.ws + (k + 1) * self.slot)
            q = min(b, edge)
            if period_of(t.date()):
                L = (q - t).total_seconds()
                day = t.date().isoformat()
                c = self.cells[(cluster, day, k)]
                c[0] += L
                c[1] += vacant * L
                if vacant == 0:
                    c[2] += L
                c[3] += known * L
                self.sources[day].add(source)
            t = q


def summarise(cells, sources, excluded):
    """Sum per-date cells into (period, cluster, dow, slot), leaving out excluded days.

    Returns ({key: [observed_s, vacant_space_s, empty_s, known_space_s, {dates}]},
             {period: {dates}}, {period: {sources}})."""
    out = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, set()])
    days, srcs = collections.defaultdict(set), collections.defaultdict(set)
    for (c, day, k), v in cells.items():
        d = dt.date.fromisoformat(day)
        per = period_of(d)
        if day in excluded or not per:
            continue
        x = out[(per, c, d.weekday(), k)]
        for i in range(4):
            x[i] += v[i]
        x[4].add(day)
        days[per].add(day)
        srcs[per] |= sources[day]
    return out, days, srcs


def load_archive(paths, cluster_spaces, acc, stale_h, rules=()):
    """Exact sweep over each cluster's merged event log. Returns dates covered."""
    covered = set()
    stale = dt.timedelta(hours=stale_h)
    keep = {s for ss in cluster_spaces.values() for s in ss}
    for path in paths:
        ev = collections.defaultdict(list)
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                if r["SpaceID"] in keep:
                    ev[r["SpaceID"]].append(
                        (dt.datetime.strptime(r["EventTime_Local"], "%m/%d/%Y %I:%M:%S %p"),
                         r["OccupancyState"]))
        if not ev:
            continue
        end = max(t for v in ev.values() for t, _ in v)
        start = min(t for v in ev.values() for t, _ in v)
        d = start.date()
        while d <= end.date():
            covered.add(d.isoformat())
            d += dt.timedelta(days=1)

        posted = windows(rules, start.date(), end.date())
        for cluster, spaces in cluster_spaces.items():
            stream = []
            for s in spaces:
                e = sorted(ev.get(s, []))
                for i, (t, st) in enumerate(e):
                    stream.append((t, s, "V" if st == "VACANT" else "O" if st == "OCCUPIED" else None))
                    nxt = e[i + 1][0] if i + 1 < len(e) else end
                    if nxt - t > stale:                    # silent too long: stop trusting it
                        stream.append((t + stale, s, None))
            # posted no-parking hours open and close like events of their own
            for a, b, closed in posted:
                for s in closed:
                    if s in spaces and a < end and b > start:
                        stream.append((max(a, start), s, "+closed"))
                        stream.append((min(b, end), s, "-closed"))
            stream.sort(key=lambda x: x[0])
            state, closed_now = {}, set()
            prev = None

            def counts():
                # a closed space is known and not free, whatever its sensor says
                return while_closed(sum(1 for s, st in state.items() if st == "V" and s not in closed_now),
                                    sum(1 for s in state if s not in closed_now),
                                    len(closed_now), len(spaces))

            for t, s, st in stream:
                if prev is not None and t > prev:
                    acc.add(prev, t, cluster, *counts(), "archive")
                if st == "+closed":
                    closed_now.add(s)
                elif st == "-closed":
                    closed_now.discard(s)
                elif st is None:
                    state.pop(s, None)
                else:
                    state[s] = st
                prev = t
            if prev is not None and end > prev:
                acc.add(prev, end, cluster, *counts(), "archive")
        print(f"  archive {os.path.basename(path)}: {len(ev)} spaces, "
              f"{sum(len(v) for v in ev.values()):,} events, {start:%-d %b}-{end:%-d %b}",
              file=sys.stderr)
    return covered


def load_polls(data_dir, cluster_spaces, acc, hold_min, skip_dates, rules=()):
    order_path = os.path.join(data_dir, "space_order.txt")
    if not os.path.exists(order_path):
        return 0
    ids = [l.strip() for l in open(order_path) if l.strip() and not l.startswith("#")]
    pos = {s: i for i, s in enumerate(ids)}
    cols = {c: [pos[s] for s in ss if s in pos] for c, ss in cluster_spaces.items()}
    snaps = []
    for path in glob.glob(os.path.join(data_dir, "*.csv")) + glob.glob(os.path.join(data_dir, "*", "*.csv")):
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                t = (dt.datetime.fromisoformat(r["polled_at_utc"])
                     .replace(tzinfo=dt.timezone.utc).astimezone(LA).replace(tzinfo=None))
                if t.date().isoformat() not in skip_dates:
                    snaps.append((t, r["states"]))
    snaps.sort()
    acc.latest_poll = snaps[-1][0] if snaps else None
    hold = dt.timedelta(minutes=hold_min)
    posted = windows(rules, snaps[0][0].date(), snaps[-1][0].date()) if snaps and rules else []
    posted = [(a, b, {pos[s] for s in closed if s in pos}) for a, b, closed in posted]
    for i, (t, st) in enumerate(snaps):
        b = min(snaps[i + 1][0], t + hold) if i + 1 < len(snaps) else t + hold
        # a snapshot held across the start or end of posted no-parking hours is
        # cut there, so the closed spaces stop counting on the minute
        cuts = sorted({t, b} | {x for w in posted for x in w[:2] if t < x < b})
        for t0, t1 in zip(cuts, cuts[1:]):
            closed = set().union(*[w[2] for w in posted if w[0] <= t0 < w[1]])
            for c, cc in cols.items():
                # uppercase only: lowercase marks a state >24h old and '?' no state,
                # both unknown, exactly as the archive sweep drops silent sensors.
                # A closed space is known and not free, whatever its sensor says.
                have = [j for j in cc if j < len(st)]
                shut = sum(1 for j in have if j in closed)
                v, k = while_closed(sum(1 for j in have if st[j] == "V" and j not in closed),
                                    sum(1 for j in have if st[j] in "VO" and j not in closed),
                                    shut, len(have))
                if len(have) == len(cc):
                    acc.add(t0, t1, c, v, k, "poll")
                elif have:
                    # A line written before some of this place's spaces were collected
                    # (Vermont grew from 44 to 65 on 16 Sep 2026) would fail the 80%
                    # rule for the whole place. It is kept apart instead, as a stand-in
                    # over just the spaces it had, under "<place>~<n spaces>".
                    part = f"{c}~{len(have)}"
                    acc.sizes.setdefault(part, len(have))
                    acc.add(t0, t1, part, v, k, "poll")
    print(f"  polls: {len(snaps):,} snapshots used"
          + (f"; archive covers {len(skip_dates)} days, polls on those days ignored" if skip_dates else ""),
          file=sys.stderr)
    return len(snaps)


def slot_label(ws, slot, k):
    m = ws + k * slot
    h, mm = divmod(m, 60)
    return f"{h % 12 or 12}:{mm:02d}{'a' if h < 12 else 'p'}"


def report(payload):
    ws, we = round(payload["window_start"] * 60), round(payload["window_end"] * 60)
    sl = payload["slot_min"]
    nslot = (we - ws) // sl
    for pr in payload["periods"]:
        print(f"\n=== {pr['label']} · {pr['days']} weekdays · {'+'.join(pr['sources'])} ===")
        for c, info in payload["clusters"].items():
            n = info["n_spaces"]
            print(f"\n{c} ({n} spaces) — mean spaces free, 30-min cells")
            print("      " + "".join(f"{slot_label(ws, sl, k)[:-1]:>6}" for k in range(nslot)))
            for d in range(5):
                row = []
                for k in range(nslot):
                    v = pr["cells"].get(f"{c}|{d}|{k}")
                    row.append(f"{v[1] / v[4] * n:6.1f}" if v and v[4] else "     ·")
                print(f"{DOW[d]:<6}" + "".join(row))
            print("      days behind each cell:")
            for d in range(5):
                row = []
                for k in range(nslot):
                    v = pr["cells"].get(f"{c}|{d}|{k}")
                    row.append(f"{v[3]:6d}" if v else "     ·")
                print(f"{DOW[d]:<6}" + "".join(row))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--places", default="places.json", help="the places studied, each a named set of spaces")
    p.add_argument("--spaces", default="spaces.json")
    p.add_argument("--no-parking", default="no_parking.json",
                   help="posted hours when spaces can't be parked in (street cleaning)")
    p.add_argument("--archive", default="usc_*.csv", help="glob of LADOT archive extracts")
    p.add_argument("--archive-cache", default="archive_cells.json")
    p.add_argument("--data-dir", default="data")
    p.add_argument("--window", default="8-16:30", help="grid window, local time, e.g. 8-16:30")
    p.add_argument("--slot", type=int, default=30, help="minutes per cell")
    p.add_argument("--stale-hours", type=float, default=72,
                   help="hours of silence after which a sensor's last state stops counting")
    p.add_argument("--min-known", type=float, default=0.8,
                   help="share of a cluster's spaces that must be known for a stretch to count")
    p.add_argument("--hold", type=float, default=10, help="max minutes a poll snapshot is held")
    p.add_argument("--out", default="../docs/data.json")
    p.add_argument("--report", action="store_true")
    p.add_argument("--stale-extracts", action="store_true",
                   help="only list the cached extracts that must be fetched again before a build "
                        "(archive.yml uses this after places.json changes)")
    a = p.parse_args()

    ws, we = parse_window(a.window)
    meta = json.load(open(a.spaces))
    places = json.load(open(a.places))["places"]
    cluster_spaces, owner = {}, {}
    for pl in places:
        if not pl["spaces"]:
            sys.exit(f"{a.places}: {pl['id']} has no spaces")
        for s in pl["spaces"]:
            if s not in meta:
                sys.exit(f"{a.places}: {s} in {pl['id']} isn't a sensored space in {a.spaces}")
            if s in owner:
                sys.exit(f"{a.places}: {s} is in both {owner[s]} and {pl['id']}")
            owner[s] = pl["id"]
        cluster_spaces[pl["id"]] = list(pl["spaces"])
    sizes = {c: len(ss) for c, ss in cluster_spaces.items()}
    rules = load_rules(a.no_parking)
    for r in rules:
        for s in r["spaces"]:
            if s not in meta:
                sys.exit(f"{a.no_parking}: {s} isn't a sensored space in {a.spaces}")

    # The cache is keyed by extract file, so a run holding only some extracts
    # (CI holds only May-June; a new month arrives alone) recomputes what it has and
    # keeps the rest instead of silently dropping it.
    cache = json.load(open(a.archive_cache)) if os.path.exists(a.archive_cache) else {}
    files = cache.get("files", {})
    # Cached cells are cut to one window and slot ([start_min, end_min, slot_min]),
    # swept under one method (stale cut, minimum known share) and over one set of
    # places, since a cell is a sweep of exactly its place's spaces. Mixing cuts
    # would leave columns silently empty, blend two methods or credit a place
    # with spaces it no longer has, so a mismatched cache is only usable if every
    # extract in it is here to recompute. (An unstamped cache predates the stamps
    # and was cut to 8-16.)
    stamp = {"grid": [ws, we, a.slot],
             "method": {"stale_hours": a.stale_hours, "min_known": a.min_known},
             "places": {c: sorted(ss) for c, ss in cluster_spaces.items()},
             # the posted hours are swept into the cells too (a cache from before
             # there were any has no entry, which is the same as none)
             "no_parking": [[r["dow"], r["weeks"], r["start"], r["end"], r["spaces"]] for r in rules]}
    was = {"grid": cache.get("grid", [480, 960, 30]), "method": cache.get("method"),
           "places": cache.get("places"), "no_parking": cache.get("no_parking") or []}
    differs = [k for k in stamp if files and was[k] != stamp[k]]
    here = {os.path.basename(p) for p in glob.glob(a.archive)}
    gone = sorted(set(files) - here) if differs else []
    if a.stale_extracts:
        print("\n".join(gone))
        return
    if differs:
        if gone:
            sys.exit(f"{a.archive_cache} was cut with a different {' and '.join(differs)}, and "
                     f"{', '.join(gone)} isn't here to recompute. Fetch it with fetch_history.py "
                     f"first (in CI, archive.yml does this when places.json changes).")
        files = {}

    order_path = os.path.join(a.data_dir, "space_order.txt")
    if os.path.exists(order_path):
        polled = {l.strip() for l in open(order_path) if l.strip() and not l.startswith("#")}
        if set(owner) - polled:
            print(f"  not polled, so archive only: {', '.join(sorted(set(owner) - polled))}", file=sys.stderr)

    acc = Acc(ws, we, a.slot, sizes, a.min_known)
    print("building:", file=sys.stderr)
    for path in sorted(glob.glob(a.archive)):
        one = Acc(ws, we, a.slot, sizes, a.min_known)
        dates = load_archive([path], cluster_spaces, one, a.stale_hours, rules)
        files[os.path.basename(path)] = {
            "dates": sorted(dates),
            "cells": {f"{c}|{k}|{day}": [round(x, 1) for x in v]
                      for (c, day, k), v in sorted(one.cells.items())}}
    covered = set()
    for blk in files.values():
        covered.update(blk["dates"])
        for key, v in blk["cells"].items():
            c, k, day = key.split("|")
            cell = acc.cells[(c, day, int(k))]
            for i in range(4):
                cell[i] += v[i]
            acc.sources[day].add("archive")
    if files:
        json.dump(dict(stamp, files=files), open(a.archive_cache, "w"), separators=(",", ":"))
        print(f"  archive extracts in cache: {', '.join(sorted(files))}", file=sys.stderr)
    load_polls(a.data_dir, cluster_spaces, acc, a.hold, covered, rules)

    def centroid(c):
        ps = [meta[s]["latlng"] for s in cluster_spaces[c] if meta[s].get("latlng")]
        return [sum(float(q["latitude"]) for q in ps) / len(ps),
                sum(float(q["longitude"]) for q in ps) / len(ps)] if ps else None

    agg, days, srcs = summarise(acc.cells, acc.sources, EXCLUDED)
    periods, stand_ins = [], collections.defaultdict(dict)
    for spec in PERIODS:
        pid = spec["id"]
        cells = {f"{c}|{d}|{k}": [round(v[0]), round(v[1]), round(v[2]), len(v[4]), round(v[3])]
                 for (per, c, d, k), v in sorted(agg.items()) if per == pid and v[0] > 0}
        # a stand-in cell gives way as soon as its half hour has data for the whole place
        for key in [q for q in cells if "~" in q.split("|")[0]]:
            if key.split("~")[0] + "|" + key.split("|", 1)[1] in cells:
                del cells[key]
        for (per, c, d, k), v in agg.items():
            if per == pid and "~" in c and f"{c}|{d}|{k}" in cells:
                place_id, n = c.split("~")
                s = stand_ins[place_id].setdefault(c, {"key": c, "n_spaces": int(n), "last_day": ""})
                s["last_day"] = max(s["last_day"], max(v[4]))
        # a period with nothing collected yet is published all the same, empty,
        # so the page can show it as upcoming
        periods.append({"id": pid, "label": spec["label"], "start": spec["start"], "end": spec["end"],
                        "term": spec["term"],
                        "sources": sorted(srcs[pid]), "days": len(days[pid]),
                        "cells": cells})

    through = acc.latest_poll or (dt.datetime.fromisoformat(max(covered)) if covered else None)
    payload = {
        # the newest data inside, in LA local time — not the build clock, so a
        # rebuild with no new data is byte-identical and there is nothing to commit
        "data_through": through.isoformat(timespec="minutes") if through else None,
        # hours, fractional when the window ends on a half hour (16.5 = 4:30pm)
        "window_start": ws // 60 if ws % 60 == 0 else ws / 60,
        "window_end": we // 60 if we % 60 == 0 else we / 60,
        "slot_min": a.slot,
        # known_space_seconds comes last so a page cached from before it was
        # added still finds the first four fields where it expects them
        "cell_format": ["observed_seconds", "vacant_space_seconds", "empty_seconds", "days",
                        "known_space_seconds"],
        "stale_hours": a.stale_hours, "min_known": a.min_known,
        "excluded_days": EXCLUDED,
        "term_start": "2026-08-24", "sensors_live": "2026-05-12",
        # keyed by place id; name and slot (its colour) are what the page shows.
        # stand_ins: the place's cells measured over fewer spaces (load_polls),
        # with the last day any of them covers; the page marks them.
        "clusters": {pl["id"]: dict({"name": pl["name"], "slot": pl.get("slot"),
                                     "n_spaces": len(pl["spaces"]), "spaces": pl["spaces"],
                                     "centroid": centroid(pl["id"]),
                                     "blockfaces": sorted({meta[s]["blockface"] for s in pl["spaces"]}),
                                     # posted hours when some of its spaces can't be parked in:
                                     # the page says so, and leaves them out of "free right now"
                                     "no_parking": [{"why": r["why"], "side": r.get("side"), "dow": r["dow"],
                                                     "weeks": r["weeks"], "start": r["start"], "end": r["end"],
                                                     "spaces": [s for s in r["spaces"] if s in pl["spaces"]]}
                                                    for r in rules if set(r["spaces"]) & set(pl["spaces"])]},
                                    **({"stand_ins": sorted(stand_ins[pl["id"]].values(),
                                                            key=lambda s: -s["n_spaces"])}
                                       if stand_ins.get(pl["id"]) else {}))
                     for pl in sorted(places, key=lambda q: q["id"])},
        "periods": periods,
        # for a page cached from before it chose the period itself, by date
        "default_period": next((pr["id"] for pr in periods if pr["cells"]), None),
    }
    json.dump(payload, open(a.out, "w"), separators=(",", ":"))
    print(f"\nwrote {a.out} ({os.path.getsize(a.out)//1024} KB)")
    for pr in periods:
        print(f"  {pr['label']:<16} {pr['days']:>3} weekdays · {len(pr['cells']):>3} cells · "
              f"{'+'.join(pr['sources'])}")
    if a.report:
        report(payload)


if __name__ == "__main__":
    main()
