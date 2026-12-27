# How free spots are calculated

The method behind every number on [Curb Log](https://citina.github.io/curb-log/).
Plain language first, then the detail.

## Reading the numbers

**"15.4 free"** in a cell (say Vermont, Tuesday, 10:00–10:30, summer) means
that across that half hour, on the Tuesdays measured, 15.4 of the stretch's 44
sensored spaces were vacant on average. It is an average over time, not a count
at one moment: if 20 spaces were free for the first ten minutes and 13 for the
last twenty, the half hour averages 15.3.

**"None free 12% of the time"** means that of all the seconds in that half hour,
on those days, 12% had not one space free. Read it as the chance of arriving at a
random moment in that half hour and finding nothing.

**"7 days"** is how many days sit behind the cell: seven Tuesdays. One day is an
anecdote, two or three are indicative, and the average firms up from there.

The colour is the share of the stretch that was free, so the two stretches
(44 spaces and 11) read on the same scale.

## Where the data comes from

Every metered space on these blocks has an occupancy sensor, run by LADOT, that
reports whether a car is in the space (it knows nothing about payment). LADOT
publishes two feeds on data.lacity.org:

- the **live feed**, each space's current state, fresh to the second;
- the **archive**, a monthly log of every change, about two months late
  (September's arrived in late October, October's in early December).

The city logs an event only when a space changes state, vacant to occupied or
back. So between two events nothing changed, and **the status of every space is
known at every minute**, to the second in fact. The grid is an exact average
over that complete record, not a sample of it.

Until a month's archive arrives, the page fills in from our own check of the
live feed every five minutes, weekdays 8:00 am–4:30 pm. When the archive covers
a day, it replaces those checks. The checks ran from 9 September to 9 December
2026 and run again through Spring 2027. Once both existed for the same days the
two were compared: [how close the checks come](#how-close-the-checks-come).

**A sensor can be late or wrong.** On 11 September one sensor logged a car
arriving within a minute but logged it leaving an hour late. The archive can't
correct that, since it records what the sensors reported. Checking the curb by
hand isn't possible at this scale, so the page assumes the sensor record is right.

## Summer is not term

The sensors went in on 12 May 2026, so the only history before term is summer.
On these exact spaces midday vacancy ran about 49% in summer and 6% once classes
began on 24 August. Summer and term are therefore never averaged together: the
page shows one at a time, and "usually" in the live panel always means a term,
never summer.

Each term has its own grid, closed at its last day of classes: Fall 2026 ran
from 24 August to 4 December 2026, and Spring 2027 runs from 11 January to
30 April 2027. Days in between (finals, the winter recess) belong to neither.
A new term's grid starts empty, so the page keeps opening on the last term, and
"usually" keeps meaning it, until the new one has five weekdays of its own.

## Days left out

USC holidays and non-teaching days aren't a normal day at these curbs, so they
are left out of every pattern (weekdays only; the grid has no weekends):

| Days | What |
|---|---|
| 25 May | Memorial Day |
| 19 Jun | Juneteenth |
| 3 Jul | Independence Day (observed) |
| 7 Sep | Labor Day |
| 8–9 Oct | Fall recess |
| 11 Nov | Veterans Day |
| 25–27 Nov | Thanksgiving |
| 7–8 Dec | Study days |
| 9–16 Dec | Final exams |
| 17 Dec – 8 Jan | Winter recess (spring classes begin 11 Jan 2027) |
| 18 Jan | Martin Luther King Jr. Day |
| 15 Feb | Presidents' Day |
| 15–19 Mar | Spring recess |

Term dates are from [USC's academic calendar](https://usc.edu/academic-calendar/).
The list lives in `NOT_NORMAL` at the top of `tools/build_data.py`.

## Street cleaning

On 36th St, parking is banned for street cleaning from 12 to 2 pm:

| Side | Spaces | When |
|---|---:|---|
| North | 6 | 1st and 3rd Wednesday of the month |
| South | 5 | 1st and 3rd Thursday of the month |

A space you may not park in is not a free space. So during those hours these
spaces count as taken, whatever their sensors say, both in the grid and in
"free right now" (which also says how many are closed). The stretch's free
count is then the open side's share free × the open side's spaces.

Before 26 December 2026 the grid counted them by their sensors, and many read
empty: on the cleaning days in September and October about two thirds of the
north side and half of the south side sat vacant during the ban. Counting them
as taken lowered Fall 2026's 12–2 cells on 36th St from about 4.3 to 2.4 spaces
free on Wednesdays and from 2.6 to 1.4 on Thursdays. No other cell changed.

Each of those cells is still an average over every Wednesday or Thursday in the
term, 7 of 13 of which were cleaning days in Fall 2026. On a cleaning day expect
fewer than the cell says, and on the others more.

The schedule is StreetsLA's posted sweeping route (10P148), matched to each side
of the block by [USC Street Parking](https://citina.github.io/la-streets/) from
where the sweeping tickets are written. LADOT enforces the ban only in the weeks
the sweeper comes, so the other weeks are left as the sensors read. The Vermont
blocks have no sweeping schedule there (one sweeping ticket in all), so nothing
is changed on Vermont. The list lives in `tools/no_parking.json`.

---

## The detail

### The sweep

A *stretch* (a "place" on the page) is a group of neighbouring spaces you'd
drive as one: the 65 on Vermont from 36th Street down to 37th Drive, and the 11
on 36th Street west of Vermont. `tools/places.json` lists them; they are picked
on the page's Basis map.
For each, `tools/build_data.py` merges all its spaces' events in time order and
walks through them, keeping a running count of spaces **known** and spaces
**vacant**. Each stretch of time in which nothing changes is split at the
half-hour boundaries and added to its cell, day by day, as four sums:

| Sum | What is added |
|---|---|
| observed seconds | the duration |
| vacant space-seconds | vacant spaces × duration |
| known space-seconds | known spaces × duration |
| empty seconds | the duration, if no known space is vacant |

Then, for each weekday and half hour:

- **share free** = vacant space-seconds ÷ known space-seconds
- **mean spaces free** = share free × spaces in the stretch
- **none free** = empty seconds ÷ observed seconds

### Known and unknown

A space is unknown before its first event, and after **72 hours** without one.
Otherwise its last reported state stands.

- **Why divide by known space-seconds, not by time.** A space we can't see is
  not a taken one. Dividing by time would silently count every unseen space as
  occupied, which is exactly the flaw fixed on 11 September (below).
- **Why 72 hours.** Silence usually just means nothing changed: a space can sit
  vacant from Friday evening to Monday, and that is real, known state. But a dead
  or stuck sensor also goes silent while its last word stands forever. In summer
  two did, both on the 3601 Vermont block: C127 (15 events in seven weeks, and
  still "occupied" in every September check) and C145 (silent from 30 May to the
  end of June). Seventy-two hours keeps a whole weekend and still drops a stuck
  sensor after three days; 96 hours or a week give nearly the same numbers.
- **At least 80% known.** A stretch of time counts only while at least 80% of the
  stretch's sensors are known: 9 of 11 on 36th Street, 52 of 65 on Vermont. Below
  that, a few sensors would be standing in for the whole block. In the summer
  data this removes only 12 May, installation day, when the sensors came online
  through the morning.
- **One consequence.** With 80–99% of sensors known, "none free" means no *known*
  space was free; one we couldn't see might have been. It can only overstate
  "none free", and only slightly.

### Our own checks

The live feed gives each space's current state, not a log of changes, so our
checks are snapshots. Each is held forward until the next one, for at most 10
minutes, so a missed check becomes unobserved time rather than being papered
over. A state LADOT marks as over 24 hours old, or a missing one, counts as
unknown. (The 72-hour rule can't apply: a snapshot doesn't say how far past 24
hours a state is. About 2% of checked states are affected, and the archive
replaces the checks anyway.) The 80% rule and the days left out apply to checks
too. Why checks are stored as snapshots rather than as a log of changes is in
the README.

**When a place grows.** A check made before some of a place's spaces were
collected has nothing for them, so it fails the 80% rule for the whole place.
Rather than leave those half hours blank, each is kept as a *stand-in* measured
over just the spaces the check had: Vermont's checks from 10 to 15 September
cover the 44 spaces tracked before it grew to 65. The page marks a stand-in with
a corner dot and a note, and never mixes it with whole-place data. A half hour's
stand-in is dropped as soon as that half hour has any whole-place data, and the
archive replaces checks outright. A stand-in understates what's free on the
whole stretch if the new spaces are emptier, as Vermont's were in summer.

### How close the checks come

September's and October's archives arrived while the checks were still running,
so for 31 teaching days (16 September – 30 October 2026) both exist and can be
compared half hour by half hour. Earlier checks didn't cover all of Vermont.

| Checks minus archive | Vermont (65) | 36th St (11) |
|---|---|---|
| Average over every half hour | +1.3 spaces | +0.15 |
| Typical gap, one half hour on one day | 1.8 | 0.7 |
| Days the checks read higher | 28 of 31 | 16 of 31 |
| 11:00 am–1:30 pm, without 26 October | +1.25, on about 9 free | +0.4, on about 4 free |

So the checks **overstate what's free on Vermont by about one space**, most at
midday, when the fewest are free. Checking every five minutes is not the cause:
at that pace sampling error is a fraction of a space and leans neither way.

**The cause is the live feed.** Space by space, a check agrees with the archive
about 94% of the time, and the feed runs a minute or two behind. Most of the
rest is not timing: three quarters of the disagreement sits in stretches of 15
minutes or more, and over half in stretches of an hour or more, where the
archive holds a change the live feed never showed. On 5 October the archive has
a car arriving in space C967 at 6:56 am and leaving at 4:30 pm; the live feed
showed that space vacant in every check that day. The feed keeps the old state
until the space's next change, or until it corrects itself hours later with no
new event at all. At busy hours most spaces are taken, so a stale state is more
often a wrong "vacant" than a wrong "occupied", and the errors don't cancel.

**The feed can also fall behind wholesale.** On Monday 26 October it lagged all
morning: at 11:30 the checks showed 34 free on Vermont and the archive 8. It had
caught up by 2:30 pm. Nothing in a check shows this as it happens.

Two consequences:

- Days that still rest on checks read about a space high on Vermont, and their
  half hours dip a little when the archive replaces them. When this was
  measured, 21 of the term's 68 days were on checks (2 November – 4 December,
  until November's and December's archives arrive): about 0.3 of a space across
  the Vermont grid and at most 0.5 in any cell; on 36th St, under 0.2.
- "Free right now" at the top of the page reads the same live feed, so it can
  count a space that has in fact been taken.

### What's stored

Each cell in `docs/data.json` is

```
[observed_seconds, vacant_space_seconds, empty_seconds, days, known_space_seconds]
```

as `cell_format` says. Mean free = `cell[1] / cell[4] × n_spaces`; none free =
`cell[2] / cell[0]`. The known field comes last so a page cached from before it
existed still reads the first four. `stale_hours`, `min_known` and
`excluded_days` record the rules the file was built with. A stand-in's cells are
keyed by the place and the spaces it counts (`vermont~44|dow|slot`), and the
place lists them under `stand_ins` with the last day they cover.

`tools/archive_cells.json` keeps the archive's sums per extract file and per
day, stamped with the grid (window and cell length) and the method (stale hours,
minimum known share). Holidays and periods are applied when the days are summed,
so changing either needs no recompute. Changing the grid or the method does, and
the build stops with a message rather than mix two.

### What changed on 11 September 2026

Before then, mean free was vacant space-seconds ÷ *time*, a sensor was dropped
after 24 hours of silence, and holidays counted as ordinary days. Dropped
sensors were therefore counted as occupied. On Memorial Day the log knew every
space all day (most had sat vacant since the weekend), but after 24 hours 98% had
dropped out, and Vermont that Monday read about one free. The stuck sensors
pulled Vermont down every day.

Rebuilt on the same data: summer Tuesday 10:00 on Vermont went from 13.7 to
15.4 free; summer Monday mornings no longer show "none free 14% of the time"
(that was all Memorial Day); 36th Street moved by at most 0.4 anywhere; the fall
grid by at most 0.8, with "none free" unchanged.
