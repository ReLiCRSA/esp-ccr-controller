# Review — findings, fixes, and what is still open

**This is the single source of truth for review findings and open items.** It replaces
the five per-batch review documents (`REVIEW_BATCH_A…E_2026-11-27.md`), which were
consolidated into this file on 2026-11-27 and removed. If you are looking for a finding
from the 2026-11-27 review, it is here; if you are looking for the *sequence* in which
they were fixed, §2 has that, and the commits have the rest.

Three things about this document are deliberate, and ignoring them is how it goes stale:

* **§1 is the only open list.** An item that stops being open stops being in §1 — it
  moves to §4 — closed without a fix, or closed by a decision not to fix, with the reason
  and the anchor that keeps it closed — or to §5, where the finding or the claim itself
  turned out to be wrong. Anything in §1 is
  something to do.
* **Every claim states what it was measured against, and re-verification is recorded
  next to the claim, not in a new document.** Several findings in here were corrected
  after they were written, by checking the claim instead of trusting the earlier line.
  §5 keeps those corrections visible on purpose.
* **An open item needs an anchor: a named test, tool or bench leg that shows it is
  open, and when it has been done.** A line in a doc is a claim; the anchor is the
  evidence. §1 gives the anchor for every item.

**Start at §1.**


---

## 0. How to work from this document

The review was one pass over the firmware (2026-11-27) that produced findings labelled
**M-2, M-3, m-1, m-2, m-4 and N1**, plus the further items that review produced, which
the rounds have named by subject. Five rounds of fixing them followed, each on a real
bench. Each
round is kept in §2 as its own section, with the commit range and gate counts it left
behind; the findings themselves are in §3. What changed across rounds is recorded once,
in §8, rather than left to be inferred from the sections.

Two conventions that make the rest of this readable:

* A finding's section ends with what **witnesses** the fix — a test name, a tool, a
  bench leg — and with what is **still not proven** about it. "Fixed" never means
  "settled"; the residuals feed §1.
* Numbers are quoted with where and when they came from. A count without a date is a
  guess.

**Re-verify before citing.** This rule is not decoration; three times in this record a
line that had been written down was false by the time it was read:

* Round E's open list repeated Round A's flag-label residual ("nothing tests that the
doc table and the JS array agree") and it was **wrong when written** — Round D had
landed `test/test_flaglabels` the same day, which parses all four vocabularies. Found by
grepping for the test instead of trusting the line; §5 keeps the correction.
* Round A's residual 4 said the warm-up extraction "was implemented but did not survive
concurrent edits", i.e. a coverage gap. What was actually on disk was worse than
untested: the extracted code wrapped after ~24.9 days and made the gate refuse forever.
Round E item 4.
* Round A's residual 1 said "3 s is now real" and "the trip is **not measured on
hardware**". The first half was a claim about a Kconfig symbol that does not exist on
this toolchain, and the second half was still true a day later. Round D item 1 measured
it at 3011–3061 ms and corrected the mechanism.

The rule: **the doc records what was verified and how; a line written yesterday can be
false today, so check it before you cite it as evidence or treat it as an open item.**


---

## 1. Open items

In the order I would take them. Each entry says what is missing, why it matters, and
what would close it. Nothing here is a style preference: every entry is either a claim
the repo makes that it cannot yet witness, or a gap where a number that cannot be
believed reaches a decision.

### P1 — the battery sense path: firmware refuses it (2026-11-27), bench metered it and the path around it (2026-11-30); the load leg ran and **CLOSED 2026-12-10** — it opened §1 P30 instead

The bench drove the `vbat` reading to a value no pack could produce, and no check in the
firmware noticed. It is the only open item that changes a dive-blocking decision, and
the only one this bench *demonstrated live* rather than reasoned about.

**Status as of 2026-11-27: the firmware half is closed.** A reading that cannot be this
project's pack now raises `BIT_BATTERY`, refuses the pre-dive BATTERY step, and says so on
the console. What is **still open is the bench half** — the divider has never been metered,
`VBAT_CAL` has never been trimmed, and no acceptance leg compares `vbat=` to a meter. The
evidence below stays exactly as recorded, because it is what the fix was written against.

**The chemistry fix is now on metal (flashed 2026-11-28, this bench).** The board reports
its own migration: `settings: NVS VBAT_MIN="10.500" refused (out of range) - the registry
default for that key is used instead`, then `settings: 35 keys from NVS`. HB went from
`vbat=4.92 batlow=1` to **`vbat=3.62…3.65 batlow=0 al=0x0000`** across seven beats, and the
handset readout on the same bench showed `batt 3.64 V` with no battery marker on screen
(it had shown `FLAGS MAJOR BATT` before). Note the shape of that number: it jitters in the
last digit, where `34.71` was dead flat across six beats — so this boot is not the pinned
pad, and the pinned-pad condition remains something the bench has produced once and not
yet re-produced under a meter. Still open, unchanged: metering the divider. The other
half of that sentence — that the refused 10.5 is **not written back**, so the board refuses
it every boot — was right about this board's history and wrong as a rule: corrected
2026-11-28, §5. `load()` really does not write back, but `Store::save` rewrites **every**
key from the in-force registry, so the stale string survives only until the next settings
write of **any** key.

**That refusal sentence became a graded leg on 2026-11-28, and it grades the part the
sentence is really claiming.** The boot line alone proves only that the firmware *said*
something: a board that prints the refusal and **still runs the refused number** passes
every check the harness had, and so does one that accepts the stale value in silence and
prints nothing. The acceptance matrix now reads the key back (`GET VBAT_MIN`) and joins
three answers taken seconds apart — the boot's refusal, the key's band and default from
the board's own `GET SCHEMA`, and the live value — so "the registry default is used
instead" is a compared fact, not a quoted one. No number is copied into the tool: the
band and the default come off the same schema row, which keeps this join board-to-board.
Eight host fixtures, each proven to be able to fail: refuse-and-still-run, refuse-and-run
-something-that-is-neither, the sentence losing its tail (the half that says what runs
instead), a refusal naming a key absent from the published table, acceptance in silence
with an out-of-band value live, and a refused key never read back — plus the honest boot
and a genuinely clean NVS, which must stay green. Wiring is graded too: a selftest case
fails if no acceptance run reaches the grader, because a check that exists and never runs
is this bench's oldest failure mode. Fixing the leg also exposed a window bug in the
matrix itself: `GET SCHEMA` answers one line per key (36), and first-match semantics
stopped after the first `K,` row and let the other 35 smear into the next check's window —
the same amputation `GET *` had and was fixed for. **Driven on metal 2026-11-28**, over the
new S3 bench bridge (`--handset /dev/ttyACM1`), in both of its states. Clean NVS: the join
ran inside the first full battery — **181 checks, 0 failures** with the pack plugged in, so
the BATTERY step ran (`logs/accept_20261128_185837_*`) — where the phase contributes its
two always-on checks and nothing else. Refusal NVS: seeded deliberately, since this bench's
flash is clean (`SET VBAT_MIN=4.400` inside the real band, a temporary build with
`VBAT_CELL_RANGE_MAX_V 4.30f` — bench seed, reverted, never committed), which makes the boot
refuse a stored value and puts the five refusal-specific checks on real numbers —
**123 checks, 0 failures** (`logs/accept_20261128_nvs_migration_seed_123p_0f.log`), against
**118** for the same matrix clean afterwards
(`logs/accept_20261128_after_seed_clean_118p_0f.log`). Driving the matrix is what found the
two defects §2 names: its own family drain livelocked on the live 2 Hz stream, and `M,`'s
pulse total charged the dive with the pre-dive test's pulses.

What was seen, on the bench, 2026-11-27:

| observation | value |
|---|---|
| HB reported | `vbat=34.71` |
| the same reading, six heartbeat beats running | **identical to the last digit** |
| implied voltage at GPIO35 (`34.71 / VBAT_DIVIDER_RATIO 11.0`) | **3155 mV** |
| ESP32 ADC1 at 11 dB, usable top | ~3.1–3.3 V |
| ESP32 ADC pin absolute maximum | VDD + 0.3 ≈ 3.6 V |
| what a working 100 k/10 k divider with 5 V on its input should give | 455 mV at the pin → HB `vbat=5.00` |

A divider reading jitters in the last digit; a reading dead flat across six beats is a
pinned input. So the 5 V feed is reaching the sense pad essentially unattenuated, and
`34.71` is the pad's clamp multiplied by 11 — not a measurement, and not even the
saturating value of the divider (that would read 55.0).

The sense path has also never been witnessed at all:

| evidence | what it shows |
|---|---|
| `grep vbatMax\|VBAT_MAX\|batValid\|senseValid` over `src/ include/ test/` | **no upper bound, no range check, no validity flag — anywhere** (measured 2026-11-27, before the fix; `VBAT_IMPLAUSIBLE_V` and `Battery::implausible()` now exist, so re-run this grep before quoting the row) |
| `tools/hw_accept.py` `HB_RE` (the heartbeat contract parser) | parses `vbat=` for **shape only**; no leg of any acceptance run ever checks its value |
| BENCH.md C3-c | the battery item is still `- [ ]` — "HB `vbat=` within 0.1 V of a meter at three loads" has never been done on this bench |
| every `vbat=` in every log this project has produced | 8992 beats in `logs/soak_20261122_094738.log`: **1.56–2.10 V**, 249 distinct values, noise everywhere. 6 beats out of 8992 exceeded 4.5 V, longest run 2, each beside an `i2cerr`/`rec` bump. All-time maximum before today: **8.94 V**, a single beat |

A 10 k bottom leg to ground would hold a floating pin near 0 V and stable; 1.56–2.10 V
drifting everywhere is a floating input. Today is the first time anything has been
driven onto that net.

Why it mattered — the three places that consume it, each with the whole test it made **when this was measured** (line numbers and tests as they now stand, after the fix):

| site | the test it made then | the test it makes now |
|---|---|---|
| `src/control/alarms.cpp:102` | `evaluate(BIT_BATTERY, in.vbat < cfg_.vbatMin, …)` — nothing else | `in.vbat < cfg_.vbatMin \|\| in.vbat > cfg_.vbatMax` — the ceiling raises the same marker, because "do not trust this pack" is the word a diver can act on either way |
| `src/control/predive.cpp:161` | `if (in.vbat >= cfg_.vbatMin) { advance(S_BATTERY); }` — the dive-blocking gate | floor, then ceiling, then — series packs only — the two halves must agree; an unwired midpoint refuses |
| `src/main.cpp:910` | `sd.vbat = g_battery.volts();` — straight into the dive snapshot, and from there to `T,` (`:1029`) and the dive row (`:1342`) | unchanged, and deliberately so: the dive file records the number, and the alarm/pre-dive verdicts are the places that act on it |

So the pinned pad produced `batlow=0`, **passed the dive-blocking battery step on a 5 V
feed**, and would have stored 34.71 V as that dive's pack voltage. `stale=` is
`g_ads.anyStale(now)` (`main.cpp:413`) — the cell ADC — and says nothing about the battery
ADC, so `batlow=` is the only battery verdict the heartbeat carries. A saturated sense input and a
healthy pack are no longer indistinguishable to this firmware — `Battery::implausible()`
(`src/sensors/battery.h`) and `VBAT_IMPLAUSIBLE_V` (`include/config/defaults.h`) exist, HB's
`batlow=` answers yes for either fault, and the console says which one it is
(`battery: sense IMPLAUSIBLE: … V cannot be a 1-cell pack of this chemistry`).

**Closed on 2026-11-27 (item 2 of the list below), and how to re-check it:**
`include/config/defaults.h` now holds the chemistry as one number — `VBAT_CELLS` (1),
`VBAT_CELL_MIN_V` (3.40 V), `VBAT_CELL_IMPLAUSIBLE_V` (4.60 V) — and every threshold is
derived from it, including the `VBAT_MIN` settings band (`VBAT_RANGE_MIN_V`…`VBAT_RANGE_MAX_V`).
The band being chemistry-shaped is also the migration: `nvs_store` range-checks what it
loads, so the 10.5 V sitting in this board's NVS falls back to 3.40 V on the next boot
instead of outliving the change. That was not a hypothetical: at 10.5 V a charged 3.7 V
pack failed the pre-dive BATTERY step **permanently**, which is why `AUTO` never unlocked
and §1 P5 stayed blocked. The witness that the derivation holds: changing that one line to
`2` reddens exactly the two settings-table legs — the published contract band in
§6 of `docs/HANDSET_PROTOCOL.md` moves with the chemistry, and the new settings-table
join says so by key name — and with that one doc row updated the same tree gives
448/448 native and 896/896 across both levels with a clean `env:esp32` link. Run
2026-11-27, in both directions — and mutating any of the three rules reddens exactly its own test leg.

**The bench half was metered on 2026-11-30, and the fault is not the one this item
expected.** The divider is right and the conversion is wrong by a constant.

Resistances first, board powered off, at the pack input pads and the GPIO35 pad:
**100.1 k** input→pad, **10.0 k** pad→GND, 110 k input→GND — ratio **11.01** against the
11.0 `defaults.h` multiplies by. Then, powered, a meter at the pin while HB answered:
4.62 V at the input and **424 mV** at the pin, which is a path ratio of 10.90. The copper
is not the fault. (The bottom leg *is* the GPIO35 pad, so a meter on that pad and the ADC
cannot disagree at the same instant; an earlier 422 mV reading came through a loose GPIO35
wire and is not evidence.)

Then four points, each a multimeter paired with a 30 s window of HB beats, produced by
clipping known resistors across the divider legs so the pin lands at a known place without
touching the supply:

| clip | pin metered | pin implied by `vbat=` | error at the pin |
|---|---|---|---|
| 10 k across the bottom leg | 221.0 mV | 241.8 mV | +20.8 mV |
| 47 k across the bottom leg | 353.0 mV | 374.5 mV | +21.5 mV |
| bare divider | 422.0 mV | 440.9 mV | +18.9 mV |
| 47 k across the top leg | 1114.0 mV | 1136.8 mV | +22.8 mV |

`--vbat-fit` over those four: 893 mV of span, **worst residual 1.8 mV**, so a straight
line describes them, and the line is **offset +19.6 mV, gain +0.9 mV at the floor**. In
pack volts that is **+0.25 V at every voltage the pack occupies** — not a percentage. That
single fact decides the fix, and it killed the two obvious ones:

* **A `VBAT_CAL` trim is refused by the tool**, not by opinion. `--vbat-fit` prints
  `no VBAT_CAL is writable from this data`, because a ratio tuned at 1114 mV leaves the
  offset intact at 309 mV — the same +0.25 V, i.e. P1 re-created with a better instrument
  pointed at it. `VBAT_CAL` stays `1.00f`, and the line in `defaults.h` now says *do not
  trim* and why.
* **The ADC range was never chosen.** The pin had run on the Arduino core's default 11 dB
  since nothing ever called `analogSetPinAttenuation`. Same four clips at each range:
  **11 dB +27.0 mV, 6 dB +19.6 mV** (12 dB→6 dB removed a third of it). So `setup()` now
  sets the range explicitly, the boot banner prints it
  (`sense: pack ADC on GPIO35, attenuation enum 2 (0=0dB 1=2.5dB 2=6dB 3=11dB)`), and
  `env:esp32_adatten` restores 11 dB for A/B. A 1S pack puts 240–420 mV on this pin; 11 dB's
  trustworthy region starts above that. 6 dB's linear region ends near 1.45 V, well above
  the 418 mV the implausible ceiling sits at, so a divider that falls open still reads out
  of band instead of clipping into a pass.

The residue is carried by the **threshold**, and the reading is left wrong on purpose:
`VBAT_CELL_MIN_V = VBAT_CELL_TRUE_MIN_V (3.40) + VBAT_SENSE_OPTIMISM_V (0.25) = 3.65`,
rounded up so what is left over fails closed. The floor is two named terms in the header
and `--vbat-fit` grades that in both directions — `the floor absorbs the metered error
(0.25 V needed, 0.25 V absorbed)` and `the floor does not absorb far more than measured
(+0.00 V over)`. A header that *declares* the optimism and never adds it is a refusal, not
a pass. Consequences stated where they are read: `vbat=` is ~0.25 V optimistic, written
into `docs/HANDSET_PROTOCOL.md` §6 so a handset that shows pack volts says so; the
ceiling is deliberately left uncorrected, so it fires at a true 4.35 V, above what a 1S
cell reaches. And the number that matters for a diver: before this, the 3.40 V floor let
through a pack that was truly **3.15 V**.

**The cell-connection question (L3) closed the moment a real pack went on the node, also
2026-11-30.** One 3.7 V Li-ion, metered at three places while HB answered:

| meter point | reading |
|---|---|
| cell terminals | 3.80 V |
| board pack input pads | **3.85 V** |
| GPIO35 pad | **353 mV** |
| HB itself | median **4.07 V**, `batlow=0`, `al=0x0000`; the handset's `T,` row ends `FLAGS0x00,4.07` |

The input reads *at* the cell terminal — a series element cannot do that — and the two
meters together bracket the whole path: **3.85 / 0.353 = 10.91** against the header's
11.00, so `pack input − pin × ratio = −0.03 V`. A diode would appear there as a **positive**
remainder (a silicon junction ~0.7 V, a Schottky ~0.3 V); the bound this pair puts on one is
**0.03 V**, an order of magnitude below either. So nothing is dropping voltage between the
cell and the divider, and the +0.25 V stays where the fit put it: the ADC conversion, not
the copper. `--vbat-fit` grades that as a check rather than leaving it as prose
(`nothing measurable sits between the pack and the divider`), and it only joins an
input-side point to a pin-side point whose HB median agrees within the tolerance — a 12 V
clip and a 4 V pin reading joined by arithmetic would print a path ratio that describes
nothing, which is the trap this check exists to catch.

Two things came free with that pair. The bare pack puts **353 mV** on the pin, exactly where
the 47 k bottom-clip put it — two unrelated ways of reaching the same node voltage, which
retroactively validates the clip method. And the fit over **six** points, clips *and* the
pack, is still one straight line: residual 2.7 mV, offset +18.4 mV at the pin, **0.25 V
needed at the pack, 0.25 V absorbed** by the floor. The header's 11.00 sits between the
in-circuit path ratio (10.91) and the off-board resistance ratio (11.01); that 1 % spread is
meter-and-lead territory and is already carried inside the fit's gain term (+1.2 mV at the
floor). The direction of the whole correction is now witnessed instead of argued: a pack
that is truly 3.85 V passes, and the gate trips at a true **3.40 V**, which is what the
chemistry item asked for — the old floor tripped at a true 3.15 V.

Still open — one item, and it needs a part this bench does not have: **the C3-c load leg**
(HB `vbat=` against a meter at idle, under injection pulses, and under a sustained load).
Idle on a real pack is done. The other two need a resistive load, because HB's `vbat=` is a
median-of-8 fed by a sample burst every ~3 s and a few hundred milliseconds of valve current
is smoothed out of the number — measured, not assumed: `MANUAL` with `sp=0.400` against air
0.217, and `TEST CELLS`, both left HB flat at 4.07–4.10 V. A power resistor across the pack
input (≈10 Ω, ≥2 W) arrives tomorrow. Until then the **sag case is unmeasured**, and the
0.25 V the floor absorbs is metered at idle only.

**2026-12-10 CLOSED — the load leg ran, and it reddened the grader before it
reddened the board.** Three metered points on the pack-input node (`--probe input`,
image tag `ship-f4c9813a`, points in `logs/vbat_points.jsonl`, windows
`logs/vbat_meter_20261210_*`, full section in BENCH.md):

- **idle** (meter 3.81): all rows PASS, exit 0 — node still across 6+ beats, HB
  optimistic by the declared residue, marker and alarm word follow the meter.
- **sustained load** (10 Ω power resistor across the pads, meter 3.55): HB settled
  at **3.80/3.81 over 12 beats (spread 0.01)** — the meter's truth plus the declared
  +0.25, residue ≤ 0.02, the agreement row PASS. **HB tracks a sustained load**; the
  2026-11-30 "smoothed out" concern applies to transients, not to load states. The
  stillness row reddened because the clip straddled the window start, and the part
  ran hot (1.26 W) and was cut short — the owner ruled the partial window the
  witness and closed the point rather than re-running a hot resistor. Recorded as
  `loaded-res10-clean`.
- **valve-pulse load** (`CHECK`'s FIRE pulses fired *inside* a 120 s window, the
  window's own log carrying the fire-witness line): HB median **4.03** (worst beat
  3.89) while the meter during clicks reads **≈2.90 and will not hold steady** — a
  real **>1.1 V transient** at the coil's moments, below the chemistry floor in the
  reported frame (2.90+0.25 = 3.15 < 3.65 → true floor territory), and **no beat
  ever carries the battery bit**. That is not a pairing artifact: it is a phenomenon
  about what `vbat=` can and cannot see, and it is split out as its own filed
  finding, **§1 P30** — closing P1 does not absorb it.

And the instrument finding the leg surfaced: `hw_accept`'s band verdict compared the
**raw meter** against the **reported-frame band** — so an honest true 3.55 V point
was *demanded* to alarm, when the shipped design trips at a true 3.40 V (floor
3.65 = 3.40 + 0.25, the 2026-11-30 ruling). A never-exercised branch: the
2026-11-30 points never went below band in raw frame. Fixed (meter's truth enters
the band through the declared correction: `pred = meter + optimism`), three fixtures
added (in-band loaded point green; true 3.10 demanded and green when spoken; silent
board at 3.10 reddens both rows), three mutations reddened by name (raw-frame
restore, sign flip, hiding a real crossing), restores byte-identical; today
**`hw_accept.py --selftest` 375 checks, exit 0**. The pulse-window marker/alarm reds
stand under the corrected frame — the fix silenced only the false red on the
sustained-load point.

Net C3-c state: **idle and sustained loads agree with the meter within the declared
optimism**; the pulse-load point cannot be paired because no steady meter reading
exists under clicks — named, split to P30, not hidden. Bench side-note: this pack
(3.81 rest, ~2.90 under clicks, further drained during the leg) is visibly soft —
material for P9's owed low-pack-margin leg, not a firmware state.

The instrument that produced all of the above is graded both ways: **291 host cases, exit
0**, and **26 of 26 mutations caught** (`logs/p1_mutation_20261130.log`), including "the
floor declares the optimism but never adds it", "the fit stops checking that the floor
absorbs what it measured", "the fit stops checking that the floor was not pushed up beyond
the measurement", "points from two firmware images get averaged into one line" (the ADC
range is *compiled in*, so a point from each side of a flash is a different conversion
wearing the same constants), "the sense-path bracket is dropped (a diode becomes invisible
to the fit)", and "the path check stops pairing by node".

**What the floor does when the reading leaves the band is now witnessed on metal, in one
boot.** `tools/bench_blindhalf_episode.py` records the console and the handset's `GET T`
row in the same window and refuses to call the item witnessed unless ONE log holds: HB
out of band with `batlow=1 al=0x0010`, a published `T,` row carrying `FLAGS0x10`, the
`battery: sense IMPLAUSIBLE: …` sentence, the different `back inside the plausible band`
sentence, and no restart marker or `smp=` rewind between the two sentences. That log
exists — `logs/p1_blindhalf_20261130_episode2.log`, boot epoch smp 16297→18049, 116 wire
rows at bit 4, 517 without — and the tool exits 0 on it. The grader itself is graded: 9
fixtures each deleting one requirement, and 6 of 6 mutations of the grader caught
(`logs/p1_blindhalf_20261130_mutation.log`, exit 0). The
clause that stays host-tested only is the **pre-dive BATTERY step refusing**, and the
reason is structural, not a missing wire: `predive.h` aborts on the first failure and
this bench's pre-dive always dies at the SOLENOID step, so the BATTERY step never runs.
BENCH.md's battery item carries the table and the same carve-out.

**The same day, re-witnessing the chemistry item's at-2 leg caught this item's failure
class inside a test.** The claim "`pio test` green at `VBAT_CELLS` 1 and 2" was true on
2026-11-27/28 and no longer true on the tree the optimism term landed into:
`test_the_floor_carries_the_metered_sense_optimism` fed **cell** volts into `pinMv()`,
which takes **pack** volts — identical scales at one cell, so the fixture was silently
1S-only, and at 2S its "full cell plus optimism" is a nearly-dead pack below a 7.30 V
floor. Fixed `× VBAT_CELLS` (numerically identical at 1), and the leg now reads: at 2,
the only cases that move are the two `test_settings` legs grading the published
`HANDSET_PROTOCOL.md` §6 `VBAT_MIN` row — which is the point, since the row is a pack
number for the build that ships it. Re-witnessed in both directions: 505/505 native +
505/505 native_o2 at 2 with the §6 row re-published for that build, 1010/1010 at 1.
BENCH.md's chemistry item carries the four-row witness table.

Note the knock-on: §1 P5 (the non-vacuous pulse witness) is blocked by *this*, not by an
absent pack — and it was blocked by the floor itself until 2026-11-27, because 10.5 V
refused every pre-dive on a 3.7 V pack whether the sense path worked or not.


### P2 — flash contention mid-dive, from the web export only — **closed as a policy, 2026-11-28**

The handset half of this was already closed (Round E item 3): `LOG EXPORT` is
refused mid-dive, witnessed on metal both ways. `/dive/N.csv` was the open half:
it read the flash during a dive and **had never been measured in a dive** — every
storm this repo has (`tools/web_storm.py`, 4/8/16/24 clients, BENCH.md's table)
ran at the surface, where the control cycle held at 4–9 ms. The highest `worst=`
anywhere in the repo's logs is **505 ms**, also at the surface and from a
different cause (P3). *(Superseded 2026-12-04: this bench has since metered
**751 ms**, now the anchor in `hw_accept.MEASURED_WORST_RECORD_MS`, and §1 P22's
cycleprobe attributes the class behind it to ControlTask's own LittleFS commits.
Neither number is mid-dive, so this item's finding and its policy are untouched.)*

Driving the measurement found out why nobody had it, and then found the number was
almost unmeasurable rather than unmeasurable. `DIVE START` takes the AP down
(`cmd_router.cpp::startDive` — `wifiOn_ = false`, restored at DIVE END only if the
diver had it on) and `WIFI ON` is itself refused mid-dive, so the only client that
can ask is one that was associated at the dive edge, and only for the time it takes
the radio action to land. Measured, 2026-11-28: the request is answered inside a
window of roughly **0.3 s** after the dive edge (`409` at +146, +251 and +309 ms),
and the AP has stopped answering by **+710 ms**
(`logs/webprobe_exportlock_20261128_run4.log`). A whole-dive read that has to
stream tens of kilobytes cannot complete in that window, so a `worst=` sample from a
mid-dive export is not something this bench can produce on purpose — and every
storm row in BENCH.md is a surface storm.

The decision taken in place of the number, in the same shape that closed the
handset half: **the web route is dive-locked too** — `409` with the body
`export locked in dive`, the same words as the handset's `ERR export locked in
dive`, one header owning both (`src/comms/export_lock.h`). The exposure was narrow,
but it was **bounded only by a radio policy three modules away** — one that never
claimed to be guarding the dive file, whose `WIFI OFF DEPTH` latch is a user
setting, and whose teardown lands asynchronously. That is not a safety boundary.
The configuration is now unreachable by policy **at the route**.

**Witnessed where.** Metal: `tools/web_probe.py --handset <port> --dive-cycle
--export-lock` grades four claims — a closed dive downloads (200, 8 rows), an open
dive refuses (three 409s inside the window), the refusal carries the handset's
sentence, read out of `export_lock.h` rather than retyped in the tool, and the dive
closes and the export works again. A run that catches no window reports itself not
evaluated; it is not a pass. Host: `test/test_exportlock` (6 cases) grades the
rule, the shared vocabulary, the refuse-before-you-allocate ordering, and that
neither caller re-types the sentence; `logs/exportlock_mutation_20261128.log` names
the eleven mutations and what each reddened (one of them, round 2's M2, mutated
nothing and the log says so — round 3 re-measured it in the right direction).


### P3 — driving the control cycle toward the watchdog: measured as far as a bench can reach (2026-11-28)

Round D measured the detector. `esp_task_wdt_init(3, true)` at `src/main.cpp:1627` asks
for 3000 ms and the measured expiry is **3011–3061 ms** (3061/3011 with SensorTask
subscribed alone, 3059/3019 with all four — `logs/twdt_measure_1.log` and
`twdt_mask_1.log` hold those probe lines; the second attempt's
`twdt_measure_2.log` logged zero bytes and was deleted under the owner's 2026-12-06
D5 hygiene ruling, contributing nothing to the measurement). The SDK's own `CONFIG_ESP_TASK_WDT_TIMEOUT_S 5`
decides nothing, because nothing in the linked image initialises the watchdog before that
call, and `CONFIG_ESP_TASK_WDT_INIT` is a macro this SDK never reads. And it **subscribes
no idle task at all** — the review's premise that a hogged core trips the watchdog through
a CPU0 idle subscription describes machinery this build does not run, so the watchdog
watches exactly the tasks that register. **(Corrected 2026-12-09, falsified by a live
witness: §1 P29's crash banner names `IDLE0 (CPU 0)` un-fed — the TWDT DOES subscribe
the CPU0 idle task on this build, and the very machinery this sentence called absent is
now the first witnessed crash mechanism of a hogged core 0. The round's own §D line —
"a web response that monopolises core 0 for >3 s will panic-reset into SAFE" — was the
accurate one.)**

What has not been done is driving the control cycle *toward* that number on purpose.
`worst=` is graded at 800 ms and the supervisor reboots at `TASK_STALL_CONTROL_MS = 1500`
ms (`include/config/defaults.h:223`, enforced at `src/main.cpp:1524` and `:1543` — the
citation this entry carried, `src/main.cpp:1373`, had drifted and pointed at a comment).
Across the 639 `worst=` samples this repo keeps, the maximum is
**505 ms** — a `CAL AIR` leg, `logs/accept_20261127_122109_watch.log`; the previous
maximum was 457 ms — and quiet benches beat at 4–300 ms while the storm configurations sit
at 4–9 ms. So the trip time is known, the largest cycle ever observed is known, and the
gap between them has never been pushed on purpose.

**The 800-versus-1500 choice is now an executable, not a comment (2026-11-28).** It was
three numbers in two files: the constant in `tools/hw_accept.py`, the define in
`defaults.h`, and a third literal `1500` inside the bench check's own words. That last
copy is gone — `grade_watch` now prints the budget **it read out of `defaults.h`** at
import time, and `hw_accept.py --selftest`'s stall-budget cases pin the relationship in
both directions: a grade at or above the reboot budget reddens (a board would reboot
before the console said anything), a grade below 30% of it reddens (it would stop being
about stalling and start failing a healthy bench — the floor comes from this board's own
505 ms record, not from taste), renaming the define reddens the join rather than letting
the tool borrow a look-alike `#define`, and putting the literal back reddens a source
check. Proven in both directions: moving the grade to 2000 ms reddens four cases including
the two pre-existing control-margin ones, moving it to 100 ms reddens the floor, flipping
the comparison from `<=` to `<` reddens the exactly-at-grade fixture.

**What the bench leg owed, and what happened when it was driven (2026-11-28).** The
close this entry asked for was "a bench leg that lengthens the control cycle
deliberately (a flash storm during a dive is the obvious lever, which is also P2) and
reports `worst=` against the 1500 ms budget rather than the 800 ms grade". Two things
changed underneath it. The named lever no longer exists: §1 P2 closed on 2026-11-28 by
locking both transports' dive export while a dive is open, so an export cannot race a
dive's row writes any more — and `DIVE START` takes the AP down within ~0.7 s of the
dive edge anyway (§1 P2). What the bench *can* still build deliberately is the same
flash read from **both transports at once at the surface**: the web flood's LittleFS
reads plus handset `LOG EXPORT n`, the biggest single read the firmware has. `tools/
web_storm.py --handset-port` now builds exactly that, and the budget reporting the
entry asked for is what the tool prints.

Measured on 2026-11-28, 40 s windows, console watched, board-side numbers read out of
the controller's own heartbeat. Every row is a file that still exists:

| configuration | answered / attempted | handset exports (rows) | max `worst=` | vs the 1500 ms budget | tool verdict |
|---|---|---|---|---|---|
| 8 clients, 0 half-open, + handset | 62 / 119 | 13 acked, 104 rows | 9 ms | 0.60% | 1 failure (the recovery leg, since corrected: below) |
| 8 clients, 0 half-open, + handset, re-run after the recovery fix | 17 / 94 | 13 acked, 104 rows | 9 ms | 0.60% | 0 failures, 1 not evaluated (the load was thin) |
| 24 clients, 120 half-open held, + handset | 0 / 240 | 13 acked, 104 rows | 5 ms | 0.33% | 1 failure: the flood answered nothing |

(`logs/storm_twotransport_20261128_c8c.log`, `..._c8d.log`, `..._c24.log`; the console
captures are the `_console.log` pairs. Ceiling 800 ms, budget read from the header at
import: each run prints "stall budget read from include/config/defaults.h: 1500 ms".
An earlier 8-client run printed 54 answered of 102 and `answered again after 1.4 s`; it
is quoted here because it was read off the console, but **its artifacts are gone** — the
re-run reused the same `--log` name and overwrote them, which is why it is no longer a
table row. §5 has that as its own correction.)

So the answer to this entry is now a measurement, not an argument: the heaviest
deliberate flash load this bench can build — 13 whole-dive exports on UART2 concurrent
with 62 answered HTTP reads, of which 6 were the 503 "no memory for export" refusal —
moves `worst=` by **single-digit milliseconds**, 0.6% of the reboot budget. The last row
is the other half of the same finding and the tool refuses to hide it: with 120
half-open connections held, the listener answered **nothing** for the whole window and
came back 29.3 s after the flood stopped, while the control chain stayed at 5 ms and the
HB beat kept arriving every ~5 s. `--min-ok` fails that run on the client side, which is
correct: the load did not land.

**The recovery leg accused the board of something it had not established, and that is
worth more space than the number it produced.** The first c8c run failed with "still not
answering 90 s after the flood stopped: the dashboard did not come back on its own" — a
sentence about a diver's phone staring at a spinner. Half an hour later the same board
answered `GET /` in 0.04 s, so the sentence was not about the board. Three things were
wrong and all three are now pinned:

- the run stopped reading the console **before** the recovery probe, so its own log ends
  at 48.7 s of a run that ran to 130 s: it could not tell a dead listener from a rebooted
  board from an unassociated bench, because it had no board-side evidence at all;
- the probe collapsed every failure to "no answer". EHOSTUNREACH (the bench's radio
  cannot route to the AP) and ECONNREFUSED (the board refusing at its socket table) came
  out as the same sentence, and this window had already printed 51 connect timeouts —
  which is what the radio looks like on this bench (BENCH.md: the control chain is
  insulated, the listener is not);
- the flood's client-side state after the window was left as it was found. A stale
  association keeps the probes blind for the full 90 s.

Fixed by `probe_outcome()` (status code **plus the errno name**), the console reader held
open through the recovery leg, one association re-arm inside the leg, and a three-state
verdict: a leg whose probes *all* failed with EHOSTUNREACH/ENETUNREACH is **not
evaluated**, not a firmware failure — the claim stays unresolved rather than being
either passed or blamed; anything else (the board answered nothing while reachable) is
the board's. The re-run makes the mechanism visible: `answered again after 13.4 s (after
re-arming the bench's association)` — the board came back as soon as the PC could reach
it. Mutations R1–R6 in `logs/stormgrade_mutation_20261128.log` each redden one of those
six cases, including R1, which re-inserts the shipped "always blame the board" branch.

Two artifacts from chasing this are **invalid and kept only as evidence of the mistake**:
`logs/cap_probe_20261128.log` ("the listener never came back after a clean boot") and
`logs/recover_probe_20261128.log` ("never joined, probe -> ConnectionRefusedError").
Both probed `192.168.4.2`, which is **this PC's own address** — the board is
`192.168.4.1`, and `192.168.4.2` is the lease wlan0 gets from the board's AP. Nothing was
listening on port 80 of the PC, hence the refusals and the 0.02 ms ping. §5 records it;
the tool itself never had this bug (`--host` defaults to `192.168.4.1`).


**What is left of this item, and it is no longer the same item.** The gap between the
505 ms record and the 1500 ms budget has never been closed on purpose, and closing it
deliberately needs a lever this bench does not have: the two configurations that ever
produced a large `worst=` are a `CAL AIR` leg (505 ms) and deep-ndl row fills, i.e. a
gas path and a pressure rig — P5 and P7's hardware. Stating it as an open task without
that hardware is a wish, so what remains open here is only: if the P5 rig ever arrives,
run `web_storm --seconds <n> --expect-depth` alongside it and re-read this entry. The
auditable part — the grade pinned against the budget, in both tools — is done:
`tools/web_storm.py --selftest` (46 cases) and the 34 named mutations in
`logs/stormgrade_mutation_20261128.log`, which include the second tool this review's §2
had left unjoined (that row is updated).

Driving the leg also found several defects in `web_storm.py`'s own measuring, all recorded
in §5: the flood's client held each socket for the whole window instead of the four
seconds its own description promised, so "24 clients" was 24 requests; an answer that
arrived and then sat in silence was counted as a read timeout and not as an answer at
all; the 50-request floor was unreachable at 8 clients × 40 s, so a good run read as "the
flood answered nothing"; the handset export half counted rows in a window where none
could arrive; and the recovery leg is the subject of the section above. The historical
client-side counts in BENCH.md were produced by that code and are quoted there with the
correction.


### P4 — m-4: the fences are measured, and still unjustified

The seqlock's two fences — `std::atomic_thread_fence(std::memory_order_release)` in
`publishView` (`src/deco/view.h:155`) and `…_acquire` in `viewSnapshot` (`:172`), the
MbedTLS-style pairing. Round E item 5 measured both ends and neither end supports the
strong reading:

| platform | fences in | fences out |
|---|---|---|
| xtensa, `env:esp32`, real ELF | `publishView` 3 `memw`, `viewSnapshot` 5 | (not buildable — that is the point) |
| x86-64 host, `env:native_o2`, `-O0` and `-O2` | 874/874 | **874/874 green at both optimisations with both fences commented out** |

Neither half is inherited. Re-witnessed on 2026-11-27, on the tree this file describes:
commenting out both fences in `src/deco/view.h` gives **874/874 green at `-O0` and at
`-O2`**; restoring them leaves an empty `git diff` and 437/437 again. The target half was
re-run the same day — `tools/fence_probe_report.py` rebuilt `tools/fence_probe.cpp` with
the shipping xtensa toolchain and regenerated `logs/m4_fence_probe_20261127_disasm.txt`
against an ELF from this tree (sha256 `63e3e0ec…`): probe publish 3 `memw` with the release
fence and 2 without, probe read 4 with the acquire fence and 3 without, shipped
`publishView` 3, shipped `viewSnapshot` 5.

So they are one real instruction each on the target (which kills the "zero cost"
argument) and invisible to every test we run (which kills the "they must be load-bearing,
the suite is green with them" argument). Nobody has demonstrated a payload/sequence
pairing that breaks without them. They stay — a cheap correct default, and deleting them
would be a change I cannot justify either.

**To close it:** either a weakly-ordered host stress harness that fails without the
fences, or a targeted ESP32 stress; either way the result becomes an anchor, not an
argument. `tools/fence_probe.cpp` + `tools/fence_probe_report.py` already carry the
counterfactual half, and `env:native_o2` is in `platformio.ini` as the gate.

Residual to state honestly: the disassembly count includes a compiler-prologue `memw`
shared with unrelated loads, so "one `memw` per fence" is measured by *difference*
(fences out removes exactly one), which is the honest form of the claim.

**2026-12-06, the second half arrived: `test/test_seqlockmodel` (4 cases, both native
envs, exit 0).** A real interleaving harness cannot be built out of x86 threads — the
2026-11-27 measurement is exactly that x86 does not perform the reordering — so this
harness states the machine the fences speak about and searches it exhaustively. The
model mirrors `publishView`/`viewSnapshot` op-for-op (odd bump, plain payload copy,
release fence, even bump; reader: seq, copy, seq) with ONE declared difference: the
ordering primitive is a switch. Switch off, the buffered payload drains at any later
point — that is what an unordered plain store means operationally; switch on, the drain
is pinned before the even bump. Brute force over every interleaving then decides the
question arithmetically: the unfenced machine admits an **accepted** read (seq stable,
even, non-zero) whose payload is the **mixed pair** — a valid-looking `View` whose
fields belong to two generations; the fenced machine admits none, and both directions
carry an anti-vacuity assertion (each switch position must also deliver a whole fresh
pair, or the position proves nothing — witnessed, see below). Two source-shape pins
join them, the `test_stackwatch` pattern: the release fence must sit between the payload
copy and the even bump, the acquire fence between the copy and the seq recheck.

Witnessed by mutation in all three failure directions, each restore `cmp`
byte-identical: commenting the release fence out of the real `src/deco/view.h` — the
same edit the 2026-11-27 pass showed the case count is blind to — reddens
`test_publishView_keeps_a_release_fence_between_payload_and_even_bump`; making the
model's fence op flush nothing reddens the fenced-side claim ("never published a whole
fresh pair"); disabling the unfenced machine's drain reddens the unfenced-side claim
("a machine that never publishes proves nothing about tearing"). That middle mutant is
the one that mattered during the build: the first version's fenced-side claim passed
vacuously — a payload that never becomes visible has no torn reads either — and only the
anti-vacuity assertion closed it.

**What this settles and what it does not.** Settled: a precise, executable statement of
the failure the fences address, and the demonstration that the fence is exactly the
primitive that removes it *in that machine shape*. Not settled: whether xtensa/the real
compiler ever performs the reordering on this board — still no metal witness, and the
fences stay as a cheap correct default. The §2 row moves to *half closed* on that wording.

Side finding while measuring this suite: the host gate's case count in the docs had
never been metered. `pio test -e native` measures **564** at `7869755` and **555** at
`994025d` (both re-measured today in throwaway worktrees, one env at a time), while the
P25 entry and BENCH quoted **1284 PASSED (1266 at `994025d`)** — that chain was addition,
not measurement. Today's honest figures: **native 568, `native_o2` 568**, and both are
what `tools/docs_audit.py --native` now grades on every run.


### P5 — the non-vacuous `pulses` witness

Round E item 2 made `M,`'s `pulses` column real — base counts, overlapping
windows, one owner, one total. What it has **not** been witnessed by is a dive this board
actually injected. The window arithmetic is anchored by native tests and by two lying
captures in `hw_accept.py --selftest`, and `tools/pulse_witness.py` will refuse with exit
2 rather than print a vacuous PASS. The acceptance dive this bench can produce has
`M, total 0`, because `AUTO` requires PREDIVE PASS and PREDIVE's BATTERY step refuses
below `vbatMin` — a board on USB power alone shows HB `vbat=1.56 batlow=1`.

**The floor is no longer the blocker (2026-11-27).** `vbatMin` was a hardcoded 10.5 V,
which on this rig's single 3.7 V cell refused even a fully charged pack (HB `vbat=4.92
batlow=1`); it is now derived from `VBAT_CELLS` in `include/config/defaults.h` — 3.40 V for
one cell — and `tools/pulse_witness.py`'s own copy of the number was wrong in the same way
(it carried `VBAT_MIN = 10.5`) and now reads 3.4 V. What keeps this item open is hardware,
not arithmetic: a pack **with enough capacity to pulse a valve**, metered, and the metered
sense path from §1 P1.

**Witnessed on metal, partly (2026-11-28).** With the fix flashed, this bench boots at
`vbat=3.62…3.65 batlow=0 al=0x0000` and the handset shows no battery marker — the battery
verdict is no longer what refuses. What has **not** been witnessed is a pre-dive run at
all: no pressure on the sensor, the cells are uncalibrated (`CELLS UNCALIBRATED: run CAL
AIR` on the boot line), and `AUTO` still needs the whole PREDIVE sequence, so the remaining
blockers are the ones named above, not the threshold.

**To close it:** P1's bench half first (the reading has to be trustworthy, and the valve needs its
real supply), then `~/.platformio/penv/bin/python tools/pulse_witness.py /dev/ttyACM1`:
exit 0 means the dive file's windows are real on metal. Re-run there 2026-11-28: **exit 2,
vacuous, and structurally so on this rig** — the pre-dive sequence still aborts at the
SOLENOID step (no pressure source to show a rise), which keeps `AUTO` refused by
`ERR predive required`, so no dive injects. The pack being plugged in removed one blocker;
the witness now waits on the pressure rig, not on power.


### P6 — calibration sequencers: implemented, tested, and unreachable — **closed, 2026-11-30 (the gas leg is owed, in BENCH.md)**

The decision, taken 2026-11-30 and executed the same day: **wire `CAL O2` as
it stands, delete `CAL DEPTH`.** The finding above — a host-tested `cal::O2Sequencer`
instantiated nowhere, and two commands answering `ERR not implemented` — is
gone, and both halves were settled rather than half-fixed:

* `CAL O2` / `CAL O2 CONFIRM` reach `g_o2Seq` in ControlTask (`src/main.cpp`,
  the AirCal pattern: the router raises a request flag, the control core owns
  the arm gate, the enrichment and the solver). The verdict travels three ways
  — `GET CALO2` (`CALO2,<code>,<age_s>,<pass>,<fail>,<raw0>,<raw1>,<raw2>`,
  masks octal like `CELLS,`), the `E,<t>,8,<code>` event (id 8, previously
  documented reserved), and a `SURFACE` record with id 8. The four settings
  keys `CAL_O2_FI`, `CAL_O2_TARGET`, `CAL_O2_MAX_PPO2`, `CAL_SLOPE_BAND`
  stopped being registry decoration: `settings_apply` reads them and owns a
  new cross-key clamp, `CALO2_ORDER` (bit 7 of the id-19 mask — target ≤
  ceiling < injection wall − 0.05, graded in `test_apply`). Enrichment rides
  the injector's own non-AUTO test-pulse path, walls/cutoff/duty/gap enforced
  there, pinned by `test_loop`'s
  `test_enrich_pulses_run_outside_auto_and_cancel_drains`.
* `CAL DEPTH` is deleted: enumerator, handset builder, grammar case and docs.
  It now answers `ERR unknown CAL target` — the `PULSE` precedent (§8 of the
  protocol spec): a verb with no consumer and no plan does not keep a door
  open. The depth chain's health is proven by the pre-dive DEPTH step, which
  is a sensor-health check and was never this command.
* The wire stayed append-only: action bits 13/14, never the retired 5/6 (the
  2026-11-24 refusal, recorded in §4.6 and the spec's changelog, is why those
  are burnt); event id 8 existed already and flipped from reserved to live;
  `design/handset-screen/` traded its `cal-unsupported` panel for `cal-o2-ok`
  and `test_designwire` flipped from "the mock must show the refusal" to "the
  mock must show the real grammar, and no panel may show `CAL DEPTH`".

**What this does NOT claim:** no bench has ever put 99 % O2 past a live cell
and graded the solved slope. That leg — six steps, written down — is in
BENCH.md, "The span calibration's own leg", and it belongs to the P7 family:
parts, not code. The honest sentence about `CAL O2` on this bench is *wired and
host-tested, gas-unproven*. Anchors: `test_router`, `test_proto`,
`test_uartlink`, `test_session`, `test_handset`, `test_designwire`,
`test_apply`, `test_loop` (all green 2026-11-30, native and native_o2, 502
cases), plus `hw_accept.py --selftest` and `web_probe.py --selftest`, which
grade the new grammar in both directions.


### P7 — C3 bench items, never done

These need hands and parts, not code. They are listed here so they cannot be lost:

* MS5837 swap and potting.
* The battery divider (§1 P1 has the procedure).
* Mechanical O₂ inhibit, with the board actually injecting.
* Solenoid driver fails-closed rig.
* The handset's screen. `handset/example_esp32_handset/` is complete working firmware —
  buttons, buzzer, link-loss alarm — and deliberately has **no display** in its classic
  and S3 builds: it prints its readout to its own USB serial and tells the integrator to
  swap `draw()` for a real one. (A display exists as of 2026-11-29 — in the C6 build, on
  the third board below.)
  The 320 × 172 OLED UI in `design/handset-screen/` therefore has no implementation, and
  the design sheet is a handoff.
  **The board is no longer unflashed (2026-11-27), because the handset board is now an
  ESP32-S3.** Measured, not assumed: `esptool` reports `ESP32-S3 (QFN56) revision v0.2`,
  `Embedded PSRAM 16MB (AP_1v8)`, 32 MB flash, MAC 38:44:be:cc:c1:d0, reachable over both
  its USB paths. Built with `-e handset_s3` and flashed over `/dev/ttyACM0`, it boots and
  prints the map it was built with: `pins (ESP32-S3): link rx13 tx14 (controller is tx17
  rx16) | btns ack4 auto5 man6 chk7 dive15 | buzzer 16 | led 21`. Two facts came out of
  that and are recorded in `handset/README.md`, because both are the kind of thing that
  otherwise costs an afternoon: the module's flash is **octal** (the mask ROM says `Octal
  Flash Mode Enabled`), so the core's default quad loader boot-looped on `assert failed:
  do_core_init startup.c:328 (flash_ret == ESP_OK)` until `board_build.arduino.memory_type
  = opi_opi` was set; and the classic handset's pins 25/26/27/32/33 and 19 are flash, USB
  or non-existent on an S3, so the button/buzzer pins moved.
  **The link itself is now witnessed on metal (2026-11-27).** Wired to the controller's
  GPIO17/16, the S3 handset runs the live protocol: the self-test counted 1154 bytes
  arrived in 1.5 s, `T,` and `D,` both came back in answer to the handset's `GET T`, and
  a `TIME SET` typed on the handset console reached the controller and returned as
  `clock +3s` in the handset's own readout — so both directions carry commands, not just
  telemetry. Getting there took the pin sweep, because both failures were copper and not
  firmware: first the controller's TX was in the buzzer hole (16), then the data pair was
  straight through instead of crossed. `handset/README.md` carries that with the readings.
  Still un-witnessed on metal, which is what keeps this item open: the **buttons, buzzer
  and link LED — nothing is attached to 4/5/6/7/15, to 16 or to 21 yet** — and the
  design sheet's navigation screens (the pre-dive / cal / settings / log screens of
  `design/handset-screen/` need the UP/DOWN/ENTER buttons this board has holes for
  but nothing attached to). The HUD home panel itself IS drawn from the sheet now
  (same-day update 2026-11-29): `handset_hud.h` renders the §4 band grid, §2 token
  colours and the honesty rules that need no buttons — `--` never 0 for NDL -1,
  `>480`, HELD heroes on FLAGS bit 3 or `DS,used=0`, `NO CLOCK` never 1970, SAFE's
  `NO DECO PICTURE · CONTROL OFF`, the `CTRL ·`/`HANDSET ·` reply split, and
  link-loss as a filled band with the seconds of silence. Flashed to the C6 the
  same day. What still keeps this leg open: the sheet's other 33 states and the
  press budget, which need the buttons. With no buttons on the board, the C2
  refusal matrix
  runs over the bench bridge — since 2026-11-28 that is *this same S3*, flashed with
  `handset/bridge_esp32`'s `bridge_s3` env and answering `/dev/ttyACM1` (the wire did not
  move: the bridge uses the handset's own 13/14 holes); still a different role from the
  handset image, which is what the C3 legs need back on this board.
  **The screen now has metal, from a third board (2026-11-29).** A Waveshare
  ESP32-C6-LCD-1.47 joined the bench — measured first, like the others: `ESP32-C6FH4
  (QFN32) rev v0.2, crystal 40 MHz`, 4 MB flash, no PSRAM, and a 1.47" ST7789 welded on
  at 6/7/14/15/21/22 with USB-C on the chip's NATIVE USB. It is not a drop-in: core
  2.0.17 has no C6 target, so only the new `handset_c6` env moves to `espressif32@8.0.0`
  (Arduino core 3.3.12) while controller/S3/bridge envs keep their pinned 6.12.0; the
  right board id is `waveshare_esp32_c6_zero` (`esp32-c6-devkitc-1` reserves 8 MB the
  module does not have); the link could not keep 13/14 (USB D-, LCD CS) and sits at
  rx10 tx11; and the C6's `Serial2` is the LP UART whose only pads are LP GPIO4/5 —
  this board's TF holes — so the link rides UART1 behind one `HS_UART` define. Built,
  flashed over `/dev/ttyACM2`, and it boots clean on its own console: `display: ST7789
  172x320 up` then `pins (ESP32-C6): link rx10 tx11 …`. What this leg does NOT close:
  the C6's link to the controller has never been wired, its buttons/buzzer/LED holes
  (0/1/2/3, 16, 17, 8) have nothing on them, and the on-screen layout is plain text
  rows, not the design sheet's UI.
* One C3-b leg was stale rather than unfinished: it cross-checked depth "vs BMP085 on the
  same standpipe", and that chip left the rig on 2026-11-23 for never ACKing. **Closed
  2026-11-28**: the leg is re-pointed at what this bench can actually compare against —
  marks on the standpipe read with a tape, each `T,` depth within 0.3 m — with the
  hysteresis half (up and back down through 3 m) kept intact, and BENCH.md now says out
  loud that a second-sensor comparison is not a leg this rig can run. The other live
  references to that part are gone too: PLAN.md's src tree named `depth_sensor.*` and
  `bmp085.cpp`, and **neither file has existed since `1e1e15a`** — the tree now lists the
  seven files that are really in `src/sensors/`. What stays: the dated 2026-11-23 entries
  in PLAN.md and BENCH.md's C3-a paragraph, because those are the record of why depth is
  claimed by identity at boot, and deleting them would delete the reason the gate exists.

**To close them:** BENCH.md's C3 checklist, one leg at a time, each with a measured
number in the log rather than a tick.


### P8 — the config box's 284-byte payload — **closed as decided, 2026-11-30**

Batch C's open item. Round E item 7 measured it and deliberately left it **not done**,
decision recorded there. `sizeof(ctrl::Config) = 284` *as measured on that tree*, published
as it is; the cost today
is one published copy (284 B) plus three per-task snapshots (852 B) ≈ **1.1 KB of 327 KB**
DRAM and ~0 flash, and `stk=` is unaffected because those copies have been statics since
Round C's copy-placement finding. Narrowing the three snapshots would recover roughly 850 B
— and only the snapshots: the writer path (`hookSettings` → `applySettings` →
`configPublish`) reads carried fields it never writes, so a narrow *published* payload
breaks it. That is why the cost is reviewability rather than size: a narrow `Applied`
struct re-lists fields, and a field a later reader wants then needs a new publish path.
Round E item 7 records the measured per-reader field lists and three shapes.

**To close it:** pick a shape, and anchor it the way the existing anchors do —
`test_configbox`'s `test_no_task_reads_the_old_global` and
`test_only_the_boot_and_the_settings_path_publish` keep the publish/read sites honest, and
`test_settings`'s `test_every_key_reaches_its_own_declared_bounds` is what keeps a key from
drifting out of the box's coverage. A narrower snapshot needs a test that fails when a
consumer reads a field the snapshot no longer carries.

**Closed 2026-11-30, as decided: shape three of the three Round E wrote up — leave it
wide, keep measuring, stop spending thought on it.** The decision is taken with fresh
numbers, because the old number rotted, and the rot is itself the evidence for the shape:

| number | measured 2026-11-30 |
|---|---|
| `sizeof(ctrl::Config)` | **352 B**, not 284 — the box grew 68 B as the rail sense block, the chemistry split and the calibration sequencer joined it, and **none of those joins touched a publish path**. A new knob was a field, not a new way to publish: that is the wide shape paying for itself, three times. Probed twice: a host compile against `src/control/configbox.h` gives 352, and the shipping xtensa object agrees — `nm --print-size .pio/build/esp32/src/control/configbox.cpp.o` lists the published copy `g_current` at `0x160` = 352. |
| the box's statics | one published copy + three per-task snapshots = 4 × 352 = **1408 B ≈ 1.4 KB of 327,680 B = 0.43 % of DRAM** |
| whole-image RAM | `pio run -e esp32`: **59,684 B / 327,680 = 18.2 %** (flash 80.6 %) |
| runtime | HB `heap=185360 heapbig=110580` at idle — with §1 P12/P13 telemetry on the wire, this cost is observable per beat, not estimated per release |

The narrow-snapshot alternative stays rejected, on the record: it recovers ~1 KB of a DRAM
that has not bound anything in any log this repo owns (the constraint that has bitten is
the supervisor's **stack**, and `stk=` is untouched either way — the copies are statics),
and it buys a permanent new anchor plus a field list re-listed in `configbox.h`, which is
exactly the duplication batch C avoided. The failure mode every narrow shape shares — a
later reader quietly reaching back for `g_ctrlCfg` — is already anchored in the wide shape,
and the anchors were **re-witnessed today rather than quoted from 2026-11-27**: adding a
third publisher (`ctrl::configPublish(ctrl::Config{})` inside the `ACK` case of
`src/comms/cmd_router.cpp`) reddened exactly
`test_only_the_boot_and_the_settings_path_publish`, with the message that tells the new
writer what to do instead, and the run exited 1 (`logs/p8_anchor_mutation_20261130.log`);
`cmd_router.cpp` was then restored byte-identical. So the "cost is reviewability rather
than size" line is now a decision with a current measurement and a live anchor behind it:
1.4 KB, 0.43 % of DRAM, two writers, a banned global, and a suite that says so.



### P9 — the rail the solenoid actually runs on is never sensed, by anything — **fire witness shipped and metal-witnessed on the healthy side, 2026-12-03; `pack → boost → coil` witnessed off a real pack 2026-12-05; the fault-side witness landed 2026-12-10 (held-dead-rail leg, BENCH second sitting); CLOSED 2026-12-10 by owner ruling — the low-pack sweep and the 17:21 attribution are waived, not run, and their unproven questions are named in the close (margin/brownout/sag shape pass to §1 P30)**

`vbat` is the **pack**, measured through a divider whose top leg sits on the 3.7 V rail
(`include/config/pins.h`, `PIN_VBAT_SENSE`). The injection valve runs at ~12 V from a
boost converter off that same pack — stated here from the bench description, since no
document in this repo said so (the row below). So the one battery number in the machine —
the number
in `T,`, in HB, in the dive file, behind `BIT_BATTERY` and the pre-dive BATTERY step — is a
verdict about the cell, and says **nothing at all** about whether the coil has voltage.
A pack reading 3.9 V with a dead boost stage, a current-limited one, or one that collapses
under the pulse passes pre-dive, starts the dive, and injects nothing.

| evidence | what it shows |
|---|---|
| `grep -rin 'boost\|12 V' PLAN.md docs/*.md BENCH.md` (2026-11-27) | the only hits are the two sentences this item and BENCH.md's C3-c just added. Before today **no document in this repo mentioned the boost converter at all**, and the architecture it needs — module part, input range, what feeds 3V3 and 5V, coil resistance — is still written nowhere |
| `include/config/pins.h` | one battery sense pin (35), and it is on the pack. Nothing else in the pin map measures a rail |
| the bench link tests, 2026-11-27 | the handset readout carries `FLAGS MAJOR BATT` and HB `vbat=4.92 batlow=1` — the pack number, in the pre-derivation build, refusing a pack that was charged. The 12 V side was never in the picture |

Why it matters in the specific way this repo keeps meeting: it is not a wrong number, it
is an **absent** one, and the decision consumes the number that is present. `pulses=`
counts what the firmware commanded the valve to do, not what the valve did; a coil with no
rail voltage produces a dive file that looks like a working loop with no O₂ in it. The
solenoid's own evidence chain (`control/injector.cpp`'s stuck-open detection, the pre-dive
SOLENOID TEST's ppO₂ rise) is the only thing that would notice, and the pre-dive solenoid
step needs a chamber that can show a rise — this bench has never gotten past step 2 for
that reason (PLAN.md C2).

**To close it:** first write the power architecture down — pack, boost, what feeds 3V3 and
5V, coil resistance, and the boost module's part and input range — because every runtime
number this project has quoted so far (duration, headroom, wire losses) is uncomputable
without it. Then decide between a second divider on the boost output (a real sense input,
one more `T,`-adjacent number, and it must fail closed like `vbat` now does) and the
cheaper bench-only answer: meter it under a pulse and record the margin in BENCH.md's C3
list. What is not acceptable is leaving `vbat` healthy standing in for "the valve has
power", which is what the current docs implicitly do by never mentioning the gap.

**Status 2026-11-28 — the decision half is done; the metal half is not.** The builder
answered the architecture questions (protected 18650; pack → its own 5 V regulator feeds
the board, the boost feeds only the coil; boost module marked "TEAYUEW mini boost module
0260508", chip unidentified; valve Heschen 2V025-08 = AirTAC 2V family, DC12 coil) and
PLAN.md §1 "Power architecture" is the written form, with the coil resistance and the
minimum working differential pressure recorded as **explicit unknowns** rather than
estimates. The chosen direction was the first option above, mirrored on `vbat`:

- `PIN_VRAIL_SENSE` 39 (the last free ADC1 input), divider 100k/10k — the pack's ratio —
  gated by `VRAIL_SENSE` in `defaults.h`, **0 until the divider is fitted**;
- band from ONE rated number (`VRAIL_NOMINAL_V` + the family's ±15% permitted variation):
  floor, plausibility ceiling, the pre-dive question and the alarm all derive from it, and
  a host test pins the derivation the same way the chemistry block's does;
- the verdict is inside the pre-dive BATTERY step as a fourth question — the `PRE,` line's
  passed bit is read by field position (`handset/handset_link.h` `parsePre`), so a sixth
  step could not be appended after it — with a settle deadline in the shape the DEPTH
  grace already uses, and `railWhy()`/`railWaiting()` saying on the console what the wire
  cannot;
- `BIT_BATTERY` for the fault (one marker; "do not trust this power" is one action, and
  the console names which rail), HB `vrail=`/`railstate=` appended after `cfggen=`;
- LOW is debounced by *sweeps*, not ADC reads or control cycles — a 300 ms pulse lands on
  about one 1 Hz sweep in seven, and a nuisance battery alarm teaches a diver to ignore
  the one marker that means the power is untrustworthy;
- the not-sensed build is loud: boot line, `rail:` console edge, HB `vrail=0.00
  railstate=3`, and a host test pins each sentence so the absence is never re-read as a
  pass. The `hw_accept.py` batch-E legs grade shape and the coherence rule ("not sensed"
  must not report a voltage) but **not** the value.

What remains for P9 is metal, and it is written as BENCH.md C3-c legs: fit the divider,
meter the rail at the coil (standing and under a pulse), measure the 2V025-08 coil's DC
resistance, and settle whether it opens at ambient differential pressure at all. The
**not-sensed half of those sentences is now bench-seen** (2026-11-28, on the flashed
build): the boot prints `rail: coil rail NOT SENSED (VRAIL_SENSE=0, no divider fitted):
no check here has looked at the 12 V the valve runs on` and every HB line ends
`vrail=0.00 railstate=3` (`logs/accept_20261128_185837_console.log`,
`logs/accept_20261128_after_seed_clean_118p_0f.log`). It is worth recording that the same
check reddened at 18:1x the same day — the board was then running a pre-batch-E image, and
the field appeared only when HEAD was flashed. That is the usual lesson again: a green or
red bench check is a statement about the image on the board, not about the source in the
tree. C3-c's first rail leg is checked off in BENCH.md; the divider legs are not. The
±15% band is a documented rating used as a placeholder verdict until that measurement
replaces it, and `T,`/dive-file publication of the rail stays deferred until the rail is
metered — publishing an unmetered number is how `vbat` became P1.

**Update the same day — the chain is sim-witnessed.** The PC rig (`src/sim/rig.*`,
graded by `test_sim`) now feeds a scripted coil rail through the **real**
`sensors/rail.h` at SensorTask's own 1 Hz sweep rate, scripted with
`Rig::setRail()` — `0` is a dead boost, and pulse-sag is deliberately **not**
simulated because its figure is one of the C3-c measurements the bench owes. Three
scenarios: a judged rig kills its boost mid-dive and `BIT_BATTERY` rises **while the
pack number stays healthy and pulses keep counting** (the exact §1 P9 failure, now
a runnable demo); pre-dive BATTERY refuses and names the reason
(`coil rail never settled back inside its band` — the assertion on the words is what
makes the leg mutation-sensitive: breaking the feed changes the sentence, not just
the verdict); and the un-judged build — today's board, mirrored — sees none of it,
never even sampling the pin. All three mutation-checked (feed removed, alarm flag
removed, sweep gate removed — each reddened its named leg). C3-c leg 5's metal run
is now a rehearsal with the exact sentences to watch for, not a first sighting.

**Update 2026-12-03 — the rail was pulsed on metal, and the metal talked back.** The
full leg is BENCH.md C3-c's rail bullets and `logs/p9_rail_leg_20261203.md` (raw
stream `logs/p9_tcells_run3_20261203.log`); the short version: the coil meters **23.0 Ω**
both polarities (0.52 A/pulse at 12 V, ~1.7–2.1 A pack-side at the boost); a 100k/10k
divider **is fitted but on the boost INPUT node, not the output** — the firmware's
12 V band cannot pass it as fitted, which is a PLAN.md decision, not a patch; the relay
fails closed (0 V at the coil and at the pin node with the relay open, witnessed twice);
and `TEST CELLS` with three 900 ms pulses (seed reverted same day, readback-witnessed)
**clicked the valve three times at ambient ΔP** — then the supply node gave up: a
monotonic decay 3.14→1.18 V pinned, battery alarm raised, reproduced 2/2, with one
earlier attempt ending in a controller reset after an impossible 5.29 V pack reading.
The shipping 300 ms pulse does none of this (24 h soak, zero battery flags), so the
finding is scoped to the ~2 A of a 900 ms pulse: the pack leg drops ~0.9 V of it
(≥0.4 Ω — §1 P1's pulse metering, witnessed by accident). What P9 still owes is in the
BENCH bullets: the divider-placement decision, the metered resistor ratio, what the
pack terminals themselves do under one pulse, and panic-vs-brownout for the reset
(the coredump partition can answer; the read has not been run).

**Update the same evening — divider moved to boost OUT, the whole sense path
verified, and the sampler proven blind.** The owner re-routed the divider's top leg
to the boost **output** (option 1 of the placement decision), and the move was
verified on metal with a raw 5 Hz pin trace (same-day seed, integer mV, clean
reflash after; `logs/p9_railraw_fire_20261203.log`): idle **142 mV steady** — the
ESP32 11 dB ADC floor at a real 0 V node, not a floating pin, and the phantom behind
the probe build's `vrail=1.56` (= 142 × 11) — and at `TEST CELLS` 3×900 ms exactly
**three high windows at t0/+2.1/+11.1 s, 860–898 mV at the pin = boost OUT 9.5–9.9 V
during a pulse**, matching the operator DMM at the node (~983 mV) and the injector's
min-gap/duty-wall schedule pulse for pulse. So tap, ratio and pin are proven, and the
finding sharpens: **even on a fresh 4.06 V pack, a 900 ms pulse drags the rail under
the 10.20 V band floor** — and the valve still clicked. The 300 ms figure, the
shipping one, is still owed. Also closed as software: the 1.18 V seen at one boot is
pack-side (the pack node was open/latched; a later session booted 4.04 clean), and
pin 39 cannot write `vbat` — it was never a sense-path story. The coredump read the
earlier paragraph deferred is now run: the 64 KiB partition is **byte-identical to
the Nov-30 dump**, so the 17:03 reset wrote **no dump at all** — brownout-shaped
death, not a panic, which deepens P17's second defect (some reset paths skip the
dump writer). And the sampling limit is no longer a comment, it is metal: probe
builds with `VRAIL_SENSE=1` never moved HB `vrail=`/`railstate` across six drive
windows — the shipping pipeline (one rail read per 1 s battery burst, median-of-8,
EMA) structurally cannot see a 900 ms drive window. The idle `rail:` LOW scream with
the relay-fed rail was seen exactly as predicted, which is the argument for a
drive-window-gated verdict **before** any `VRAIL_SENSE=1` flip: sample during or
just after `driveHigh`, judge max-in-window, not the sweep median (PLAN decision).

**Update the same evening — the verdict was re-specified, shipped, and witnessed
on metal.** The owner decision is PLAN.md "Rail verdict": the ~12 V verdict is now
a **FIRE WITNESS**, not a standing band — the boost is fed *through* the injection
relay, so an idle node at 0 V is correct (measured twice) and no standing level can
pass a rated band, and a 1 Hz sweep structurally cannot see a 300 ms window
(measured: six fires moved nothing). What is judged: each commanded drive window
(bracketed at the fused solenoid write in ControlTask, sampled on later cycles —
never the write cycle itself), against `VRAIL_FIRE_MIN_MV=800` at the pin, an
owner-chosen pull-in margin, not a metered one. `VRAIL_SENSE=1` is a real build
change now. HB publishes `railstate=` 0-4 and the counters `rfires=/rmiss=/rmax=`;
`vrail=` was taken out of HB the same evening (owner: it judged nothing, and the
idle 142 mV floor × 11 reads as a phantom 1.56 "V") — `test_heapwatch` pins the
absence, and `SensorData::vrail`/`predive::Inputs::vrail` went with it, because a
field that judges nothing is exactly how `vrail=0.00` became this item.
`BIT_BATTERY` is raised only by a witnessed fault, never by "not read"; the
pre-dive BATTERY step refuses on the verdict code and names the kind of wrong.
**Metal, at shipping config, no seeds** (`TEST CELLS`, streams
`logs/p9_firewitness_tcells_20261203.log` and `logs/p9_firewitness_novrail_20261203.log`
+ raw `.hb`): `rfires=3 == pulses=3` — every commanded window sampled, none blind —
`rmiss=0`, peaks 892–1001 mV (the 300 ms shipping pulse sags *less* than the 900 ms
probe figure, as expected), and the idle board sits at `railstate=0 al=0x0000` with
no complaint — the line where the band verdict screamed forever. Graders all
exit-graded: `pio test -e native -e native_o2` 1014/1014; `hw_accept.py --selftest`
0 failures with the new fire-tail/coherence fixtures reddened both directions;
`soak_logger.py --selftest` 26 fixtures across both wire shapes; `soak_replay.py`
exit 0 on the untouched 24 h capture (`rail_unseen_lines=17270` survives the key
renames); and 8/8 live metal HB lines parse through both graders' rail legs.
What P9 still owes: the **fault** side on metal (starve the boost during a
commanded window and watch `railstate=1 rmiss>0` while `vbat` stays healthy —
BENCH.md C3-c fifth half, re-pointed), the low-pack run that tests the 800 mV
line's ~60 mV worst-case margin for nuisance trips, the per-leg resistor meter
(the 11.0 ratio is corroborated by trace-vs-DMM, not meter-confirmed), and the
300 ms sag figure at the pack terminals (§1 P1's pulse meter). What the witness
does **not** claim, by construction: coil current — the node is upstream of the
coil, so an open lead or shorted coil still passes. If the low-pack run trips at
800, the constant moves, not the alarm shape.


**Divider legs metered — 2026-12-05, owner, multimeter.** The owed item above that asks
for "the per-leg resistor meter" is answered: **both** divider pairs, the coil rail's
and the pack's, metered OK as fitted, and the `legs not metered yet` caveat at
`include/config/defaults.h` is retired with it. What that does **not** buy is written in
full in BENCH.md's 2026-12-05 section, because the first use of it was wrong: the
2026-12-04 captures (`railstate=2` with `rmax=3155`, 38 beats in **each** of
`logs/airpoint_predive_20261204_rblind.log`, `..._stack6144.log`, `..._stkslot.log`)
were taken with the divider **not installed correctly**, so by the owner's ruling that
number is void — it is an instrument fault, not ~34.7 V at the coil (3155 mV sits at
the **top of the pin's 11 dB range**, i.e. the pad was pinned — §1 P1's `vbat=34.71`
signature again, so multiplying it by 11 was never valid), and it must not
reach a constant, a margin, or a constraint. So the rail HIGH-side judgement is **not**
metal-witnessed: its only witness is the host test
`test_overvolt_window_is_a_divider_fault` (`test/test_battery/test_battery.cpp:298`), and
`test_sim` S8 covers the other half — the dead-boost `kFireMiss` chain. Its metal witness
needs a real over-volt or starved-node condition on a correctly fitted divider.
The judgement's own threshold is unaffected (`VRAIL_OVERVOLT_MAX_MV` = 1255 mV at the
pin, derived from the rated 12 V). P9's remaining debt: the starved-boost fault side, the
metered node under a pulse (the DMM pairing is still open — BENCH.md), the boost's no-load
output, and the 300 ms pack-terminal sag. **What today took off the list:** the chain itself.
With a real 1S pack named as the input (owner, 2026-12-05), run 2's 15 fires at the widest
pulse the firmware accepts — every commanded window reaching 909–943 mV at the pin,
`rblind=0`, `batlow=0` — are the first metal witness this repo has that `pack → boost → coil`
delivers, rather than a claim inherited from the schematic.

**Same day, one step sideways — §1 P24.** The fire legs of 2026-12-05 produced two rail
verdicts this bench had never held: a witnessed `FIRE WITHOUT RAIL` whose cause was a
disturbed bench supply (so still not P9's fault-side witness: `vbat` collapsed with it), and
the first metal `railstate=4` (`kStuckHigh`), which latches and never clears. Both are
written up under P24 rather than here, because the open question there is the idle check and
the latch, not the fire window.

**2026-12-08 — the fault-side fire-miss witness exists, unnamed, from 2026-12-07
17:21.** The release battery acceptance `logs/accept_20261207_172148_*` caught
it spontaneously during power-settling after the owner fitted the pack: the
console printed the named sentence — `rail: FIRE WITHOUT RAIL. The gate was
high and the node never reached 800 mV (worst window peaked at 142 mV; ...)` —
the watch counters show `rmiss` climbing to **3** and `railstate=1` held for
**4 beats**, while `vbat` read **4.05** (healthy), and the run's own witness
line reads "3 pulse(s) delivered, 3 rail drive window(s) witnessed, 3 short of
the pull-in line". That is the metal fault witness this entry's re-point asked
for — a miss, not a latch, with the pack fine. What remains owed: the
**held-dead-rail half** — **witnessed 2026-12-10**: the deliberate bench leg with the
owner physically pulling the boost input across two whole checks produced the named
refusal `pre-dive: FAIL step 2: coil rail stayed below its pull-in line while the
valve was driven` at the solenoid/FIRE address. (This line expected "the BATTERY step"
when it was written — wrong step name, right string: the sequence stops at the first
failing step, which is P20's own rule.) Fire witness `3 short of the pull-in line` at
the 142 mV floor, wire `PRE,2,2,3,0,0,0,0` on poll, surface records 518/519 `value 2`
joined through `/surface.csv`, and the refusal **self-retiring** after reconnect at
`VRAIL_FIRE_CLEAR_FIRES=5` consecutive good windows — no reboot, no ACK. Capture
`logs/p9_deadrail_20261210_console.log`, BENCH.md 2026-12-10 second sitting. The
port-open-reset obstacle named here is solved by the watcher holding the console
through the whole leg. Remaining: the
**low-pack margin** leg, and attribution of
why 17:21 missed while the 17:41 rounds drove 901–916 mV (boost re-energising
after the pack swap is the named-but-unproven neighbourhood).

**2026-12-10 CLOSED — owner ruling: bench and coil behave as expected, no further
testing.** The two remaining legs are **waived, not run**, and this close names what
that leaves unproven so no later reader mistakes a decision-close for a witness:

- The **800 mV line's low-pack margin was never swept.** The ~60 mV worst-case
  margin in `VRAIL_FIRE_MIN_MV`'s provenance is metered at healthy-pack fires only
  (843–898 mV window peaks). The decision rule stays written for anyone who later
  runs it: a nuisance trip at low input moves the **constant**, not the alarm shape.
  The soft pack now on the bench (rail `rmax` 843–869 while its terminals sag past
  2.9 V under the same pulses) makes that run cheap whenever it is wanted — and it
  is also §1 P30's brownout-order meter. That question moved to P30 with this close;
  it does not die here.
- The **2026-12-07 17:21 miss stays a one-sighting event** in the named-but-unproven
  boost re-energising neighbourhood: witnessed by the run's own counters, never
  reproduced deliberately, and P9's closure does not pretend to explain it.
- The **sag figure at the pack terminals** stays unshaped: the 2026-12-10 P1 leg
  proved the transient exists (>1.1 V, unsteady at ~2.90 V under clicks) but its
  duration/shape needs an oscilloscope nobody is pointing at the pad. Owned by P30.
- The construction-level limit is permanent, restated so it closes with the item:
  the witness sees the node **upstream of the coil**, so an open lead or a shorted
  coil passes the fire witness no matter what the pack does.

What it takes as **settled instead of measured**: the healthy-side fire witness
(3/3 windows, 2026-12-03 onward, re-witnessed 2026-12-10 across five boots), the
`pack → boost → coil` path off a real pack (2026-12-05), both divider pairs metered
(2026-12-05), and the fault side at full grade — held-dead-rail refusal, three-
transport join, self-retirement at 5 clean windows (2026-12-10,
`logs/p9_deadrail_20261210_console.log`). The alarm that P9 opened the way for —
fire-without-rail naming its sentence and latching state anyone can read — has
fired correctly in every fault leg since.


### P10 — a bus error line the bench cannot attribute, and an observation that does not exist — **closed, 2026-12-02: the healthy-24 h count came back zero**

The console prints `requestFrom(): i2cWriteReadNonStop returned Error -1`. The line names
**no bus and no address**, so the bench cannot tell a probe NACK from a fault NACK — which
is how a real intermittent I²C fault gets tuned out on a bench that has learned to ignore
that line.

**Counted, not reasoned, 2026-11-28.** Every copy of this line in this repo's logs, and
what each one is:

| where | how often | what it is |
|---|---|---|
| `logs/accept_20261127_122109_console.log`, `_151346_console.log`, `_151848_console.log`, `accept_20261128_095753_console.log` | **exactly once per boot**, immediately before `depth: LPS28DFW @0x5D ready` | the two-address identity probe at `src/sensors/lps28.cpp:15` walking `{ADDR, ADDR_ALT}`: this board's XSA pad is high, so `0x5C` NACKs and `0x5D` answers. Expected, benign, and the price of a probe that decides the address instead of assuming it |
| `logs/soak_20261122_094738.log` | **pairs, 17 ms apart, every ~25 s**, at uptime 29 573 s — eight hours in | the depth arbiter recirculating (`src/sensors/depth_manager.cpp:26-30`: `RECIRCULATE_MS`) with **no depth chip fitted**: that soak is 2026-11-22, one day before the LPS28DFW went on the bench. Two NACKs per cycle is the MS5837 pair. Working as designed |
| a line said to recur "every ~6 s while `i2cerr=0 fresh=111`" | **not in any log here** | an observation from a console tail that was never captured. The cadence does not appear in the four acceptance captures or the 24 h soak; the repo cannot check what it did not keep |

So the two things that were guessed about this line are both closed by the log: it is not
the depth chip that used to hold this bench slot (**absent from `lib_deps`, absent from
`~/.platformio/lib`, and `grep -c BMP085 .pio/build/esp32/firmware.map` is 0**), and on a
bench with a fitted sensor it is a boot-time probe, not a heartbeat.

**What is still owed, and it is not the same item:** an un-captured console observation
cannot be closed or kept, so the bench half is to run `tools/soak_logger.py` over a healthy
24 h and count the line with its timestamps. If it recurs on a locked source, that is a new
finding and the arbiter, not the probe, is where to look. The tooling half stands on its
own: the message comes from the Arduino core (`Wire.cpp:499` in this core), which cannot be
made to name our bus, while the two `requestFrom` call sites in this repo are
`src/sensors/wire_transport.h:64` (every depth read on both buses) and
`src/sensors/ads1115_bus.cpp:57` (the ADS1115). Naming bus + address at the transport turns
"that line again" into an attributable event. A host test can pin the sentence; whether it
ever fires needs the console.

**The tooling half closed 2026-11-29, and the sentence has already fired on metal.**
It is `I2C FAULT bus=<bus> sda=<n> scl=<n> addr=0x<hex> op=<Wire call> len=<n>`,
formatted by one pure function (`src/sensors/i2c_fault.h`) so the native build can
pin it: `test/test_i2cfault` grades the exact sentence, the `0x%02X` padding, and a
cap that refuses rather than truncates — and, because the call sites live in
Arduino-only files the host build never compiles, it reads both sources and fails
if either named site stops printing through the formatter (the source-reading
precedent is `test_flaglabels` reading FLAGNAMES). Every failed transaction on both
transports prints it — the depth transport's five failure paths and the ADC
driver's three, not only the two `requestFrom` sites, because an unattributable
`endTransmission` failure is the same blindness wearing a different core line.

Witnessed the same evening on the flashed image (`logs/soak_20261129_201110.log`,
a reset pulsed while the logger held the console): boot prints
`I2C FAULT bus=Wire1 sda=19 scl=18 addr=0x76 op=endTransmission len=1` **three
times** — the preferred-MS5837 identity probe, a fault the core never gave a line
of its own, invisible in every pre-P10 log — and then, at the exact moment this
section describes, `[E][Wire.cpp:499] requestFrom(): i2cWriteReadNonStop returned
Error -1` with `I2C FAULT bus=Wire1 sda=19 scl=18 addr=0x5C op=requestFrom len=1`
on the very next line, one beat before `depth: LPS28DFW @0x5D ready`. Nothing
further in the following 45 s of beats: on a fitted board these lines are
boot-only, by design.

The count this section owes became an instrument, not a grep: `soak_logger.py` now
keys every attributable line by `bus/op/addr`, counts the core's own line
**separately** — the two counts apart is itself a diagnosis: a core complaint with
no attributable sentence names a Wire user outside the two transports — and writes
both into the summary (`logs/soak_20261129_201805_summary.json`: 4 attributable —
`Wire1/endTransmission/0x76 x3`, `Wire1/requestFrom/0x5C x1` — plus 1 core line,
1 boot). The selftest grew 11→17 fixtures: the two real witnessed lines counted to
4, the core line matching only its own counter, and three near-misses (lowercase
address, stripped field, an HB line) refused. Mutation-checked both directions:
a renamed regex group, a key that merges bus with op, and a core pattern that
stops matching — 3 breaks, 3 caught, every file restored byte-identical
(`logs/p10_mutation_20261129.log`: 5 of 5 on the test suite, and
`logs/p10_mutation_soak_20261129.log`: 3 of 3 on the soak counters).

**What stays open is the observation, not the instrument:** a healthy 24 h soak
whose summary reports those counts against the raw log's timestamps. On this bench
the expected number is four attributable plus one core line per boot and nothing
between boots; any line outside that shape is exactly the fault this item was
raised to catch, now with a name on it.

**The 24 h attempt of 2026-11-30 20:42 is spent, and it did not come close** (recorded
here so nobody re-grades it as a clean window). It ran ~63 min with `ctrl=1` healthy,
then the P17 panic forced a reset and SAFE, and the remaining ~19 h of the capture are
`HB st=3 ctrl=0` — SAFE idle, which is no evidence about a running controller. The
counters themselves were exactly in shape for that one boot (`Wire1/endTransmission/0x76
×3` + `Wire1/requestFrom/0x5C ×1` + 1 core line, nothing between boots — replayed with
`tools/soak_replay.py`, exit 0), and the kill at 2026-12-01 17:08 meant no
`_summary.json` was ever written; the replay is the record for that run.
So P10 is graded on the restarted soak instead: **`logs/soak_20261201_171147.log`**,
24 h from 2026-12-01 17:11:47, on the instrument as fixed the same day (P17) — board
put back to STANDBY first by the published route (`ACK` → `OK SAFE RESTART`), and the
new capture starts clean: `st=0 ctrl=1` from the first beat, empty sidecar, and the
first beat carries `smp=294` — the logger attached about 30 s after the `ACK`
restart, so **this capture holds no boot banner at all**. Close condition, graded by
the replay rather than by eye: `boots=0` (the tool's gate is `boots<=1`: at most one
unexpected reset in 24 h), `panic_lines=0`, `safe_boots=0`, `fatal=0`,
`gap_events=0`, no I²C line of any kind inside the steady window, `lossy_lines=0`,
and the tool's exit code 0.

**Correcting a condition I wrote wrong the same afternoon:** that first version asked
the replay for "4 attributable + 1 core line". This capture cannot produce them — they
belong to a boot the logger was not attached for. The 4+1 shape is witnessed
elsewhere (the 2026-11-29 metal log, and P17's crashed run, both replayed), and what
P10 owes is the count **inside a healthy 24 h window: zero**, which is what a capture
with no boot inside it can and must show. A future soak opened before power-on gets
the boot cluster as well; this one does not, and that is a property of the capture,
not a hole in the result.

Mid-run witness, 2026-12-02 11:59 (18 h 48 min in, 13 528 beats): that replay already
exits 0 at this point — `boots=0, panic_lines=0, safe_boots=0, fatal=0, gap_events=0`,
no I²C line of any kind, `lossy_lines=0`, sidecar 0 bytes, **every beat `st=0 ctrl=1`**,
`i2cerr=0 rec=0` and `expref=0 expab=0` on all 13 528. The run's one unusual feature is
a heap event, not a reset; it is recorded under §1 P13 and touches none of these
counters.

**Final witness, 2026-12-02 17:11:47 — closed.** The run went the full window: the
summary's own stamps are `"started": 2026-12-01T17:11:47.058` and
`"finished": 2026-12-02T17:11:47.789` (`logs/soak_20261201_171147_summary.json`). Its
counters: **17 270 beats**, `boots=0 safe_boots=0 fatal=0 panic_lines=0 gap_events=0`,
`i2c_fault_lines=0` **and** `core_i2c_lines=0` — zero I²C lines of *either* vocabulary
across the 24 h — `max_i2cerr=0 max_rec=0`, `lossy_lines=0`, sidecar 0 bytes,
`stale_lines=0 batlow_lines=0`; the summary also carries `rail_unseen_lines=17270`, the
rail divider still unfitted and said out loud rather than left silent (§1 P9's first
half). Every beat `st=0 ctrl=1` — 17 270 beats of a *running controller*, the half the
crashed run's remaining ~19 SAFE-idle hours could not say. The logger's gate is
`boots<=1 AND gap_events==0 AND panic_lines==0` (`tools/soak_logger.py:798`) and the
summary carries 0/0/0, so the process exited 0; the exit code graded **for the record**
is the replay's, run against the finished log:

```
tools/soak_replay.py logs/soak_20261201_171147.log --want boots=0 --want panic_lines=0 \
  --want safe_boots=0 --want fatal=0 --want i2c_fault_lines=0 --want core_i2c_lines=0 \
  --want lossy_lines=0 --want gap_events=0      →  "counts match the stated shape", EXIT 0
```

So the observation this item started from — the line recurring "every ~6 s while
`i2cerr=0 fresh=111`" — is now absent not just from kept logs but from a kept **healthy
24 h**: 17 270 beats, locked source, an attributable instrument listening, and it never
fired. If it ever does, the line names bus + address and lands in the summary; that is
the whole point of the tooling half. The capture's one anomaly — the 63-line radio
cluster inside §1 P13's crater — touches none of these counters (no I²C shape among
them, `i2c keys: {}`), and the `classify_line()` gap it exposed is recorded below for
the next soak, not as a reopening of this item.

**One instrument gap that gap exposed, for whoever runs the next soak:** the capture holds
**63 non-`HB` lines** — the AsyncTCP / WiFiUdp / `wifi: radio down` / `web: radio off`
cluster of §1 P13 — and `classify_line()` counts **none of them**: it knows boot, SAFE,
fatal, panic, I²C and gap shapes, and radio-layer failure lines are not a shape. A soak
can therefore exit 0 with a radio stack printing errors for 40 seconds in the middle of
the window. That is not P10's condition (this item is about bus attribution), but a
`radio_lines` counter with the same treatment as `panic_lines` — pattern, fixture,
mutation in both directions — is the cheap close, and it cannot be added to the logger
while it holds the port.

**Closed 2026-12-04 (the logger was free — no soak holding the port).** `classify_line()`
now has an error-level pass over the two shapes the two layers actually print, taken from
the capture rather than guessed: the Arduino-cores form `[26939509][E][AsyncTCP.cpp:2262] …`
and the IDF form `E (27175049) wifi_init_default: …`. It counts three named things —
`radio_lines` (AsyncTCP / WiFi\* / `wifi_*` / esp_netif / esp_phy), `fs_missing_lines`
and `other_err_lines` — under one `core_err_lines` total, and **replaying the §1 P13
captures through it is what turned the gap into a number**: across the nine
`logs/p13_fragment_20261129_[a-i].log` captures, **296 E-level core lines = 38 radio-stack
errors + 258 `does not exist, no permits for creation` + 0 anything else**
(`logs/soak_radio_replay_20261204.log`). The 258 are the Arduino core complaining that the
web layer asked for `/littlefs/app.js` and `/littlefs/style.css`, which this build does not
carry because the page ships inside the app image — so they are **noise with a name**, and
naming them is what stops a soak summary from reading "296 error lines" as a fault and from
hiding the one error line that would matter. In capture f alone: 156 lines, **70 non-`HB`**
(a fresh count, prefix-stripped — the paragraph above said 63 and that figure was not
re-measured, so treat 70 as the counted number), of which 29 are E-level: 2 radio, 27
missing-file, 0 other. Graded: `soak_logger.py --selftest` **46 fixtures, exit 0** (was 30, then 41)
— the three real error shapes must count, the ordinary radio sentences from the same capture
(`wifi: radio down`, `web: radio off`, `WIFI,1,0,600,1`) and a warning-level `W (…) wifi:`
line must **not**, the missing-file line must land in its own counter, a non-radio error
(`E (…) task_wdt:`) must count as `other` and never as radio, and the Wire core's
`requestFrom` error must keep exactly one owner (the pass runs **after** the i2c pass, and a
fixture reddens if it is moved before). Mutation battery **7 mutants, exit 0**
(`logs/soak_radio_mutation_20261204.log`, all restores byte-identical): gap re-opened by
deleting the pass, either error shape dropped from the pattern (9 and 11 fixtures red),
the radio split widened so benign chatter counts, the named-noise split deleted, the
component list narrowed to `AsyncTCP` only, and the pass reordered before i2c.
**Two limits stated, not papered over:** the counters are not in the exit-code gate —
these are exactly the lines a deliberately flooded board prints, so gating them would grade
the soak on whether somebody else attached a client, the same reasoning that keeps heap
refusals out of the gate; and `--selftest` grades `classify_line()` only, so a mutant that
deleted the **summary printing** would not redden — the port loop and the summary are
unreachable without a board, which is why the numbers above come from replaying real
captures rather than from trusting the print.

### P11 — `web_probe`'s transport comparison lost one answer and reported every
later one as a firmware disagreement — **closed, 2026-11-29**

`compare_transports` sends the same command over `/ws` and UART2 back to back and
compares the answers. On 2026-11-28 an answer window was missed part-way through the
phase (`GET CALAIR` over the web: 0 lines, marker `None`) and every pair after it
then carried the **previous** command's answer: `GET SCHEMA` "answered" `ERR out of
range` (the reply to the `SET SP2=2.5` before it), `GET FAULT` arrived with `GET *`'s
marker `#36`, and so on — 13 of the phase's 15 pairs red in one run, 4 in the next
(`logs/webprobe_exportlock_20261128_run3.log`, `_run4.log`). The board's answers were
all present and correct. Not firmware, and not the dive-lock work: the page legs and
`--export-lock` went green in the same runs.

**The mechanism, now read out of the source rather than inferred from the shift.**
The phase held **one** `Ws` for all 15 commands. `runCommand` addresses every reply to
a client id (`src/comms/web_server.cpp:137-156` → `g_ws->text(id, …)`), so a reply
produced after its window closed is still in that client's queue, and the next command
that reads the same connection receives it — with a marker counting its own lines, so
the pair looks self-consistent and no per-pair check can see the slip. The batching
comment at `web_server.cpp:79-86` is why the reply can be late at all: a SCHEMA burst
once stalled AsyncTCP's output for >13 s on this bench.

**What the tool does now** (`tools/web_probe.py`):

* one **window** per command: `web_answer_window` handshakes, asks, reads, closes. A
  late reply is delivered to a client that is gone, so it cannot move sideways;
* the pair's grade is a **three-state** function, `grade_transport_pair`: agree,
  disagree, or *not comparable*, the last one whenever a window never showed its
  answer boundary — the web's `#<n>` marker, or on UART2 the 2 Hz stream resuming.
  UART2 has no marker, so silence with no boundary is never read as "answered nothing";
* a lost boundary is retried once on a fresh window (`--compare-retries`), then reported
  `NOT EVALUATED`, and the phase adds its own check naming the pairs nobody compared
  (`--compare-window` shortens the window to witness that path on metal);
* if a self-consistent shift ever does land, the pair stays red but the detail names the
  command whose reply was quoted, so the red says "the tool's independence broke"
  instead of reading like a firmware disagreement.

| run | web load | pairs compared | pairs not evaluated | what came out red |
|---|---|---|---|---|
| `logs/webprobe_p11_calm_20261129.log` | none | 15 / 15 over 15 windows | 0 | nothing: 68 checks, 0 failures |
| `logs/webprobe_p11_flood_20261129.log` | 12 keep-alive clients alongside, 766 / 789 requests answered | 15 / 15 | 0 | only the two `/surface.csv` `503 "no memory for export"` — §1 P12, not this phase |
| `logs/webprobe_p11_heavy_20261129.log` | 24 clients + 120 half-open, 864 / 962 answered | 15 / 15 | 0 | the same two §1 P12 reds |
| `logs/webprobe_p11_lostwindows_20261129.log` | answer window forced to 0.05 s | 11 / 15 | 4 | **nothing.** 7 of the 15 first windows lost their boundary, the retry recovered 3 of them, the other 4 pairs are `NOT EVALUATED` and the coverage check says so (22 web windows opened in all) |

The last row is the item's own claim witnessed on metal: the load that used to produce
a red on every later pair now produces four not-evaluated pairs and no firmware claim.

Host grading: `--selftest` went 48 → **90 cases**, including a scripted board that
addresses replies per client and can be told to answer late (`late_for`) or to hand a
window the previous command's reply (`shift_for`), and a scripted UART2 that goes quiet
mid-answer. **16 named mutations** of the new code are in
`logs/comparegrade_mutation_20261129.log`: each reddens its named case, all 16 detected,
file restored byte-exact, 0 failures before and after. Three defects were found in the
new code by its own tests before any of it was run against a board — the marker regex's
first group is the ` dropped` suffix, not the count, so the first cut crashed on
`int(None)`; a failure text quoted the module's 6 s window instead of the one the run
was given; and the retry hid the truncation case until the planted gap was made to
repeat on every attempt.

**Fixing it also removed a quieter defect in the same phase.** `uart_reply_lines` used
to stop reading at the first `readline()` timeout — 0.5 s of wire silence — so a
multi-line answer split across a gap was compared **half against whole**. That is the
same class as the shift: a harness window that is shorter than the answer. It now reads
the whole window unless it sees the boundary, pinned by mutation C13.

**Not proven:** that the metal runs would have caught a shift on their own — none of the
three lost a boundary, so the not-evaluated path is witnessed by the forced 0.05 s run
(real board, artificial window) and the planted transcripts, not by a natural flood.
The natural-flood rows prove the other half: fifteen independent windows survive a
12-client and a 24-client flood that the old single connection did not.

### P12 — the board refuses exports for want of memory, and nothing anywhere recorded what its memory was — **closed, 2026-11-29**

Queued from the §1 P3 storm runs, 2026-11-28. Under a modest flood — 8 keep-alive
clients, no half-open sockets — `GET /dive/N.csv` answered **`503 "no memory for
export"` 6 times out of 62 answers** (`logs/storm_twotransport_20261128_c8c.log`; 2 more
in `..._c8d.log`). That refusal is the designed degradation and the route is correct to
make it: `serveDiveCsv` asks for a 64 KB block before reading any flash
(`src/comms/web_server.cpp:305`, and the refusal at `:307`) so a failed export costs no
allocation and no read. What does not exist is any record of the memory itself that
**anyone can read**. The `HB` heartbeat line — the one line the bench, `soak_logger` and
`hw_accept` all parse — carries no heap field. Corrected 2026-11-29, because the first
version of this paragraph overstated the grep: the web layer *does* watch its heap
(`noteHeap()` at `src/comms/web_server.cpp:72-75` keeps `g_minHeap`, updated on connect,
after each command, and at boot) and it even exports the number —
`uint32_t minFreeHeap()` (`:534`, declared in `web_server.h:75`) — and **nothing in the
tree calls it**: the only places the value reaches a human are the boot line
`web: AP … (heap %lu)` (`:455`) and the page greeting (`:169`), both one-shot at connect.
So the firmware told the bench "I could not get 64 KB" and told it nothing else:
not how low the heap had gone, not whether it recovered after the flood, not whether the
next export would fail. The 503 count is the *only* heap telemetry this bench can see, and
it arrives only after the allocation has already failed.

Seen again on 2026-11-29, and this time on the **surface** route rather than the dive one:
`GET /surface.csv` answered `503 "no memory for export"` during both floods run for §1
P11 — `logs/webprobe_p11_flood_20261129.log` (12 keep-alive clients, 766/789 requests
answered) and `logs/webprobe_p11_heavy_20261129.log` (24 clients + 120 half-open,
864/962). Each run logged it twice, as the HTTP fetch failure and as the missing identity
row, which is the page-side consequence: the surface log export came back as twenty bytes
of refusal text where a `SURFACE,` header and its records should have been. The dive
route's 64 KB block was not the only one that went wanting.

Why it is worth queuing rather than closing: a diver's phone retrying an export sees
refusals and the dive log shows nothing about why. And the two transports read the same
flash in two different memory shapes — the handset's `LOG EXPORT n` streams through a
sink callback (`diveLogExportCsv`, `src/comms/session_wiring.cpp:607`, 104 rows streamed
per storm run without a large allocation) while the web route collects the whole file in
one 64 KB block — so the export a diver's phone takes is the one that can fail, and it
fails invisibly. It is also the cheapest open item on this list that is not a measurement
of someone else's decision: no rig, no gas path, no C3 hardware.

**To close it:** read the heap in the heartbeat and put it on the wire as an appended
`HB` field (append-only is the rule for that line, and `soak_logger`, `hw_accept` and
`web_storm`'s parsers must all be updated in the same change — `soak_logger --selftest`'s
fixtures are the ones that break first), or cheaper still, answer a `GET HEAP` console
command. `minFreeHeap()` is already there and already called at the right moments — connect,
after every web command, boot — so the cheap version is plumbing an existing number out,
not measuring a new one; what it will *not* answer is the minimum during a window in which
no web command completed, which is what an `HB` field would.
Then have a storm run report **minimum free heap during the window** next to the
503 count, and grade it against the export's own 64 KB cap — a flood whose minimum heap
is below the block the export path asks for is a flood that *must* produce 503s, and that
is the sentence worth pinning. Whether the fragmentation is caused by the web layer's own
buffers or by the AsyncTCP socket table is a separate question this telemetry would make
answerable; nothing here claims which it is.

#### Closed 2026-11-29: the number is on the wire in three places, from one owner

Both suggested shapes, plus the counter the suggestion did not mention, so that no
copy of the number can drift from another:

* **`src/comms/heapwatch.{h,cpp}`** is the single owner. `note(free, biggestBlock)`
  keeps the last sample and a CAS-loop floor (the beat task, the web task and the
  export path all sample; `if (f < min)` on three cores loses samples), `format()`
  writes the answer line, and `kExportBlock = 64u * 1024u` is now the constant both
  web routes malloc — the routes used to type `64u * 1024u` themselves in two places.
  The only device read, `sampleDevice()` (`ESP.getFreeHeap()` plus
  `heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT)`), is declared in the header
  and defined in `main.cpp`, so the module is host-buildable and every case below runs
  on the host.
* **The console beat appends four fields**, per the append-only rule:
  `… railstate=0 heap=191204 heapmin=191192 heapbig=110580 expref=0`. A soak that
  straddles this flash reads every line it can and the summary says how many came from
  an image that could not say.
* **`GET HEAP`** answers `HEAP,<free>,<min>,<big>,<refusals>` on **both** transports,
  from the same counters, and is in `docs/HANDSET_PROTOCOL.md` §3/§4 and in
  `hw_accept.py`'s command matrix and `web_probe.py`'s cross-transport table.
* **`expref=`** counts refused web exports, and a refusal samples the heap *before* it
  counts, so the moment of failure is in the record and not merely near it. The web
  layer's private `g_minHeap` / `minFreeHeap()` — dead, and the shape this item was
  about — is gone, and a test reddens if a private minimum comes back.

**The pairing the item asked for, measured the same day on the flashed board.**

| run | what the beats said | what the clients saw | the grade |
|---|---|---|---|
| `web_storm` 8 clients + 120 half-open, 40 s (`logs/p12_storm_8c_d_stdout_20261129.log`; console `logs/p12_storm_8c_d_20261129.log`) | the tool's own line, verbatim: `9 beats: min free 117928, board floor 117928, biggest block down to 38900, firmware export refusals 19 (the export routes ask for 65536 in one block)` | 156 of 181 answered, of which **19 × `answered-503`** | **PASS, as arithmetic**: 19 counted = 19 seen, and the beats explain them — the flood's first beat reported 38 900, and two consecutive beats at +19.9 s and +24.9 s sit at **65 524, twelve bytes under** the 65 536 the routes ask, across which the counter went 15 → 17. Run total: **0 failures** |
| the same shape earlier that day, first flood of a different boot (console only: `logs/p12_storm_8c_20261129.log`; that run's stdout was not kept, so its client-side tally is not cited) | 12 beats: the block went 110 580 → 69 620 → **55 284** by +23 s, then back to 81 908 by +48 s; `expref=` reached 8 | not in the kept artifact | the beats alone: 55 284 < 65 536, and 8 refusals the firmware itself counted |
| a second flood in that boot, ~10 min later (`logs/p12_storm_8c_b_stdout_20261129.log`) | `8 beats: min free 132428, board floor 107604, biggest block down to 31732, firmware export refusals 8` — the counter did **not** climb in this run | 0 × 503; the flood answered 4 of 80 | **NOT EVALUATED** — beats are 5 s apart and the low moment and the export requests need not overlap; the tool refuses to grade that either way (its one red is the flood reaching nobody) |
| `web_probe --handset` (`logs/p12_webprobe_pairing_b_20261129.log`) | `GET HEAP` on UART2: `HEAP,162228,107604,36852,14` | `/surface.csv` and `/dive/2.csv` both refused | PASS: 14 counted ≥ 2 routes refused, and 36 852 < 65 536 explains both refusals without a guess |
| `hw_accept.py` full battery (`logs/p12_accept_full_b_stdout_20261129.log`) | 57 beats, block never under **110 580**, `expref=0`; the handset's floor sits inside the bracket the beats make (`191184 >= 191184 >= 171340`) | no export refused | **190 checks, 0 failures** |

The ruler is the firmware's own number, not a remembered 64 KB: `hw_accept.py`
reads `kExportBlock` out of the header at import (same join pattern as
`TASK_STALL_CONTROL_MS`), `web_storm.py` and `web_probe.py` import that reader rather
than a second copy, and `--selftest` reddens if the define is renamed, rewritten as a
sum, or unreadable. The three tools parse ONE wire format: `web_storm` imports
`hw_accept`'s `HB_HEAP_RE` instead of keeping its own, and
`hw_accept --selftest`'s soak-contract legs check `soak_logger`'s copy against it —
including the case where the tail matches and captures nothing, which used to crash
the selftest with an `IndexError` instead of naming the broken contract.

**Witnesses, both directions.**

* `test/test_heapwatch` (new, 13 cases, host): the floor only goes down; the largest
  block is the last sample, not a floor; a concurrent sampler cannot lose the lowest
  sample (three threads, planted values); `format()` is byte-exact; a small buffer is
  refused rather than truncated; a reset is a boot; the `HB` tail is appended after
  `railstate=` and in order; the web layer samples at ≥ 4 points and owns no minimum of
  its own; and the two cross-language joins — every tool parses `heapbig=`, and the
  protocol document publishes `HEAP,<free>,<min>,<big>,<refusals>` verbatim.
* `test/test_router`: `GET HEAP` answers the four counters in the published order from
  planted samples, is NOT in the settings registry (it is a status query), and SAFE mode
  refuses it the way it refuses `GET FAULT`.
* `hw_accept --selftest` **218 checks, 0 failures**, of which the new legs are 19 heap
  cases (missing tail, `heapbig > heap`, a rising floor, a refusal reported clean, the
  block exactly at the ruler passes and one byte under it reddens, the handset's floor
  outside the beats' bracket, the matrix row that stopped asking `GET HEAP`, regex group
  order, and the scan that the live run calls `grade_heap` at all), plus 6 heap legs in
  the soak-contract join and 14 for the air-calibration verdict; `web_storm --selftest`
  **56**; `web_probe --selftest` **121**; `soak_logger --selftest` 9 fixtures.
* Mutations (`logs/p12_mutation_20261129.log`): **14 applied, all caught**, each file
  restored from the text read at the start and verified by sha256. H1 the ruler's `>=`
  → `>`; H2 a rising floor stops reddening; H3 a refusal reported clean; H4 the
  handset↔console join dropped; H5 the section never called on metal; H6 `soak_logger`
  matches the tail and captures nothing; S1 a fragmented flood with no refusal becomes
  a PASS; S2 the 503 tally stops meeting `expref=`; S3 the console reader drops the
  fields; P1 `GET HEAP` compared byte-identical (6 checks); P2 the shape gate off (4);
  P3 a refusal nobody counted; P4 the pairing not called; C1 the calibration verdict
  bug below.

**What the four numbers do *not* settle.** `heapmin` is a floor of samples, not a
record: the lowest value between two 5 s beats is not reported, and one line can
briefly carry `heapmin > heap` mid-update. Both limits are now in
`docs/HANDSET_PROTOCOL.md` §4 next to the line. And the flood's fragmentation is still
unattributed — the telemetry makes the question answerable, it does not answer it, and
the observation that it is now *visible* is a new item: **§1 P13**.

---

### P13 — a flooded board's biggest free block sits under the export block while 160 KB is free, and whether it comes back is not predictable — **closed, 2026-11-29**

Sighted by the telemetry §1 P12 put on the wire, on 2026-11-29, across four boots and
three tools' logs of one afternoon. The quantity that matters is the **biggest
contiguous block** (`heapbig=`), against what a web export asks for in one allocation
(`kExportBlock` = 65 536 B):

| boot | moment | `heapbig` | `heap` | what the same log shows |
|---|---|---|---|---|
| A | its first flood's beats, `logs/p12_storm_8c_20261129.log` | 110 580 → 69 620 → **55 284** at +23 s, back to 81 908 at +48 s | 124 276 min | `expref=` reached 8 in that window |
| A | ~10 min later, second flood, `logs/p12_storm_8c_b_20261129.log` | **31 732** at +4.8 s, then 34 804 for eight beats, 36 852 at +49.8 s | 132 428 min | the counter did not move (8), because the flood reached 4 requests |
| A | ~20 min later, `logs/p12_webprobe_pairing_20261129.log` then `..._pairing_b_...log` | **36 852** in both | 161 988, then 162 228 | both legs refused `/surface.csv` and `/dive/2.csv`; the tool's pairing line reads `(12 >= 3)` in the first and `(14 >= 2)` in the second, next to `[PASS] the refusal is arithmetic (biggest block 36852 < 65536)` |
| D (the next boot) | the full acceptance battery, `logs/p12_accept_full_b_stdout_20261129.log` | 110 580, never lower across 57 beats | 191 424 | no refusal, 190 checks 0 failures |
| E | mid-flood, `logs/p12_storm_8c_d_20261129.log` | 38 900, 77 812, 57 332, **65 524**, 65 524, 110 580, 65 524, 86 004, 110 580 beat by beat | 117 928 min | 19 refusals, and the last beat of the window says the block is back at 110 580 |
| F | the flood never landed (16 × EHOSTUNREACH), `logs/p12_storm_8c_c_20261129.log` | **73 716** and did not move for ten beats | 148 960 | 0 refusals: a board nothing is hammering keeps a block above the ruler |

Three things follow from those rows and none of them was known before the field existed.

**Free bytes are not the limit.** 162 228 B free and 36 852 B in the biggest piece, and
both exports a diver asks for failed. A `free`-only telemetry line would have called
that board healthy.

**Within one boot the block does not behave like a quantity that relaxes.** In boot A it
recovered to 81 908 while the first flood was still running, then sat between 31 732 and
36 852 for at least the twenty minutes that took it to the two `web_probe` legs, where
the same exports refused. In boot E it crossed the 65 536 line **five times inside one
flood** — under, over, under, over, over — while 19 requests were refused. Nobody has
explained the difference between those two boots, and this document does not claim to.

**The refusal counter is monotone per boot on purpose**, so `expref=14` next to
`heapbig=36852` says both "this happened" and "it can still happen"; it does **not** say
an export would fail right now, and `heapbig=` is the field that does. In boot B the
counter stayed at 19 for the last three beats while the block was 86 004 and 110 580 — a
reader who watched only the counter would keep expecting refusals that the block says
are now impossible.

Not claimed here: that the fragments are the web layer's buffers rather than the
AsyncTCP socket table; that a reboot is the right answer; that the 64 KB block is the
right size; or what a fix costs. What is claimed is the table above, every row from a
log this repo keeps.

**The measuring leg exists now, and it found things the plan for it did not expect.**
`tools/heap_fragment.py` walks one boot through five labelled windows — `idle`, `flood`
(`web_storm.py`'s clients, paths and shape-derived floor, imported rather than rewritten),
`after` (load off, access point still up), `ap-down` (`WIFI OFF` sent over the wired
handset link, never the console) and `ap-up` — and reports `heapbig` per phase: its
minimum **and** the state the window ended in (the highest block in its last four beats),
because those are different questions and the first cut confused them. Both transports are
read at every phase edge (`GET HEAP` and `GET WIFI` on the handset link, the beat stream on
the console). Nine legs, 2026-11-29,
`logs/p13_fragment_20261129_a…_i` (each
`_x_stdout.log` is the report, `_x.log` the beats it reads). Columns are `heapbig`: idle →
flood minimum → `after` (minimum / last four beats) → AP down → AP up.

| leg | shape | the load claim | `heapbig`: idle → flood minimum (its tail) → `after` minimum / tail → AP down → AP up | refusals↔503 | Q1 / Q2 / Q3 / Q4 |
|---|---|---|---|---|---|
| a | 8 clients + 100 half-open, 40 s flood, 70 s after | PASS: 45 answered of 144 attempts | 110 580 → **59 380** (tail 102 388) → 102 388 / 110 580 → 110 580 → 110 580 | MISSING | YES / YES / n/e / SAME † (radio bracket 14/15) |
| b | 12 + 160, 150 s flood, 150 s after | FAIL: 368 connects failed with EHOSTUNREACH / ENETUNREACH: the bench was not associated with the access point, so the flood phase measured an idle board | 110 580 → **1 524** (tail 40 948) → 42 996 / 47 092 → 110 580 → 110 580 | PASS | n/e / n/e / n/e / n/e † (radio bracket 14/15) |
| c | 8 + 100, 120 s, 90 s after | NOT EVALUATED: 24 connects failed with EHOSTUNREACH / ENETUNREACH and the bench's radio was re-armed 1 time | 110 580 → **57 332** (tail 90 100) → 90 100 / 110 580 → 110 580 → 110 580 | PASS | n/e / n/e / n/e / SAME † (radio bracket 14/14) |
| d | 8 + 100, 120 s, 90 s after | PASS: 112 answered of 277 attempts | 110 580 → **61 428** (tail 61 428) → 61 428 / 110 580 → 110 580 → 110 580 | PASS | YES / NO / YES / SAME † (radio bracket 14/15) |
| e | 12 + 160, 150 s, 150 s after | PASS: 77 answered of 466 attempts | 110 580 → **65 524** (tail 110 580) → 110 580 / 110 580 → 110 580 → 110 580 | PASS | YES / YES / n/e / SAME † (radio bracket 14/15) |
| f | 8 + 100, 120 s, 90 s after | PASS: 101 answered of 258 attempts | 110 580 → **45 044** (tail 110 580) → 110 580 / 110 580 → 110 580 → 110 580 | PASS | YES / YES / n/e / n/e  (radio bracket 14/14) |
| g | 12 + 160, 150 s, 150 s after | PASS: 120 answered of 499 attempts | 110 580 → **45 044** (tail 106 484) → 106 484 / 110 580 → 110 580 → 110 580 | PASS | YES / YES / n/e / n/e  (radio bracket 14/14) |
| h | 12 + 160, 150 s, 150 s after | PASS: 96 answered of 482 attempts | 110 580 → **65 524** (tail 94 196) → 110 580 / 110 580 → 110 580 → 110 580 | PASS | YES / YES / n/e / SAME  (radio bracket 14/15) |
| i | 16 + 200, 180 s, 180 s after | PASS: 144 answered of 770 attempts | 110 580 → **12 276** (tail 73 716) → 102 388 / 106 484 → 110 580 → 110 580 | PASS | YES / YES / n/e / SAME  (radio bracket 14/14) |

† Legs `a`, `b`, `c`, `d`, `e` ran before the report printed a tail column. Their tails are
re-derived from the beat logs by re-labelling the beats backwards with the report's own
per-phase beat counts — a reconstruction that only counts if it reproduces every phase's
reported minimum (it does, on every leg), and it is cross-checked against the console's own
radio lines: the per-leg beat counts inside those lines are printed in the table, and every
leg has at most one `ap-down` beat outside them (the beat taken while `WIFI OFF` was taking
effect). `b`'s report predates two more rules: its four phase answers all print `NOT
EVALUATED` with a bare beat-count reason, which no current grader produces, and its load
claim was keyed on the errno list rather than the shape floor — so its four answers are that
cut's, not this one's. `c`'s phase answers do stand (its load claim was NOT EVALUATED for the
same errno reason; re-keyed on the floor it grades, 96 answered of 280 against a floor of
32), but they are keyed on the phase minimum. `d`'s Q2/Q3 (`NO` / `YES`) were printed under
that same superseded rule, and its reconstructed tail —
110 580 — puts the block back over the ruler
before `WIFI OFF`, so today's tool prints `NOT EVALUATED` for Q3 there. The table shows what
each cut printed; the paragraphs below read it under the current rule. `f` and `g` carry a
`[FAIL]` each that is this tool's own clock bug, caught by the check that compares beats
with console lines: their load, refusal and phase numbers stand, their two AP answers do
not (§5).

**The load takes it under, and on every leg where the load graded the refusals are
arithmetic.** On the seven legs whose load claim graded — `a`, `d`, `e`, `f`, `g`, `h`, `i` — the flood-phase
minimum of `heapbig` is 59 380, 61 428, 65 524, 45 044, 45 044, 65 524, 12 276, against the 65 536 the routes ask for in one
allocation, and the flood-phase block is under the ruler on every one of them. Where the
report carried the clients' 503 counter, the firmware's counted refusals and the refusals
the clients saw are equal or one apart (d: 17 counted / 17 seen; e: 11 counted / 11 seen; f: 29 counted / 29 seen; g: 24 counted / 24 seen; h: 17 counted / 16 seen; i: 36 counted / 33 seen); `a`'s cut predates that counter, so its
pairing row prints MISSING and the table says so. The tool's `refusal_pairing` check grades
that pair rather than asserting it. The boot's idle value is 110 580 on all nine.

**Whether it comes back is not one behaviour, and these legs did not unify it.** On
`a`, `c`, `e`, `f`, `g`, `h`, `i` the block was back over the ruler somewhere in the post-load window — on `e`,
`f` and `g` it read 110 580 for every beat of it, and its last
four beats were over the ruler on all of them. On `d` its bottom sat at
61 428 while its last four beats read
110 580, and the wired `GET HEAP` at that same boundary read
86 004: the quantity moved in the seconds between two reads of
it. On `b` it stayed pinned between 42 996 and
47 092 for twenty beats with no client connected, and did not
recover until the radio went down. That is the same spread the four-boot table above
showed, now with the phases labelled — which is what makes it a question about the
sequence rather than about when someone happened to look.

**The AP-down half is narrower than it first looked, and the tool now refuses to overstate
it.** On `a`, `c`, `e`, `f`, `g`, `h`, `i` — and on `d`, by the reconstructed last four beats of its post-load
window — the block was already over the ruler when `WIFI OFF` was sent, so the AP-down
reading says nothing there, and the current tool prints NOT EVALUATED rather than "the
access point went down and the block came back" (`d`'s own report, written before that
rule, printed `YES`: §5). The one leg where a low block was still there when the radio went
down is `b`: its ap-down edge reads 47 092, all 15 beats the console brackets read 110 580, the firmware's own `WIFI,0,` answer appears 2 times inside that window, and its load claim is FAIL. So the sentence that survives is about a state, not about its cause:
**a post-load block that stays under the ruler with nobody connected comes back when the
access point is taken down** — and on `b` at least, the flood that made that state was not
measured.

**Taking the access point back up changed nothing on any leg**: every leg's `ap-up` beats
read 110 580, the same as its `ap-down` beats. A layout that does not re-fragment when
the AP returns is a different finding from a live socket holding a fragment, and this bench
cannot separate them with a leg that ends with the block healthy.

**What the legs do not settle.** Which allocation holds the gap: `heapbig` is
`MALLOC_CAP_DEFAULT`, so a fragment held by another capability set is invisible, and the
tool prints that caution on every leg. Whether the beat saw the low moment: the beat is 5 s
wide and `heapmin`/`expref` are per-boot samples, not records. And the bench itself: the
board's own access point stopped answering this PC mid-window at 12 clients + 160 half-open
(368 × EHOSTUNREACH in `b`, 24 in `c`) while the console's own `WIFI,1,0,600,1` line at
312.66 s of `b` still claimed one associated station — a second-hand observation from the
client's errno, with no board-side line naming the loss, and now its own entry (**P14**,
below), because it caps which shapes this bench can run.

**What is left to work on.** The attribution: the phases say what the block does under
which state, not which owner holds the bytes. The tool's next useful leg is the squeeze
`--expect-depth` variant with the flood running and the AP down at the same time, which no
leg here has run; and a second battery at more than one boot per shape, because the
`after`-window spread above is one sample per shape. The measurement itself is in
BENCH.md.


A second decision, separate and cheaper to reason about: what a route does when it
cannot get its block — refuse, as now, or stream the way the handset path does, which
never asks for one at all (`diveLogExportCsv`, `src/comms/session_wiring.cpp:607`).
§1 P12's table is the evidence: the streamed handset export never once failed in a
window in which the web route's did. **Taken 2026-11-29: stream** — that is §1 P15
below, and the wrapper named in this paragraph is gone together with the buffered
path it wrapped; the sentence above records what existed when P13 was filed.

**Closed 2026-11-29, on two legs.** First, the §1 P16 PC-Wi-Fi fault was checked for
contamination and does not touch this finding's evidence: every claim in the table and
the nine legs rests on the **console wire** — the board's own `heapbig=` samples — and
each leg's flood-reached-the-board gate passed on board-side counters (rising heap
cost, refusal deltas matching), never on the client's errno; the legs' *client-side*
answer tallies are floors (§1 P16), and none of this section's claims depends on them.
Second, the consequence that made the number worth chasing is closed by §1 P15: no
export pays for the ruler any more, so "the block dips under it and returns
unpredictably" is no longer a question anyone has to act on. The attribution — which
owner holds those bytes — and the squeeze `--expect-depth` battery were the deeper
study the section itself called curiosity-grade once the allocation was gone; they
stay described here as legs the tool *can* run, not work queued. What remains true
from P13 forever: a board's biggest contiguous block under load is not its free heap,
and the six-row four-boot table plus the AP-down witness on `b` are the measurement of
that. What is closed: the expectation that the firmware must do anything about it.

**A witness from 2026-12-02 that moves the squeeze's trigger off "under a web flood"
entirely:** the 24 h soak (`logs/soak_20261201_171147.log`, read mid-run — 13 528 beats
at 11:59) put the block under the ruler **with no web request served at all**. `heapbig`
fell 110 580 → 106 484 → 94 196 → 25 588 → **1 716** in four beats (00:28:57 → 00:29:12),
free heap 187 880 → **80 472**, and stayed under 65 536 for **443 consecutive beats
≈ 37 min** (00:29:07 → 01:05:59). Then, at **01:06:03–01:06:04**, in the same second:

```
[01:06:03] wifi: radio down (idle: no station for WIFI_IDLE_MIN)
[01:06:03] E (28510614) wifi_init_default: esp_wifi_get_mac failed with 12289
[01:06:03] web: radio off
[01:06:04] HB … heap=228136 heapmin=80472 heapbig=110580     (previous beat: 125900 / 8692)
```

So the owner of those bytes is now named, and it is the **radio**: the idle policy
(`WIFI_IDLE_MIN` default 10 min, `src/comms/settings.cpp:92`; the cause string is
`main.cpp:2296`) took the stack down, and the block came back and free heap rose to
**228 136 — 40 KB above the 187 880 the board held with the radio up**. 110 580 is not
this board's resting block; the resting block **with the radio up** is smaller, and
whatever churned at 00:28:57 pushed it to 1 716 for half an hour.

What the same 63 non-`HB` lines in the capture say about those 37 minutes: 59 of them sit
inside it, at 00:29:06–00:29:46 — `tcp_accept(): _accept failed: pcb is NULL` (AsyncTCP,
×54) and `endPacket(): could not send data: 12` (WiFiUdp, ×5). So the radio stack was
failing to take connections and failing to send UDP while the block was at 1 716, and
`expref=0 expab=0` says no HTTP request was ever served or refused in the window.

Three things this settles and one it does not. It settles that P13's squeeze **does not
need a served client** — no leg of the flood table was running here, and the block still
went under the ruler. It settles that **110 580 was never a resting value**: every leg
that quoted it sampled a radio-up boot, and this soak watched the radio's own footprint
(≈40 KB) leave in one beat. And it prices what §1 P15 bought: the identical shape in the
P12 storm produced 19 counted export refusals; here, with the block at 1 716 for 37 min,
the routes asked for nothing and `expref=0` across 13 528 beats is the measurement, not
an assumption. What it does **not** settle is what started the churn at 00:28:57 — the
`pcb is NULL` errors arrive 9 s *after* the block had already gone, so they are a symptom
in the same stack, not the trigger. Attribution one level deeper needs a per-owner byte
budget, which the beat line has no field for, and that is the study P13 already labelled
curiosity-grade once the 64 KiB allocation was gone.

Comparators so this is not read as a standing condition: the previous 20.4 h idle soak
(`logs/soak_20261130_204214.log`, 14 713 beats) never took the block off 110 580, and
`logs/soak_20261129_205938.log` reached 55 284 for 2 beats — milder, and in neither case
did a client pay for it.

---

### P15 — the web's two CSV downloads stop asking for one contiguous 64 KiB block: they stream — **closed, 2026-11-29**

This is §1 P13's second open decision, taken on the evidence §1 P12 and §1 P13
already put in this document. Both web routes malloc'd one contiguous
`heapwatch.h::kExportBlock` (65 536 B) before reading any flash; behind them
`DiveStore::exportCsv` malloc'd the whole dive file, capped at 48 KB — a bigger
file answered `no such dive` while sitting there readable. The flood legs refused
`503 "no memory for export"` 17 / 29 / 33 times for the clients in legs d / f / i
while the per-boot counter ended those legs at 58 / 98 / 175
(`logs/p13_fragment_20261129_{d,f,i}{,_stdout}.log`), and the handset's
`LOG EXPORT n` — which always streamed through a sink callback and never asked for
a block — never once failed in a window in which the web routes did.

**What shipped.** The chunked row walk lives in `logfmt` (host-built, host-tested):
`csvRowNext` / `csvRowSummary` for dive files and `surfaceCsvRowNext` for the
surface log, driven by a caller-supplied `ByteReader`, so the web and the handset
now walk the same bytes with one set of stop rules — the whole-file slurp and its
48 KB cap are deleted, and `test_uartlink` keeps the handset path honest against
the same walker. The web serves them through `AsyncWebServer::beginChunkedResponse`
(the library defers the filler when the socket has no room, and returning 0 from
the filler ENDS the response, so 0 means only "the file ended" or "cut on
purpose"). Slots are bounded statics — two dive streams and two surface streams,
handles partitioned so a live handle is never re-taken — and a request past the
pool answers `503 "export already streaming"`, deliberately NOT counted in
`expref=`: the board is out of slots, not out of memory, and the two 503s are two
facts. The routes prime the first row before sending so a 404 stays honest after
the 200 is cheap, and `onDisconnect` releases a hung-up client's slot without
counting it.

**The dive-edge exposure P2 was closed as a policy for is now re-asked where the
read actually lives.** A streamed read runs over seconds, so one decision at the
request cannot cover it: every chunk re-asks the header's rule
(`exportlock::csvStreamMayContinue`), and unknown is diving there too. The surface
route has no dive lock but watches the store's new `compactions()` counter, taken
with the identity row and the record count under the log mutex at open — a
compaction mid-stream aborts the stream rather than sending rows from two
generations of the file. `diveLogExportCsv` / `surfaceLogExportCsv` (the
`session_wiring.cpp:607` wrappers) are gone; the handset reaches the store through
the link's own export hook, already inside the session lock.

**A stream that is cut cannot take back its 200, so the honesty lives where it can:
on both sides.** The client compares the file's own promise with the rows that
arrived — the surface view against its identity row's count, the dive view against
the `M,` trailer's snapshot and event counts, and a dive with NO trailer row is
flagged `no trailer row: file truncated` in its own right. The board's half is the
new `expab=` beat field and the sixth field of `HEAP,` (append-only; a five-field
`HEAP,` is no longer a legal answer and `web_probe`'s shape gate reddens one). No
new wire sentence was invented for an abort — inventing a second way to say it is
how two transports drift.

**The crossing is measured, not remembered.** `test_the_block_crossing_is_measured_
not_remembered` bisects the fixture's own rows: this firmware's CSV text passes the
65 536 B block between 914 rows (65 535 B) and 915 rows (65 607 B) — about 6 h 57
min at the bench's 30 s dive grid. The soak-sized fixture (1400 rows: 51 881 B of
file, 100 527 B of CSV) put 486 rows PAST the block — the buffered route's answer
to a dive like that was a 200 whose body stopped at the ruler and said nothing.
`kExportBlock` stays in the header as the ruler every log artifact in `logs/` is
graded against, and `test_heapwatch` pins that no route mallocs it any more — a
constant that measures while a route quietly allocates is the drift that suite
exists to catch.

**The bench reads the append everywhere.** `soak_logger`, `hw_accept`, `web_storm`
and `heap_fragment` parse `expab=` (optional group: every pre-P15 leg still
parses, and absence grades NOT EVALUATED, never a quiet zero); `web_storm`'s flood
clients now classify each 503 by its body and pair only the memory-worded and
unworded ones against `expref=`, leaving slot-cap refusals reported but unpaired;
`web_probe` splits the two vocabularies the same way and refuses to guess a
bodyless 503 into either bucket. 494 native tests pass in `native` and `native_o2`
(was 482), the esp32 image builds (Flash 80.0%), and every new contract was
planted wrong and caught: **18/18** in `logs/p15_mutation_20261129.log`, including
the window that loses unread bytes, the CRC stop that stops reporting truncation,
the filler that stops re-asking the dive rule, the uncounted cut, the renumbered
`HEAP,` line, and the page that stops flagging a missing trailer.

**Witnessed on metal the same day, 2026-11-29** (`logs/p15_witness_20261129.log`,
`logs/p15_storm_8c_a{,_stdout}_20261129.log`, `logs/p15_cut_race_20261129.log`,
firmware at this section's own commit, flashed with the explicit-port gate):

* the P13 heavy shape rerun — 8 clients + 100 half-open, 40 s, plus the handset
  export leg (13/13 acked, 104 rows streamed) — fragmented the board to a
  `heapbig` of 59 380, *under the ruler*, and produced **0 `no memory` refusals
  and a flat `expref=` 0**, against 17 / 29 / 33 client 503s and 58 / 98 / 175
  counted in legs d / f / i. The block still moves under load — it simply is not
  what an export pays for any more. The leg's one 503 was the **slot cap**
  (`export already streaming`, two of the flood's own export requests overlapping
  a third), graded NOT EVALUATED against the counter exactly as designed, and the
  tool refused to call the block-vs-503 pairing arithmetic any more.
* `web_probe --handset /dev/ttyACM1 --dive-cycle --export-lock`: 86 checks,
  0 failures — and note the refusal during a dive is still the request-time 409
  `export locked in dive`, so the lock leg alone never exercises the abort path.
* the abort path itself was raced on purpose: `GET /dive/8.csv` opened,
  `DIVE START` on UART2 into the stream. The client held `200` with 8 bytes, one
  row, **no trailer row** — the page's truncation check is what names that file
  cut, not a status code — and the board answered `HEAP,178696,138440,110580,0,2`:
  the sixth field moved 1→2 with the cut (and again 2→3 in the repeat race, a
  second boot's stream). `DIVE END`, and the same URL answered the whole file,
  trailer row included, byte-identical across two fetches. A first probe attempt
  is deliberately NOT in the artifact: the PC's wlan0 was disconnected after the
  flash reset and every fetch timed out — recorded here so the next reader knows
  what a void leg looks like.


---

### P14 — under a storm shape the board's access point stops answering this PC, and nothing on the board says so — **closed as this PC's hardware fault, 2026-11-29 (§1 P16)**

Raised by the §1 P13 legs, not by the firmware review, and it is a bench item: it caps
which shapes this bench can put on the board, and one P13 leg was already lost to it.

**What was observed.** At 12 clients + 160 half-open (leg `b`) the bench's connects to
192.168.4.1 started failing with `EHOSTUNREACH` partway through the flood window:
368 of them, with 32 answers in the same window, against a floor of 60 — so
that leg measured a board nobody was talking to, and the tool reddened it. At 8 + 100 (leg
`c`) it happened too and the bench repaired it: 24 unreachable connects, and the
capture names the loss in its own words — "this PC is no longer associated with the board's AP" — with the tool's `nmcli`
reconnect immediately below it and `(rejoined ESP-CCR-3828 on attempt 1: the server
answered)` three lines later. The board's own console lines bracketing that annotation are
stamped 144.16 s and 144.66 s. Both files: `logs/p13_fragment_20261129_b{,_stdout}.log`,
`logs/p13_fragment_20261129_c{,_stdout}.log`.

**What the board says about it: nothing.** In leg `c` the wired handset link is answered
throughout — `WIFI,1,0,600,1 at 56.29 s` immediately before the loss is noticed, `WIFI,1,0,600,1 at 184.76 s` immediately
after the bench reconnects: access point up, **one station associated** in both, and
nothing between them about a station leaving. The beat's `WIFI` fields say the same all
the way through. The station counter is not a witness of this PC's association: it keeps
claiming one station while that station cannot open a socket.

**Not claimed.** Whether the board's AP dropped the station, stopped answering it, or the
PC's own client fell over — 392 unreachable connects across the two legs say
something on the bench's side failed, not which side. Nor whether the shape or the count
matters, nor whether anything a diver would notice is involved at all: a diver's phone is
not a bench running 160 raw sockets. What is claimed is the numbers above and the board's
silence about them.

**What would close it.** A witness that is not the client's errno: a bench-side association
log (`iw dev wlan0 station dump`, or the tool's own nmcli probes) run across a heavy shape,
so the loss gets a time and a side. Then decide whether it is a bench limit to document in
BENCH.md — which shapes this PC can drive — or a firmware one to open as its own item.

**Closed from the PC side on 2026-11-29 — see §1 P16.** The non-client witness asked for
above exists: the kernel journal. It shows this PC's Wi-Fi driver dying by itself, in the
same windows, with the association kept up underneath it — which is exactly the "one
station associated while that station cannot open a socket" state P14 had to describe as a
paradox. The heavy-shape numbers stay a bench limit until a rerun on repaired hardware
says otherwise; what is re-attributed is *which* side failed.


---

### P16 — the bench PC's own Wi-Fi driver crashes every 10–45 s, and the dashboard's "board down" is that, not the board — **closed as this PC's hardware fault, 2026-11-29**

Found watching the flap itself, and it started as a question about the page: the web
dashboard periodically shows **NO DATA — the radio is off in a dive, or the link is
down**, goes green again a few seconds later, and the same window a phone sees fine —
the user's "it does not happen on mobile" is what pointed the bench at itself.

**What watching produced** (page sampler in the browser, board beats from
`tools/soak_logger.py`, `ping -i 0.4`, curl timelines — all in one clock window):

* The page's WebSocket is never dropped during a flap: the pill stays `live` and only
  the 3 s silence rule (`web_page.h`, `Date.now()-lastRx>3000`) greys the banner; then
  the queued replies arrive as a burst — "it flows back with a few lines" is the queue
  draining, not the link recovering.
* The board never notices anything: console beats every 5 s with monotone `smp=` across
  every flap, `worst=4` ms, `heapbig=110 580`, no stall, no WIFI line, no boot.
* On the PC, TCP to the board dies in blocks: curl `connect` in 5–27 ms (SYN lands) then
  **no answer at all for ~3–10 s**, in ~10 s blackouts every ~13–20 s; ICMP to the same
  IP answered through them at 7–13 ms. 24 of 150 curls failed inside one such window.
* The kernel journal names the side. `iwlwifi 0000:05:00.0` (Intel 9260, firmware
  `46.7e3e4b69.0`, kernel 7.3.6-3-cachyos):
  `Queue 10 is active on fifo 1 and stuck for 10000 ms` followed by
  `Microcode SW error detected. Restarting 0x2000000.` — a 10 s TX-queue stall, a
  firmware crash, a device restart, while wpa_supplicant keeps the association and the
  kernel keeps replying to ping. **209 of these crashes on 2026-11-29 alone** (first at
  02:53:35), 63 on 2026-11-28; during the observation they fire every 9–45 s.
* Signal is not the variable: the board's AP is at **−28 dBm**, 81/150 MBit/s — a clean
  close link. The mobile client that *doesn't* flap is the discriminator the bench
  should have used first.

**What it re-attributes.**

* The dashboard flap: the PC's radio, for 10 s at a time. Nothing firmware-side was
  involved, and `expref=`/`expab=` stayed flat through every window.
* §1 P14's `EHOSTUNREACH` storms and its "station counter claims one station while that
  station cannot open a socket": the driver is alive enough to hold the association and
  answer ICMP, dead enough to stall TCP — the paradox is the restart, not the board.
  P13 legs d–i were run on 2026-11-29, a day with 209 driver crashes; their **firmware
  counters (console beats, `expref=`, the board's own answers) are unaffected** — the
  console is a wire — but their *client-side* answer tallies are floors, not measurements.
* §1 P15's own witness leg `p15_storm_8c_a` (ran ~18:35:30–18:37:26; crashes logged at
  18:35:29, 18:36:45, 18:36:54, 18:37:01, 18:37:15, 18:37:25): its load was delivered
  over a crashing Wi-Fi card. Its graded claims — 0 memory refusals, flat `expref=`,
  the slot-cap 503 classified correctly — come from the console and the firmware's
  counters and stand; the client-side `answered-200 48` total is a victim and is now
  labelled so on the leg.

**Not claimed:** whether any particular P13 `EHOSTUNREACH` cluster coincides with a crash
line — the legs' epoch windows have not been cross-checked against the journal
line-by-line. What IS claimed is that during 2026-11-29 this PC's Wi-Fi was down ~10 s at
a time every tens of seconds, with kernel evidence, while the board's beats never blinked.

**Next step (a bench-hardware decision, not taken yet).** This is the PC's own hardware
at fault — the Intel 9260 card and its firmware — not the bench tooling and not the
controller, and the controller is exonerated by its own beats through every crash. Repair
or replace the card before any further heavy client-side shape is believed: the loaded
9260 firmware (46) is the newest installed; the known workaround directions are the
TX-aggregation quirk (`iwlwifi.11n_disable=8`) and trying the older installed firmware
(34/38 are on disk). A rerun of one P13-shape leg after the repair is optional — it is
only needed if a *client-side* heavy-shape number is ever wanted again; P13 and P14 are
closed on the console-wire evidence, which never depended on this card.

### P17 — an unsolicited `IllegalInstruction` panic at idle, 63 minutes into a soak — **CLOSED 2026-12-07, named non-reproduction (owner's ruling); the dump-retention half survives as P27**

Found by the very soak §1 P10 was waiting on. At **2026-11-30 21:45:27**
(`logs/soak_20261130_204214.log`) the board took a hardware reset it had not been
asked for, and the panic's own first line survived — badly garbled, but readable:

```
…tation Error: Core… 0 panic'ed (IllegalInstruction). Exception was unhand…
rst:0x7 (TG0WDT_SYS_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)
reset reason: TASK_WDT
```

This is the **first unexpected panic in any log this repo owns**. Every other
panic-class line in `logs/` (`grep -ahoE 'Guru|IllegalInstruction|abort\(\)' logs/*.log`)
is an `abort() was called at PC 0x400fc83…` from `env:esp32_twdtmeasure` /
`env:esp32_twdtmask` — probes built to crash on purpose.

**What the board's own last words were** — the beat immediately before it, at
21:45:25, is unremarkable on every axis the telemetry covers:

| witness at the last beat | value | reading |
|---|---|---|
| `st=0 ctrl=1` | STANDBY, control task alive | not SAFE, not a dive |
| `worst=3` (ms) | whole capture: 13 955 beats at 0, 614 at 3, 144 at 4 | no ramp toward the 1500 ms stall budget, no approach to the 3 s TWDT |
| `stk=1996 u2stk=3648` | | no stack creep; the uart2 overflow of 2026-11-23 is not this |
| `heap=187456 heapmin=169824 heapbig=110580` | | no memory pressure, no fragmentation trend |
| `i2cerr=0 rec=0`, 4 `I2C FAULT` lines total | all four at 21:45:28-31, i.e. inside the post-panic boot; **zero before the crash** | no bus trouble preceded it |
| `vbat=4.08 batlow=0`, `logskip/surfskip/contskip=0`, `cfggen=1/1` | | power and logging healthy |

So: idle, healthy on every measured quantity, 3 953 s into the boot (`smp=59 298`
at that last beat), one occurrence
in 20.4 h of capture, and nothing in the beats predicts it.

**What the fail-closed chain did with it — this half is a pass, and an unusually
complete one.** The IDF's panic handler tripped the task watchdog (`TG0WDT_SYS_RESET`),
the boot read `reset reason: TASK_WDT`, and the WDT branch of the boot policy forced
**SAFE**: `** SAFE MODE: acknowledge over the handset link (ACK) or power-cycle after
fix`, `solenoid pin left failsafe-high-impedance, no control task`, web AP offline,
handset link ACK-only. `HB st=3 ctrl=0 vote=0.000` for the following 19 h. The heap
number that looks alarming across the boundary — free 185 360 → 261 752 — is the
control task's and sensor-side stacks simply not allocated in SAFE, not a leak: the
same jump appears on every SAFE boot in the log. Recovery was the published one:
`ACK` over the handset link → `OK SAFE RESTART` → `T,…,STANDBY`. The boot's I²C
cluster was exactly P10's shape (`Wire1/endTransmission/0x76 ×3` +
`Wire1/requestFrom/0x5C ×1` + one `Wire.cpp:499` core line), which is worth stating:
the crash did not disturb the bus story.

**Why it stays open: the evidence was destroyed by our own instrument, not by the board.**
`soak_logger.py` decoded every line with `decode("utf-8", "replace")` before writing
the log. The IDF prints its panic header and register dump with high bytes interleaved
— values no UTF-8 sequence can represent — so what reached the file was U+FFFD where
the PC, the backtrace and even the core number used to be. The class survived; the
address did not. And it is unrecoverable now: the file *is* the post-decode text, so
there is nothing left to re-parse (a fixture in `soak_logger.py --selftest` pins
exactly that — already-decoded mojibake round-trips losslessly and keeps nothing).
Hence the split verdict: **P10's instrument worked** (it caught the boot, counted the
faults, and named the class), **and the same instrument was blind to any artefact that
reached the wire.**

**Correction found the same evening, and it changes what closing this needs.** Two
claims above are less true than they looked, and both were checked against the build
artifacts rather than against memory:

- *The flashed build already writes a crash dump to flash, and has a partition for it.*
  `CONFIG_ESP_COREDUMP_ENABLE/_ENABLE_TO_FLASH/_DATA_FORMAT_ELF/_CHECK_BOOT` are all 1
  in the header the flashed build actually compiled
  (`framework-arduinoespressif32-esp32-libs/qio_qspi/include/sdkconfig.h`), 36
  `esp_core_dump*` symbols are linked into `firmware.elf`, and the partition table
  decoded from the flashed `partitions.bin` ends with
  **`coredump,data,coredump,0x3f0000,64K`**. So the register dump has a second home
  that never goes near the serial line: a 64 KiB flash partition.
- *The register dump was most probably lost on the wire, not in the decoder.* The
  panic line in the log begins with **28 NUL bytes** and starts mid-word
  (`…tation Error: Core…`), and the IDF's usual `rst:0x7` line appears *before* that
  panic header — the ordering of a crash whose own panic output (header, registers,
  backtrace) was cut by the reset or printed into a glitched UART, not of text whose
  high bytes were merely mis-decoded. The decoder fix is still worth having (it caught
  and classified this crash, and it keeps verbatim whatever a future crash does send),
  but it was not the only thing standing between this bench and a PC.

The log cannot say whether that partition holds anything: the post-panic boot printed
no `Core dump:` line at all, and with `ESP_COREDUMP_CHECK_BOOT` an empty or
CRC-invalid partition is silent — so absence of chatter proves nothing either way.
What *is* established, from the artifacts: the crash and the decode tooling are the
same build — `firmware.bin`/`firmware.elf` are dated **2026-11-30 18:01**, nothing in
`.pio/build/esp32` is newer than the 21:45 panic, and no `src/`/`include/`/
`platformio.ini` commit has landed since. *(The inference the next clause drew from
that — "so a dump read from that partition is decodable against the ELF already on
disk" — was false, and the read of 2026-12-02 below is what caught it: the partition
outlives reflashes, so a dump in it can predate the app that sits beside it.)* Only
one boot has happened under logging
since the crash, and the board has not been re-flashed.

**The fix, measured 2026-12-01** (same day, before the next soak started):
`capture_line()` now byte-level round-trips every line — re-encode what was decoded
and compare — and `sidecar_bytes()` appends the lossy lines **verbatim** to
`logs/soak_<stamp>_capture.bin`, which the tool creates on every run and reports in
`capture_note`. The panic's own first line now also has a counter, `panic_lines`, and
it joined the exit gate (`clean = boots≤1 AND gaps=0 AND panic_lines=0`): counting
this event only as a boot was nearly enough, but a panic can garble its own boot
banner inside the same corrupted burst, and a gate reading a boot count of zero would
have called that run clean. An intentional `abort()` from the twdt probe builds must
**not** count as a panic, and a fixture pins that too. Selftest 17 → 25 fixtures,
exit 0; mutation-checked in five directions — loss check removed, sidecar writes
nothing, sidecar writes re-encoded text, sidecar writes clean lines too, panic counted
as a boot — 5 breaks, 5 caught, file restored byte-identical. `tools/soak_replay.py`
was added to grade the counters against a *real* capture instead of only hand-built
fixtures: replaying the crashed log gives boots=1, panic_lines=1, safe_boots=2 (the
one boot printed `SAFE MODE` twice), 4 attributable I²C faults keyed
`Wire1/endTransmission/0x76 ×3` + `Wire1/requestFrom/0x5C ×1`, 1 core line, and
`lossy_lines=0` — that zero is the finding, not a pass.

**How this gets closed — three steps, ranked, and only the third is a reproduction
question.**

1. **Read the coredump partition that is already there — executed 2026-12-02 17:46,
   and the read itself settled the question.** The first draft of this step said the
   partition "has seen exactly one crash since it was flashed — this one": **false**. A
   `pio upload` writes bootloader/app/spiffs and never touches `0x3f0000`, so the
   partition outlives reflashes and can hold a crash from any earlier build. No button
   decision turned out to be needed either: esptool's DTR/RTS auto-reset carried the
   board into download mode by itself. The commands as actually run (esptool comes from
   the staged venv — `penv` has **no** `esptool`, so the first draft of this command
   block could not have worked as written; the gdb binary is chip-suffixed
   `xtensa-esp32-elf-gdb`, not `xtensa-esp-elf-gdb`):

   ```
   tools/vendor/venv-coredump/bin/python -m esptool --chip esp32 -p /dev/ttyUSB0 \
       -b 921600 read_flash 0x3f0000 0x10000 logs/coredump_20261130.bin    # exit 0
   tools/vendor/venv-coredump/bin/python -m esp_coredump --chip esp32 info_corefile \
       -t auto -g ~/.platformio/packages/tool-xtensa-esp-elf-gdb/bin/xtensa-esp32-elf-gdb \
       -c logs/coredump_20261130.bin .pio/build/esp32/firmware.elf          # exit 1, result below
   ```

   **The decoder is staged and versioned** — `tools/vendor/esp-coredump/`
   (clone of `espressif/esp-coredump`, commit `36baa53`) with its own venv
   `tools/vendor/venv-coredump/` — espcoredump **v1.18.1**, esptool **5.7.0** — because
   neither is in the bench `penv` and nothing here has a gdb on `PATH`.

   Staged with graded witnesses, in the failure direction only, and the limit is stated
   rather than glossed: the tool's core-parse and CRC check are live (the upstream
   `tests/esp32/coredump.b64` fixture through this venv exits 1 with `Failed to load core
   dump: Invalid core dump CRC …`), and its ELF parse is live (a random 4 KiB blob exits 1
   at `elf_header -> e_ident -> EI_MAG`). And the ELF's provenance survived the staging:
   the one `pio run` this session ran (`--target list`, which scons rejected as an unknown
   target in 0.56 s) touched only `.pio/build/esp32/.sconsign314.dblite` — `firmware.bin`
   and `firmware.elf` are still dated 2026-11-30 18:01, older than the 21:45 panic.

   **What the read found.** The partition is not empty and the segment is internally
   intact: length field 15 652 B, an embedded `ET_CORE / EM_XTENSA` ELF, the tool's
   segment checksum passes (it was the *fixture* that failed CRC, not this dump), and a
   direct pyelftools parse of the embedded ELF finds **10 `NT_PRSTATUS` task notes, an
   `ESP_CORE_DUMP_INFO` and an `EXTRA_INFO`** (tool output kept:
   `logs/coredump_20261130_info.txt`). But the tool refused to symbolize it, and the
   refusal is the finding:

   ```
   Invalid application image for coredump: coredump SHA256(8ac1bbe42a35f2ee)
                                            != app SHA256(07c296f1b8a2f13a).
   ```

   Both halves were then checked rather than argued:

   * **The flashed app's identity, from the chip.** The app descriptor at `0x10020`
     (magic `abcd5432`, `esp-idf: v4.4.7`, prebuilt-core stamp Mar 5 2024) carries
     `app_elf_sha256 = 07c296f1b8a2f13ada888a2f3f593e30`, equal to
     `sha256(.pio/build/esp32/firmware.elf)` — and esptool's `image-info` over the
     staged `firmware.bin` reports the same embedded value. The flashed app **is** the
     staged build, now proven by the chip's own descriptor, not by file mtimes.
   * **What the note stores.** `ESP_CORE_DUMP_INFO` = a version word (`0x100`) then 16
     ASCII hex chars — the first 8 bytes of the **writing** app's `app_elf_sha256`. A
     dump written by the 21:45 crash would have to read `07c296f1b8a2f13a`. It reads
     `8ac1bbe42a35f2ee`: **this dump was written by a different build.**

   So the partition holds an older crash — the last one before this one. Candidates this
   repo's logs name: the deliberate `abort()` runs of `env:esp32_twdtmeasure` /
   `esp32_twdtmask` on 2026-11-27 (`logs/twdt_measure_1.log`, `logs/twdt_mask_1.log`) or
   the 2026-11-28 float-printf crash; the ELF that build produced is long gone from
   disk. And it was **deliberately not decoded** against the staged ELF — registers
   symbolized through the wrong build yield confidently wrong backtraces, which is the
   worst false pass this finding could have made. The SHA check is exactly what stood in
   its way, and it is now the bench rule: *before believing any backtrace, compare the
   dump's `ESP_CORE_DUMP_INFO` sha against the flashed app's descriptor (both readable
   with two `read_flash` calls).*

   And the 21:45 crash therefore **wrote no dump** — a positive statement, not an
   assumption: writing starts by rewriting the segment at partition offset 0, the read
   returns the older build's segment intact end to end, and a write begun and cut away
   would have left an invalid segment that `COREDUMP_CHECK_BOOT` erases at the next boot
   (the 21:45:27 boot printed no such complaint and the bytes are the old dump anyway).
   The mechanism fits the console's own tail: `rst:0x7 (TG0WDT_SYS_RESET)` — the task
   watchdog's hardware reset cut the panic path off mid-burst, before the flash writer
   ran. The ELF core and its 10 register sets are kept verbatim as
   `logs/coredump_20261130.bin`; a *successful* espcoredump symbolization remains
   unwitnessed on this machine, and for this dump it can no longer legitimately succeed
   — there is no matching build to decode it against.

   It cannot be read during the soak: the
   partition is only reachable through the serial port the soak holds, and pull-down
   mode ends the capture anyway. Doing it now would trade ~24 h of watch for the same
   bytes.
2. **Branch on what the read says — all three branches produce a real finding.** The
   read of 2026-12-02 landed in the **middle** branch, with a twist: the dump is not
   empty and not CRC-bad — it is valid and belongs to an *older build*, and this
   crash's own write never started. That is a second defect worth having — a crash this
   build cannot keep a dump for — and the fix is measured, not assumed: a
   `CONFIG_ESP_COREDUMP_ENABLE_TO_UART=y` env so the base64 dump rides the same byte
   pipe the sidecar now keeps verbatim, plus `CONFIG_ESP_SYSTEM_PANIC_PRINT_HALT=y`
   for a probe run so the UART can finish before the WDT resets the chip.
   *No usable dump and no repeat:* then, and only after step 1, the owner's realistic
   close is a **named non-reproduction** — N further clean soak hours, the class named,
   the fail-closed response proven, and the address permanently unknown.
3. **Buy the repeat in advance either way.** That watch has now run and come back
   clean: the restarted soak finished its full 24 h at 2026-12-02 17:11:47 — 17 270
   beats, board uptime reaching ≈86 300 s (`smp=573 479`), **22× past the 3 953 s the
   November panic sat at, with no repeat** (`panic_lines=0`, `boots=0`). Nobody asked
   this panic to reproduce and it did not. With step 1 executed and exhausted — the one
   dump the partition holds is not this crash's, and there is no matching ELF to decode
   it against — the owner's **named non-reproduction** close is no longer blocked: the
   class is named, the fail-closed chain is proven (TASK_WDT → SAFE, solenoid high-Z,
   AP offline, `ACK` recovery), and 24 clean h sit 22× past the crashed uptime. What
   P17 still owes before that close is decided: the retention failure is a defect of
   its own, and the UART-dump probe is cheap enough that a repeat — if one ever comes —
   should now arrive with bytes attached.

**Re-read before the 2026-12-06 flash — the owed first move, executed 21:06.**
At the 24-hour soak's close and before any flash, the partition was read again:
`read_flash 0x3f0000 0x10000` → `logs/coredump_20261206_2106.bin`, exit 0, and
**md5-identical to `logs/coredump_20261130.bin`** (`d8884f4ebf9d126b5d89cc1176545587`,
both files). Nothing wrote to the coredump partition between 2026-12-02 17:46 and
tonight — a full 24-hour soak and app-only reflashes left the older probe crash's
segment intact. A fresh decode attempt exited 1 on the same SHA guard
(`coredump SHA256(8ac1bbe42a35f2ee) != app SHA256(5ed607bdf2233285)`) — the
refusal, not a backtrace, is still all the tool offers (attempt kept:
`logs/coredump_20261206_2106.readable`). P17's claim that the crash wrote no
dump stands, re-witnessed four days and several images later.

**CLOSED 2026-12-07 — named non-reproduction, owner's ruling.** The criterion this
entry set for itself (step 2 above) was N further clean soak hours, the class named,
the fail-closed chain proven, and the address permanently unknown. All four now hold,
re-measured the day of closing:

- **Clean watch: 66.2 h over three soaks, zero repeats.**
  `logs/soak_20261201_171147.log` — 24.00 h, 17 270 beats, `panic_lines=0 boots=0`;
  `logs/soak_20261205_210353.log` — 24.00 h, 17 264 beats, same zeros;
  `logs/soak_20261206_225332.log` — 18 h 10 min (22:53:32 → 17:03:24), 13 068 beats,
  `panic_lines=0 fatal=0 boots=0 gap_events=0`, graded exit 0 on the P17-class claims
  the day it was cut. That third run was stopped early **by bench work — the owner
  swapping the power source mid-window — not by anything the controller did**; the
  swap's one artifact (a single undriven 834 mV rail sample inside the connector
  window) is named in P24's entry, not here. Even the cut run sits 16× past the
  3 953 s the crash occurred at (the full ones ~22×), and the watch spans several
  build lineages — none of them repeated it.
- **Class named:** `Core 0 IllegalInstruction` reached through `rst:0x7
  (TG0WDT_SYS_RESET)` at idle, every beat-health witness clean at the last beat.
- **Fail-closed chain proven** on the event itself: TASK_WDT → SAFE, solenoid
  high-Z, web AP offline, recovery via `ACK`.
- **Address permanently unknown**, three independent reasons: the console copy of
  the dump was wire-cut; the flash-coredump write never started (the reset class
  cuts the panic path before the writer — that is now P27); and the one ELF the
  partition holds belongs to an older build, digest-mismatched at both 2026-12-02
  and 2026-12-06 reads.

What the close does NOT claim: no cause was found, and the class is not extinct —
`panic_lines` is in the replay exit gate, so any repeat reddens a grade immediately
and re-opens this under its own beat. The retention defect that motivated step 2's
"second defect" leaves P17 as **P27**, still open; the `CONFIG_ESP_COREDUMP_ENABLE_TO_UART`
probe env was costed and offered 2026-12-07, and the owner declined it for now.

**2026-12-08 follow-up, no re-ruling:** the closed tally stands at 66.2 h as
ruled, but the watch has a 4th clean soak now — the battery-fed 24 h
(`logs/soak_20261207_175736.log`, 17 266 beats, close replay exit 0, five in-run
health replays all exit 0): clean idle watch would read **90.2 h** if the claim
were re-measured. The class stays quiet; `panic_lines` stays in the gate.

---

### P18 — a calibration write re-scales every cell at once, and the collapse gate reads a scale step as a falling loop — **open, deferred by the owner 2026-12-03 until the rig is on gas; the size of the step is metered, the trip is not**

**What was seen.** On 2026-12-03 evening the handset sat showing `FLAGS0x08`. Read back
off the controller it was `al=0x200` — alarm bit 9, **HYPOXIA** — the only bit in the
word that an event latch holds (`alarms.h`'s `kLatchAck` is true for HYPOXIA alone), and
it was latched while the loop was demonstrably not falling: `vote=0.199` (above the 0.18
low bar, so bit 0 was clear), cells dead steady at 1593–1605 counts, `fresh=111`,
`i2cerr=0`, `stale=0`. A CRITICAL whose evidence had walked away, held by the latch until
ACK or a reboot. The 24 h soak before it (17 270 HB lines, the 2026-12-02 replay) never
showed bit 9 once, so this is one occurrence, not a pattern.

**The candidate mechanism, and how big the step actually is.** The air point is
per-power-up RAM: boot installs the factory slope and nags `[CELLS UNCALIBRATED: run
CAL AIR]` (`main.cpp`), and committing a point assigns `rawAir`/`airBar` per cell, so
from that instruction on, `apply()` maps the same raw counts to different bar values.
`voting.cpp` computes `slope[i] = (ppo2[i] - st_[i].last) / dtS` on the control loop's
own dt (0.1 s) and calls a cell collapsing below `dropoutRateBarS` = 0.15 bar/s — i.e.
**0.015 bar inside one cycle is, to this gate, a vertical collapse**. A calibration step
moves all three cells simultaneously, which is exactly the shape that turns a dropout
verdict into the `collapsingAll` → `hypoxiaSuspect` path.

Measured on the bench, not inferred (`logs/calair_step_measure_20261203.log`, board
reset then `CAL AIR` at t+45 s): the cells sat at raws ~1590–1622 against a factory air
point of 1490, so before the apply they read **0.224 / 0.225 / 0.224**; the point
committed at t+56.9 s (`cal air: OK raw cell0=1591 cell1=1594 cell2=1608`) and the next
wire sample, one second later, read **0.210 / 0.214 / 0.207**. Simultaneous steps of
**−0.014, −0.011, −0.017 bar**, largest per-cell step of the run −0.021 bar. Held to the
100 ms control period that is **0.11–0.21 bar/s against a 0.15 line**: tonight's air
point landed straddling the threshold, cell for cell.

**What did not happen, and that matters.** No HYPOXIA: that run's summary line is
`HYPOXIA (bit 9) witnessed: False`, and `al` never gained `0x200`. The alarm word that
*was* live around the apply was `al=0x0004` CELL_DRIFT, raised at t+55.5 s — **before**
the apply, while cell 2 wandered 1622 → 1589 → 1624 counts — and it cleared at t+57.0 s.
So tonight's calibration step did not fake a collapse, and tonight's drift marker was a
real cell excursion, not the step.

**What is still not proven** (say it, don't round it away): the wire's `T,` stream
samples at ~2 Hz while the control loop runs at 10 Hz, so the per-**cycle** delta is not
observable from outside — a −0.014 bar step seen across 0.5 s of wire could be one 100 ms
cycle at −0.14 bar/s or two cycles at −0.07. Whether a larger offset trips the gate is
therefore still an inference: an earlier session tonight implied an air point near 1688
counts (≈198 above the factory point, a ≈0.028 bar step = −0.28 bar/s), which would sit
well past the line, but those numbers are pre-reset and cannot be re-metered. The host
test that answers the question deterministically — shipping `Config`, all three cells
stepped by the measured 0.021 bar in one cycle, read what the engine returns — is listed
as a BENCH.md leg and has not been written yet.

**Two related transients, metered the same night** (`logs/boot_hypoxia_watch_20261203.log`,
a 110 s untouched boot): `FLAGS0x08` appears at t+1.8 s and self-clears at t+3.3 s — that
is the sensor-class aggregate (bit 3) while no cell sample is fresh yet, not hypoxia; and
a CELL_DRIFT marker at t+69 s self-clears at t+107 s. Both behave the way the owner's
2026-12-03 ruling requires — a low-or-high ppO2 or a drifting cell is a transient state,
not a sensor failure, and does not latch. HYPOXIA is the one bit that does hold.

**Deferred by the owner, deliberately, 2026-12-03** — "remember this point so we can
answer this after the unit is ready for full tests and observe this behaviour again":

1. Should a scale change (`CAL AIR` apply, `CAL O2` solver) **re-anchor**
   `voting::Engine::st_[i].last` so the write cannot be seen as a rate? The edit is
   small, but it reaches into the memory the dropout and glitch gates also run on — that
   is a PLAN.md decision, not a patch.
2. What should the **HYPOXIA event latch** do? It is the only bit that survives its own
   evidence going away, which is what made tonight's marker outlive a healthy loop. Either
   it stays (a collapse verdict is a moment in time and the diver should have to
   acknowledge it) or it self-clears like the level alarms.

**Bench legs owed** (in BENCH.md): the cold-start settling curve behind the 30 s warm-up
budget; a `CAL AIR` run mid-power-up watching `al` for `0x200` and the handset for
`FLAGS0x09`; and a deliberately larger air-point offset (a same-day bench seed of
`CELL_AIR_RAW_NOMINAL`, reverted and re-flashed clean) to find out whether the step can
be made to trip the collapse gate at all.

### P19 — CAL AIR's air point survives power-up: the belief rule is graded, the metal leg is witnessed, and the discard path exists — **CLOSED 2026-12-10: the under-floor refusal side ran on metal against a deliberately planted record (env `esp32_airfloorseed`, BENCH.md), the mid-dive refusal of the discard is witnessed, and only the construction-level limits (b)/(d) stay named**

**Opened 2026-12-04 while implementing the owner's reordered pre-dive sequence**, whose
step 2 asks "is there a valid calibration?" — a question the firmware could not answer
across a power cycle, because the point lived in RAM (`g_cellCal`) and every boot re-seated
the cells to the factory slope and printed `[CELLS UNCALIBRATED: run CAL AIR]`.

**What is built and host-witnessed.** The air point (mask, per-cell air raw, `airBar`) goes
to flash in a versioned, checksummed record written read-back-verified
(`src/comms/cal_store.cpp`); whether it may be *believed* is `cal::judgeAirPoint()`
(`src/control/calibration.cpp`), graded by six `test_cal` cases. The rule is all-or-nothing:
no fitted channel covered, a covered cell under the same `CELL_AIR_MIN_COUNTS` floor that
refuses to SAMPLE it, NaN / zero / over-`CELL_AIR_MAX_COUNTS` raws, or a junk `airBar` each
refuse the whole point, with its own console sentence carrying the deciding cell and
reading. Mutation-checked in both directions on 2026-12-04 — neutralising the floor, the
corrupt-raw test, the air-reference test or the mask gate reddened `test_cal` (3, 1, 1 and 1
cases respectively), and the file was restored byte-identical each time (`restored_identical=True`).

**Still not proven:**
1. ~~**The metal leg.**~~ **Witnessed 2026-12-04**, `tools/bench_airpoint_predive.py`
   over `logs/airpoint_predive_20261204_run2.log`: `cal air: OK raw cell0=1565
   cell1=1569 cell2=1583 worst spread 25 (12 samples)` → `cal air: saved to flash` →
   EN cycle → `cal air: loaded from flash raw cell0=1565 cell1=1569 cell2=1583
   air=0.210 bar cells 007`, and the leg grades the join **by number** (saved raws ==
   loaded raws) rather than by the word "loaded". The `[CELLS UNCALIBRATED]` nag is
   gone from a boot the leg proves it captured — an empty boot window is itself a
   graded failure, and that guard earned its keep: the first two runs of this leg lost
   the banner they claimed to grade. The payoff row: `CHECK` on that reboot, with no
   cell re-sampled this power-up, passes the AIR step (`PRE,…,2,…`).
   **Still owed on this item:** ~~the refusal side — a record whose raws sit under
   `CELL_AIR_MIN_COUNTS` must print the FLOOR sentence at boot, not re-seed. It cannot
   be produced from the wire (CAL AIR refuses to *write* such a point, which is the
   point of the floor), so the leg needs a fitted cell reading under 1152 counts.~~
   **Witnessed 2026-12-10** by a deliberate seed — see the close block at the end of
   this entry: env `esp32_airfloorseed` writes a 640-count point and the unmodified
   load path rejects it in words, with the planted number quoted back.
2. ~~**Nothing on the wire discards a stored point.**~~ **Closed 2026-12-04 as a protocol
   append, and witnessed on metal.** The verb is `CAL AIR CLEAR`: parser
   `CalAction::AIR_CLEAR` → router `ACT_CAL_AIR_CLEAR = 1 << 15` (**a new bit — action bits
   5..8 are retired and were not recycled**) → `hw.onCalAirClear` → `g_calAirClearRequest` →
   ControlTask. ControlTask erases flash and RAM overlay **together**
   (`calstore::clearAirPoint()` → `Clear::{NONE,REMOVED,FAILED}`, the erase read-back-verified
   through the same reader a boot uses) and then re-runs the boot's own `seedCellCal()`, so a
   discard drops the **O2 span** with it: after a pack swap no number derived from the old
   cells survives. New wire codes: `CALAIR,8` cleared, `CALAIR,9` clear-failed. Dive-locked by
   the same cal gate that locks `CAL AIR`; an in-flight `CAL AIR` window is cancelled by the
   discard, and an armed `CAL O2` refuses it.
3. ~~**A client cannot see that a boot-loaded point exists.**~~ **Closed 2026-12-04, same
   protocol append.** `CALAIR,10` (`CALAIR_STORED`) answers `GET CALAIR` on a boot that loaded
   its point from flash, and carries **the record's raw counts — the same numbers the boot line
   printed**. Code 10 is a **STATE, not a verdict**, so it publishes no `E,` row
   (`bridge::publishCalAirStored`, sent by ControlTask off `g_calAirStoredPending`); a boot that
   loaded nothing still answers code 0, and that pair is graded, not assumed.

**The metal leg for (2) and (3): `tools/bench_cairclear.py`, exit 0**, over
`logs/cairclear_20261204_run2.log` — nine phases (A–I) on one boot series, every join graded
**by number**:

* boot 1 loads `raw cell0=1616 cell1=1608 cell2=1494` and answers
  `CALAIR,10,8,0,0,1616,1608,1494,0` — wire counts **==** console counts — with no `E,` row
  pushed for that state;
* the near-miss `CAL AIR CLEA` is refused at the grammar and the point survives it (still code
  10). This guard is the reason the leg's **first run failed**: it watched the near-miss window
  for 3 s and found one console line, and the tool refused to grade a claim over a window it
  had barely seen. The watch is 12 s now — as long as a sampling run's first seconds — with a
  2-line floor, so a started-but-quiet window cannot hide;
* `CAL AIR CLEAR` returns `OK CAL AIR CLEAR` on the handset, the console names the discarded
  raws **and they are the raws the boot loaded**, the wire carries code 8 with every payload
  number zeroed, and `E,26,7,8` records the verdict durably;
* a second `CAL AIR CLEAR` takes the idempotent path — "no point was on flash to discard" —
  and still answers 8, never a stranger code. Firmware-side honesty fix landed with this leg:
  the NONE branch used to print the counts it was holding *after* the reseed beside a
  "discarded" verb, which would have shown a diver numbers that were never thrown away; it now
  names no raws when it erased nothing;
* cold boot 2 (RTS→EN) says `cal air: no point on flash` **and** raises the
  `[CELLS UNCALIBRATED: run CAL AIR]` nag — the state and the nag agree, which is the same
  never-both-never-neither rule from item 1;
* `CAL AIR` restores: `OK raw cell0=1608 cell1=1588 cell2=1489 worst spread 136 (12 samples)`
  → `saved to flash`, and cold boot 3 reloads **those** counts. The bench's stored point is
  restored by the leg, not destroyed by it;
* the stack floor across those four boots: `min_stk=1956`, `max_worst=674 ms` — the discard
  path does not dig a new floor.

`hw_accept.py`'s matrix now accepts either `CALAIR,0,…` or `CALAIR,10,age,0,0,raw,raw,raw,0`
on an early `GET CALAIR` (which one is correct is decided by that boot's console line, and the
tools grade that agreement), plus a new row `CAL AIR CLEA` → `ERR CAL AIR takes CLEAR`; the
destructive verb itself is never run inside the acceptance matrix.
`tools/bench_airpoint_predive.py`'s phase-D row was **inverted** to the closed contract — it
used to require code 0 on a loaded boot as a documented gap, and now requires code 10 with the
boot's own counts, with two planted faults (wire back to code 0; counts zeroed behind a code 10)
both reddening it. Its `--selftest` is 30 rows, 0 failures.

Witnesses: `pio test -e native -e native_o2` **1092/1092** (new parser cases, the receipt-on-its-
own-bit test, the `CALAIR,8/9/10` answer shapes, and `publishCalAirStored`'s code / payload /
no-`E,`-row checks); `bench_cairclear.py --selftest` 21 fixtures, 0 failures; the firmware-path
mutation battery — 8 mutants: parser case removed, a retired action bit recycled, the hook
unwired, the store verdict forced to `NONE`, the payload left standing, code 10 collapsed to 0,
the raws dropped from the record line, and the state pushed as an `E,` row — all reddened their
named suite, restores byte-identical, **exit 0** (`logs/p19_clear_mutation_20261204.log`);
the grader battery for the two new tools — 10 weakenings, all caught, **exit 0**
(`logs/graders_mutation_20261204.log`); and the clean post-un-seed leg
`logs/sanity_cair_20261204.log`, re-run after the last edit as
`logs/sanity_cair_20261204_run2.log` (shipping image reflashed, no probe define): boot
loads `1620/1623/1476`, no nag, `CALAIR,10,11,0,0,1620,1623,1476,0`, 9 beats, `worst=` max
5-6 ms, 7 checks, **exit 0**.

**Still not proven after closing (2) and (3):** ~~(a) item 1's refusal side — a stored record
whose raws sit under `CELL_AIR_MIN_COUNTS` must print the FLOOR sentence at boot rather than
re-seed, which needs a fitted cell reading under 1152 counts~~ — **closed 2026-12-10 by the
seeded boot below**; (b) `clearAirPoint()`'s
read-back verification is **not host-compiled** (`cal_store.cpp` needs `Preferences`), so it is
witnessed only by the post-discard cold boot above, not by a unit test; (c) ~~the dive-locked
refusal of `CAL AIR CLEAR` is inherited from the cal gate and host-tested at the router, but no
metal leg has attempted the verb mid-dive~~ — **witnessed on metal 2026-12-10**: `DIVE START` →
`CAL AIR CLEAR` answers `ERR cal locked in dive`, and `GET CALAIR` before and after that attempt
carries the **same** point (`CALAIR,10,…,1481,1471,1476`), so the refusal is a real refusal and
not a receipt over a completed erase; (d) the bridge-side mutants above are visible only to
`test_uartlink`, because the router formats a code it is handed — a router-only regression in
the code number would not redden `test_cmd_router`.

**One hazard this change created, found and closed in the harness the same day.**
`web_probe.py` sent `CAL O2 CONFIRM` unconditionally, on the recorded reasoning that the arm
is always refused on a cold board (RAM-only point) so confirm can find nothing armed and
cannot open the valve. With a point on flash that premise is false: the arm succeeds and
confirm starts enrichment, which drives the solenoid on a bench with no chamber. The phase
now asks the arm's real verdict (`CALO2,1` = armed) before that row and holds it back,
reporting the pair as NOT EVALUATED rather than comparing what it never sent. Witness: four
new `--selftest` cases (skip happens, skip is named, window count drops, coverage calls the
skip a hole) plus the pre-existing all-pairs case as the other direction; mutation-checked
2026-12-04 — a guard blind to `CALO2,1` reddens 7 cases, a guard that skips on a refused arm
reddens 8, and counting the skip as compared reddens 2; file restored byte-identical.

**2026-12-10 CLOSED — the refusal side ran on metal, with the sub-floor record planted
on purpose.** Planning the leg first cost a false assumption worth recording: the air
point is **not** writable over the wire — the shipped registry (`src/comms/settings.cpp`,
`kTable`) is **36 keys** and carries no air-count key at all. That matches the design:
`CAL AIR` refuses to *write* a sub-floor point, so no command can produce one, and the
only honest route is the bench's own.

- **The seed:** env `esp32_airfloorseed` (`-DBENCH_AIRFLOOR_SEED=640`, block in
  `src/main.cpp` before `loadStoredAirCal()`) writes raw **640 counts on all three
  cells, mask 0b111, `airBar` 1.013** — positive, finite and with a valid reference, so
  RANGE must not outrank FLOOR and MASK must not cover for it. The number lives in
  `platformio.ini`, never in `defaults.h`; the shipping ELF carries neither the marker
  nor the sentence (`BENCH SEED` / the marker tail: **0** occurrences in `esp32`, 1 each
  in `esp32_airfloorseed`).
- **Boot 1, seeded** (`logs/airfloor_seed_20261210.log`, **16 rows, exit 0**): console
  `cal air: BENCH SEED WRITTEN to flash — 640 counts on all three cells, mask 007 (the
  floor is 1152 counts)` and then the **unmodified** load path answering
  `cal air: point on flash rejected: a fitted cell's air raw is under the air floor
  (cells 007, worst 640 counts, floor 1152, mask 007)  — factory slope until CAL AIR`.
  Graded by number, not by the word "rejected": the refusal quotes the planted 640 and
  the shipped 1152; the point is provably **not applied** (`GET CALAIR` answers
  `CALAIR,0,0,0,0,0,0,0,0` — a stated nothing — while the boot's status line carries
  `[CELLS UNCALIBRATED: run CAL AIR]`, and no boot line claims a load); the consequence
  shows on both transports (`cal o2: REFUSED at arm - no air point this power-up (run
  CAL AIR)` and `CALO2,4` = `CALO2_NOAIR`, and no `CALO2,1` anywhere). Console order is
  graded too: the seed line precedes the refusal that reads it back, and the refusal is
  boot traffic that came before any ask.
- **Boot 2, un-seeded** (shipping image back on, `logs/airfloor_unseed_20261210.log`,
  **6 rows, exit 0**): no seed marker in the boot, `cal air: no point on flash`, code 0
  — the planted record is really gone and the shipping boot has no seed block at all.
- **Boot 3, the bench left calibrated** (`logs/airfloor_restore_20261210.log`, **8 rows,
  exit 0**): `CAL AIR` → `OK raw cell0=1481 cell1=1471 cell2=1476  worst spread 15
  (12 samples)` → saved; a cold boot reloads **those** counts, console raws == wire
  raws cell for cell, all clear of the 1152 floor. The leg ends non-destructive.
- **What this also shows the firmware cannot see, named rather than patched:** a boot
  that **rejected** a stored point and a boot that has **no** point answer the *same*
  `CALAIR,0` with a zeroed payload. The console tells those two apart in words; the wire
  does not. Whether a diver should be able to ask is an owner call, not a change this leg
  was authorised to make.
- **Instrument notes, same-day fixes:** the tool's first live attempt died in its own
  handset drain (`UnboundLocalError`, not a board verdict); its chunk-based reader
  chopped boot traffic (`c`, `contin`, `schema: 36`) — the reader now takes
  `in_waiting` + `readline()` whole; and the probe's own marker printed the floor as
  **1151** (int truncation of the `CELL_AIR_MIN_COUNTS` float) against the refusal's
  **1152**, which would have left two different floors in one witness — the marker now
  prints through `numfmt` exactly as the refusal does. A grader that compared the
  marker's floor would have reddened on its own firmware.
- **Grading the grader:** `tools/bench_airfloor_seed.py --selftest` **15 rows, exit 0**;
  six weakenings each reddened it — accept any `CALAIR` code as "not applied", stop
  comparing the refusal's numbers to the planted seed, clean mode stops demanding no
  seed marker, drop the boot-before-ask order test, drop the write-before-read order
  test, drop the restored-point floor margin — and the last two fixtures exist because
  the **first** battery missed the ordering row: MUT-D passed it, which was a hole in the
  fixtures, not a fact about the board. Restores byte-identical each time.
- **Witnesses:** host gate `pio test -e native -e native_o2` **591 + 591 exit 0** (the
  seed block is `#ifdef`-guarded, so the ELF string check above is the direction that
  matters); the mid-dive refusal row above.
- **Still not proven after this close:** (b) and (d) of the list above stand unchanged;
  and no fault on this bench has ever *written* a sub-floor record — the FLOOR sentence
  is witnessed against a planted record, not against a naturally corrupt one, so this
  closes the belief rule's metal witness, not a story about how a record goes bad.

### P20 — the sequence split: the FIRE rule and the `PRE,` append are graded on the host; **both bench halves and the old-client read witnessed 2026-12-10** — owed: INJECT's PASS side (gas-rig family) only

**Opened 2026-12-04**, same change as P19, split off it because it is a different owed leg.

The split separates what the old solenoid step conflated: FIRE (pulses delivered + the
rail's drive-window arithmetic accounts for them) and INJECT (the injected oxygen actually
raised every fitted cell). The bench finding that forced it is metered in
`logs/predive_two_modes_20261203.log`: three pulses, three witnessed windows, `rmiss=0`,
peaks 918-931 mV — and a FAIL, because the rise cannot happen on an open loop.

**Host-witnessed:** the FIRE arithmetic both ways (`test_fire_step_passes_on_pulses_plus_the_witness`,
`test_fire_step_refuses_every_way_the_witness_falls_short`: no pulses, fewer windows than
pulses, a window under the pull-in line, a blind drive, windows > pulses), the unsensed
build's unwitnessed-PASS label, INJECT failing at its own address (5) while FIRE passes, the
address-vs-schedule rule (`test_step_addresses_are_append_only_and_the_order_is_a_table`),
the wire's field layout in `test_router` and `test_handset` (a 7-field pre-split line still
parses and invents no step 5), and `hw_accept.py --selftest`'s planted `PRE,` lines —
mutation-checked: dropping the field-7 read reddens it, reading the passed bit as a step
status reddens it, and removing the shape guard reddens it (loudly: `IndexError`, non-zero
exit).

**Still not proven on metal:**
1. **INJECT's PASS side needs a sealed chamber.** On this bench the step FAILs by design,
   so the honest bench expectation is `pre_dive_fail` at step 5 — and what grades is that
   the surface record's `value` and the `PRE,` field agree on 5. A PASS has never been
   witnessed anywhere. The **wire half is now witnessed** (`PRE,2,2,2,2,2,0,3` on the
   bench, `tools/bench_airpoint_predive.py`, `logs/airpoint_predive_20261204_run2.log`);
   the **record half and the join are witnessed as of 2026-12-10** — this item's older
   sentence ("the console prints `surface: record N id 16` with no `value` field" and
   "`/surface.csv` … cannot reach (no Wi-Fi path)") is stale on both counts and is
   corrected here: the post-split drain confirms with the landed stamp, so the console
   prints `surface: record 518 id 16 value 2` (main.cpp:599), and the bench has a Wi-Fi
   path to the board. The 2026-12-10 dead-rail leg joined all three transports in one
   capture: failed-step ADDRESS 2 on the console (`value 2` ×3), the `PRE,` solenoid
   field (3=fail) and `/surface.csv` rows `R,518/519/520 …,pre_dive_fail,2`, then
   ADDRESS 5 on recovery (`value 5` ×2, csv rows `521/522 …,5`). Only the **PASS side**
   itself is still owed, and it needs the gas rig (P5/P7 family).
2. ~~**FIRE's fault side on a real coil**: a fire miss (`rmiss>0`) must refuse the FIRE
   step with the pull-in sentence while the pack step passes. The sim has the shape
   (`test_predive_refuses_a_dead_boost`), metal does not.~~ — **witnessed on metal
   2026-12-10**: boost input pulled, two whole checks refused at the FIRE address with
   the pull-in sentence (`FAIL step 2: coil rail stayed below its pull-in line while
   the valve was driven`), `rmiss` 0→3→6, `railstate=1` held, and the refusal
   self-retired at 5 clean windows after reconnect — the sim's twin, plus the wire and
   record joins above. Capture `logs/p9_deadrail_20261210_console.log`.
3. ~~**The reordered run itself**~~ — **witnessed 2026-12-04**: the console walk runs
   warmup → air → FIRE → battery → depth → INJECT (`PRE` answers step by step in that
   order while the fields keep their addresses), the FIRE tail closes
   (`3 pulse(s) delivered, 3 rail drive window(s) witnessed, 0 short, 0 never sampled`)
   and HB's boot totals agree (`pulses=6 rfires=6 rmiss=0`), and the appended step is
   where the verdict fails. ~~What has **not** been witnessed is a handset built against
   the old six-field `PRE,` reading `passed` from field 6 on this image: the firmware
   side of that is graded on the host (`test_handset`) and the bench read the 8-field
   line itself, but no old client has ever been pointed at this board.~~ — **witnessed
   2026-12-10**: `tools/legacy_pre_read.py` does not model the old client, it *builds*
   it — `abc5a76:handset/handset_link.h` (the last revision before the split) checked
   out of git with its blob pinned (`c064af85…`, the tool refuses to grade if the pin
   moves), compiled with g++ into a native binary calling the old `hs::parsePre`
   verbatim, then fed the **live** `PRE,` answers pulled off the bridge around a CHECK
   on this board: `logs/legacy_pre_20261210.log`, **7 checks 0 failures exit 0** (and
   `--replay` green). The old grammar ACCEPTS the 8-token line (its `split()` caps at
   7 fields and returns 7, so the append cannot make the old parse return false), reads
   `passed`=0 and steps `2,2,2,2,2` identical to the contract's parse of the same bytes,
   and the verdict line carries `inject=3` past the passed bit — the old client got the
   verdict right WITHOUT ever seeing the field that explains it. That is the exact
   promise the split made: append after the passed bit, or hand every existing client
   another step's status as "this dive passed". What is still NOT witnessed is a
   physical handset: this is the shipped library's parser compiled native, not a C6
   sketch built from the 2026-12-04 sources — the wire contract is what any display
   sits on, and that is what was pointed at the board.
4. **A new dependency the split put on the beat** (opened as §1 P22): the FIRE rule's
   arithmetic is only as good as the witness, and the witness brackets the pin once per
   control cycle. Metered `worst=` beats of 445-662 ms sit beside `INJ_PULSE_MS 300`, so
   a drive can close no window on this bench — the FIRE step then refuses (right
   direction), but a dive's `rfires=` under-reports and the beat cannot say why, because
   `Rail::blind()` is not published on HB.

### P21 — the control task's stack floor is set by its command-branch console/flash paths, and on two of four boots it lands under the firmware's own shout line — **closed 2026-12-04: attributed by the bootstack probe, remedy shipped (6144 B) and metal-witnessed, floor-holder named on the beat (`stkslot=`); the deepest-callee residual closed 2026-12-10 by the frame trace**

**Opened 2026-12-04** by `tools/bench_airpoint_predive.py`, which grades `stk=` from
every HB beat it captures. **Attributed the same day** by the probe build
(`env:esp32_bootstack` + `tools/bench_bootstack.py`); the remedy is now the open half.

What is metered, same driver, same day, four boots:

| capture | control-task `stk=` floor | `** stack low:` |
|---|---|---|
| `logs/airpoint_predive_20261204_run2.log` | **384 B** | 11 shouts, first at **t+15.5 s** |
| `logs/airpoint_predive_20261204_floor592.log` | **592 B** | none |
| `logs/stk_rfires_attrib_20261204.log` (fresh boot, then `TEST CELLS` and nothing else) | 1908 B | none |
| `logs/check_stk_attrib_20261204.log` (fresh boot, then `CHECK` and nothing else) | 1908 B | none |

What the probe says, metal, 2026-12-04 (all legs exit-graded, `logs/bootstack_*_20261204.log`):

* The probe exploits one free property: `uxTaskGetStackHighWaterMark()` only ever
  **falls** within a boot, so the first cycle it falls is the first moment the deepest
  path in the machine's history ran, and the activity tag `main.cpp` held at that sample
  brackets the branch. The sample is taken at the cycle top **before** the tag resets, so
  the printed tag is the branch the previous iteration ended on — the first probe run
  sampled after the reset and blamed `cycle:top` for everything, which is what fixed the
  ordering (`test/test_bootstack` now pins the order, not just the presence, of the sites).
* **Idle boot** (`logs/bootstack_idle_20261204.log`, 90 s, no traffic): floor **1520 B**,
  every drop inside the first 0.4 s, none under the shout line, 0 shouts. So boot itself
  is not the deep path — the original "it is a boot path" reading, made from `stk=`'s
  once-per-5 s samples, was wrong.
* **Deep-boot shape** (`logs/bootstack_cmds2_20261204.log`: CAL AIR in the gate at t+8 s,
  CAL AIR after the gate at t+40 s, CHECK at t+70 s): floor **384 B**, 8 shouts, and the
  staircase names the crossings — **592 B at t+8.1 s tagged `aircal:gate`** (0.5 s after
  the console printed `cal air: REFUSED - cells still warming up`), and **384 B at
  t+106.5 s tagged `predive:record+console`** (0.4 s after the pre-dive fire line). A
  first run of the same shape (`logs/bootstack_cmds_20261204.log`, before the ordering
  fix) put the 384 B drop 6 ms after `cal air: saved to flash` instead — so the deepest
  set is **{the CAL AIR gate-refusal print, the CAL AIR save-to-flash, the pre-dive
  record+console path}**, all command-branch console-printf/flash-write paths on the
  control task, each reaching the same ~3.7 KB of its 4096 B.
* **The join holds**: in every probe run the probe's floor equals the minimum `stk=` of
  HB beats in the same window to the byte (1520/1520, 384/384), and the firmware's own
  shout fires exactly when the staircase crosses 512 B. The two readers of
  `stackwatch`'s task and the probe agree.
* This also explains the 1908-vs-384 spread between the four boots above: the floor is a
  function of **which command branches ran in that boot**. `TEST CELLS`-only and
  `CHECK`-only boots never entered the CAL AIR branches, and stayed at 1908 B — the
  earlier single-command attributions were right, and their negative is what forced the
  probe.

Why it matters here rather than being a number to note: this is the task that drives the
solenoid pin and holds the fuse, this repo has already had a small-stack printf panic
(the `%f` rule in AGENTS.md, enforced by `tools/float_audit.py`), and §1 P17 is an
unsolicited panic at idle that left no dump. A control task reaching 384 B free — 12 bytes
under a tenth of its stack — on an ordinary `CAL AIR` refusal is the same failure shape.

**What is proven:** which branches — the CAL AIR print/save paths and the pre-dive
record+console path — cost the depth, on metal, tagged, with the probe-vs-`stk=` join
agreeing. **What would close it:** the remedy decision, which is PLAN.md territory (its
task layout is load-bearing): raise the control task's stack in `platformio.ini`, or move
the console prints / flash writes of those three branches off the control task. The probe
build is also now a standing tool: `bench_bootstack.py --selftest` is 14 fixtures, and its
graded rows were mutation-checked in both directions (5 grader weakenings, all reddened,
restores byte-identical). **Not proven:** ~~which *callee* inside those branches is the
single deepest frame — the tag is a bracket, not a call graph~~ (**named 2026-12-10, in
the block below**) and whether any *unrun*
branch (fault paths, dive-time web off, web-on mid-dive traffic) goes deeper than 384 B.

**Update the same evening — the owner decided, and the fix was witnessed with the same
driver that found the defect.** PLAN.md "Control task stack": raise it, do not restructure
the console model. The size moved out of `main.cpp`'s bare literal into one define,
`TASK_STACK_CONTROL_BYTES` (`include/config/defaults.h`, 6144), whose comment carries the
metered depth; `test_stackwatch` reddens both a literal back at the create site and a
define under depth + 2×512 B (mutation-checked: 6144→4096 reddens, create-site literal
reddens, restores byte-identical; host gate 1062/1062).

Metal witness, shipping image reflashed, the identical driver and command shape that
produced the 384 B floor (`logs/airpoint_predive_20261204_stack6144.log`): **0
`** stack low:` shouts** (the pre-fix boot under the same leg: 11), and the probe build
under the same shape puts the control task's own floor at **2440 B**
(`logs/bootstack_cmds3_20261204_stack6144.log`, 11 checks 0 failures).

What that run also settled, and it changes how every historical `stk=` line reads: **HB's
`stk=` is `stackwatch::worstFree()` — the minimum over all six task slots — not the
control task's number** (`src/main.cpp:576`). It read as "control's floor" because control
*was* the tightest task, and the probe confirms it for the finding captures: its
control-only watermark equalled HB's floor to the byte (1520/1520, 384/384). With control
at 6144 B the two legitimately diverge — HB's floor is now **2164 B** belonging to some
*other* task while control sits at 2440 B — and `bench_bootstack.py`'s join row was
rewritten to grade that correctly instead of reddening it: the impossible direction is the
probe floor *below* HB's worst-of-all (then the probe is not reading the task it claims),
while HB below the probe is the fix working, printed as a note. `bench_airpoint_predive`'s
stack row is re-labelled "the tightest task's floor" for the same reason, and
`hw_accept.MEASURED_WORST_RECORD_MS` re-anchored 505 → **751 ms** because that same leg
metered a 751 ms control cycle (§1 P22's record; `rblind=0` still, `rfires=6 == pulses=6`).

**P21 is closed on measurement, and the same evening closed its own residual.** HB's
floor now carries a name: `stkslot=` is appended at the end of the beat (`src/main.cpp`,
printed from `stackwatch::name()` — the one slot-name vocabulary — and `none` while
nothing has sampled), and the metal answer to the question it exists to answer is
`logs/bootstack_cmds4_20261204_stkslot.log`: the floor belongs to **`hud` at 2084 B**
while control sits at 2440 B — early beats name `supervisor` at 2628 B, later beats
`hud`, and no beat ever named `control` after the fix, exactly what the join note
predicted. `bench_bootstack`'s name join grades that on metal (12 checks 0 failures):
a beat that NAMES control is a reading of control's own watermark, and the watermark
only falls — such a reading below the probe's control floor is impossible and reddens,
while pre-`stkslot=` captures pass the half with a loud ungradeable-note, never a
silent one. `hw_accept` grades the field on acceptance (presence per beat, the name
inside `kNames` read out of the firmware at import, arithmetic coherence with `u2stk=`:
a beat naming uart2 must have `stk == u2stk`), and `soak_logger` folds a per-task
floor (`stk_floor_by_slot`) so a 24 h soak can finally say *which* task ran down and
since when. Both graders pin the same wire shape against each other, era-aware, like
every other HB tail here. ~~Still owed beside P21: the single deepest callee inside
the three tagged branches.~~

**Residual closed 2026-12-10 — the deepest FRAME, not just the deepest branch.** The
probe now marks call sites and prints a line whenever the deepest marked site
moves (`src/util/bootstack.{h,cpp}; env:esp32_bootstack` stays the only build that
compiles it — the shipping ELF carries **0** `BOOTSTACK-DEEP`/`anchor_src` markers,
the probe ELF 2). Units are BYTES OF STACK USED, measured downward from an anchor
frame taken at controlTask's top. There is no vendor way to ask for a task's stack
allocation here: `vTaskGetInfo` and `uxTaskGetSystemState` are declared but not
compiled (`nm --defined-only` on this Arduino core's `libfreertos.a` shows only
`uxTaskGetStackHighWaterMark`), so the scale is cross-checked instead of trusted —
`floor_used` = the create site's stack size minus FreeRTOS's watermark, and `gap` =
the frames *below* the deepest marked site, printed rather than hidden.

Metal, two boots of one leg (`tools/bench_bootstack.py --commands --seconds 115`:
CAL AIR inside the warm-up gate, CHECK before any calibration, CAL AIR after the
gate, CHECK again) — `logs/bootstack_frame2_20261210.log`,
`logs/bootstack_frame3_20261210.log`, **19 checks 0 failures, exit 0 on both**, and
the frame answer is identical boot to boot:

| reading (bytes used of 6144) | boot 2 | boot 3 |
|---|---|---|
| before any repo code, at the first watermark read (banner `anchor_join`) | **1040** | **1040** |
| at the anchor sample, after the probe's own banner print | 2268 | 2496 |
| `boot:entry-0`, then after `esp_task_wdt_add` | 2364 → 2364 | 2496 → 2496 |
| the boot's floor | **2896 used / 3248 free** | **2896 used / 3248 free** |
| doorway of that chain | `numfmt:render` | `numfmt:render` |
| frames below the doorway, unattributed | **2528** | **2528** |

So the deepest frame this tree can name is `numfmt::render`, reached under the
staircase tag `aircal:gate` — the CAL AIR warm-up refusal, whose console line and
bridge publish both cross numfmt — and **the 2528 B beneath it belongs to code this
repo does not instrument**: Arduino's `Print` and newlib's vfprintf. The deep end of
the control task is the **print path**, not the flash path, and that is now metered
instead of remembered (AGENTS rule 3's stack bomb, sized): the CAL AIR save to NVS
(`aircal:save-call` → `aircal:store-put`) ran under the same leg and never reached
the floor, and the pre-dive refusal sites printed no line because nothing they
touched got deeper. The margin reads differently too: ~1040 B of the 6144 B budget
is gone at controlTask's first statement (the task-entry chain), and the watchdog
registration adds **0 B** of depth (2364 → 2364, 2496 → 2496); repo code above that
chain costs ~630 B, and 3248 B stays free.

Kept in the output, not under it: the 2528 B below the doorway stays unattributed
(no site can be marked inside vendor code); the probe's own banner print is itself
an instance of that print path and shows up as the 1040 → 2268/2496 step, which is
in the table above rather than smoothed away; **947 / 940** samples from other tasks
were dropped (`deepskip=`) because the scale belongs to the control task alone; and
the *unrun*-branch question above is still unproven — the probe only sees what ran.

The instrument was graded before the metal was believed. The pure tracker
(`bootstack::deepStep`, which `test/test_bootstack` calls instead of copying) gained
five cases — improvements only, above-anchor refused, past-the-watermark refused,
past-the-allocation refused, and the doorway record — and five weakenings reddened
the host gate (each `applied=` asserted, restores byte-identical); deleting a
`BOOTSTACK_DEEP` site from `main.cpp` reddens the site-presence case.
`bench_bootstack.py --selftest` is now **39 rows, exit 0**, with eight grader
weakenings reddening it in both directions: the anchor accepted anywhere non-zero,
the entry-overhead ordering dropped, `bool(sites)` relaxed to any deep line, the tag
vocabulary check dropped, the impossible-line and self-coherence rows neutered, the
doorway/floor join widened, and the beat-over-named tie preference removed. Its new
graded rows: the scale and the anchor inside the allocation; the entry decomposition
(`probe:anchor` / `boot:entry-0` / `boot:wdt-add`, ordered); the doorway's name;
impossible readings; self-coherence; and the doorway-sampled-at-the-staircase-floor
join. Captures from the pre-2026-12-10 probe (no `anchor=` banner) report the era
instead of passing quietly; an empty capture reddens every one of them.

### P22 — a control cycle can outlive the pulse the rail fire witness brackets, and the beat that shows the gap cannot explain it — **`rblind=` published on HB 2026-12-04 and metal-witnessed; the period stretch is now attributed to named calls (cycleprobe, same day); the lost-window shape itself is still unobserved**

**Opened 2026-12-04**, same driver. The fire witness is per-cycle by construction:
ControlTask samples the rail, runs `Loop::cycle()`, writes the pin, and only then
`fireBegin()`/`fireEnd()` bracket the level the pin actually got (`src/main.cpp`). So the
witness sees the pin **once per control period**. If a period is longer than the pulse,
a commanded drive can start and end inside one period and close **no window at all** —
not a miss (the node did come up), not a blind window (none was opened), just absent
from `rfires=`.

Metered on this bench against `INJ_PULSE_MS 300`: `worst=` beats of **662 / 445 / 492 ms**
(`logs/airpoint_predive_20261204_run2.log`) and **452 / 480 / 538 ms**
(`logs/airpoint_predive_20261204_floor592.log`), the largest in each run at t+10.5 s —
at boot, with no traffic. Precedent, so this is not new behaviour: an acceptance run in
§1's table records `worst=` max 505 ms.

The shape was seen once and only once: an earlier capture today ended with
`pulses=9 rfires=6 rmiss=0 rmax=913` — three commanded drives with no window behind
them — and both runs kept above show `pulses == rfires` on every beat, so the loss is
intermittent. It is also **unreadable from the beat**: the counter that would name
such drives, `Rail::blind()`, is not published on HB (`railstate= rfires= rmiss= rmax=`
are; `blind` is not), so a reader comparing `pulses=` with `rfires=` sees a gap with no
field to attribute it to.

**Direction of harm is bounded, and that is why this is P22 and not an M-finding:** the
FIRE step compares its own delivered pulses against windows **plus blind**, so a lost
window refuses the step rather than passing it — the failure goes toward a refusal, not
toward an unproven PASS. What is unprotected is (a) the dive-time witness counters, which
under-report, and (b) the loop itself: a 500-660 ms control period is a control period,
whatever the watchdog budget tolerates.

**Update the same evening — half of the proposed closure shipped and was witnessed on
metal.** `rblind=` (the `Rail::blind()` count: drive windows that closed with no sample
inside them) is appended on HB after `rmax=`, append-only like every other field, and
three graders own the tail: `soak_logger.py` folds it era-aware (a pre-`rblind=` line
clears the value instead of carrying it forward, and `fire_pre_blind_lines` counts that
era), `hw_accept.py` grades its presence on every fire tail plus two coherence rules
(`pulses >= rfires+rblind` per beat plus `rmiss <= rfires` — the additive form
that stood here, `rfires+rmiss+rblind`, double-counted `rmiss`; corrected
2026-12-06, §1 P26 — and `railstate=3` — never sensed — must report
`rblind=0`), and `bench_airpoint_predive.py` grades the identity per beat on metal.
Witnesses: `pio test -e native -e native_o2` **1060/1060** (new: a field-count test that
walks HB's printf and refuses a format/argument mismatch, plus the append-order guard);
`hw_accept --selftest` 0 failures, `bench_airpoint_predive --selftest` 0 failures
(27+ fixtures incl. the honest P22 shape `rfires=6 rblind=3 pulses=9` that must PASS),
`soak_logger --selftest` green across both wire eras; all new grader rows
mutation-checked in both directions (12 weakenings, all reddened, restores byte-identical).
**Metal** (`logs/airpoint_predive_20261204_rblind.log`, shipping image reflashed): every
fire tail carries `rblind=`, the identity holds on every beat (`pulses=6 rfires=6
rmiss=0 rblind=0`), the console's own fire line closes `3 delivered, 3 windows witnessed,
0 never sampled` — so this run needed no blind credit, and `rblind=0` beside a healthy
witness is the no-false-positive side of the field being proven. The leg still FAILs
overall for its known unrelated reasons (the pre-dive stops at step 2's rail-rating
refusal — `rmax=3155` mV, a reading the owner **voided** on 2026-12-05 because the
divider was not installed correctly in those runs, so an instrument fault and not a
rail fault, §1 P9; and `worst=` max 508 ms > the
300 ms pulse, this item's own other half).

**Still open:** the lost-window shape itself — a beat where `pulses > rfires+rblind` is
an arithmetic impossibility now, so the next time drives vanish the beat will *say so by
number*, but no capture has shown `rblind>0` yet. And the period stretch got worse, not
better, while staying innocent: the 2026-12-04 evening leg on the 6144 B control stack
metered **`worst=` 751 ms** — this bench's new record, re-anchored into
`hw_accept.MEASURED_WORST_RECORD_MS` (was 505) — beside `pulses=6 rfires=6 rmiss=0
rblind=0` (`logs/airpoint_predive_20261204_stack6144.log`). So a control period 2.5× the
pulse does **not** by itself blind a window: the witness brackets the fused pin write and
samples on later cycles, and in that run a sample still landed inside every window. That
narrows the mechanism — the vanished drives of the `pulses=9 rfires=6` capture were not
merely long periods — and it cannot be re-read retroactively, because that capture
predates `rblind=`. The beats that stretch cluster at boot and around flash writes, which
still points at LittleFS commits and the console's blocking `printf` at 115200 rather than
at the control math; §1 P21's probe lands on the same sites from the stack side. Neither
half has been measured against a call yet: **not proven**.

**Update the same evening — the stretch now has a name, and the name is not
"scheduling".** `src/util/cycleprobe.{h,cpp}` is a new probe (bench env
`esp32_cycleprobe`, `-DCYCLEPROBE`; never a dive image) that reuses §1 P21's region tags
and **times** them. Each closed control iteration prints `span` (start-to-start, the same
quantity HB calls `worst=`), `attr` (time inside named brackets) and `unattr` (time this
task was not running). Either a region name owns the long iteration or `unattr` does — there
is no third answer, and `attr + unattr == span` is graded on every line. The grader is
`tools/bench_cycleprobe.py` (exit code graded, `--selftest` 14 fixtures, 0 failures), and
one of its checks is
that the probe's biggest span **is** HB's biggest `worst=` in the same capture: one quantity,
measured twice, by two independent code paths.

The probe paid for itself before it produced a single number, because its first two metal
captures were **blind** and then **false**:

* `kNameLen` was 24 and the tag `cycle:fuse-check+sensorcopy` is 27. The stored name was
  truncated, `slotFor`'s `strncmp` lookup missed, every `ACT` of that region registered a
  **new** slot, and the 24-slot table filled: `logs/cycleprobe_20261204_run2.log` carries
  1983 `CYCLEPROBE-VIOLATION` lines and **zero** attribution lines. The probe reported that
  it was blind instead of inventing numbers — which is the right failure direction — but a
  blind probe answers nothing.
* Next capture printed `attr=508ms` beside four regions listed as `=0ms`: the printer read
  the live table **after** `step()` had zeroed it for the next iteration. A line whose total
  and whose parts disagree is worse than no line.

The fixes: `kNameLen` 32, an over-long tag is **refused and reported**, never truncated; the
lookup is `strcmp`, and a host test pins that two real tags sharing a prefix
(`cycle:fuse-check+sensorcopy`, `cycle:fuse+pin`) stay separate rows; the report carries its
own per-region microseconds (`rep.topUs`) so the printer never reads a cleared table; and
`test/test_cycleprobe` refuses any vocabulary that outgrows either table, so the blindness is
caught on the host rather than in a capture. All of that is mutation-checked in both
directions — 6 mutants (refusal removed, width back to 24, `strcmp`→`strncmp`, `topUs` zeroed,
table shrunk, and the grader's capture-stamp stripping removed), each reddening its named
witness, every restore byte-identical: `logs/cycleprobe_fixes_mutation_20261204.log`,
**exit 0**.

Then the answer, from `logs/cycleprobe_20261204_run5.log` (grade **exit 0**, 9 checks,
0 failures):

| iteration | span | who owns it |
|---|---|---|
| `it=28529`, t+59.6 s — the `CHECK` pre-dive | **524 ms** | `predive:record+console=508ms`, `predive:announce=11ms` |
| `it=92386`, t+190.6 s — `CAL AIR`'s save | **522 ms** | `aircal:sample+flash=521ms` |

`unattr=0ms` on both lines: the control task was **running the whole time**, and the time
sits in two named regions — the durable record row the pre-dive failure appends, and the
calibration point `CAL AIR` commits. Both are **flash writes issued by ControlTask itself**.
The probe's max span (524 ms) equals HB's max `worst=` (524 ms) in that capture. And because
`predive:record+console` was split in two for exactly this question, the split settles the
old guess about *which half*: of that block, **508 ms is the record write and 11 ms is the
console prose** — the blocking `printf` at 115200, the term every earlier leg suspected, is
the small one.

**What this closes and what it does not.** The "the beat cannot explain it" half is closed:
the 500 ms class is attributed by name, on metal, with a grader that reddens a mis-attribution.
Strictly, the **751 ms** record belongs to the earlier `stack6144` leg, which predates this
probe, so that specific event is attributed **by class, not by capture** — the probe's own
boot record in run5 is 524 ms. The mechanism is now a design question with a name attached
(should ControlTask commit LittleFS rows inline at all?) rather than a measurement gap; that
is a `PLAN.md` decision, and it is the same territory §1 P2's flash-contention policy covers.
**Still not proven:** the lost-window shape — no capture has shown `rblind>0` — and whether
moving those two writes off the control task brings `worst=` back under `INJ_PULSE_MS`.

**2026-12-06, two things about this probe.** First, the design question it left open was ruled:
the owner ruled (b) "the LittleFS commits move off ControlTask", and both of run5's named 500 ms
classes are exactly that — `predive:record+console=508ms` and `aircal:sample+flash=521ms` reach
the **surface** store, which now commits on HudTask (`src/log/surfgate.h`, §1 P25's entry). So the
open question "does `worst=` come back under `INJ_PULSE_MS`" now has an implementation waiting for
its metal leg rather than a proposal; the dive-file grid row's zero-wait retry
(`diveLogRetryGrid`, `main.cpp:2041`) is a different, already-ratified design and was left alone.

Second, the probe had to learn that **not every tag it sees belongs to the task it measures**. With
the store's brackets running on HudTask, a single global `Trace` would charge a HudTask compaction to
whichever control iteration happened to be open — the exact error class this probe exists to catch.
`cycleprobe::begin()` now records the handle of the task it started on; `act()` ignores and **counts**
tags from any other task; and an iteration with such tags prints
`CYCLEPROBE-FOREIGN it=N: K tag(s) ran on a task other than the measured one…`, outside the print
gate, because a probe that leaves work unexplained has to say so. The count is never folded into
`attr`/`unattr`, and the banner now states the behavior so a capture knows its own vintage:
`tools/bench_cycleprobe.py` grades a `surf:store-*` bracket inside a control attribution as a
contradiction **only** for a banner that claims the filter, which keeps the pre-split captures this
repo cites (`logs/cycleprobe_20261204_run5.log`, `logs/accept_20261205_205246_*`) grading green —
re-run after the change: **10 checks, 0 failures, exit 0**. Host case count for
`test/test_cycleprobe` is now **16** (re-run, not quoted), and the grader's selftest is **18
fixtures**; mutation-checked by neutering the new rule in the grader → selftest **exit 1** naming
"planted a post-split build charging a surface-store bracket to a control iteration", restore
byte-identical → **exit 0**. What that filter does NOT witness on the host: `act()`'s task check is
device-only code (`#ifdef CYCLEPROBE`), so its behavior is witnessed only by the
`CYCLEPROBE-FOREIGN` lines in a future probe capture — there is no host stand-in for
`xTaskGetCurrentTaskHandle()`.

**2026-12-07 evening, on metal: the lost-window shape is not merely unobserved —
it is structurally unreachable through pulse width on the release image.** The
owner queued a deliberate `rblind>0` leg: `SET INJ_PULSE_MS=50` (read-back
confirmed), three predive rounds, then restore to 300 and a verify pass — all
exit 0. Result: `rblind=0` in every watch, 9/9 drive windows witnessed. The
mechanism in `rail.h` explains it: the window opens at the fused drive level and
closes only at the next task pass after the pin drops, sampling every pass in
between — shortening the pulse shortens nothing about the window. So a non-zero
`rblind` on metal requires a window that closes *between* task passes, which the
release-image control path does not produce at any SETtable width; the witness
stays host-fixture-only unless the owner rules a probe-bracket leg to force the
shape. This narrows what "still unobserved" means; it does not close it.

### P23 — the `CELL DRIFT` this bench has been showing is a units error: the collapse gate divided by the control cycle, not by the sample interval (2026-12-04, closed on metal)

**What the operator saw.** On STANDBY, depth 0.15 m, loop unmodified, no gas touched: the
handset's `T,` FLAGS toggled `0x00 ↔ 0x04` (bit 2 = CELL DRIFT), cell 1 stepped 0.212 → 0.191
bar while the other two held, and the board's own
`CALAIR,10,587,0,0,1718,1720,1597,0` line showed the three cells agreeing at **0.212 / 0.212 /
0.209 bar calibrated** — 0.003 bar apart, well inside the `CELL_DRIFT_BAR = 0.050` band the
machine was configured with. The acceptance capture of 23:03
(`logs/accept_20261204_230348_handset.log`, read back with `tools/celldrift_probe.py --replay`)
holds 41 `T,` rows of which **16 carry bit 2**, with **10** `E,<t>,5,<cell>` exclusion rows and
11 rejoins, spread 0.002..0.017 bar.

**The rule the owner asked for, and what the code was doing instead.** His statement (PLAN.md's
cell row): calibration brings the cells into line, and afterwards the machine watches for
**drift on calibrated values, not raw cell mV**; a new pair starts ~13 mV apart, a pack is
replaced below 9 mV, and an 11 mV cell beside a new 13 mV cell is a valid pack that must not
alarm. The level machinery already honours that — `voting.cpp` measures each cell's distance
from the median of the others **after** `cal::CellCal::apply()` (`src/main.cpp`), so the mixed
pack reads as ~0.003 bar, not as 2 mV. The alarm was not coming from the level rule.

**The defect, measured.** `src/control/voting.cpp` computed `slope = (ppo2[i] − st_[i].last) /
dtS` with `dtMs = nowMs − lastCycleMs_` (`src/control/loop.cpp`) — the **control cycle**,
`CONTROL_TASK_PERIOD_MS = 100` — while one ADS1115 channel converts every ~200-450 ms
(`ADS_SLOT_MS 65`, round-robin over three channels, `include/config/defaults.h`). Every rate
was read ~3× hot, and one sample was enough: a single −0.021 bar step is 0.21 bar/s against
`dropoutRateBarS = 0.15`, so the cell was excluded and `src/control/alarms.cpp` maps any
exclusion to bit 2. In counts, at the factory slope (0.21 bar / 1490 counts): **any
single-sample fall over ~0.015 bar ≈ 106 counts condemned a cell** — a third of the drift band
the same layer is supposed to watch. Cell 1's 150-count step did exactly that.

**The remedy the owner chose (option A, 2026-12-04):** judge each cell's fall on **that cell's
own sample boundary**, and require the fall to persist over **2 consecutive fresh samples**
(~0.4 s) before the seat is lost. Shipped:

- `Ads1115Bus::lastSampleMs(ch)` — the channel's own conversion stamp (an edge, not an age);
- `SensorData::cellSampleMs[3]` (filled in `src/main.cpp`), and `src/control/loop.cpp` derives
  a **`freshMask`** of which channels produced a new conversion since the previous cycle;
- `voting::Engine::update(ppo2[], dtMs, freshMask = 0xFF)` — per-cell `sampleAgeMs_`
  accumulators, slope measured over that age, `cfg_.dropoutSamples = 2` (`fallStrikes_`), and
  `cfg_.hypoxiaWindowMs = 1200` so "all cells fell together" is judged across staggered
  round-robin edges instead of inside one control cycle;
- the `0xFF` default keeps callers with no sample clock (simulator, older host fixtures) on the
  old synchronous reading rather than silently measuring no rate at all.

No fault shape is lost by demanding the second sample: a cell that steps down **once** and stays
down is still excluded — by the drift gate within `driftWindow` cycles, with `disagreement`
set — and a cell reading nonsense is still excluded by the implausibility window, which counts
cycles because it is a statement about a value, not a rate. Only the diagnosis word changes.
Host: `test_a_cell_declining_every_conversion_is_not_a_vertical_collapse`,
`test_one_step_inside_the_drift_band_never_excludes_a_cell`,
`test_confirmed_collapse_over_real_sample_intervals_excludes`,
`test_a_cell_that_steps_down_and_stays_low_is_still_excluded`,
`test_staggered_fresh_edges_still_report_hypoxia`, two hypoxia-lifecycle cases, and the
plumbing witness `test_cells_sinking_with_the_loop_are_not_called_collapsing` (`test_loop`:
three cells sinking 0.02 bar per 300 ms conversion must not be called a collapse).

**Witnessed.** Host gate `pio test -e native -e native_o2`: **1110/1110, exit 0** (+9 cases).
Mutation battery **8 mutants, exit 0**, restores byte-identical
(`logs/voting_sampling_mutation_20261204.log`): restore the control-cycle denominator (2 named
cases red), drop the persistence (6), stop reporting sample edges (1), never refute a hypoxia
claim (1), never age it out (1), remove the collapse gate (13), remove the hypoxia path (9),
judge hypoxia only inside one cycle (3). **Two grader bugs of my own were caught before they
could mislead:** the battery's first version called mutant 1 caught because it matched the case
name anywhere in the runner's output — a name also appears in a *passing* run — and the
loop-level test graded only the last cycle's `Result`, so a fault that appeared at tick 6 and
healed by tick 12 passed. Fixed by reading only `[FAILED]` lines and accumulating every cycle;
the numbers above come from the corrected battery.

**Metal** (`tools/celldrift_probe.py`, three legs on one exit code: quiet window → tighten
`CELL_DRIFT_BAR` under the real spread → restore it): the same grader **refuses the pre-fix
bytes** (`--replay logs/accept_20261204_230348_handset.log` → exit 1, naming `E,24,5,1` and a
bit-2 `T,` row) and **passes the post-fix image**: `logs/celldrift_postfix_20261204_run2.log`
and `_run3.log` **exit 0** — quiet windows of 120 s / 90 s with **zero exclusions and zero
bit-2 rows**, worst calibrated spread 0.013 / 0.014 bar; exactly one exclusion per run, landing
inside the deliberately tightened leg (`>> SET CELL_DRIFT_BAR=0.010` → `E,1125,5,0` in that
leg's own read window), each answered by a rejoin when the band went back to 0.050
(`E,1160,6,0`), band read back at 0.050 at the end of every leg. The grader is itself
mutation-checked: `--selftest` 15 fixtures exit 0, **11 mutants, exit 0**, byte-identical
(`logs/celldrift_probe_mutation_20261204.log`), and its first live run reddened on two of its
own bugs — replies logged above their `>> cmd` marker (so a response to a SET read as if it
preceded it), and a restore leg demanding a rejoin inside its own window, which a cell that
rejoined early cannot satisfy; that leg now folds every `E,` row seen and asks *is any cell
still barred*. `run1`'s exit 1 was that probe bug, not the board.

**Interaction with §1 P18, stated carefully.** P18 suspected a calibration scale step (a
`CAL AIR` apply moved the cells −0.014 / −0.011 / −0.017 bar in one second, largest −0.021 bar)
reading as a falling loop through this same gate. After P23 that shape needs **two consecutive
falling fresh samples per cell** to do damage and a scale write is one step, so the single-step
suspicion P18 carried is gone — without re-anchoring `st_[i].last`. P18 stays **open** on its
own two questions (re-anchor on a scale write? keep the HYPOXIA event latch?), deferred by the
owner until the unit is on gas.

**Still not proven.** (a) The positive half — that a *real* vertical collapse (starved, shorted,
or disconnected cell) still costs the cell its seat ~0.4 s later — is **host-witnessed only**;
it needs the gas / starved-cell rig. (b) The `hypoxiaWindowMs` reasoning is host-shaped
(`test_staggered_fresh_edges_still_report_hypoxia`, the window-0 mutant); no metal capture of a
genuine all-cell drop yet. (c) `dropoutSamples = 2` buys ~0.4 s of detection delay for a dead
channel; that bound is arithmetic from the bench's ~300 ms channel cadence, not metered on
metal. (d) The probe's `--drain` attribution and the live `run_live()` exit aggregation are not
fixture-witnessed (the fixtures grade the judgements; the drain exists because the bridge
queues `E,` rows behind the 2 Hz stream).

### P24 — `Rail::kStuckHigh` latches on metal for the first time, and one latched sample locks the pre-dive fire step for the rest of the boot (2026-12-05; ruled + host-landed 2026-12-09, **metal-witnessed and CLOSED 2026-12-10**)

**What happened.** In `logs/railmeter_20261205_run2_console.log` (the fire leg, BENCH.md
"2026-12-05"), at t+142.35 s the console printed:

> `rail: the node has sat above 800 mV with NOTHING commanded for 2 samples: the output stage is not failing closed.`

and the beat went `railstate=1 → 4` — the first `4` in any capture this repo holds
(`logs/` searched; the only other hit for `railstate=4` is the 2026-12-03 leg's *fixture*
list in `logs/p9_rail_leg_20261203.md:206`). It arrived through the retire rule: `state()`
reports `kFireMiss` before `kStuckHigh` (`src/sensors/rail.h:156-158`), so reaching 4 means
run 1's `miss_` had already been retired by 5 clean windows (`rail.h:107-112`) — a retirement
that had only ever been host-graded before today. Note the beat never passed through `0`: the
verdict went 1 → 4, so `stuck_` was already latched when the miss retired.

**Why it matters more than one odd reading.** `stuck_` is write-once. Grep `src/sensors/rail.h`
for `stuck_`: it is assigned at `:124` (`if (stuckRun_ >= VRAIL_STUCK_SAMPLES) stuck_ = true;`)
and read at `:139`, `:152`, `:158` — nothing clears it. `stuckRun_` resets on a low sample;
`stuck_` never does. And `src/control/predive.cpp:148` fails the solenoid step on **any**
non-zero `railState` (`if (in.railState != 0)`). So two ≥800 mV samples at the wrong moment
convert into a pre-dive refusal at step 2 that lasts until reboot — a fault claim of unverified
provenance becomes a lockout, with no `ACK` path and no way for the diver to see what was read.

**What is not yet known: whether the verdict is true.** Two candidate causes, and today's
captures separate them only partly:

- *Rig, not code.* The coil rail is fed through the boost **and** the injection relay (owner,
  2026-12-05), so if the node stood at rail potential whenever the gate is low, the idle check
  would be right to complain. **Now witnessed against:** the separating leg (BENCH.md, "The
  separating leg for §1 P24") watched a fresh boot for **355 s with no command sent at all** —
  72 beats, `pulses/rfires/rmiss/rmax/rblind` all 0, `al=0x0000`, and **`railstate=0`
  throughout**, i.e. roughly 355 undriven sweeps never came within one sample of the
  2-in-a-row latch. So this rig's idle node behaves as `rail.h:117` expects, and the check is
  not tripping on ADC wander either.
- *Code: no post-drive grace in the idle check.* The fire witness brackets the fused drive level
  each control cycle (`src/main.cpp:1240-1253`); when `driveHigh` is false the same cycle calls
  `noteUndriven()` on a 1 Hz sweep. Inside a multi-pulse burst the gaps between pulses are full
  seconds wide, and the boost output and coil store energy — a sweep landing in a gap samples a
  node still decaying from a fire, and `noteUndriven()` asks only `adcMilliVolts >=
  VRAIL_FIRE_MIN_MV` (`rail.h:122`) with no memory of the drive that just ended. The stuck
  verdict appeared at t=142.35 s, four seconds into a commanded round of 800 ms pulses, not
  during a quiet period — consistent with this cause. It is also worth naming that the idle
  check reuses `VRAIL_FIRE_MIN_MV`, the *pull-in* line, as its idea of "drive level": a node
  merely passing through 800 mV on the way down counts as "not failing closed".
  **Against this cause:** `defaults.h:232-234` already records the decay as metered — "the coil
  and the boost's output capacitance hold the node up for a short while after the gate goes low
  (measured: back to the floor inside 200 ms)" — and a 1 Hz sweep cannot land inside a 200 ms
  tail. But that figure is from 2026-12-03, on the divider as fitted then, and the rail is fed
  differently today; the decay time has not been metered on the current rig, so the figure
  constrains the hypothesis without closing it. **Closed on this rig 2026-12-05, at both
  widths:** the probe image now prints the node itself (`cp fire_sample:` / `cp rail_sweep:`,
  added to the probe build the same day), and one run at the shipped 300 ms and one at a
  wire-seeded 800 ms
  (`logs/p24_decay_probe_20261205_193107.log`, `logs/p24_decay_probe_20261205_202956.log`)
  both put the node back at the 142 mV floor by the FIRST undriven look after the window
  closed — 100 ms after the last in-window read (893 mV at t=82819, floor at t=82919) in the
  wide run. Across 727 + 740 undriven 5 Hz samples: zero reads at or above the 800 mV line,
  `stuckRun_` never rose off 0, `railstate` 0 in every beat. The wide run's width is witnessed
  inside the log — drive-window sample spans of 700/701/701 ms against 200 ms spans at the
  shipped width (the compile-time seed never reached the pulses: the NVS register overlay wins
  over `main.cpp:2200`, so the seed went over the wire as `INJ_PULSE_MS=800`/`INJ_MAX_DUTY=25`
  and both were reverted the same day, `GET` back at 300/10). A 1 Hz idle sweep cannot land
  inside this decay tail at either width.

**Diagnosability gap this exposes.** The announcement quotes a threshold and a sample count,
but the readings themselves are nowhere in the capture: `vrail=` was removed from HB on
2026-12-03 (`src/main.cpp:641-649`, owner decision, because on correct wiring its idle value is
the ADC floor and "reads as a fault to anyone who has not metered the floor"). So no log in
existence can show what the two tripping samples actually read. The counters `rfires=/rmiss=/
rmax=/rblind=` are all fire-window fields; nothing publishes the undriven side.
**No longer true as of 2026-12-06 (D4(iii) landed):** HB now appends
`railumax=` — the peak node mV on the **undriven** path since boot — and the
combo's first beats witness it live (`railumax=142`, the idle floor, honest).
The next stuck verdict can be read against its own evidence: a latch implies
`railumax >= 800` on the same boot, visible on the beat. The 2026-12-05 latch
itself still has no witness — the field postdates it.

**What would close it.** (a) ~~A separating metal leg on a fresh boot~~ — **done the same day**
(`logs/railidle_20261205_console.log`): 355 s with nothing commanded, `railstate=0` the whole
way, so the standing-rail explanation is out and the post-drive window is the suspect.
(b) ~~**The leg that is left:** a decay leg~~ — **run the same day, and it reddens the suspect**:
one commanded fire at the shipped 300 ms and one at a wire-seeded 800 ms, the node metered at
5 Hz by the probe build; both runs land on the 142 mV floor at the first undriven look, with
zero ≥800 mV undriven reads in 1467 samples and `stuckRun_` never moving (numbers and the width
witness above). `noteUndriven()` keeping its 1 s clock means it can never sample this decay
tail, so no post-drive grace and no wider debounce is needed **for this rig's decay**; the
800 ms seed reaching the pulses is witnessed by the 700 ms sample spans inside the log. That
does not explain the one latch the rig did produce at t=142.35 s — see *Still not proven*.
(c) Decide, as a PLAN.md rail-verdict decision (PLAN.md "Rail verdict", 2026-12-03
row), whether `stuck_` should be able to retire the way `miss_` does after N clean idle sweeps —
independent of (b), because even a *correct* stuck verdict currently locks every pre-dive for the
rest of the boot with no path back. That is a safety-skeleton judgement, not a patch, so it is
not being made here. **RULED 2026-12-09: the owner chose retirement (option ii, N=5 —
symmetric with `miss_`), and it landed host-side the same day**: `VRAIL_STUCK_CLEAR_SAMPLES=5`
(`defaults.h`, provenance in the constant), retire rule in `rail.h:noteUndriven` debounced
exactly like the latch (any high sample restarts the count), only the stuck verdict touched
(over-volt stays per-boot by the PLAN row; fire-miss keeps its good-fire rule), and the
evidence survives — `railumax=` keeps the peak for the whole boot, so a retired latch is
still nameable. Host witness: two new fixtures in `test_battery` (retires at N, NOT below N,
restart on a high sample, over-volt survives the retirement) with the N pinned as a literal
(so widening the constant cannot glide green), four mutations all `applied=1` and reddened
by name (retire removed / retire after one sweep / no restart / N moved 5→9), host gate
591+591 exit 0 and the esp32 env compiles clean. **Still owed before this entry closes:
the metal legs** — force the latch by injecting ≥800 mV at the rail-sense node while idle
(the latch's inputs finally witnessed, with `railumax=` jumping to the injected reading),
then remove the injection and watch `railstate` walk 4→0 without reboot, pre-dive back to
refusing at step 5 (no gas) instead of step 2. They need the console (soak owns it tonight)
and ride the next flash batch with the P25 cycleprobe legs. (d) ~~If the idle side is to stay judged, publish one field for it (the last
undriven reading, or the current `stuckRun_`)~~ — **landed 2026-12-06 as
`railumax=` (D4(iii): peak node mV on the undriven path, after D3's surf fields;
`hb_contract` reads it among 16 regexes).** It publishes the peak rather than the
last reading, which is what answers the latch question — the next stuck verdict
is nameable from the beat's own number.

**Immediate consequence for the bench.** This boot's board has `4` latched, so its pre-dive
fails at step 2 whatever the rig does — reboot before any dive-creating leg (the C2 battery's
legs that create a dive). **The reboot half is now witnessed:** after a power-down the same board's
pre-dive fails at **step 5** (injection/rise — this bench has no gas), not step 2, and its beats
carry `railstate=0` (`logs/accept_20261205_144901_console.log`, whose boot also prints
`surface: 256 records, seq 115..370` — see §1 P25). So the lockout is per-boot exactly as claimed,
and clearing it is free.

**Adjacent, found while citing the divider (2026-12-05, comment fixes only).** Two docs still
described this pin as un-fitted (`README.md`'s GPIO39 row said `VRAIL_SENSE = 0` and HB
`vrail=0.00`; `include/config/pins.h` said "NOT FITTED YET") while `defaults.h:256` has had
`VRAIL_SENSE = 1` since the 2026-12-03 re-spec and today's captures prove the pin is read. Both
were corrected in place. Doing that surfaced one thing worth a line: the firmware sets
attenuation for **one** pin — `analogSetPinAttenuation(PIN_VBAT_SENSE, …)` at
`src/main.cpp:2464` — and never for GPIO39, so the rail input runs on the Arduino core's default
(11 dB), which is the range the 142 mV floor constant was metered on. Nothing on the beat or in
the boot banner confirms the rail pin's range (the banner prints only the pack's enum), so the
floor constant rests on a default the code never states. Not a fault today, but the same class of
gap this finding is about: a judgement whose input range is asserted, not published.

**Still not proven.** Whether the node really sat above 800 mV at those two samples — the idle
leg rules out a *standing* high node, and the decay legs (above) rule out a transient that
outlives a fire at either width by the first idle look, but the two tripping readings were
never published, so the latch that did happen has no witness of its own inputs; whether
`kStuckHigh` has ever been correct on a pack-fed rail; whether the latch is reproducible on
demand — today's is one sighting in one run, and neither the idle leg nor the 300 ms and 800 ms
decay legs reproduced it, on the same rig and supply that produced it; and whether `miss_`
retirement (witnessed today for the first time) also retires a *real* single-window miss too
eagerly —
today's retirement followed eight misses from a disturbed supply and five clean windows, which is
exactly the shape the retire rule is written for, so it behaved; whether it behaves for a
genuinely dead boost that comes back is untested. **Re-witnessed by the full
watch that closed 2026-12-06 21:03:54:** the 24 h soak on this rig adds no
sightings — **17 264 railstate-carrying beats, every one `railstate=0`**, summary
rail counters (fire/overvolt/unseen/stuck/pre-fire) `0/0/0/0/0`, `boots=0
panic=0 gaps=0`. The 2026-12-05 t+142.35 s latch remains the only one this rig
has produced.

**2026-12-07 afternoon — the pull-in line crossed on metal again, and the latch did
exactly what it is built to do: nothing.** In `logs/soak_20261206_225332.log` the
`railumax=` counter stepped 142→**834 mV** at the 16:56:43 beat — one undriven
sample over the 800 mV pull-in line — and never rose again; `railstate=0` on all
13 068 beats. The neighborhood names the cause: the pack was fitted at 16:40
(`batlow=0`, vbat 4.05), out again by 16:56:03 (vbat 1.18), back across the
16:56:53–58 beats (3.57→3.98 V) — the owner was handling the battery connector, and
the sample sits inside that window. `VRAIL_STUCK_SAMPLES=2` demands *consecutive*
over-line samples, so a single connector transient cannot latch; it did not. First
metal evidence of the latch's transient tolerance, witnessed by the very field D4(iii)
exists to publish. Two procedural facts ride it: `railumax=` is a **per-boot peak**,
so 834 stays in every replay of that boot until a reboot — the 24 h close bounds
graded **exit 1** (`max_railumax = 834, wanted at most 799`) while the P17-class
claims graded **exit 0**, which is the grader refusing the easy false pass, working
as designed; and the owed repro-attempt leg now runs on the release image (the
shipping build already samples undriven at 1 Hz and publishes the field — no probe
flash needed).

**2026-12-07 evening — the repro-attempt leg ran, on the release image, and the
latch did not reproduce — within a stated bound.** Three short predive rounds
(each a fresh boot, 6 commanded fires, ~100 s watch): `railstate=0` on all 61
beats, per round `rfires=6 rmiss=0 rblind=0`, drive peaks 901–916 mV, undriven
`railumax` plateau 142 mV. With the pack healthy the post-drive ≥800 mV undriven
dwell the Dec-05 latch needs is unreachable on this rig — the hunt is honest but
bench-bounded, and the 2026-12-05 latch remains the only sighting this hardware
has produced. The battery-fed 24 h soak running from 17:57 extends the passive
watch on the same field (its close automation names the rule: an over-bound
`railumax` without owner bench handling is a genuine P24 sighting, named with
its own beat).

**2026-12-08 close — that watch came back clean.** The battery-fed soak ran its
full 24 h (`logs/soak_20261207_175736.log`, 17 266 beats, BENCH.md Dec-08
section): `railstate=0` on every beat, `railumax` plateau **142 mV** — no
over-bound sample and no second latch; with a healthy pack the field never even
left the idle floor. The 2026-12-05 latch remains the only sighting this
hardware has produced.

**2026-12-10 CLOSED — the metal legs ran: the latch forced at its own inputs,
the ruling (ii) retirement walked, and a correction to this entry's own
wording.** Injecting ~850 mV at the GPIO39 sense node (inside the 800–1255 mV
stuck band; the over-volt line at 1255 mV pin was computed from `defaults.h`
before the leg so the leg would not test the wrong verdict): the console latched
at its words — `the node has sat above 800 mV with NOTHING commanded for 2
samples` at 09:10:23 — beats walked `railstate 0→4`, and D4(iii)'s field carried
the tripping readings live: **`railumax=` 142 → 843 → 856**. Removing the
injection ~09:10:35 → **`railstate` 4→0 within 5 s, no reboot, no human
intervention** — the first metal witness of `VRAIL_STUCK_CLEAR_SAMPLES=5`, and
the whole point of the ruling: a sense-node fault announces and self-clears
instead of locking the boot. `CHECK` ran before, mid-latch, and after
retirement: the fire witness stayed 3/3 windows every time and the refusal
stayed step 5 (no gas on this bench). The evidence rode the retirement exactly
as designed — every later beat still reads `railumax=856`. Capture
`logs/p24_metal_20261210_console.log`; full leg in BENCH.md's 2026-12-10 batch.

One wording correction this leg forced, marked per §0: this entry and its §2 row
say `predive.cpp` "fails the solenoid step on any non-zero railState" — that was
true when written (2026-12-05) but not at the time of the leg: ruling D4(i)
(landed 2026-12-06, `2e92077`) already tolerates code 4, so a latched rail
reports without refusing the fire; codes 1/2/3 still refuse. The metal leg
witnessed the D4(i) behaviour, not the old sentence.

What stays named and unresolved, and does not block closure: the 2026-12-05
sighting itself — its two tripping readings predate `railumax=` and can never be
recovered. Every path from it now terminates in an announced, witnessed state
that clears itself.

### P25 — the surface log's one pending slot loses a record at the dive edge, and the record it loses is the aborted air-calibration verdict (2026-12-05; (a)+(b) ruled 2026-12-06 and **metal-witnessed the same night** — the split's battery rows read loss-green (thin: 24 beats), and D2's drop-8 batch was seen on metal exactly as ruled (one batch for six appends, fill 256→254; the retention cost, a floor of capacity−slack+1, is now encoded in the persistence witness); (c) landed as `surfpend=/surfill=/surfcomp=` (D3) plus `surflo=` (seq-range, 2026-12-09 metal) plus `surfpost=/surfdrain=` (ratio, 2026-12-10) — **CLOSED 2026-12-10**, all legs metal-witnessed)

**What happened, and it is reproducible.** The C2 acceptance battery run three times today
(`logs/accept_20261205_141004_watch.log`, `…_141719_watch.log`, `…_144901_watch.log`) and once
on 2026-12-04 (`logs/accept_20261204_230348_watch.log`) prints the same four lines at the dive
edge — here the 14:49 run verbatim:

> `[  41.41s] surface: record DEFERRED - store busy (pending retried; a lost record shows as surfskip= on HB)`
> `[  41.41s] cal air: FAILED (diving: CAL AIR is a pre-dive act)`
> `[  41.44s] surface: record DEFERRED - store busy (pending retried; …)`
> `[  42.37s] [ 41761][E][vfs_api.cpp:105] open(): /littlefs/surface.tmp does not exist, no permits for creation`
> `[  42.79s] surface: record 371 id 17 (delayed write)`

The next heartbeat carries `surfskip=1` where the boot beats carried `surfskip=0`, and that is the
**only** row today's full battery fails: **204 graded rows pass, 1 fails, 1 half not witnessed,
exit 1**. Four runs, four sightings, same shape. The three dive-creating runs of the same
evening — `logs/accept_20261205_193640/194800/200738_watch.log` — reproduce it 3/3: two
`DEFERRED` inside 30 ms, one `(delayed write)` surviving as **id 17**, the beat turning
`surfskip=1` (with a three-digit `worst=` — 431, 463, 562 ms — on the beat that first carries
it in all three), and the final battery at **205 pass, 1 fail — this row** — after the warm-up half got
its own witnessed leg. Seven dive-creating runs, seven sightings, same shape; in every one the
survivor is the dive-edge record and the displaced one is the aborted-calibration verdict.

**The mechanism is named in the source, not inferred.** `surfaceLogAppendBounded`
(`src/comms/session_wiring.cpp:535`) keeps **one** pending record and opens with:

```cpp
if (g_surfPendingDue) g_surfLost++;  // a record displaced is a record lost
…
g_surfPending = r;                    // :540 — the new record overwrites the parked one
```

So two verdict records arriving while the store is busy do not queue: the second **displaces the
first**, and the displaced one is the *older* record. Which two records, and which one went, is
readable from the print order — `src/main.cpp:1471` calls `surfaceCalAir(…)` (which prints its own
`surface: record N id 7 value <code>` line, `main.cpp:830`) **before** the `cal air: FAILED (…)`
sentence at `main.cpp:1510`, so the first `DEFERRED` is that air-calibration record; the second
`DEFERRED` at +30 ms is the dive-seed continuity record from `main.cpp:934`; and the record that
finally landed printed **`id 17`** — the continuity one. The loser is the calibration record,
`id 7 value 4` (`CALAIR_DIVING`, `src/comms/telemetry_bridge.h:88`), and `main.cpp:803` records
the code, not a boolean, precisely so the log can say *why* a calibration did not happen.

**The export corroborates it independently.** `GET /surface.csv` answers
`SURFACE,1,256,119,374` — a full 256-record ring covering every write of all three of today's runs
— and its id-7 rows carry values 2 (66 rows), 3 (74), 5 (4) and 8 (4). **There is no value-4 row
anywhere in the log**, although four runs printed a diving-aborted calibration, and
`src/main.cpp:794-795` states that record "does land mid-dive". An entire verdict class is absent
from a log that spans the runs that should have produced it.

**Why it matters more than one missing row.** The ordering decides who dies, and nothing controls
the ordering. Today the *less* important of the two records was the one lost; reverse the arrival
order and the loser is the continuity row, which this repo's own comment describes as
"the only trace that a diver was owed a ceiling and was handed zero" (`src/main.cpp:931-933`). The
window is not rare either: it is the dive edge, the one moment when a pre-dive act, a dive seed and
a pre-dive verdict are all writing at once.

**Why the store was busy is now measured, not just named.** With the ring full at 256 records,
`SurfaceStore::append` compacts on **every** append: `compactSurface(held, kMaxRecords)` returns
`drop > 0`, and `compact()` (`src/log/surface_store.cpp:62-99`) copies 255 × 24 B records out to
`/surface.tmp`, `remove`s and `rename`s, all under the caller's log lock — and `append()` first
calls `count()` (`surface_store.cpp:39-44`), which opens the file and CRC-checks every record.
The cost of that path is no longer a guess: the probe image brackets its own seams and internals
(`surf:append+lock`, `surf:store-count/compaction/write`, 2026-12-05 evening), and the dive-creating
battery on it (`logs/accept_20261205_205246_*`, graded by `bench_cycleprobe.py` exit 0) attributes
every three-digit control iteration end to end — **compaction 305/325/530/347 ms per append**
(1160 ms over four appends), record write 165–180 ms, `count()` scan 63–96 ms, iteration spans
540/593/630/792 ms, probe max span equal to the published `worst=` (792) and **zero**
unattributed time. One full-ring append therefore holds what the other writers race for —
`logLockTry(2u)`'s single 10 ms tick (`src/comms/session_wiring.cpp:542`) — for a few hundred
milliseconds, and the retry that finally lands costs the control task the same again. The
`/littlefs/surface.tmp` VFS complaint is that path's fingerprint: 1–3 lines per battery run today,
2 per boot in the 2026-12-04 cycleprobe legs, always on a full-ring board.

**Diagnosability gap.** The `DEFERRED` sentence says a record was parked, never *which*; `surfskip=`
is a bare count with no id and no value. Today the identification came from the print order plus the
export's missing value class — a reconstruction, not a published fact. Nothing on the beat or in the
boot banner publishes the ring's fill, its `seq` range (that is boot-banner only), or its compaction
count, although `SurfaceStore::compactions()` exists and is already read by the export's abort check
(`src/comms/session_wiring.cpp:758`, `src/comms/web_server.cpp:430`).

**What would close it — all of these are owner decisions, none taken here.** (a) a deeper pending
queue (2–3 × 24 B instead of one) so a dive-edge burst cannot displace a record; (b) batch the
compaction (`drop` 8 at a time) so a full ring rewrites once per 8 appends rather than per append —
same family as §1 P22's un-ratified "LittleFS commits moved off ControlTask" half; (c) publish the
ring's state (fill, `seq` range, compactions) so a capture can witness the condition instead of
inferencing it. The battery's `surfskip= == 0` row is the witness here, not the problem, and it
stays red until the owner rules on the policy: making it tolerate 1 would turn a lost verdict record
into a pass, which is the kind of quiet no-op this repo's rules exist to prevent.

**Ruled 2026-12-06: (a) and the storage half of (b) are taken, and landed host-side that day.**
The owner's words were "a 2–3 slot surface queue" and "move the LittleFS commits off ControlTask" —
that is (a) at depth 3 and the `contgate.h` architecture applied to the surface log. (b)'s batched
compaction and (c)'s ring-state publish are **still not ruled**, so nothing was done for them here.

What the change is, in the order the two halves are actually felt:

* `src/log/surfgate.h` — `logfmt::SurfaceGate`, a pure gate the `native` env builds and drives:
  `post()` (ControlTask: a 24 B copy, no store call, no log mutex, no flash), `drain(budgetMs,
  &landed)` (a lower-priority task: bounded store wait, then the commit, called with **no gate
  mutex held**), `WRITTEN / BUSY / FAILED / EMPTY` answers, and counters `lost / posted /
  writtenThroughGate / drainAttempts / pending`. Queue depth is `SURFACE_PENDING_SLOTS = 3`
  (`src/log/divelog.h`, 3 × 24 B = 72 B).
* Policy, fixed in code because it is a safety ordering, not a tuning knob: drain is **FIFO** (the
  file keeps arrival order, which `hw_accept` grades as "the verdict rows are in the order they
  happened"); a full queue loses the **oldest** waiting record — the inherited rule, since the
  one-slot gate it replaces already lost the older one, `divelog.h:413`'s ring evicts oldest-first,
  and the newest verdict is the one a reader most recently asked for; `BUSY` requeues at the head
  and does **not** count; `FAILED` (the store took the lock and still could not write) drops and
  counts rather than retrying forever, per `contgate.h`'s precedent.
* Who drains: **HudTask** each beat, budget `SURFACE_DRAIN_BUDGET_MS = 100` (`defaults.h`, sized
  against this finding's own 305–530 ms compaction + 63–96 ms `count()` numbers and kept under a
  fifth of `TASK_STALL_HUD_MS`), plus one bounded pass at dive close on the **command task**
  (`hookCloseDive`, unbounded seam) so a verdict row cannot miss the dive it belongs to. The
  ControlTask retry site is deleted; four verdict call sites (`surfaceCalAir`, `surfaceCalO2`,
  `surfacePredive`, the continuity-loss record) now share one `surfaceQueueRecord()` that only posts.
* The diagnosability gap closes with it: the announce `surface: record <seq> id <id> value <value>`
  rides the **drain** (the `seq` exists only once the store stamps it — the 2026-11-26 failure was a
  gate printing its own unstamped copy), and a loss is now said as
  `surface: record LOST id <id> value <v> - queue full, the oldest waiting record is gone`, naming
  the record that died instead of saying something was parked.
* `tools/hw_accept.py` grades the **pairing**, not the sentence: a `surfskip=` increment with no
  named `LOST` line in the capture reddens, and a named `LOST` line with the counter unmoved also
  reddens. The old `surfskip= == 0` row is untouched and still the witness.

* Drain answers are four, not two: `SurfDrain { SURF_DRAINED, SURF_BUSY, SURF_EMPTY,
  SURF_DROPPED }` (`src/comms/session.h`). Folding BUSY/EMPTY into "lost" would push the caller back
  to diffing `surfaceSkippedRecords()` before and after a drain — which is a race, because the dive
  closer drains the same queue on the command task and its loss would be reported here against a
  `landed` record that is not the one it lost. Both drain sites name what they dropped
  (HudTask's pass and `hookCloseDive`), which is what keeps the invariant `hw_accept` now grades —
  every counted loss has exactly one console line naming it — true by construction.
* Host witnesses, all re-measured on this change (not quoted): `pio test -e native -e native_o2`
**1136 cases PASSED, exit 0** (re-measured 2026-12-06, one line on purpose: the tool that grades
these claims is line-scoped; 568 native + 568 native_o2). The **1284 PASSED** this entry carried on
2026-12-05 does not reproduce at any commit — 564 native-only at `7869755`, 555 at `994025d`, both
re-measured in throwaway worktrees — the P25 queue's seven new cases and their neighbours are named
below and were all real; only the total was arithmetic. Including seven new `test_controlplane`
cases that drive the gate itself
(post never reaches the writer; depth 3 with FIFO arrival order; a full queue loses the oldest and
names it; `BUSY` keeps the record queued and uncounted; `FAILED` drops, counts and does not block
the head; the store's stamp reaches the announce and the caller's budget reaches the seam; and the
narrow race where the record being written cannot get back into a queue three newer posts filled —
counted exactly once, order of the survivors intact). `tools/hw_accept.py --selftest` **364 cases,
0 failures, exit 0**; `tools/bench_cycleprobe.py --selftest` **24 fixtures, 0 failures, exit 0** (the
`--expect-split` mode of BENCH.md's 2026-12-06 section turns the split's expected witnesses into
bounds, so the metal leg is graded rather than eyeballed);
`pio run -e esp32` and `pio run -e esp32_cycleprobe` both **exit 0** (build only — the 24 h soak of
2026-12-05 21:03 still owns `/dev/ttyUSB0`, so nothing was flashed).

Mutation-checked in both directions, each with `applied=` printed and the restore byte-identical:
evicting the **newest** instead of the oldest reddens
`test_a_full_queue_loses_the_oldest_and_names_it`; not requeueing after `BUSY` reddens
`test_a_busy_store_keeps_the_record_queued_and_uncounted` and the requeue-race case; swallowing the
caller's store budget reddens `test_the_stamp_reaches_the_announce_and_the_budget_reaches_the_store`;
a HudTask drain stubbed out with `if (false && …)` survives every string check — which is why the
source-shape test now bans dead-code markers in the three bodies it reads — so that mutant is caught
by the ban, and on metal by `bench_cycleprobe.py`; neutering the grader's new cross-task rule
reddens its own fixture; neutering the `surfskip=`/console pairing row reddens
"control margin: a counted loss with NOTHING named beside it"; folding the drain's four answers
back to two reddens `test_surface_announce_carries_the_written_seq` naming the answer that vanished
("the drain folded away SURF_BUSY"); and a drain site that counts but never names — `(void)d;` where
the `LOST` sentence was — reddens the same case ("the drain site does not name the record the gate
dropped"). Restores: `cmp` byte-identical, native exit 0 each time.

**The long-run grader gained these counters the same day (2026-12-06).** Building tonight's grading
command found that `soak_logger` never folded the cycle tail at all — `logskip=`/`surfskip=`/
`contskip=` were parsed by `hw_accept` and by nobody else, so the 24 h witness could not state record
loss and `soak_replay --want max_surfskip=0` was not even a key. They are now folded as maxima (the
counters are cumulative since boot) with a `hb_cycle_lines`/`hb_cycle_pre_lines` split — a beat from
an image that had not appended the tail is absence, never a zero-loss claim — and all three joined
`soak_is_clean()`'s gate, extracted out of `main()` so the *decision* has fixtures (the `flag_failures`
lesson, applied twice). Three mutations reddened, `applied=` printed, restores byte-identical: counters
not folded; the era branch removed so a tail-less beat counts as clean; the gate narrowed to `logskip`
only, which reddens naming the lost surface verdict. Suite **46 fixtures exit 0**. Pass side on real
captures: today's log replays exit 0 with all three maxima 0 over **11 571** cycle-bearing beats, and
the era capture `logs/soak_20261130_204214.log` still replays exit 0 with the shape its docstring
names. The fold also caught the mechanism without the loss mid-soak: at 12:34–12:39 two 3-pulse
pre-dive fires pushed four surface records through a full ring (4 `surface.tmp` VFS complaints, 2
`DEFERRED` retries that landed) and every beat still read `surfskip=0` — which is what the pre-split
rate (1 lost in 1422) predicts, so it is a baseline, not a witness for the split.

**Still not proven.** A direct lock-hold measurement — no instrument publishes how long
`g_logMtx` itself is held; what the probe brackets measure is the control task's own call at the
lock (305–530 ms of compaction per full-ring append, the writer that then holds it), not the
duration a *blocked* waiter would have faced; whether a **real** descent that aborts a live
calibration hits the same collision
(all four sightings are the battery's own `DIVE START` pre-empting its own `CAL AIR`); how many
records pile up at the edge of a dive that also fails its pre-dive (each of today's runs landed
**four** records — `17 continuity_restored`, `7 cal_air`, `16 pre_dive_fail`, `17
continuity_restored`, seq 371-374 — and displaced a fifth, so the pile is at least five attempts
inside ~90 s and exactly two of them collided); and whether
`compactions_` counts what the VFS complaint implies, since no `surface: compaction failed` line
appears in any capture.

**And, for the ruling itself, one metal leg plus one risk row nobody has metered.** Nothing above is
witnessed on the board yet: the split compiles and the queue's policy is host-driven, but the metal
witness is a dive-creating battery on `env:esp32_cycleprobe` graded by `bench_cycleprobe.py
--expect-split` (BENCH.md's 2026-12-06 section: those claims are now bounds, not expectations — banner
claims the filter, ≥1 foreign sighting, no control iteration over 200 ms, `surf:post*` under 20 ms),
showing (i) the three-digit control
`worst=` fall to tens of ms with no `surf:store-*` bracket in any control attribution, (ii)
`CYCLEPROBE-FOREIGN` lines publishing the store's brackets landing on another task, and (iii)
`surfskip= == 0` going green for the first time. The risk the split **creates** is unmeasured and is
named here rather than assumed away: HudTask can now hold `g_logMtx` for the same 305–530 ms while
ControlTask's dive-grid append makes its bounded `logLockTry(2u)` attempt, so the counter that can
start moving is `logskip=` (a lost dive-file row), and `hw_accept` has graded that row at 0 all
along. The gate's `drainAttempts / posted` ratio — the number that says whether a 100 ms budget wins
the store door on the first pass — is counted in the gate but not yet published on the beat, so
that ratio has no capture behind it either.

**The split's first metal witness — 2026-12-06 21:19, `env:esp32_cycleprobe` at
`2e0c6af`.** The owed dive-creating battery ran on the split image; its 24
cycle-tailed beats carry `logskip=0 surfskip=0 contskip=0` — the first
dive-creating capture whose own counters report zero lost records (the pre-split
class: `surfskip=1` in **7 of 7** acceptance runs). The split's attribution
claim grades green too: `tools/bench_cycleprobe.py --expect-split` on the joined
console+watch capture exits 0 (14 checks, 0 failures), 16 foreign tags refused
over 15 iterations, max control span 26 ms against the 431–792 ms class the split
retired, `surf:post` ≤ 20 ms. Thin witness, named as such: 24 beats on a
starved-rail boot (vbat 1.18, `batlow` latched, four `railstate=1` beats at the
142 mV floor), and `logskip=` under real dive-row contention — HudTask holding
`g_logMtx` while ControlTask's zero-wait retry runs — is metered only by those
beats so far. The release image got a 3-minute soak witness at 21:36 (boots=1,
panic=0, cycle 35/0, floor 2320 B), not a second battery.

**And §1 P21's remedy closes under the split image (D1):** the battery's global
stack floor is **2220 B**, held by `sensor` — `hud` has not taken the global
floor once since the change, and because `stk=` is the minimum across the
watched tasks, every beat bounds `hud`'s own floor at ≥ 2220 B, over the owner's
2048 B closure gate; the bootstack image names the size directly
(`BOOTSTACK-creator name=hud stack=6144 ok=1`). **D1 closed 2026-12-06 night.**

**2026-12-10 CLOSED — (c)'s last half landed and every remaining leg has metal.**
The seq-range field `surflo=` rode the 12 h P29 soak (`logs/soak_20261209_085700.log`,
8 632 beats): it printed on every beat, steady at **260** (fill 250, compactions 0 —
an idle board appends no surface verdicts, so the soak witnesses the field alive and
the ring stable, zero skipped records; the retention-floor law itself was already
seen on metal 2026-12-06, D2's drop-8 batch). The same boot's own announce
(`surface: 255 records, seq 260..514`) and the next morning's probe boot — appends
`record 515`/`record 516` with `surflo=260` unchanged on the beats — close the range
half: the top moves with appends, the floor holds until the ring fills. The ratio half — the claim the
2026-12-06 owner ruling made but never witnessed — is now published as the HB pair
`surfpost=`/`surfdrain=` (append-only after `wchurn=`; `soak_logger` folds it with the
same era discipline, mutation-checked both ways with byte-identical restores;
`hb_contract` grades 45 fields / 20 regexes exit 0) and bounded on the
`esp32_cycleprobe` image in the same day's batch (`bench_cycleprobe.py
--expect-split` **exit 0**: 14 checks, spans n=12 max=148 ms equal to HB's own
`worst=` max, 7 foreign store brackets refused off the control task, unattributed
total 0 ms, capture `logs/p25_probe2_20261210_console.log`):

- idle verdict post (a pre-dive FAIL record, nothing else touching the store):
  **`surfpost=1 surfdrain=1`** — the 100 ms budget wins the first pass, no retry;
- dive-end edge (the dive-close continuity record posted while ControlTask wrote
  the dive file's last rows): **+1 post, +5 drain attempts** — BUSY backoff
  against the close's store work, record landed anyway (`surface: record 516`),
  `surfskip=0` on both arms.

So the ruling's "first-pass wins at idle, retries at the dive edge, no loss in
either" is a bounded measurement, not an assumption; and the earlier thin witness
(24 loss-green beats, 2026-12-06) is now backed by 8 632. `logskip=` under heavy
dive-row contention keeps its watch in the soak gate (`--want-max logskip=0` is a
gated term, not a comment). Full leg in BENCH.md's 2026-12-10 batch.

### P26 — the bench's own rail identity double-counted `rmiss`, and it convicted two honest batteries on metal (2026-12-06, closed the same night)

**What reddened, and why the bench was the defendant.** The owed dive-creating
battery ran twice, 21:14 and 21:19, and `hw_accept.py` exited 1 both times on
exactly one named row: `pulses= covers rfires+rmiss+rblind (4 impossible lines)`
— 4 beats per run shaped `pulses=3 rfires=3 rmiss=3 rmax=142 rblind=0` at
t≈120–150 s, beside `railstate=1`. The beats were honest and the arithmetic was
not: `rail.h`'s `fireEnd()` (read at the source) closes every commanded window
as **blind** (`blind_++`, early return — never counted in `fires_`) or **judged**
(`fires_++`), and a miss is a *kind* of judged window (`misses_++` only after
`fires_++`). So `rmiss` counts **inside** `rfires`, and the additive identity
charged it twice: `3+3+0 > 3` was a double-count, not a counter skew. The honest
identity is `pulses >= rfires + rblind` — judged and blind are the disjoint
halves of every commanded window — with the companion `rmiss <= rfires`. The
board's story was coherent in every other field: `rmax=142 mV` is the ADC idle
floor, `vbat 1.18` with `batlow` latched — every window judged, every one
missed: a starved rail witnessed exactly as §1 P9 would predict.

**Where the wrong arithmetic lived, and one older verdict it had already bent.**
`tools/hw_accept.py` (the live row), `tools/bench_airpoint_predive.py` (the
per-beat row, whose 2026-12-04 mutation fixture leaned on the double-count), the
firmware's HB field comment in `src/main.cpp`, and doc claims in BENCH/PLAN/
REVIEW — all corrected in place, dated. It had also bent one older reading: the
2026-12-04 sagged-pack boot's `pulses=3 rfires=3 rmiss=3 rmax=142` was recorded
as an "impossible beat" and attributed to "counter skew around a brownout-shaped
death" — under the corrected identity that beat is arithmetically honest, and
the skew hypothesis is withdrawn (the BENCH leg corrected in place).

**The fix, witnessed both directions.** Both graders now compute
`rfires + rblind > pulses` and `rmiss > rfires` as separate rows; each gained
two fixtures — tonight's relay-open shape (must PASS: 3 pulses, 3 judged, all
missed) and `rmiss > rfires` (must REDDEN) — and `hw_accept`'s control-margin
fixture-count pin moved 18 → 19. Mutations, both tools, both directions:
containment row removed → selftest exit 1 (`applied=containment-removed`);
additive identity restored → selftest exit 1 (`applied=additive-restored`);
restores `cmp` byte-identical. After restore: `hw_accept.py --selftest`
**366 fixtures, exit 0**; `bench_airpoint_predive.py --selftest` exit 0. The
fixed grader then replayed **the same captures it had reddened**: 0 failures
(the counter rows live in the watch half; a watch-only replay still correctly
names its missing boot banner, which is the grader refusing a vacuous pass, not
a new fault). The 2026-12-04 rule survives in corrected form: the next soak that
catches `rfires + rblind > pulses` **or** `rmiss > rfires` on a healthy boot
opens §1 — tonight's 24-hour soak holds the corrected identity at 0 everywhere.

**Still not proven:** whether the rail counters have ever actually disagreed on
a healthy boot — the corrected rows have met real metal only in the PASS
direction; the disagreement-shape fixtures are host-side, and no capture in
`logs/` (re-checked tonight) shows `rfires+rblind > pulses` or `rmiss > rfires`.

### P27 — flash-coredump retention across WDT-class resets: the 2026-12-08 pre-upload read splits the class in two — abort-type WDT panics DO keep their dump (first full-symbol decode on this board); only TG0WDT_SYS_RESET loses it (2026-12-07, corrected 2026-12-08, open narrowed)

Filed by the owner's ruling when P17 closed as named non-reproduction: the
retention half of that entry is a defect of its own and must stay visible under
its own heading, not folded into a CLOSED text.

**The fact, as filed 2026-12-07 (corrected below on its class claim).** The
shipping config carries a flash coredump writer —
`CONFIG_ESP_COREDUMP_ENABLE_TO_FLASH`/`_ELF`/`_CHECK_BOOT`, 36
`esp_core_dump*` symbols, and a `coredump,data,coredump,0x3f0000,64K` row in the
flashed partition table — and the 2026-11-30 21:45:27 crash
(`rst:0x7 (TG0WDT_SYS_RESET)`) wrote nothing: that reset class resets the chip
before any panic handler runs. What the entry then generalized — that *any*
WDT-class panic arrives with no bytes — is what the 12-08 read falsified.

**Witnessed (all reads, exit codes in §1 P17's entry):** the partition is intact
and outlives app reflashes — `logs/coredump_20261130.bin` and
`logs/coredump_20261206_2106.bin` are md5-identical (`d8884f4e…5587`); its
`ESP_CORE_DUMP_INFO` names build `8ac1bbe42a35f2ee` while the flashed app
descriptors read `07c296f1b8a2f13a` (2026-12-02) and `5ed607bdf2233285`
(2026-12-06), so the held dump belonged to an older probe build and those
decodes exit 1 on espcoredump's SHA guard — the refusal, not a backtrace, was
all those reads could offer, correctly.

**2026-12-08 correction — the writer was witnessed writing, and the decode
finally ran end to end.** The pre-upload read before flashing the command-rate
image (`logs/coredump_preupload_20261208.bin`, esptool exit 0) found the
partition now holds an intact core whose `ESP_CORE_DUMP_INFO` names
**`fc661f8536954f94` — the flashed shipping image itself** — written by the
21:14:56 §1 P28 reproduction crash: a `task_wdt` **abort** (`rst:0xc
(SW_CPU_RESET)`). So the class splits: the abort-type path (`task_wdt` →
`abort()` → panic handler → writer) keeps its dump, and the TG0WDT_SYS_RESET
class (panic handler never runs) still does not. The decode exited **0** with
full symbolized per-task stacks
(`logs/coredump_preupload_20261208_info_full.txt`) — the first clean coredump
decode this board has produced — because the bench rebuilt the flashed commit
`2e92077` **in the same checkout directory**, and the image ELF hashes to
`fc661f8536954f94` byte-for-byte; a git **worktree** rebuild hashes
`be11c9f9…` instead (embedded paths differ). That same-directory rule is the
trick and it rides BENCH.md so the next decode does not re-derive it.
**Retention now stands 3/3 for the abort class:** the P28 metal crash and the
2026-12-09 §1 P29 crash each left their own intact core on the single slot and
each decoded exit 0 against a same-directory ELF (the P29 banner
`93b28eb1c3af68ea` matched this tree's `firmware.elf` hash exactly, no rebuild
even needed — the tree had not changed src since the flash).

**What survives of the original entry:** the TG0WDT_SYS_RESET half — the one
idle panic this board has actually suffered (P17's class) — still leaves no
bytes, and for that class the UART-dump bench env (`CONFIG_ESP_COREDUMP_
ENABLE_TO_UART=y` + `CONFIG_ESP_SYSTEM_PANIC_PRINT_HALT=y`; offered 2026-12-07,
owner declined) remains the only lever; the offer stands.

**What changes while this stays open:** a future abort-class WDT panic is now
decodable — read the partition, rebuild the flashed commit in the same
directory, `info_corefile` with the vendored venv + explicit `-g`. The
retention complaint narrows to the TG0WDT class and to any crash landing
before the coredump config takes effect at boot.

---

### P28 — a legal-rate handset command flood starves the `uart2` bridge task's watchdog, and TASK_WDT takes the board down mid-dive into SAFE (2026-12-08, closed same night: owner-ratified feed fix + published rate limit, both metal-witnessed)

**What happened.** During a P25 stress-leg attempt (scratch driver, not a repo
tool): the leg opened both ports at 20:20:0x, `DIVE START` was accepted
(`OK DIVE`, 20:20:08), and the harness then flooded the handset line with **2
commands every 0.3 s** (`LOG LIST` — legal mid-dive — plus `GET STATE`, which is
NOT a published key: each cost an `ERR unknown key`, itself rate-limited to one
per 2 s per the protocol's own flood defence). Total ≈ **6.7 commands/s**.
At **20:20:11**, 3 s into the dive, `task_wdt` fired:

```
E task_wdt: Task watchdog got triggered. The following tasks did not reset the
            watchdog in time:  - uart2 (CPU 1)
E task_wdt: Tasks currently running:  CPU 0: ipc0   CPU 1: hud
E task_wdt: Aborting.
abort() was called at PC 0x400ffe80 on core 0
Backtrace: 0x40083ae9:0x3ffbfd7c |<-CORRUPTED
ELF file SHA256: fc661f8536954f94        (= the flashed release image)
rst:0xc (SW_CPU_RESET)
```

**The safety chain worked — that part is witnessed green.** The reboot came up
with the console printing `** solenoid pin left failsafe-high-impedance, no
control task` and `SAFE MODE: handset link up, ACK only; web AP offline`;
dive continuity was carried (`continuity: record 93 … carried into the next
dive`); a web storm launched seconds later correctly got **0/184 answered**
(the AP is genuinely offline in SAFE — the board was honestly dark, not
misreporting); `ACK` restored it (`OK SAFE RESTART`, `T,` → `STANDBY`). A
mid-dive board loss that lands in SAFE-with-continuity is exactly what the
fail-closed skeleton promises.

**The finding is the loss itself:** the diver's command path, at a rate a
115200-baud handset can legally produce, starved `uart2` past its watchdog
budget. Evidence: `logs/p25_stress_20261208_201944_console.log` +
`_handset.log`; storm report `logs/p25_storm_web3.log` (0/184, floor 24 — its
refusal-to-pass gate did its job).

**Not proven.**
- **Attribution:** the backtrace is CORRUPTED; WDT names `uart2` un-fed with
  `hud` running. `LOG LIST` mid-dive reads the log store (a `g_logMtx` + flash
  path — §1 P25's door) and the dive had just started (continuity seed, surface
  record 492 appended one line before the abort) — plausible that a session
  operation blocked the bridge, but nothing in this capture proves which call.
  *(Superseded the same night by the decoded coredump of the reproduction
  crash — see the follow-up below: the stack names the exact call, a LittleFS
  read's cross-core flash handshake.)*
- **The rate question:** the protocol rate-limits **error replies** (one/2 s)
  and says nothing about a max legal-command rate; whether "the bridge must
  survive line-rate command streams" is a requirement is a **protocol/safety
  decision for the owner** — it decides whether this is a bug or a spec hole.
- **Reproduction:** one instance; a same-shape run at 1 command/s (the
  plausible handset cadence, run 4 of the same leg, 20:2x) did not crash —
  filed as the lower bound found so far, not as a passing rate.
- **Dump retention:** see §1 P27 follow-up above — WDT class, cut copy, no
  partition re-read that night.

**Next moves if chased (owner's call):** attribution is DONE one level down —
the decoded dump names the call class (cross-core flash handshake inside an
inline store read). What remains is a decision, not a measurement: whether the
single-command stall variant deserves a firmware change (store I/O off the
WDT-supervised task) or stays retired-by-luck-with-no-witness; the existing
`esp32_twdtmeasure` / `twdtmask` bench envs can put budgets on it first. The
command-rate limit landed that night (see the follow-up below).

**2026-12-08 late night — the owner ruled a published command-rate limit, and
the rate-ladder put numbers near it, with one contaminated arm named.** Ladder
(same dive shape, flood of `LOG LIST`, 60 s per step, `logs/p28_ladder_
20261208_*`): **2 Hz survived (122 OK replies); 4 Hz JAMED — `uart2` un-fed —
after only 16 commands, 4 s into the flood**; the 6 Hz / 8 Hz / 8 Hz-idle
"survivals" are **VOID**: SAFE mode persists across port-opens, so those steps
spent their whole window talking to a SAFE-mode board (362/482/481 replies
were `ERR safe mode`, every captured beat `st=3`) — my scratch tool reported
"survived" without checking what answered, a lying-PASS exactly the sort the
repo's tooling rules forbid; corrected here. Usable bracket: **the jam
threshold sits between 2 and 4 cmd/s** (and both real jams — the incident at
6.7 and the ladder at 4 — came 3–4 s after a `DIVE START`, with the SAME
33-min-old boot serving both the 2 Hz pass and the 4 Hz jam, which removes
boot-freshness as a variable between those two). The 4 Hz step then
**reproduced** (`logs/p28_ladder_20261208_211430_*`: JAM after 17 cmds, 4.3 s
into the flood, same `uart2` un-fed) from a 56 s-fresh boot with **`IDLE0`**
running on CPU 0 at the abort — nothing else on the other core needed to be
busy.

**Attribution — no longer inferred: the crash itself left a full coredump
(§1 P27's 12-08 correction), decoded exit 0 with symbols.**
`logs/coredump_preupload_20261208_info_full.txt`, THREAD 15 `uart2` at the
abort, read back to the instruction:

```
DiveStore::list  (src/log/dive_store.cpp:222 — a LOG LIST)
  → fs::FS::open("/dive4.bin") → VFS stat → lfs_dir_find → lfs_bd_read
  → esp_partition_read → esp_flash_read → spi1_start → cache_disable
  → spi_flash_disable_interrupts_caches_and_other_cpu
  → esp_ipc_call_and_wait(cpu0, spi_flash_op_block_func) → xQueueSemaphoreTake  ← parked here
```

So the bridge starved on **the cross-core flash-cache handshake**, one level
below the `g_logMtx` store-door theory: `uart2` already held the session lock
(`loopTask` was queued behind it at `session_wiring.cpp:163` — visible in the
same dump) and was parked waiting for CPU 0 to service the flash-operation
IPC, inside ONE inline `LOG LIST`. *(What the snapshot could NOT prove — that
this single call is what ate the 3 s — was corrected later the same night by
the clean single-command probes and the pump-batch reading; see the
follow-up's correction below.)* The other stacks at the instant: `control`
/`hud`/`sensor` all in `vTaskDelay`, `ipc0` in its normal wait — nothing was
visibly hogging a core. **What the dump cannot answer:** why that rendezvous
took >3 s (lost-wakeup vs slow handoff is one level deeper than one snapshot),
and which of the three crashes wrote it — the single-slot partition keeps only
the last, and the `IDLE0` match says the 21:14:56 reproduction.

**Consequence for the ruling:** the command-rate limit is aimed exactly at the
measured bracket, and the gate refuses over-limit `LOG LIST`s **before** they
can do this I/O — the flood shape becomes out-of-spec by construction. What it
cannot retire is the single-command variant: an IN-spec `LOG LIST` still does
its LittleFS I/O inline on the WDT task, and one >3 s stall starves `uart2` at
any legal rate. No metal instance of that variant has ever been witnessed (2
Hz survived a whole dive), so it stays a named residual, not a finding. The
remaining fix options, if the single-command variant is ever chased: move
store I/O off the WDT task, or give the bridge a cheaper flash path — owner's
call, and nothing here forces it tonight.

**Landed the same night, and the metal leg then REFUSED to flatter it.** The
limit is implemented and host-witnessed — `proto::CommandRateGate` (bucket 10,
3 cmd/s, notice 1/2 s) wired in `uart2_task.cpp` before the router; the
protocol publishes it ("Uplink rate" row + rule block); `test/test_rategate`
9 cases green at both levels (host gate **1166/1166**, counted 2026-12-08),
mutation-graded five ways including UNWIRED. Flashed (upload exit 0, hashes
verified) and driven straight away
(`logs/p28_gate_20261208_221331_{console,handset}.log`, leg exit **1**): the
2 Hz legal stream ran untouched (every command answered), and the 8 Hz flood
**still jammed `uart2` ~5 s in — with ZERO `ERR rate limit` on the wire**.
The refusal path was never reached before the abort. The crash's own coredump
(read + decode exit 0, `logs/coredump_gated_20261208*`) shows the identical
`uart2` stack, now inside the gated build.

**What the pair of dumps now reads as — corrected again the same night, by
the probes.** A follow-up probe (`logs/p28_single_20261208_221836_*`, exit 0):
**one `LOG LIST` at the dive edge, 3 trials — all clean.** So the earlier
sentence in this entry, "parked there inside ONE inline LOG LIST", overstates
what a snapshot can prove: the crash shape is a **pump-batch** shape. The task
feeds the TWDT once per pump; the pump's inner loop drains ALL arrived bytes
before returning; when the arrival rate exceeds the bridge's digest rate
(~2–3 heavy `LOG LIST`/s while the dive edge is churning flash), the pump
never returns and the batch crosses the 3 s budget — the abort snapshot just
catches whichever handshake the batch was on. That single model fits every
measurement: 2 Hz survives (≤1 line per pump, fed between), 4–8 Hz jams
(backlog → one unbounded batch), and on the gated image the jam came at
command ~11–13 — i.e. inside the **gate's own burst allowance: 10 heavy
commands ≈ 3 s of inline I/O, so capacity-10, sized for key strokes, is about
one watchdog budget expressed in `LOG LIST`s.** The gate correctly refuses
SUSTAINED floods — it simply never got the chance before a burst-sized batch
ate the budget.

**Owner ruled the fix the same night ("drain-loop feed") and it landed, and
the metal re-run closed the loop.** `util::wdtFeed()` now runs in the drain
loop **after each completed command line** (`uart2_task.cpp`) — M-1's rule:
a feed after finished work is evidence; a command wedged inside one call
still never feeds and still dies to the WDT into SAFE. Anchor: `test_rategate`
grades the feed **positionally on effective (non-comment) lines** — the first
version of that anchor was itself caught being weak by its own mutation
(feed commented out, suite stayed green: a substring find matched the
*comment*), rewritten line-level, then the same mutation reddened it by name.
Host gate **1168/1168** both levels (counted 2026-12-08). Re-driving the
**exact leg that had gone red** (`logs/p28_gate_20261208_224648_*`): 320
`LOG LIST` flood inside a dive — **no WDT, no crash** (the gated-but-unfed
image died at command ~11–13), `worst=46` ms, `logskip/surfskip/contskip` all
0 through the flood, dive closed after it, HB `st=0`. That leg still reported
zero named refusals — which exposed a bench-path fact: **the handset wire is
through the bridge MCU** (ttyACM1 is an ESP32-S3 relay, not a bare tap), and
under heavy inline digesting the parsed arrival rate at the controller sits
near the gate's own ceiling, camouflaging the flood at the gate. Probing the
gate directly with cheap commands on the same boot (`GET SP2` at 8 Hz, 240 in
34 s, `logs/p28_gateprobe_20261208_225748_handset.log`, probe exit 0, counts
identical across two runs minutes apart): **14 named `ERR rate limit`**,
first refusal ~2–3 s into the flood — burst-10 + 3/s refill arithmetic —
notice cadence ≈ 1/2 s, the excess answered nothing
(99 answers + 14 notices of 240 sent). So both rules now hold witnessed on
metal, each on its own axis: **the per-command feed retires the crash shape;
the gate retires sustained floods by name before they reach the router** —
and the heavy-flood zero-refusal is explained, not waved away. P28's crash
has now been reproduced on the pre-fix image 3× and survived the identical
drive on the fixed image. The published rule also bound this repo's own
tools: the first acceptance run on the fixed image exited **1** because
`hw_accept`'s protocol matrix outran the published rate and the gate refused
`CAL DEPTH` with `ERR rate limit` (`logs/accept_20261208_230138_handset.log`
— correct refusal, out-of-spec witness). `hw_accept` now paces its handset
writes with `_UplinkPacer`, a mirror of the published bucket; the identical
re-run is exit **0** with zero refusals on the tool's wire
(`logs/accept_20261208_230738_handset.log`), `--selftest` exit 0 both arms.

### P29 — the web path on core 0 starves the CPU0 idle watchdog: a task_wdt panic during an idle soak, board into SAFE (2026-12-09; ruled 2026-12-10, storm-at-scale leg ran same day — **CLOSED 2026-12-10**, residues named per owner's scope ruling)

**Witnessed live by the soak.** The 12 h soak on the P28-fixed image
(`logs/soak_20261208_231216.log`) ran clean for 72.7 min — 871 beats `st=0`,
every counter 0 — then at 00:24:50–54 the console carried **47 lines of
`tcp_accept(): _accept failed: pcb is NULL`** (AsyncTCP, ~7 ms apart — the
only such burst in the capture), followed by `task_wdt: Task watchdog got
triggered … - IDLE0 (CPU 0)`, `CPU 0: tiT`, `CPU 1: control`, `abort() was
called at PC 0x400fff4c on core 0`, a CORRUPTED backtrace, and `Rebooting...`
with boot banner `reset reason: TASK_WDT`. A fully idle board: no dive
(`rec=0`, zero `D,` rows the whole run), zero handset traffic, 72 min into the
boot. It came back **in SAFE mode and stayed 6.6 h** until an ACK (4888 beats
`st=3`, `railstate=3` rail inhibited, HB still beating, counters 0) — the
fail-closed chain, witnessed working, again. The soak was cut short by owner
ruling after the capture: its clean-12 h witness is void by the crash itself,
and the SAFE era was already witnessed 6.6 h.

**The crash left its coredump — third consecutive abort-class retention
(§1 P27's split holding 3/3) — and the decode re-framed the console story.**
Read + decode exit 0 (`logs/coredump_p29_20261209.bin`,
`logs/coredump_p29_20261209_info.txt`); the boot banner's ELF
`93b28eb1c3af68ea` matches this tree's `firmware.elf` hash exactly — the
same-directory rule (BENCH) paying for itself a third time. Stacks at the
abort:
* crashed thread **`tiT`** (lwIP tcpip, pinned to CPU 0): only the ISR frame
  reads (`task_wdt_isr → abort` via `_xt_lowint1`) — the watchdog fired
  **while tiT was running on CPU 0**. This is the first witnessed member of
  the hogged-core-0 class that the review itself predicted (§D: "a web
  response that monopolises core 0 for >3 s will panic-reset into SAFE") —
  and it falsifies M-2's "subscribes no idle task at all" sentence, which
  carries its correction in place.
* `async_tcp` parked in `xQueueGenericSend` inside `sys_mbox_post(tcpip_mbox)`
  under `with_tcp_core_lock` — blocked posting to the tcpip thread's mailbox
  **while holding the tcp-core lock** — in `AsyncClientImpl::send` on a web
  response's `_ack` path: **there was a live web client streaming at crash
  time**.
* every firmware task (`control`/`sensor`/`hud`/`uart2`/`loop`/`supervisor`)
  in normal `vTaskDelay`; `uart2` idle at `uart2_task.cpp:125` with 3048 B
  free stack — **not a P28 repeat**: the per-command-feed build behaved;
  different victim, different core.

**Named to one level; the snapshot cannot price it.** The listen pcb was gone
(`pcb is NULL`) while AsyncTCP's accept loop kept trying (~4/s for 4 s); the
tcpip mailbox was full; and CPU0's idle did not run for ≥3 s. Pcb-loss →
accept spin → mailbox overflow → lock convoy → tiT never yields is the shape,
but which link in that chain ate the 3 s the dump cannot say: why the listen
pcb went NULL (client churn? a leak?), what tiT was executing (its work
stack is corrupted in the dump), whether the mailbox filled before or because
of the spin. And one input the record cannot see at all: **who the web client
was** — one live connection streaming, ~4 connect attempts/s arriving, and HB
carries no web-connection counter (visibility gap, named here; the web side
has never been observable on the handset wire).

**The capture exposed an instrument gap — closed the same morning (the P10
pattern, second hit).** The named panic witness MISSED this crash: the
task_wdt abort class printed banner + `abort() was called` + backtrace but
no `panic'ed`/`Guru Meditation` line (grep of the capture: 0 — lost in the
panic flood), and the crash boot was the ONLY boot in the logger's window
(the 23:07 boot predated the logger's port-open), so `boots<=1` silently
consumed the crash boot while `panic_lines==0` stayed green — **the full 12 h
run would have exited 0 around a witnessed crash.** Hardened: `twdt_lines`
counts the banner under its own name (the deliberate probe-build `abort()`
cannot print it, so the existing probe exclusion still holds), `safe_boots`
and `twdt_lines` joined the clean gate, the console now shouts the trip, and
P10's residual slot moved to the banner's continuation line (real line from
this capture). Witnessed 2026-12-09: `soak_logger --selftest` **57 fixtures
exit 0** (the count when the gate was hardened, before the visibility pass's fold below, was 56); mutations both directions — increment removed → reddens by name on
the banner fixture; gate terms removed → reddens by name on the
gate-decision fixture; `applied=1` asserted both; restore byte-identical md5,
green; and the REAL capture replays `--want twdt_lines=1 --want safe_boots=2`
exit **0**, `--want twdt_lines=0` exit **1**. The §5 row for the falsified
"the soak gate reddens on a crash" arithmetic sits in the corrections table.

**Next moves are a decision, not a measurement (owner's call, queued
2026-12-09).** Options as they stand: (a) web-side hardening on the
controller — bound connection churn / make the accept path yield and
fail-safe — which reaches into the AsyncTCP/ESPAsyncWebServer vendor stack,
PLAN.md territory; (b) accept SAFE as the mitigation — the board fail-closed
visibly and an ACK restores it — but a MID-DIVE instance of this class ends a
dive, and that severity question is the owner's, not mine; (c) visibility
first: a web-connection counter on HB, then a bench reproduction (the
web_storm shape at human connection rates, per P16's hardening precedent)
before any firmware move. Not proven it reproduces at all: ONE live
instance, 4 s of evidence, 72 min into a 12 h soak nobody was driving.

**Repro state, same day (owner ruled "visibility + repro first"):** two
shaped drives on the shipping image, console-witnessed, graded on exit code.
(1) `logs/p29_repro_20261209_080154_console.log`: the *benign* shape — one
live keep-alive streaming client + 425 well-behaved GET/connect cycles at
~3.5/s for 120 s — produced **zero** pcb-NULL lines and no abort (leg exit 1
= bounded non-reproduction): a readable human-rate cadence alone is not the
trigger. (2) `logs/p29_repro2_20261209_080424_console.log`: 27 rounds of
**30 simultaneous half-requests then RST-close** (SO_LINGER 0 — the dying-
flaky-client shape) drew **110 `pcb is NULL` lines** from the board — the
*precursor is now triggerable on demand* (no abort in that window; leg exit
1). Post-storm the board recovered fully: HTTP 200 in 0.18 s, spin stopped
with the storm, HB `st=0`. So: precursor reproducible, the 3 s hog itself
still not summoned deliberately — which is exactly the gap the visibility
build (web counters on HB) is meant to close before any vendor-stack change.

**Visibility build landed the same day (owner: visibility first).** HB now
appends `wreq=` (requests that reached our routing — an ESPAsyncWebServer
*middleware*, so no path bypasses it) and `wchurn=` (the P29 precursor line
itself). `wchurn` had to learn where it may live: the first implementation
hooked `esp_log_set_vprintf`, and the **metal witness refused it** — console
printed 12 churn lines, the counter stayed 0 (exit 1). Cause read out of the
pinned core (`espressif32@6.12.0` → arduino core 2.17.1): without
`USE_ESP_IDF_LOG`, arduino's `log_e` expands to `log_printf` — a direct UART
write that never passes `esp_log_write`, so an esp_log hook is structurally
blind to the very lines it counts. The counter moved to a shim around
**AsyncTCP's own supported custom-log config point**
(`CONFIG_ASYNC_TCP_LOG_CUSTOM=1`, `comms/AsyncTCPLoggingCustom.h`): no vendor
source patched, and the console witness stays byte-faithful — the churn line
still prints as `[…][E][AsyncTCP.cpp:2262] tcp_accept(): _accept failed: pcb
is NULL` (measured identical before/after). Graded 2026-12-09: metal witness
exit **0** — `wreq` 1→13 over 12 GETs, `wchurn` 0→12 matching the console's
precursor count exactly (`logs/p29_webwatch_20261209_084930_*`), with the
pre-shim dead-hook run (exit 1) as its mutation pair; `test_webwatch` 5 cases
in both native envs, host gate **1178**; the soak fold gained the web tail
with era discipline (an older image counts into `hb_webwatch_pre_lines`,
never invents zero counters) — `soak_logger --selftest` **57 exit 0**; host
mutations on five anchors each `applied=1`, reddened **by name**, restored
byte-identical. A LIVE-connections counter was deliberately NOT built: this
ESPAsyncWebServer 3.12.1 fork exposes no public per-request end hook, so a
started-minus-ended heuristic would leak and lie on every mid-request RST —
an honest live counter needs a vendor hook, which is the deferred hardening
call's territory. Neither counter joins the clean-soak gate: churn alone is
witnessed benign (the repro legs churned 110+ lines with no abort), and P29
was priced as churn-plus-starvation, not churn alone.

**The 12 h re-watch on the visibility image (closed clean 2026-12-09 20:57, BENCH.md
2026-12-09 evening):** 8632 beats, and for the first time the clean gate itself could
see this crash class — `twdt_lines=0` and `safe_boots=0` were GATED terms (the old
gate would have passed 00:24's panic). The web witnesses held: every beat carried the
tail (`hb_webwatch_pre_lines=0`), **max_wreq 98, max_wchurn 0** — benign LAN probes
reached routing all day with no accept-failure burst. What it does not buy: the
dying-client shape was never provoked in-window, so P29 stays open — the precursor
still needs on-demand abuse legs, and the vendor-hardening vs accept-SAFE call is
still the owner's.

**RULED 2026-12-10 (owner, all four points):** (1) the **mid-dive exposure is closed
by policy** — the wifi hold turns the radio off past `WIFI_OFF_DEPTH=2.0 m`
immediately (`settings.cpp` defaults, `cmd_router.cpp` hold states), and the owner
ACCEPTS that behaviour as correct, **observed from their own side**; the crash class
needs a live web connection, so it is a surface/idle class, not a dive-support one.
(2) The **surface residual is accepted**: a recurrence reboots into SAFE (the chain
witnessed 6.6 h) and is priced as a surface nuisance requiring ACK, not hardened away.
(3) Hardening scope is **(a) config points only — no vendor patch, no fork divergence**
— and the (a) audit (same day, reading the pinned sources) found the config layer
**already at its effective ceiling**: `CONFIG_ASYNC_TCP_RUNNING_CORE=0` /
`STACK_SIZE=8192` / `MAX_ACK_TIME=30000` are deliberate with provenance (the 5 s
default ACK watchdog CLOSED sockets on the bench radio — witnessed, do not re-tighten);
the two knobs that would actually reach the witnessed chain are NOT config points here —
`ASYNCTCP_LISTEN_BACKLOG=5` is a bare `#define` in the vendor source (patch = option
(b), declined) and the tcpip mailbox size is baked into the core's **precompiled** lwIP
binary (no build flag reaches it on core 2.17.1); and the pin `AsyncTCP @ 3.6.1` IS the
newest upstream release (2026-11-14), which already carries the null-pcb accept abort
(since 3.3.5) — the exact line this crash printed. One config-level exposure knob was
considered and REFUSED with reason: a softap `max_connection` cap does not remove the
crash shape (ONE live client + ~4 connects/s sufficed), so it would be a placebo flag —
against this repo's rules. Net: **(a) is implemented as the audit above; no flag was
added because no reachable flag reaches the chain.** (4) The remaining leg is **folded
into the next bench batch**: drive the dying-client shape at scale (web_storm ×
half-request/RST patterns) and see whether the class can be summoned at all. P29 then
closes naming its residues: pcb-loss cause, tiT's 3 s (corrupt stack), the client's
identity, and whatever the storm attempt does or fails to do.

**2026-12-10 CLOSED — the storm-at-scale leg ran; the class was not summonable at
tried intensities, and the residues close as named, not solved.** On the shipping
visibility image (ELF `f4c9813a16095da6`), two `web_storm` runs with the console
watched by the same owner, both **exit 0**: 24 clients + 8 dying half-open clients
for 120 s (1 926 attempted / 1 756 answered, `wreq`→1 691, `wchurn` 884), then
escalated to 24 + 24 for 180 s (`wreq` 4 151, `wchurn` 2 361 — ≈50× the 47-line
burst that preceded the 00:24 crash). The storms **did** summon the precursor at
scale — **884 and 1 483 `tcp_accept ... pcb is NULL` lines** in the two captures —
and **nothing else followed**: zero `task_wdt`, zero Guru/abort, zero `rst:0x` in
either, max `worst=` 7 ms, heap floor 66 KB held, board answered again 0.1 s after
each. Captures `logs/p29_storm_20261210`, `logs/p29_storm2_20261210`; the grader's
two NOT-EVALUATED rows (export-ruler shape, slot-cap 503s) are its own stated caveats
and were not reached. What the leg settles, sharply: **the precursor at 50× scale is
not sufficient** — pcb-loss churn alone does not fill the mailbox or starve IDLE0;
the incident needed something the storm never supplied, and the 12 h soak plus two
storms now bound the exposure on the visibility image. What it does NOT settle, and
the close names instead of solving (owner's scope ruling):
**why the listen pcb went NULL** in the incident (not reproduced by 27 rounds +
2 storms of the shape that summoned the precursor on 2026-12-09), **what tiT executed
for its 3 s** (corrupt work stack, unrecoverable), and **who the web client was**
(the one input the crash record never had — now at least countable via `wreq=/wchurn=`
if it recurs). Residual contract if it ever recurs: SAFE + ACK, priced per ruling (2).
Full leg in BENCH.md's 2026-12-10 batch.

### P30 — the battery gate cannot see the pack during valve drive: a node reading 4.03 V on the beat reports `batlow=0` while the meter reads ~2.90 V at the coil's moments (filed 2026-12-10 from P1's load leg — named, not chased)

**What was measured.** P1's load leg put the valve's own load on a single-cell pack
and metered the pack-input node while HB answered. During `CHECK`'s FIRE pulses the
meter reads **≈2.90 V and will not hold steady** (a >1.1 V transient off a 3.81 V
rest); HB's median over the same window is **4.03 V**, its worst beat **3.89** — the
sample bursts mostly miss the sag, and when one catches it the dip lands far short of
what the meter saw. No beat in the window carries the battery bit; in the reported
frame the true click voltage (2.90 + the declared 0.25 optimism = 3.15) sits below
the firmware's 3.65 V floor, which means the dive-blocking battery gate is judging
the **rest** voltage while the coil's moments are the dangerous ones. The board
itself survived every sag (no boot marker, `smp=` unbroken; the rail fire witness
stayed 3/3 through the same window — the boost holds the coil even from a 2.9 V
input). Anchors: `logs/vbat_meter_20261210_135039_console.log` (the window's own
fire-witness line), `logs/vbat_points.jsonl` point `inj-pulses`, BENCH.md 2026-12-10.

**What is NOT yet proven, and why this is filed rather than priced.** Whether the
sag can actually brown the board out (the LDO's margin at a 2.9 V input is
unmeasured; this pack is visibly soft — a fresh pack may not sag at all, and that
question belongs with P9's owed low-pack-margin leg). Whether the sag reaches
reset/SAFE territory under a **worse** combination (cold pack + continuous valve
duty in a dive, where the solenoid works far harder than 3×900 ms on the bench).
What the alarm policy **should** be if the sag is real: the sense path's
median-of-8 every ~3 s is a deliberate choice (task-cadence, PLAN territory), and a
worst-case tracker would be a new mechanism, not a patch. This entry also corrects,
in passing, the bench's 2026-11-30 belief ("valve pulses do not move `vbat=`"):
HB's *number* does not move — the *pack* moves far more than the number shows.
Ranking and any policy call are the owner's; the witness above is the anchor.

---

## 2. The finding index

One row per finding. The review's own labels are **M-2, M-3, m-1, m-2, m-4 and N1**; the
remaining items it produced are named by their subject, because that is how the rounds
named them and inventing an id here would be a label nothing else uses. "Status" is the
current verdict; "Resolution" is what the repo now does about it. The detail — symptom,
fix, tests, and what is still not proven — is in the round's section named in the last
column: **§A … §E are the five round sections in §3**, and §D1 means Round D's item 1.

| finding | what it was | status | resolution | section |
|---|---|---|---|---|
| **M-2** | the task watchdog was never initialised; "3 s" was a fiction | **closed** | one `esp_task_wdt_init(3, true)` in `setup()` (`src/main.cpp:1627`), its result checked and announced on failure; nothing in the linked image initialises the TWDT earlier, and it subscribes no idle task; the 3 s is now a measured 3011–3061 ms | §A, §D1 |
| **M-3** | the FLAGS byte dropped `CNS_HIGH` in **both** duplicate mappings under a comment claiming the aggregate covered it; and bit 6 was labelled `SENSOR` on a cell-proof failure | **closed** | one projection — `comms::flagsFromAlarmWord` in `src/comms/flags.h` — called by both transports, CNS appended as bit 7 with no renumbering; `test/test_flaglabels` grades all four vocabularies against each other | §A, §D2 |
| **m-1** | two 32-bit wrap bugs whose failure direction was a *lie*, not a hazard: the injector duty window, and the warm-up gate's deadline | **closed** (the gate's fix was itself wrong — §5) | wrap-safe signed comparison, native test with the sign pinned by mutation; the gate's logic now lives in `util::WarmupGate`, host-tested | §A, §E4 |
| **m-2** | values legal per key that were inverted *together*, silently — `GF_LOW=90`+`GF_HIGH=50`, `D1=40`+`D2=15` | **closed** | ordered/clamped in `settings_apply.cpp` with per-pair result bits visible on the console; host-tested | §A |
| **m-4** | the published deco view had no ordering guarantee between payload and sequence number | **fix verified live; necessity open (§1 P4)** | seqlock with fences; the torn read is witnessed on metal; the fences are 1 `memw` each on xtensa (measured) and invisible on x86 (measured) | §A, §B1, §D1, §E5 |
| **N1** | the freshness rule was stated in `deco/view.h` and broken by the order of two statements | **closed** | the event ring is staged and committed atomically at the tick's end; a native test proves an event cannot be read against a plan it was not computed from | §B1 |
| **N1, the row beside it** | an event-driven dive row's picture could come from a different cycle than its own fields | **closed** (a second bug in this same code found in E) | `EventRing::beginTx()`/`commitTx()` staging, and `bridge::EdgeSnap` + `bridge::captureEdge` taken before the first row of a drain, handed to `Hooks::appendSnapNow` — one instant per drain batch | §B2, §E1 |
| **"a value out of range reads as *no obligation*"** | int16/uint16 narrowings that wrapped | **closed** | narrowing saturates at every site that feeds a decision, each with a host test; `ndl` is `-1` on the only rows that have no picture | §B3, §B4 |
| `g_ctrlCfg` double-buffering (batch B's open item 2) | `postConfig()` copied a struct while ControlTask read it | **closed** | the applied rules are one generation — `src/control/configbox.h`, a per-reader private copy, and a third publisher refused with the skew printed on HB | §C, §D4 |
| the 3 s trip time was unmeasured (batch B open 1) | a detector whose trip time nobody knew | **closed as a measurement** (headroom open, §1 P3) | measured 3011–3061 ms on metal, CPU0 idle monitored; the mechanism the review proposed was wrong (§5) | §D1 |
| flag labels duplicated in three places (batch A residual 5) | hand-editing three files to fix a label, which re-breaks next time one is touched | **closed** | `test/test_flaglabels` grades agreement across `comms/flags.h`, `web_page.h`, the flashed `data/index.html` and §4 of the spec | §D2 |
| dive-log rounding inconsistent with the printed digits (batch B open 6) | `* SCALE + 0.5` while the repo's rule is `numfmt::scaled` | **closed** | one rounding rule at 4 call sites, both range-gated | §B, §D3 |
| the design sheet's mock wire lines | a design that showed success the firmware refused | **closed** | the mock lines are graded as wire lines; `test_designwire` pins that the design shows `ERR not implemented` | §D5 |
| the clamp verdict was console-only (batch B open 2) | `GET GF_LOW` answered what was typed while the chain ran the clamped pair | **closed** | event id 19 carries the verdict; witnessed end to end on metal | §B2, §E1 |
| `pulses` on event rows was always 0 (batch B open 4) | a column read and written nowhere | **closed** (metal witness open, §1 P5) | real per-cycle windows, one owner, `M,` the only total | §E2 |
| `LOG EXPORT` dive-lock policy undecided (batch B open 5) | the policy was open | **closed as a policy, on both transports** (the web route was locked on 2026-11-28; §1 P2) | refused mid-dive, with the refusal witnessed on the handset; `/dive/N.csv` now refuses the same way — `409` with the same words, graded by `test/test_exportlock`. The mid-dive web request is answered only inside ~0.3 s of the dive edge, before the radio teardown lands, and `web_probe --export-lock` grades that window (`logs/webprobe_exportlock_20261128_run4.log`); the same narrowness is why the `worst=` number this item asked for cannot be produced on purpose (§4.3) | §E3 |
| the warm-up gate had no native coverage (batch A residual) | a safety-relevant gate tested only by reading it | **closed** | `util::WarmupGate` is host-tested, and reading it found a second bug (§5) | §A, §E4 |
| are the seqlock fences load-bearing? (batch A residual) | a claim with no measurement either way | **measured at both ends; the failure is now modelled and searched, §1 P4 — half closed**: the mixed pairing is schedulable in the unfenced machine and unschedulable in the fenced one (`test/test_seqlockmodel`, mutation-witnessed), and what stays open is whether xtensa on this board ever reorders | `env:native_o2` gate + `tools/fence_probe.cpp` counterfactual + `test/test_seqlockmodel` | §E5 |
| the config box's payload size (batch C open item) | unmeasured size, undecided shape | **closed as decided, 2026-11-30 (§1 P8)** | shape chosen: wide and measured. Re-measured the same day it closed: `sizeof(ctrl::Config)` is **352 B, not 284** — the box grew 68 B as rail/chemistry/calibration joined without touching a publish path, which is the shape's argument; 1408 B of statics = 0.43 % DRAM; anchors re-witnessed (a third publisher reddened the count test, exit 1) | §E7 |
| the three dead `eraseAll()` functions (a nitpick) | dead code in a safety-relevant store | **closed** | deleted, with the reasoning recorded | §A |
| this bench, 2026-11-27 | `vbat=34.71` on a 5 V feed, and no bound anywhere to notice | **firmware half closed (2026-11-27); the metering half open, §1 P1** | `VBAT_IMPLAUSIBLE_V` + `Battery::implausible()` raise `BIT_BATTERY`, refuse the pre-dive BATTERY step and print which fault it is; `tools/pulse_witness.py` refuses above the ceiling too (7 captures, `--selftest`). What is NOT closed: no acceptance leg compares `vbat=` to a meter, and `VBAT_CAL` has never been trimmed | new |
| the pack chemistry was frozen into six places, and one of them was wrong | a 12 V-style `VBAT_MIN` 10.5 V sat in `defaults.h` while the rig ran a single 3.7 V cell: it refused the pre-dive BATTERY step permanently (HB `vbat=4.92 batlow=1` on a charged pack), so `AUTO` could never unlock, and the same 10.5 was copied into `predive.h`, `alarms.h`, the settings default/range, the test fixtures and `pulse_witness.py` | **closed** (2026-11-27) | one number — `VBAT_CELLS` in `include/config/defaults.h` — derives the floor, the ceiling, the settings band and the sim rail; witnesses: `VBAT_CELLS` 1 → 2 reddens only the published-band legs, and with `docs/HANDSET_PROTOCOL.md` §6's one row updated gives 448/448 native, 896/896 both levels and a clean `env:esp32` link; a new settings-table join (`test_the_published_settings_table_matches_the_registry_it_documents`) now grades all 36 keys of §6 against the registry in both directions, and the tightened band is what clears the stale 10.5 out of NVS on load without a schema bump | new |
| a series pack would have been judged by one number | 6.80 V is compatible with 4.00 + 2.80 — one dead cell behind a passing voltage gate — and nothing in the tree could see the difference | **closed as far as the bench allows** (2026-11-27) | `PIN_VBAT_MID_SENSE` (GPIO36) plus the pre-dive agreement step (`VBAT_CELL_SPREAD_MAX_V`), which refuses an unwired midpoint rather than passing it; the wiring itself is a C3-c leg with nothing attached yet | new |
| the rail the solenoid actually runs on is sensed by nothing | `vbat` is the 3.7 V pack; the valve runs at ~12 V off a boost stage nothing measures, so "battery healthy" was standing in for "the coil has voltage" — and no document mentioned the boost converter at all | **fire witness shipped and metal-witnessed healthy-side 2026-12-03; `pack → boost → coil` witnessed off a real 1S pack 2026-12-05; fault-side witness + low-pack margin owed, §1 P9** | architecture written (PLAN.md §1 "Power architecture"); coil 23.0 Ω, relay fails closed, valve clicks at ambient ΔP; divider moved to boost OUT and the sense path metal-proven (idle 142 mV = ADC floor; fires 860–898 mV at 900 ms). Verdict re-specified by owner to a **FIRE WITNESS** (PLAN.md "Rail verdict"): `VRAIL_SENSE=1` shipping, windows bracketed at the fused solenoid write, `railstate=` 0-4 + `rfires=/rmiss=/rmax=` in HB, `vrail=` removed from HB. Metal at shipping config: `rfires=3 == pulses=3 rmiss=0` peaks 892–1001 mV, no idle complaint. A 900 ms pulse reproduces a pack-side collapse (≥0.4 Ω pack leg) — scoped to 900 ms. Legs: BENCH.md C3-c | new; fire witness 2026-12-03 |
| the stall warning and the stall reboot were the same number written three times | `HB_WORST_CYCLE_MS = 800` in the bench tool, `TASK_STALL_CONTROL_MS 1500` in `defaults.h`, and a literal `1500` inside the bench check's own output text — a comment claimed the first two were related and nothing enforced it, so a firmware budget change would have left the console grading an unrelated threshold in silence | **closed as a decision, in both bench tools; the metal leg measured, §1 P3** | the tool reads the budget out of the header at import (and warns on stderr if it cannot), the check's words print what it read, and `--selftest` pins the relationship both ways: grade ≥ budget reddens, grade < 30% of budget reddens (floor from this board's own 505 ms record), a renamed define reddens the join, a look-alike define is refused, and the literal coming back reddens a source check. Mutations: 800→2000 reddens 4 cases, 800→100 reddens 2, rename reddens 1, literal back reddens 1, `<=`→`<` reddens the exactly-at-grade fixture. **The same defect was still live in `web_storm.py` a day later** (`--max-worst default=800` plus a hand-typed "measured watchdog expiry 3011..3061 ms" in its failure text, with a comment claiming the two were related): closing it on 2026-11-28 made that tool import `HB_WORST_CYCLE_MS`, `MEASURED_WORST_RECORD_MS` and the header reader from `hw_accept` — one grade for the same field in both tools — and print the margin as a percentage of the budget it read. Mutation S14 (the literal default back in the parser) and S15 (the expiry back in the text) each redden one case; S17 shows the record floor is load-bearing | new; both tools joined 2026-11-28 |
| the boot leg accepted the NVS migration sentence as the whole witness | `settings: NVS VBAT_MIN="10.500" refused … the registry default for that key is used instead` was graded as "the boot is clean". A board that prints that refusal **and still runs 10.5** passed; a board that accepts the out-of-band value **in silence** also passed. Both are the failure the sentence exists to prevent | **closed — host-side and on metal, 2026-11-28** | the matrix reads the key back (`GET VBAT_MIN`) and joins the refusal against the band and default on the board's own `GET SCHEMA` row — no number copied into the tool — over eight fixtures (refuse-and-still-run, refuse-and-run-a-third-value, the sentence losing its tail, a refusal naming an unpublished key, acceptance in silence, a refused key never read back, plus honest and clean boots that must stay green), and one case fails if no acceptance run reaches the grader. Driving the leg out also found that `GET SCHEMA` answers 36 lines and the matrix's first-match window stopped after the first, letting 35 smear into the next check's window — the `GET *` amputation again, now `collect`. **The metal half was driven 2026-11-28** by seeding it, because this bench's NVS is clean: `SET VBAT_MIN=4.400` (legal inside 2.80…4.50), a temporary build with `VBAT_CELL_RANGE_MAX_V 4.30f` (bench seed, reverted, never committed), flash — boot refuses, and six join checks run on real numbers, 123 checks 0 failures (`logs/accept_20261128_nvs_migration_seed_123p_0f.log`). The red direction, refused *and still running*, stays host-only: that is a firmware mutation, not a bench state | new |
| `M,`'s pulses was the dive's total only in the spec | the dive file's summary column claimed the dive (docs say so) and `DiveTotals.totalPulses` was fed the injector's **boot-cumulative** counter with no base: the pre-dive solenoid test's 3 pulses were charged to the first dive while every `S,` window correctly said 0 — exactly the wall-of-zeros-beside-a-nonzero-total shape the bench's pulses check hunts. It had never been sighted because this bench's pack was unplugged, so the counter never left zero | **closed** (2026-11-28, bench-first) | one base captured at the dive edge, one subtraction (`main.cpp`). `lastPulseBase` cannot double as it: that one advances every cycle to feed the `T,`/event-row window. `main.cpp` is out of the host build's reach, so the witness is the wire and it runs both ways: pre-fix firmware reddened the check on hardware twice (`logs/accept_20261128_183319_*`, `_184225_*`: `M,` total 3, `S,` windows [0,0,0]), post-fix the full battery is 181 checks 0 failures (`logs/accept_20261128_185837_*`) | new |
| a C3-b leg and PLAN.md's src tree still named depth parts that are not on the bench | the leg told the next operator to cross-check depth "vs BMP085 on the same standpipe" — a comparison this rig cannot run since 2026-11-23 — and the plan's tree listed `depth_sensor.*` and `bmp085.cpp`, **neither of which has existed since `1e1e15a`** | **closed** (2026-11-28) | the leg is re-pointed at the reference the bench actually has (tape marks at 0.0/2.0/5.0 m, each `T,` depth within 0.3 m, hysteresis through 3 m kept) and says out loud that a second-sensor comparison is not runnable here; the tree line now lists the seven files really in `src/sensors/`; the dated 2026-11-23 records in PLAN.md and BENCH.md's C3-a paragraph stay, because they are the reason depth is identity-gated at boot | new |
| a bus error line the bench cannot attribute, plus an observation that was never captured | `requestFrom(): i2cWriteReadNonStop returned Error -1` names no bus and no address, so a probe NACK and a fault NACK look identical — and the "every ~6 s on a healthy bench" version of it, repeated in this session's own notes, is **not in any log the repo keeps** | **closed, 2026-12-02** (the healthy-24 h count, tooling half closed 2026-11-29), §1 P10; both guesses about the line closed by counting | every copy in the repo's logs identified: once per boot in all four acceptance captures, immediately before the depth announce — the two-address identity probe (`src/sensors/lps28.cpp:15`) on a board whose XSA pad puts the chip at `0x5D`, so `0x5C` NACKs by design; and pairs 17 ms apart every ~25 s in `logs/soak_20261122_094738.log` at uptime 29 573 s, which is the arbiter recirculating one day **before** the LPS28DFW was fitted. Not the removed chip: absent from `lib_deps`, from `~/.platformio/lib`, and **0** `BMP085` symbols in `firmware.map`. Owed: a timestamped soak count. Delivered and witnessed: the transports print `I2C FAULT bus=… addr=0x… op=… len=…` on every failed transaction (`src/sensors/i2c_fault.h`, pinned by `test/test_i2cfault` including source-pinned call sites), it fired beside the core's line at the exact probe moment the table describes (`logs/soak_20261129_201110.log`), it gave the boot-time MS5837 probe a line the core never printed, and `soak_logger` counts both vocabularies into the summary (`logs/soak_20261129_201805_summary.json`: 4 attributable + 1 core line, boot-only); the healthy-24 h count then came back **zero**: `logs/soak_20261201_171147_summary.json`, 17 270 beats, 0 I²C lines of either vocabulary, replay exit 0 | new |
| the acceptance matrix's reply window was a per-row custom, and a third multi-line answer walked into it | `GET *` had the amputation in 2026-11-26 — first-match stops at the first line of a 36-line reply, and the tail then answers the NEXT command — `GET SCHEMA` got its marker today, and `GET HIST` (one `HIST,` line per cell, `src/control/cellhist.h:62`, all of it a single `write()`) did not. Two of three rows patched by hand with the rule kept in a comment: the third one was still waiting | **closed** (2026-11-28) | the rule lives in one reader (`ReplyWindow`) and a row declares `family:<regex>`. The window drains the family, steps over the controller's volunteered `T,`/`D,`/`E,`/`HB ` lines, and pushes back the first line belonging to neither — pushback is what makes draining safe instead of merely thorough. The old `collect` marker, which drained to silence and could not push back, is retired. Nine host cases grade **two consecutive windows** (what the first consumed, what the second found), including the defect reproduced on purpose: with no family, two `HIST,` lines answer `GET VBAT_MIN`. Five mutations, five reddened — drop a family marker, drop the pushback, end the drain at interleaved telemetry, remove the family boundary, restore `GET *`'s old shape. A sixth mutation attempt reported zero failures and meant nothing: it was a syntax error, so the suite never ran; re-run as a valid row it reddened. `--selftest` is 179 cases, the extra three being the replay guard below. **The rule then failed its first live drive (2026-11-28, over the S3 bridge): the drain's only exit was a silent line, and a bench is never silent** — the first family row (`GET *`) was still inside its drain **801 s** into a matrix-only run (`logs/stall_repro_run2_stdout.log`, last console line `[801.32s]`, its handset phase log never written), and two earlier full batteries (started 17:13:53 and 17:56:54) were killed with the console log frozen at its 2260 B boot flush and no phase log at all. Proven from outside first — `ptrace` tools were unavailable, so the witness is `/proc/<pid>/io` deltas: ~170 B/s read (the volunteered stream), no writes to the handset port — then read back from the code, one unbounded loop. Host fixtures could not have caught it: they run out and answer `""`, which is the exact silence a bench withholds. The drain is now bounded twice — the window's deadline, and at most 10 consecutive stepped-over lines (a family is ONE `write()`; at 2 Hz telemetry, ten volunteered lines means it is over) — and the tenth case drives a 4000-line never-quiet flood, its bound asserted as a literal so widening the constant cannot mutate the test green. Three more mutations, three named reddens: limit→10⁹, restore-the-unbounded-loop, remove-step-over. | new |
| one web connection carried the whole transport-comparison phase | a reply produced after its window closed was read by the **next** command on that connection, self-consistently: 13 of 15 pairs red on good firmware (§1 P11) | **closed 2026-11-29** | one window per command, three-state pair grading keyed on the answer boundary, one retry, and a coverage check that names the pairs nobody compared; 90 `--selftest` cases, 16 named mutations | §1 P11 |
| the board's heap was invisible to everything except a 503 count | `503 "no memory for export"` was the only heap telemetry this bench could see, and it arrived after the allocation had already failed; the web layer kept a minimum (`minFreeHeap()`) that **nothing in the tree called** | **closed 2026-11-29** | one owner (`comms/heapwatch`) for four counters: the `HB` beat's appended `heap=/heapmin=/heapbig=/expref=`, `GET HEAP` on both transports, and a refusal counter sampled at the refusal. Both export routes malloc the header's own `kExportBlock`, and the tools read that constant out of the header. Witnessed as arithmetic on metal (`logs/p12_storm_8c_d_stdout_20261129.log`): block 38 900 against the 65 536 asked, **19 refusals counted and the same 19 seen by clients** | §1 P12 |
| a flooded board's biggest contiguous block sits under the export block while 160 KB is free, and whether it comes back is not predictable — **and no client had to be served for it to happen** | 162 228 B free with 36 852 B in the biggest piece and both web exports refused; in another boot that number crossed the 65 536 line five times inside one 40 s flood — sighted only because §1 P12 put it on the wire | **closed, 2026-11-29** | the six-row four-boot table, plus nine labelled five-phase legs (`logs/p13_fragment_20261129_a…_i`): the load takes the block under the ruler on every leg where the load graded and the refusals match; **and a 2026-12-02 idle soak did it unasked — block 1 716 B for 443 beats, released in the same second `WIFI_IDLE_MIN` took the radio stack down (≈40 KB), so 110 580 was a radio-up sample, not a resting value** the clients' 503s; the post-load window comes back on some legs and not on others; a low block that survives the whole post-load window came back when the access point was taken down, witnessed on both transports, while `ap-up` changed nothing on any leg. Closed on two legs: the evidence is console-wire (immune to the §1 P16 PC fault, flood-reached gates passed board-side), and §1 P15 removed the allocation that made the dip actionable; attribution and the squeeze battery stay described, not queued | §1 P13 |
| under a storm shape the board's AP appeared to stop answering this PC (368/392 `EHOSTUNREACH` on legs b/c) while its `WIFI,` line kept claiming an associated station | the PC's own Wi-Fi (Intel 9260 `iwlwifi`) crashed 209× on 2026-11-29 — `Queue … stuck for 10000 ms` + `Microcode SW error` restarts: association and ICMP survive, TCP blacks out ~10 s at a time | **closed as this PC's hardware fault, 2026-11-29 — not the bench tooling, not the controller** | §1 P16 names it with kernel evidence; P13 legs' client tallies re-labelled as floors (firmware counters unaffected); repair or replace the card, then one rerun if any client-side heavy-shape number is ever needed again | §1 P14, §1 P16 |
| an unsolicited `IllegalInstruction` panic at idle, 63 min into a soak — and no way on the bench to get its address | first unexpected panic in any log here (`logs/soak_20261130_204214.log` 21:45:27); every witness at the last beat healthy (`worst=3 ms`, `stk=1996`, `heapmin=169824`, `i2cerr=0`, `vbat=4.08`); the fail-closed chain passed cleanly (TASK_WDT → SAFE, solenoid high-Z, web AP offline, back via `ACK`). The console copy of the dump was cut on the wire (28 NUL bytes, panic header before `rst:0x7`) and the pre-fix decoder would have garbled what survived | **CLOSED 2026-12-07 — named non-reproduction (owner's ruling)**: 66.2 clean idle hours over three soaks (`…20261201_171147` 24.00 h/17 270 beats; `…20261205_210353` 24.00 h/17 264; `…20261206_225332` 18 h 10 cut by bench work — P17-class claims graded exit 0 the day it stopped), class named, fail-closed chain proven, address permanently unknown (wire-cut console copy; flash write never started — now P27; the partition's only ELF belongs to an older build, digest-mismatched at two reads). The coredump read executed 2026-12-02 and the crash left no dump — byte-level round-trip + verbatim `soak_<stamp>_capture.bin` sidecar + `panic_lines` in the exit gate (selftest 17→25, 5 mutations reddened); `tools/soak_replay.py` grades counters against real captures; **the flashed build carries the ELF coredump writer** (`CONFIG_ESP_COREDUMP_ENABLE_TO_FLASH`/`_ELF`/`_CHECK_BOOT`, 36 `esp_core_dump*` symbols, `coredump,data,coredump,0x3f0000,64K`) but for THIS reset class it can never fire — that retention defect survives as **P27**, and its UART-dump probe env was offered and declined 2026-12-07 | §1 P17 / P27 |
| a calibration write re-scales all three cells at once and the 0.15 bar/s collapse gate can read that step as a falling loop (HYPOXIA — the word's only event-latched bit) | a latched `al=0x200` on a loop metering 0.199 bar with cells steady at 1593–1605 counts, `i2cerr=0`, `fresh=111`; the step is now metered: a `CAL AIR` apply moved the three cells −0.014 / −0.011 / −0.017 bar inside one second (largest per-cell step −0.021 bar = **0.11–0.21 bar/s against a 0.15 line**), `logs/calair_step_measure_20261203.log`. **No trip witnessed**: that run's `al` never gained `0x200`, and the `0x0004` live around it was a real cell excursion (1622→1589→1624 counts) that self-cleared | **open; deferred by the owner 2026-12-03 until the unit is on gas and the behaviour has been seen again** — the two questions (re-anchor `voting::Engine::st_[i].last` on a scale write; keep or drop the HYPOXIA event latch) recorded with the numbers. The per-**cycle** delta is not observable through the ~2 Hz wire, so the trip question is still an inference; the host test that settles it is a BENCH.md leg | §1 P18 |
| the air-calibration leg graded a **stale** answer as its verdict | `--cal-air` reddened five checks on firmware whose console said `cal air: sampling (1 Hz x 12, trend-band-limited)`: `OK CAL AIR` is a receipt, ControlTask publishes the state on its next cycle, so the leg's first `GET CALAIR` after the receipt read the warm-up refusal the leg had just waited out — `CALAIR,3,64,0,0,0,0,0,61`, 64 s old — and its loop broke on the first answer whose code was not `1`. The calibration itself succeeded 11 s later (`cal air: OK … (12 samples)` at +134.72 s of `logs/p12_accept_full_stdout_20261129.log`) | **closed 2026-11-29** | the leg waits for a **terminal** code (2/4/5/6) and re-reads the state after the verdict instead of trusting the verdict's own code; the `E,<t>,7,<code>` check now carries the verdict's code, so a code-5 bench condition reddens once, not twice; 14 fixtures in `--selftest` plant the stale window, and mutation C1 in `logs/p12_mutation_20261129.log` reddens when the stale break returns. Re-run clean the same day: 190 checks, 0 failures | §1 P12's battery, BENCH.md's calibration item |
| the web's two CSV downloads each malloc'd one contiguous 64 KiB block, and a flooded board — or a dive past ~915 rows — lost them | `503 "no memory for export"` 6 of 62 reads in a P12 flood; 17/29/33 client-side 503s in P13 legs d/f/i; the streamed handset export never failed where they did | **closed, 2026-11-29** (witnessed on metal the same day) | both routes stream the handset's own chunk walk; bounded static slots; a cut stream is visible on both sides (`expab=`, the page's row-count check); the block survives as a ruler no route allocates | §1 P15 |
| the dashboard flaps "board down" → green under no load, and heavy flood legs lose connects — and 209 kernel `iwlwifi Microcode SW error` / `Queue … stuck for 10000 ms` crashes on this bench PC on 2026-11-29 explain both | the page's socket survives and only its 3 s silence rule trips; the board's beats never blink; TCP to the board blacks out ~10 s at a time while ICMP answers at 7–13 ms, at −28 dBm; the same cadence as P14's EHOSTUNREACH | **closed as this PC's hardware fault, 2026-11-29** — neither the bench tooling nor the controller | BENCH.md names the card's signature; P13/P15 client-side tallies re-labelled as floors; firmware counters unaffected; P14 closed on this | §1 P16 |
| `--replay` with an unreadable path meant "no replay" | truthiness on a path argument: `--replay ""` (an empty shell variable, 2026-11-28) fell through to the live branch and opened the controller console, whose CP2102 reset pulse rebooted the board mid-session — the rule that says do not open that port was prose, and a typo walked through it | **closed** (2026-11-28) | an unreadable `--replay` exits 2 with the reason, the replay test is now `is not None`, and it sits before `import serial`. Three cases: one graded as a subprocess on a non-existent path (deliberately not `""` — a selftest must never be able to open `/dev/ttyUSB0`), two by source scan. Reverting the guard reddens all three | new |
| **P19** (2026-12-04) | CAL AIR's air point died with every power cycle, so the reordered pre-dive's "is there a valid calibration?" was unanswerable — and a stored point is a new way for an unverified number to reach every ppO2 the machine votes and injects against | **CLOSED 2026-12-10** — store, discard verb and wire contract were metal-witnessed 2026-12-04; the last owed half, the under-floor refusal, ran on metal 2026-12-10 with a deliberately planted sub-floor record (env `esp32_airfloorseed`, 640 counts against the 1152-count floor): three boots graded **16 / 6 / 8 rows, all exit 0**, and the mid-dive refusal of the destructive verb is witnessed with the point's raws unchanged (§1 P19) | versioned, checksummed record in NVS `cellcal`/`air`, save verified by reading it back through the same reader boot uses; the BELIEF rule is host-tested `cal::judgeAirPoint()` — all-or-nothing, the same floor that refuses to sample a deaf cell, four named refusals each carrying the deciding cell and reading. Four mutations (floor, corrupt raw, air reference, mask) reddened `test_cal` by 3/1/1/1 cases and the file came back byte-identical. **Same day, the two open halves:** `CAL AIR CLEAR` on `ACT_CAL_AIR_CLEAR = 1 << 15` (retired bits 5..8 not recycled) erases flash + RAM overlay together and reseeds, so the O2 span goes with the point; `CALAIR,10` (`CALAIR_STORED`, a state, no `E,` row) makes a boot-loaded point readable with the boot's own counts. Metal: `tools/bench_cairclear.py` 9 phases, **exit 0** (`logs/cairclear_20261204_run2.log`) — boot loads 1616/1608/1494, code 10 carries those numbers, `CLEAR` names the same raws as discarded, cold boot 2 says "no point on flash" + nags, `CAL AIR` restores 1608/1588/1489 and cold boot 3 reloads them, `min_stk=1956` across four boots; its own first run **failed** on its near-miss watch-window guard and the window was widened to 12 s. 1092/1092 native; 8 firmware-path mutants + 10 grader weakenings all reddened, restores byte-identical (`logs/p19_clear_mutation_20261204.log`, `logs/graders_mutation_20261204.log`, exit 0); clean post-un-seed leg `logs/sanity_cair_20261204.log` exit 0 | §1 P19 |
| the harness's own safety claim about `CAL O2 CONFIRM` went stale the day the air point became persistent | `web_probe.py` sent confirm unconditionally on the recorded reasoning "the arm is always refused on a cold board"; with a point on flash the arm succeeds and confirm starts enrichment, driving the valve on a bench with no chamber | **closed in the harness (2026-12-04)** | the phase asks the arm's real verdict (`CALO2,1` = armed) and holds the row back, reporting that pair NOT EVALUATED; `coverage_check` counts a deliberate skip as a hole rather than a pass; 4 new `--selftest` cases and 3 mutations reddening 7/8/2 cases, file restored byte-identical | §1 P19 |
| **P20** (2026-12-04) | the solenoid pre-dive step answered "did the valve move" and "did ppO2 rise" with one verdict, so a bench with no chamber FAILed a provably healthy coil — metered: 3 pulses, 3 witnessed rail windows, `rmiss=0`, peaks 918-931 mV, still FAIL | **split shipped + host-graded; both metal halves witnessed 2026-12-10 — dead-boost refusal at the FIRE address (`FAIL step 2: coil rail stayed below its pull-in line…`, `PRE,2,2,3,0,0,0,0`, records 518-520 `value 2`, joined through `/surface.csv`, self-retiring at 5 clean windows); capture `logs/p9_deadrail_20261210_console.log`; owed: INJECT PASS side (gas rig) and an old six-field client read (§1 P20)** | FIRE step = pulses delivered + the rail's window arithmetic; the rise becomes a 6th step (`S_INJECT`) appended at `PRE,` field 7 with fields 1-5 and the passed bit untouched; the schedule (`predive::kOrder`) is separated from the addresses; planted `PRE,` answer lines in `hw_accept.py --selftest`, mutation-checked in both directions; the reordered run and the 8-field line witnessed on metal (`PRE,2,2,2,2,2,0,3`, fire tail 3/3/0/0); the old six-field client read live on this board 2026-12-10 (`legacy_pre_read`, pinned pre-split library compiled verbatim, 7 checks exit 0, `logs/legacy_pre_20261210.log`) | §1 P20 |
| **P21** (2026-12-04) | the control task boots with **384 B / 592 B** free on two of four captures and **1908 B** on two others — 384 B is under the firmware's own 512 B shout line (`hw_accept`'s `stk=` row fails that boot) | **closed 2026-12-04: attributed, remedy shipped (owner: raise the stack), metal-witnessed; the floor now carries its holder's name on the beat (`stkslot=`). Deepest-callee residual CLOSED 2026-12-10: the frame trace names `numfmt:render` as the doorway of the deepest chain, 2528 B of vendor print frames below it unattributed; two boots identical, 19 checks exit 0 each** | `tools/bench_bootstack.py` + `env:esp32_bootstack` (watermark-only-falls probe): idle boot floors at 1520 B with no drop after the first 0.4 s, and the deep-boot shape crosses **592 B tagged `aircal:gate`** (0.5 s after the CAL AIR refusal print) and **384 B tagged `predive:record+console`** — a twin run put the same crossing 6 ms after `cal air: saved to flash`. The 1908-vs-384 spread is which command branches a boot ran. Fix: `TASK_STACK_CONTROL_BYTES 6144` in `defaults.h` (one define, reddens a literal at the create site and an undersized value); same driver, same shape, shipping image → **0 shouts, control floor 2440 B** (`logs/airpoint_predive_20261204_stack6144.log`, `logs/bootstack_cmds3_20261204_stack6144.log`). Residual closed the same evening: `stkslot=` appended to HB names the minimum's owner — metal answer **`hud` at 2084 B** beside control's 2440 B (`logs/bootstack_cmds4_20261204_stkslot.log`, name join graded live, 12 checks 0 failures) | §1 P21 |
| **P22** (2026-12-04) | the rail fire witness brackets the pin **once per control cycle**, and control cycles of **445-662 ms** were metered beside a **300 ms** pulse; one capture ended `pulses=9 rfires=6 rmiss=0` — three drives with no window — and the beat had no field that could say so | **half closed: `rblind=` published on HB and metal-witnessed 2026-12-04, and the period stretch now attributed to named calls the same day; the lost-window shape stays unobserved — and since 2026-12-07 known unreachable through pulse width on the release image (`SET INJ_PULSE_MS=50` ×3 rounds → `rblind=0`, 9/9 windows witnessed; the window closes only at the next task pass, seed reverted same day)** | `rblind=` appended after `rmax=`; three graders own the tail (soak era-aware, hw_accept presence + `pulses >= rfires+rmiss+rblind` (since corrected to `rfires+rblind` + `rmiss <= rfires`, §1 P26) + `railstate=3⇒rblind=0`, bench_airpoint per-beat identity); 1060/1060 native, 12 mutations both directions, metal run shows the field present and the identity holding at `rblind=0` (`logs/airpoint_predive_20261204_rblind.log`). **The stretch half, same evening:** `src/util/cycleprobe.{h,cpp}` + `env:esp32_cycleprobe` time P21's region tags per control iteration (`span` == HB's `worst=`, `attr` inside named brackets, `unattr` = not running), graded by `tools/bench_cycleprobe.py`; the probe first went **blind** (24-byte name width truncated `cycle:fuse-check+sensorcopy`, 1983 violation lines, zero attribution) and then printed a **false** line (`attr=508ms` over four `=0ms` names, the printer reading a table `step()` had cleared) — both fixed with host tests, 6 mutants reddened (`logs/cycleprobe_fixes_mutation_20261204.log`, exit 0). Metal `logs/cycleprobe_20261204_run5.log`, grade **exit 0**: 524 ms = `predive:record+console=508ms` + `predive:announce=11ms`, 522 ms = `aircal:sample+flash=521ms`, `unattr=0ms` on both, probe max span == HB max `worst=` — the stretch is ControlTask's own LittleFS commits, and the console `printf` every earlier leg suspected is the 11 ms term | §1 P22 |
| **P23** (2026-12-04) | the bench's `CELL DRIFT` (handset FLAGS bit 2) was lighting on a board whose cells agree to 0.003 bar calibrated: the collapse gate measured each ppO2 step over the **100 ms control cycle** while one ADS channel converts every ~200-450 ms, so a −0.021 bar step (150 counts, a third of the drift band) read as 0.21 bar/s against a 0.15 line and **one sample** took the cell's seat | **closed 2026-12-04: fixed on the owner's option A and metal-witnessed; the "a real collapse still excludes" half is host-witnessed only (§1 P23 owed list)** | rates are now measured on **each cell's own sample boundary** (`Ads1115Bus::lastSampleMs` → `SensorData::cellSampleMs` → `loop.cpp`'s `freshMask` → `voting::update(..., freshMask)`), and a collapse must be **confirmed by 2 consecutive falling fresh samples** (`dropoutSamples = 2`, ~0.4 s); "all cells fell" (hypoxia, an alarm not an exclusion) is judged across `hypoxiaWindowMs = 1200` because round-robin edges never share a cycle. Host **1110/1110**, 8-mutant battery exit 0 byte-identical (`logs/voting_sampling_mutation_20261204.log`) — including the original mis-scale, which the battery's **first version missed** (it matched a case name in a passing run; graders now read only `[FAILED]` lines). Metal: `tools/celldrift_probe.py` (quiet → tighten `CELL_DRIFT_BAR` → restore, one exit code) refuses the pre-fix capture at exit 1 (16/41 `T,` rows with bit 2, 10 exclusions) and passes the new image at exit 0 — 300 s of quiet window, **0 exclusions, 0 bit-2 rows**, spread 0.013/0.014 bar, and exactly one exclusion per run inside the deliberately tightened leg, each answered by a rejoin (`logs/celldrift_postfix_20261204_run{2,3}.log`); 15 fixtures + 11 mutants exit 0 (`logs/celldrift_probe_mutation_20261204.log`), the probe's own first run having reddened on two of its own attribution bugs | §1 P23 |
| **P24** (2026-12-05) | `Rail::kStuckHigh` latched on metal for the first time (console `the node has sat above 800 mV with NOTHING commanded for 2 samples`, beat `railstate=1 → 4`), and **nothing clears it**: `stuck_` is write-once (`src/sensors/rail.h:124`) and `predive.cpp:148` fails the solenoid step on any non-zero `railState` (superseded 2026-12-06 by ruling D4(i): code 4 now reports without refusing), so two ≥800 mV undriven samples lock pre-dive for the rest of the boot — while the two readings that tripped it are unpublished (`vrail=` removed 2026-12-03), so no capture can witness the verdict it announces | **CLOSED 2026-12-10** (see close at end of cell): both named causes were **witnessed against** — the standing-rail leg (fresh boot, nothing commanded: **`railstate=0` in all 72 beats over 358 s**, `logs/railidle_20261205_console.log` — the ~355 `noteUndriven()` samples is the documented 1 Hz cadence inferred from the window, not a line count in that capture), and the post-drive-decay leg at both widths (probe-image node meter at 5 Hz: floor by the first undriven look, zero ≥800 mV reads in 727+740 sweeps, `stuckRun_` never rose, `logs/p24_decay_probe_20261205_193107.log` / `..._202956.log`, wide-fire width witnessed by 700 ms in-window sample spans) — leaving the one latch itself unexplained: its two tripping readings were never published | filed; both separating legs run and reddened their hypotheses; what remains is the PLAN.md verdict decision on retiring `stuck_`, the append-only HB field that would let a future latch witness its own inputs, and the one unexplained sighting. 2026-12-07: a single undriven 834 mV sample crossed the pull-in line during battery-connector handling and did NOT latch — `railstate=0` over all 13 068 beats — the latch's transient tolerance witnessed on metal by the very field D4(iii) published (`railumax=`), and the repro-attempt leg ran on the release image the evening of 2026-12-07 — **bounded-no-repro**: 3 × (fresh boot + 6 fires + ~100 s watch), `railstate=0` on all 61 beats, undriven `railumax` plateau 142 mV; the post-drive ≥800 mV dwell the latch needs is unreachable on this rig with a healthy pack, so the Dec-05 latch stays the only sighting. **2026-12-09: owner ruled retirement (ii, N=5)** — `stuck_` now retires after 5 consecutive clean undriven sweeps, debounced like the latch, over-volt untouched, `railumax=` keeping the evidence through retirement; PLAN row amended, host fixtures pin N as a literal, four mutations reddened by name, gate 591+591. Owed: the metal legs (inject ≥800 mV at the sense node to force the latch, watch it clear without reboot) — ride the next flash batch. **2026-12-10 CLOSED on metal**: ~850 mV injected at the GPIO39 node latched it at its own words (`railstate 0→4`, `railumax=` 142→843→856 — first latch witnessed at its inputs), removal retired it **4→0 within 5 s, no reboot** — first metal witness of the N=5 rule; CHECK fire witness 3/3 before/mid/after; capture `logs/p24_metal_20261210_console.log`; the 2026-12-05 sighting stays named-unexplained (its readings predate the field that would have witnessed them) | §1 P24 |
| **P25** (2026-12-05) | the surface log parks **one** pending record, and at the dive edge two verdicts arrive inside 30 ms: `session_wiring.cpp:536` (`if (g_surfPendingDue) g_surfLost++; // a record displaced is a record lost`) then overwrites the slot, so the **older** record disappears — witnessed in 7 of 7 dive-creating acceptance runs (`… DEFERRED` ×2 then `surfskip=1` at the next beat). The lost record is identifiable as the aborted air-calibration verdict (`id 7 value 4`): the print order names it, and `/surface.csv` (`SURFACE,1,256,119,374`) holds **no value-4 row at all** across four runs that printed the abort | **CLOSED 2026-12-10** (see close at end of cell); was ruled 2026-12-06: reproduced 7/7 (six runs on 2026-12-05, one on 2026-12-04); the collision and the counter are witnessed, and as of the evening's probe leg the **holder and its hold time are measured**: the control task's own full-ring append — `surf:store-compaction` 305/325/530/347 ms plus 165–180 ms write inside the log lock, attributed end to end with zero unattributed time (`logs/accept_20261205_205246_*`, `bench_cycleprobe.py` exit 0) — for a few hundred ms against `logLockTry(2u)`'s single 10 ms tick; what is **not** witnessed is a direct lock-hold duration (the brackets measure the holder's call, not a blocked waiter's wait) | owner ruled (a) a 2–3 slot queue and (b) the LittleFS commit off ControlTask; **implemented host-side 2026-12-06**: `src/log/surfgate.h` (post on ControlTask, drain on HudTask, `SURFACE_PENDING_SLOTS=3`, oldest dies and is **named**, `BUSY` requeues uncounted, `FAILED` drops and counts), `SURFACE_DRAIN_BUDGET_MS=100`, the ControlTask retry deleted, the dive closer draining on the command task, and `hw_accept` grading the counter↔named-loss **pairing**. Witnessed so far: native+native_o2 **1284 exit 0**, `hw_accept --selftest` **364 exit 0**, `bench_cycleprobe --selftest` **24 exit 0** (incl. the `--expect-split` bounds mode), both device builds exit 0, eight mutants reddened with byte-identical restores. **Not yet on metal** (the 24 h soak owns the console), and the split's own new risk — `logskip=` while HudTask holds the log lock — was metered **thin** 2026-12-06 night: the split battery's 24 beats all read `logskip=surfskip=contskip=0` (first green on a dive-creating capture); full dive-row-contention metering stays owed. (c) publish ring fill/`seq`-range/compactions: fill/pending/compactions landed as D3 2026-12-06; the seq-range half ruled approved 2026-12-07, landed host-side as `surflo=` (HB tail, cached — never a beat scan), metal-witnessed 2026-12-09; the ratio half landed as `surfpost=`/`surfdrain=` and bounded on metal 2026-12-10 — **CLOSED 2026-12-10**: 12 h soak carries `surflo=` on all 8 632 beats (260/250/comp 0, zero skips), and the cycleprobe leg (`bench_cycleprobe.py --expect-split` exit 0, capture `logs/p25_probe2_20261210_console.log`) bounds the ruling's claim: idle verdict post `surfpost=1 surfdrain=1` (first pass wins), dive-end edge +1 post / +5 drain attempts (BUSY backoff against the dive close, landed, `surfskip=0` both arms) | §1 P25 |
| **P26** (2026-12-06) | the bench's rail identity `pulses >= rfires+rmiss+rblind` double-counted `rmiss` — `rail.h fireEnd()` counts a miss *inside* `rfires` — and reddened 4 honest beats in each of two starved-rail batteries | **closed same night:** identity corrected to `pulses >= rfires+rblind` + `rmiss <= rfires` in both graders and the firmware comment; +2 fixtures each, mutations both directions (`applied=` lines), restores byte-identical; `hw_accept --selftest` 366 fixtures exit 0; the same captures replay 0 failures; the 2026-12-04 "impossible beat" verdict corrected — that beat was always honest | §1 P26 |
| **P27** (2026-12-07, corrected 2026-12-08) | retention of a flash coredump across WDT-class resets — **corrected by a pre-upload read:** the class splits. The `task_wdt` **abort** class DOES write: tonight's reproduction crash left an intact core named to the flashed app (`fc661f8536954f94`), decoded **exit 0** with full symbols via same-directory ELF rebuild of `2e92077` (`logs/coredump_preupload_20261208*`) — the first clean decode on this board, and it is what attributes §1 P28 | **open, narrowed:** only the `TG0WDT_SYS_RESET` class (P17's actual 2026-11-30 crash) still leaves no bytes — for that class the declined UART-dump probe env remains the only lever; older reads stand as read (partition held the foreign build `8ac1bbe4…` through 2026-12-06, exit-1 SHA-guard refusals); same-directory-rebuild rule now in BENCH so decodes don't re-derive it | §1 P27 |
| **P28** (2026-12-08) | the `uart2` bridge task starved past its watchdog at dive edges under command load — on the OLD image (6.7 incident, 4 Hz×2) **and on the gated image** (8 Hz flood, jam with zero refusals); the rate-ladder bracketed the old-image threshold at 2–4 cmd/s (6/8 Hz arms VOID, corrected) | **closed, owner-ratified fix witnessed on metal:** the crash shape is the **pump batch** (once-per-pump feeds + unbounded drain; the dumps caught a flash handshake mid-batch, not one 3 s call — single commands ×3 clean, exit 0). Fix: `util::wdtFeed()` after each completed command line (M-1 rule, positional anchor on effective lines, mutation-self-caught); the gate (bucket 10, 3/s, notice 1/2 s, published) refuses cheap-command floods by name on metal (14 refusals, arithmetic exact). Identical 320-cmd flood that crashed the pre-fix image: no WDT, logskip 0, session healthy. Host gate 1168/1168. Residual, by design not defect: one genuinely wedged call still dies to the WDT (that is the watchdog's job); store I/O stays inline on the WDT task | §1 P28 |
| **P29** (2026-12-09) | a task_wdt panic starved **`IDLE0` on CPU 0** during an idle soak: 4 s of AsyncTCP `tcp_accept ... pcb is NULL` (~4 connect attempts/s, one live web client streaming), then `reset reason: TASK_WDT`, board into SAFE for 6.6 h until ACK — witnessed live by the first 12 h soak on the P28-fixed image, which was cut short by owner ruling | **CLOSED 2026-12-10** (see close at end of cell); was attributed to one level by its own coredump (3/3 abort-class retention, §1 P27): `tiT` was running on CPU 0 at the abort; `async_tcp` blocked posting to a full `tcpip_mbox` under the tcp-core lock in a web-response send; every firmware task idle (NOT a P28 repeat). Unpriced: the pcb-loss cause, tiT's 3 s (corrupt stack), the web client's identity (no web counter on the wire — visibility gap). Side finding: the soak's clean gate would have exited 0 around this crash (crash boot consumed the `boots<=1` allowance, no Guru line for `panic_lines`) — witness hardened same morning (`twdt_lines` + `safe_boots` gated, selftest 57 today, mutations both ways); owner ruled **visibility + repro first** (2026-12-09): web witnesses (`wreq=`/`wchurn=`) landed on HB the same day metal-witnessed, precursor reproducible on demand (RST churn), the 3 s hog itself not yet summonable — **RULED 2026-12-10 (owner)**: mid-dive exposure closed by the wifi depth-hold (radio off past 2 m; owner-observed, accepted), surface SAFE residual ACCEPTED as priced, hardening limited to config points — audit found the layer already at its ceiling (backlog/tcpip-mbox are not reachable flags; the pin is the newest release; no placebo added) — **CLOSED 2026-12-10**: the storm-at-scale leg ran — 24+8 then 24+24 dying clients, 120 s/180 s, both `web_storm` **exit 0**, `wreq`/`wchurn` to 4 151/2 361 (≈50× the incident burst); the precursor fired at scale (884 + 1 483 `pcb is NULL` lines) and **nothing followed** — zero task_wdt/Guru/abort/reset, max `worst=` 7 ms, recovered 0.1 s — so precursor-at-50×-scale is not sufficient; residues close named per scope ruling: pcb-loss cause unreproduced-by-storm, tiT's 3 s unrecoverable (corrupt stack), client identity now countable via the new fields if it recurs; captures `logs/p29_storm_20261210`, `logs/p29_storm2_20261210` | §1 P29 |
| **P30** (2026-12-10) | the battery gate judges the pack's **rest** voltage while the coil's moments are the dangerous ones: during `CHECK` FIRE pulses the pack-input node meters **≈2.90 V** (unsteady, >1.1 V transient off 3.81 rest) while HB's median holds **4.03 V** (worst beat 3.89) and no beat carries the battery bit — in the reported frame the true click voltage (3.15) is below the 3.65 floor | **filed, not chased** (owner closed P1's load leg with this observation split out; ranking and any alarm-policy call are the owner's): what is NOT proven — LDO/brownout margin at 2.9 V input, sag behavior with a fresh pack (belongs with P9's low-pack-margin leg), sag under dive-continuous valve duty, and whether any worst-case tracking is wanted at all (the median-of-8 cadence is deliberate). Anchor: `logs/vbat_meter_20261210_135039_console.log`, `logs/vbat_points.jsonl` point `inj-pulses` | §1 P30 |
| HB's rail witness fields are the **last** of the beat, after the heap tail, and the bench's 220-char echo cut them off — a capture could witness FIRE's console arithmetic while holding nothing for the beat that had to agree with it | found while writing the 2026-12-04 metal leg, which is why it was caught instead of trusted | **closed in the harness (2026-12-04)** | echo cap raised to 340, every beat stored whole and dumped per beat with its elapsed second; `--selftest` plants a tail-truncated beat and requires that row to be refused | §1 P20 |


---

---

## 3. The five rounds, in order

Each round is carried through **verbatim** from the document it was written in, with its
base commit, its gate counts and its bench state as they stood that day. Read them for the
*why* — the symptom, the reasoning about the failure direction, what the tests pin, and
what the round itself said it had not proven. Read §1 for what is open today: a round's own
"still open" list is a snapshot of that afternoon, and each one is marked as such.

The provenance of every number below is the round that measured it. `437` native cases,
`874/874` across `env:native` and `env:native_o2`, `158 PASS`, `3011–3061 ms` — each is
quoted where it was taken, and §6 says what was re-run after this merge.

### Round A — what was fixed first: the watchdog that did not exist, the flags byte, and two wraps whose failure direction was a lie

Scope: findings **M-2, M-3, m-1, m-2, m-4** and one nitpick from the 2026-11-27
review. Bench state: base `038df54`, native suite **398/398** (was 393),
`pio run -e esp32` and `pio run -e esp32_stalltest` both SUCCESS, no new
warnings from the touched sources. Nothing committed; `graphify-out/` left
untracked and untouched. **No hardware was flashed or read** — everything below
is code, static SDK evidence and native tests.

---

#### M-2 — the task watchdog was never initialised, and the 3 s was a fiction

**Symptom.** `esp_task_wdt_init()` was called nowhere, so the TWDT the four
registered tasks (`main.cpp:163` sensor, `:279` hud, `:601` control,
`uart2_task.cpp:41`) expect did not exist: a stalled task would spin forever
instead of dumping backtraces and panicking into the TASK_WDT boot path that
drives SAFE mode.

**Deviation from the suggested fix.** The review proposed
`build_flags = -DCONFIG_ESP_TASK_WDT_INIT=0`. That flag is a **phantom on this
toolchain**: the SDK `env:esp32` compiles against (Arduino core 2.1.7,
ESP-IDF v4.4-style `tools/sdk/esp32`) has no consumer for that macro at all.
Adding it would have been a second no-op, and "correcting" the call to the IDF
v5 `esp_task_wdt_config_t` signature would not compile here. So the fix is an
**explicit, checked init** instead.

**Fix.** `src/main.cpp:1295-1301`

```
const esp_err_t wdtErr = esp_task_wdt_init(3, true);
if (wdtErr != ESP_OK)  Serial.printf("** TWDT init FAILED (%s) …");
else                   Serial.println("TWDT: 3 s timeout, panic on  (registered: sensor, hud, control, uart2)");
```

Ordering is correct: init at `:1295`, tasks created at `:1360-1366` and
`uart2_task.cpp:87`, so every `esp_task_wdt_add()` runs against an initialised
watchdog. The result is printed because a detector that is off in silence is
indistinguishable from a detector that never fires.

**Evidence chain** (recorded in the comment block `src/main.cpp:1258-1294`, so
the next reader can re-check it rather than trust prose):

1. `tools/sdk/esp32/qio_qspi/include/sdkconfig.h` defines `CONFIG_ESP_TASK_WDT`,
   `CONFIG_ESP_TASK_WDT_PANIC`, `CONFIG_ESP_TASK_WDT_TIMEOUT_S 5` and
   `CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU0` — and **not**
   `CONFIG_ESP_TASK_WDT_INIT`. No header in that SDK reads the macro.
2. `nm -U` over every archive in `tools/sdk/esp32/**/lib` finds **no reference to
   `esp_task_wdt_init`**; `firmware.map` lists `src/main.cpp.o` as the sole
   puller of `task_wdt.c.obj`. Nothing boots the watchdog before our line.
3. `objdump` of `task_wdt.c.obj` shows the already-initialised branch rewriting
   `ctx->timeout`/`ctx->panic` and re-arming the hardware
   (`wdt_hal_disable/config_stage/enable`) rather than returning early — so a
   second init **reconfigures** instead of no-opping.

**Consequence of 2 + 3:** the SDK's 5 s is the interval the **CPU0 idle task**
is subscribed with; the timeout every task registered below is checked against
is the **3 s** raised here. Comments that claimed the watchdog "re-initialises"
were corrected: `src/util/wdtfeed.h:45`, `src/comms/uart_link.cpp:30`.

**Not verified on hardware.** The 3 s trip has not been measured on the bench.
Recommended: stall the control task (`while(1);` behind a build flag) and time
the reset from serial, confirming the reboot reason reads TASK_WDT.

---

#### M-3 — CNS overload was dropped on both transports

**Symptom.** Both duplicate flags-byte mappings aggregate alarm bits
3/6/7/9 into FLAGS bit 3 and their comment claimed the aggregate covered CNS —
it did not: `BIT_CNS_HIGH` (alarm bit 8, a **WARNING** level) fell through both
functions, so a diver over his oxygen budget was invisible on `T,` and on the
web, while a *sensor fault* was the only thing that bit 3 ever meant.

**Fix — append-only, bit 7 only, no renumbering, no `row_format` bump:**

| edit | file:line |
|---|---|
| `if (a & (1u << alarms::BIT_CNS_HIGH)) f |= 1 << 7;` | `src/comms/uart_link.cpp:155` (inside `emitT`, `:124`) |
| the same line in the duplicate mapping | `src/comms/cmd_router.cpp:192` (`telemetryFlags`, `:180`; feeds `GET T` **and** the web) |
| comment rewritten to name the 3/6/7/9 aggregate and say what was dropped | `src/comms/cmd_router.cpp:170-179`, `src/comms/uart_link.cpp:145-153` |
| `Telemetry::flags` field comment gains bit 7, append-only noted | `src/comms/uart_proto.h:120-123` |
| §4 FLAGS table gains `| 7 | CNS over the diver's alarm limit (added 2026-11-27) |` + narrative that names the drift direction | `docs/HANDSET_PROTOCOL.md:378` and the paragraphs at `:380-397` |
| web pill labels corrected | `src/comms/web_page.h:352` and `data/index.html:326` (re-synced with `tools/sync_webdata.py`) |

The two label bugs found while doing this: index 6 was labelled **SOLENOID**
(bit 6 has always been cell-proof FAIL; a stuck-open valve rides in bit 3) and
index 7 was labelled **PROOF FAIL**, which is what bit 6 means. Both corrected,
and bit 7 renders as a *warn* pill, matching the alarm's own WARNING level
(`i<3||i===6?"bad":"warn"`). The alarm word itself is untouched — the `E,*,1/2`
rows still carry the same 10 bit ids.

**Tests (new).**
- `test/test_uartlink/test_uart_link.cpp:259`
  `test_cns_high_gets_its_own_flag_bit_and_stays_out_of_the_fault_aggregate` —
  CNS alone ⇒ exactly bit 7; a stale sensor ⇒ bit 3 with no invented bit 7;
  CNS + stale ⇒ both.
- `test/test_router/test_router.cpp:574`
  `test_get_t_projects_cns_exactly_as_the_pushed_stream_does` — the two
  duplicate mappings must agree, so the pull path is pinned against the pushed
  stream rather than against a hand-written expectation.

---

#### m-1 — two 32-bit wrap bugs whose failure direction was a *lie*, not a hazard

**`Injector::dutyPct`** (`src/control/injector.cpp:17-39`). The window test was
`nowMs >= p.startMs && p.startMs + windowMs >= nowMs`. Both unsigned comparisons
go false for the first window after the `millis()` wrap, and the second can wrap
round past `nowMs` on its own. Direction: **duty reads 0%** — "the solenoid has
not run at all this window" — about a machine that had been injecting normally.
Now: `const int32_t ageMs = static_cast<int32_t>(nowMs - p.startMs);` with
`ageMs >= 0 && ageMs < windowMs` (`:32`), the signed-difference form the rest of
the codebase already uses. Exact for any gap under 2^31 ms; a 10 s window is
four orders of magnitude inside that.

**CAL AIR warm-up gate** (`src/main.cpp:682-691`). `now < PREDIVE_WARMUP_MS`
became true again for the first 120 s after the wrap (49.7 days of uptime — a
soak or an un-power-cycled bench board reaches it), refusing an air calibration
with "cells still warming up" on a machine two months past warm-up. Now
`static_cast<int32_t>(PREDIVE_WARMUP_MS - now) > 0` (`:685`), and the seconds
left are printed from the signed value. Direction: a **refusal with a wrong
reason** — safe, but indistinguishable from the honest refusal, which is why it
counted.

**Tests.** `test/test_injector/test_injector.cpp:93`
`test_duty_window_is_wrap_safe`, plus `:272` registration. **Negative check
run:** reverting `dutyPct` to the old unsigned form made that test fail
(observed, then the file was restored) — so the case is load-bearing, not
decorative. The warm-up gate itself has no native coverage (see residuals).

---

#### m-2 — legal-per-key values that were inverted *together*, silently

Registry ranges are per key, so `GF_LOW=90` + `GF_HIGH=50` and `D1=40` +
`D2=15` both pass validation and then reach the chains inverted.

**Fix (`src/comms/settings_apply.cpp`, declarations in `.h:38-56`):**
- **GF pair** (`:116-134`, `CLAMP_GF_ORDER = 1 << 5` at `.h:40`): when
  `gfLow > gfHigh`, **both** keys take the stricter edge (`gfLow := gfHigh`).
  A swap was rejected deliberately: the gradient line interpolates from the
  fast compartment at `gfLow` up to the slow ones at `gfHigh`, so swapping
  would leave the **permissive** factor governing the tissues that load first —
  the direction that lengthens the ceiling a diver is allowed to skip.
- **Depth band edges** (`:42-60`, `CLAMP_BAND_ORDER = 1 << 6` at `.h:41`): the
  engine reads `d < D1` as the shallow band and `d > D2` as the deep band, so
  crossed edges make every depth past the deeper edge select **band 0** — the
  lowest setpoint and shortest deco in the deepest water. Here a **swap** is the
  right repair (`std::swap`, `:58`): both depths the diver entered survive.
  Equal edges collapse the middle band to nothing but do not oscillate — the
  hysteresis is measured against the same edges it switches on — so nothing is
  invented to prop the middle band up.
- **Verdict is named, not masked.** `clampName()` (`.h:49`) and `clampList()`
  (`.h:55`) map each clamp bit to a comma/space-free name; printed at boot
  (`src/main.cpp:1316-1327`) and on every SET (`src/comms/session_wiring.cpp:287-305`).
  Chosen over inventing a new event id or protocol field: the registry keeps
  what the diver typed, so `GET GF_LOW` answers the typed number and only the
  verdict says the chain is running something else.

**Tests.** `test/test_apply/test_settings_apply.cpp:112-161` (crossed GF ⇒ both
keys at 50 and `CLAMP_GF_ORDER`; legal GF pair ⇒ `CLAMP_NONE`; crossed bands ⇒
swapped and `CLAMP_BAND_ORDER`; equal/legal bands ⇒ `CLAMP_NONE`), `:243`
`test_clamp_verdict_is_readable` (graded: every clamp bit has a name, the name
contains no comma or space, and an unknown bit must not borrow somebody else's
name), and `test/test_router/test_router.cpp:546`
`test_cross_key_sets_are_clamped_before_they_reach_the_chain` (the SET path, not
just the applier).

---

#### m-4 — the published deco view had no ordering guarantee between payload and seq

`src/deco/view.h`: `publishView` (`:131`) writes the payload and then the
sequence, and `viewSnapshot` (`:146`) re-checks the sequence after copying the
payload. Neither side was ordered relative to the other field. Added:
- **release fence** after the payload copy, before the seq store — `:140`.
  Without it a compiler may hoist payload stores past the seq store, and a
  reader can accept a generation whose payload was written *after* the seq it
  matched.
- **acquire fence** between the payload read and the second seq read — `:157`.
  Without it the plain payload loads may be reordered before the seq check, so
  the seq recheck no longer says anything about what was actually copied.

Result: a torn `D,` line (ceiling from one generation, stop list from another)
is excluded by the memory model rather than by luck. Both edits carry the WHY
and the direction of the drift.

**Coverage.** `test/test_controlplane/test_controlplane.cpp:324`
`test_the_seqlock_publishes_generations_never_torn_pairs` already runs a real
two-thread publish/read race (2000 generations, invariant `ceilingCm == ndl*10`
and `stopDepthCm[0] == ndl*100`). Note the honest limit: on x86 `-O0` the
compiler does not reorder, so no native test can *observe* the fences; the test
proves the shape stays torn-pair-free, the fences are the portable guarantee.

---

#### Nitpick — three dead `eraseAll()` functions

`DiveStore::eraseAll`, `SurfaceStore::eraseAll`, `ContinuityStore::eraseAll`
deleted (30 lines, `git diff --stat src/log/`): no caller in `src/`, `test/` or
`tools/`. `BENCH.md:96-101` already documents the real route (esptool
`erase_region 0x290000 0x160000` over the LittleFS partition, then the mount
that formats it), so removing them removes an attractive-nuisance that would have
silently wiped dive history from a debug build.

`DiveStore::exportRaw` remains dead — out of batch scope. `pendingRecord` is
**not** dead: `corrupt()` uses it.

---

#### Gates and test count

| gate | result |
|---|---|
| `pio test -e native` | **398/398 PASSED** (base 393, **+5** cases) |
| `pio run -e esp32` | **SUCCESS** — RAM 16.9% (55428/327680), Flash 78.9% (1034349/1310720) |
| `pio run -e esp32_stalltest` | **SUCCESS** |
| warnings from touched sources | none |

New cases: `test_duty_window_is_wrap_safe`, `test_clamp_verdict_is_readable`,
`test_cross_key_sets_are_clamped_before_they_reach_the_chain`,
`test_get_t_projects_cns_exactly_as_the_pushed_stream_does`,
`test_cns_high_gets_its_own_flag_bit_and_stays_out_of_the_fault_aggregate`.
No case was removed or weakened.

---

#### Residual risks — superseded by §1; kept as the 2026-11-27 snapshot

1. **3 s is now real.** Every registered task is checked against it, and
   `CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU0` means the CPU0 idle task is
   subscribed too — nothing feeds idle. Worst measured control cycle is ~288 ms
   and the LOG EXPORT row gap is ~0.15 s (`util::wdtFeedDue`/`wdtFeed`), so
   today's headroom is ~10x, but a long `LOG EXPORT` or web response that
   monopolises core 0 for >3 s will panic-reset into SAFE. The trip is **not
   measured on hardware** — do it once on the bench before trusting it.
2. **The clamp verdict is console-only.** No protocol field and no event id:
   a handset still sees `OK GF_LOW` and `GET GF_LOW` still answers the typed
   value while the chain runs the clamped one. Fixing that properly needs a
   protocol addition (§4/§8) that this batch deliberately avoided.
3. **m-4's fences are unobservable natively** (x86 `-O0` never reorders). They
   are compiler-level guarantees; only an ARM compiler at `-O2`/`-Os` could
   demonstrate the difference, and no such build is in the gates.
4. **CAL AIR warm-up arithmetic lives in `main.cpp` with no native coverage.**
   An extraction into `src/util/warmup.h` (so `warmupLeftMs` is testable in
   `test/test_predive/`) was implemented but did not survive concurrent edits to
   the working tree; the gate is correct as written, unverified by tests.
5. **Flag labels are duplicated in two places.** `FLAGNAMES` in
   `src/comms/web_page.h` and `data/index.html` must be kept in step with §4 by
   hand (`tools/sync_webdata.py` propagates one from the other, and was re-run);
   nothing tests that the doc table and the JS array agree, and no test parses
   §4's rows. Adding bit 8+ later needs all three places.
6. **Dead code left:** `DiveStore::exportRaw`.
7. **Working tree drift.** While this batch ran, the tree was edited
   concurrently; the report describes the state verified on disk
   (2026-11-27, base `038df54` + the diff in `git status`), not an intermediate
   one. Re-verify with `git diff` before committing anything from it.

#### Status of these residuals, as of Round E (same day)

Batch Round E worked this list. Recorded here so the
list is not read as current:

* **2 — closed.** The clamp verdict is protocol now: `E,<t>,19,<mask>`, mask =
  `comms::ApplyClamp`, appended to §4 without renumbering anything (batch E §1).
  `GET GF_LOW` still answers the typed value — §6 says so on purpose.
* **3 — half closed, and the wording here was too optimistic.** `env:native_o2` is
  in the gates now, and the fence-removal mutation **still passes at `-O0` and
  `-O2` on x86-64**: this host cannot witness those fences at all (their
  `fetch_add(acq_rel)` is a `lock xadd` barrier by itself). On the shipping core
  they are one `memw` instruction each, measured in the linked ELF (batch E §5).
  Nobody has yet demonstrated the pairing that breaks without them.
* **4 — closed, with a correction.** The extraction described above was not merely
  untested: its signed difference `int32_t(120000 - now)` wraps positive once
  `millis()` passes ~2^31, which pins the calibration refusal on forever. Replaced
  with a latching `util::WarmupGate` and pinned by `test/test_warmup`, including a
  scan that bans that arithmetic in `src/main.cpp` (batch E §4).
* **6 — closed.** `DiveStore::exportRaw` deleted, suite green (`e0c3b25`).
* **1 — closed by batch D** (measured expiry 3061/3011 ms), **5 — still open**,
  **7 — as written**.

### Round B — event-row honesty, one instant per batch, and narrowing that cannot lie

Scope: the 2026-11-27 review's **N1 freshness rule** (stated but broken by the
order of two statements), the row-coherence finding beside it, and the int16/uint16
narrowing that a review call described as "a value out of range reads as *no
obligation*". Bench state: base `038df54` with local commits `144928d` (Batch A),
`0eabfdd` (its write-up) and `adeb689` (the handset design sheet) beneath it;
native suite **406/406** (was 398 after Batch A), `pio run -e esp32` and
`pio run -e esp32_stalltest` both SUCCESS, no warnings from the touched sources.
**No hardware was flashed or read in this batch** — code, a host probe and native
tests. `graphify-out/` left untracked.

---

#### 1. The event ring is staged, so an edge cannot be read against a stale plan

**Symptom.** `deco/view.h` publishes a deco generation and states N1's freshness
rule: the picture an event-driven dive row carries is the one ControlTask computed
*for that edge*. `publishEvents()` pushed edges into the ring and `main.cpp`
recomputed the plan afterwards. Between those two statements the ring was already
readable by the handset task on the other core, so a drain landing in that window
filed "the machine decided X" beside the plan of the last 30 s grid. The rule was
documented and the code next to it contradicted it — nothing observable, because
the window is one `schedule()` call wide and the consumer is on another core.

**Fix.** `src/comms/telemetry_bridge.h:159-207` — `EventRing` gains `beginTx()` /
`commitTx()`. `push()` advances a producer-private cursor `write_` and only moves
`head_` when no batch is staged; `commitTx()` publishes with a **release store on
`head_`**, which is what orders every event payload before the head move. That is
why `head_`/`tail_` became `std::atomic<uint16_t>`: a `volatile` plain store
carries no ordering, and "the payload is visible before the head is" *is* an
ordering claim. A consumer that sees an event sees a whole `Event`, never a torn
slot.

**Call site.** `src/main.cpp:687` (`beginTx`, top of the cycle, before any push)
and `:891` (`commitTx`, after the plan republish at `:886-889`). The pair brackets
`publishEvents()` and the recompute — "the publish and the commit are one pair;
swapping them is the bug they exist to prevent". The only `continue` in the
iteration is *above* `beginTx`, so a staged batch never outlives the cycle that
staged it. `publishCalAir()` and the other out-of-cycle producers push outside a
batch, and `push()` publishes those immediately — a commit that never comes must
not hold an event hostage.

**Tests** (`test/test_uartlink/test_uart_link.cpp`): a staged batch is invisible
until committed; a push outside a batch is readable at once and staging is not
sticky; a staged batch still respects the ring's `kSize - 1` capacity (staging is
not an unbounded buffer — the honest answer to a full ring stays a counted refusal).
`test/test_controlplane/test_controlplane.cpp` pins the *order* as text:
`beginTx < publishEvents < viewPlan < commitTx`, and that `drainEvents` calls
`captureEdge` exactly once.

#### 2. One drain batch describes one instant

**Symptom.** Each event drained its own snapshot row by reading the live bridge
scalars, so eight edges drained together were eight rows read from eight control
cycles. A dive file showing the clamp engage beside an override then showed the
depth and ppO2 underneath them drifting between the rows that recorded both.
Separately, the event row's `t_s` was counted from the command task's file-open
instant — up to one control cycle later than the `E,` line beside it, so a verdict
and the row written to explain it could sit a second apart.

**Fix.** `bridge::EdgeSnap` (`telemetry_bridge.h:282-313`) +
`bridge::captureEdge(tel, totals, nowMs, out)` (`telemetry_bridge.cpp:204`): copies
the published scalars and takes one `deco::viewSnapshot` generation. It also
carries `diveStartMs` from the published telemetry, so the `S,` row and the `E,`
line from the same edge state the same `t_s`. `UartLink::drainEvents(sink, ctx,
nowMs)` (`uart_link.cpp:181-210`) captures **before the first row of the batch**
and passes the snap to `Hooks::appendSnapNow(const EdgeSnap&, void*)`;
`session_wiring.cpp:240-260` fills `RowInputs` from it. The boot-window case
(`hasPic == false`) is the only row with no picture, and it now answers the `ndl`
sentinel rather than zeros.

**Tests**: `test_one_drain_batch_reads_one_instant` moves the bridge scalars after
every row the hook is handed — which is what ControlTask does while the command
task is halfway across a batch — and asserts that stamp, depth, ppO2, ceiling and
NDL are identical across the three rows of one drain, and that `diveStartMs` is the
chain's, not the pump's. `test_a_capture_before_the_first_picture_says_there_is_no
_picture` covers the boot window end to end (`captureEdge` → `fillSnapshot` → the
sentinel).

#### 3. `ndl` is `-1` on the only rows that have no picture

`fillSnapshot`'s no-picture branch used to leave `ndl = 0`. `0` minutes means "your
no-deco time is finished, you are obligated now" — a reading, and the most alarming
one available on a row whose picture does not exist. It now writes
`deco::kNDL_UNKNOWN` (-1), the marker `D,` has always used for "no number", so one
client rule serves the wire and the file. `ceiling_m`/`ceiling_cm`/`deco_min` stay
`0`: the row format defines no absence for them, and a negative ceiling would read
as a *shallower* obligation, not as no picture. Pinned in
`test/test_logfmt/test_divelog.cpp` and documented in `docs/HANDSET_PROTOCOL.md` §5.

#### 4. Narrowing saturates; it never wraps

**Reproduced on host** (`/tmp/opencode/probe/probe.cpp`): every compartment seeded
to `kSeedMaxBar = 100.0` (the widest load `setTissueState` accepts), CNS clock 999 %,
60 m absolute — `ceilingBar = 96.843`, `schedule()` 16 stops, `capped = 1`, and
`viewFull` wrote `ceilingCm = 29800`, `stop0Depth = 29864`, `cnsX10 = 9990`,
`decoTotalX10 = 23980`. `29800` is `95336 - 65536`: the engine's 953 m ceiling,
printed as a plausible shallow ceiling, which this document and the web page both
read as "no decompression obligation". No dive reaches it — the sensor bottoms near
25 bar absolute — so the only route is a well-formed and wrong continuity record,
i.e. a future unit or format mistake. The guard is the net for that route, and the
**direction** is the argument: saturation keeps the diver *more* obligated than the
truth and is recognisable as the column's own limit, where a wrap hands back a
number from a different dive.

**Helpers** (`src/util/numfmt.h:77-117`): `narrow<T>(long long)` and
`scaledInto<T>(double, decimals)`. Hand-rolled ternary clamps were replaced by
them, and the rule is enforced on the text: `test/test_numfmt` scans the five
storing files for `static_cast<…>(numfmt::scaled` and fails with "wraps; go through
numfmt::scaledInto".

**Sites**: `deco/view.h` (ceiling, CNS, deco total, stop depth and minutes),
`log/rowfill.cpp` (depth, voted, cells, setpoint, battery, window pulses),
`comms/telemetry_bridge.cpp` (`EVT_SP_CHANGE` payload, `toMeta` min/max ppO2,
`totalPulses`), `main.cpp` (totals depth/voted, GF pair, sp1..sp4, surface spread),
`control/cellhist.cpp` (the `HIST,` bin width). `countsFromFloat` and the
already-clamped `cnsPeakPct`/`creditS` sites were left as they are.

**Pulses deliberately changed.** `S,`'s window `pulses` used to truncate — pinned by
a test that called truncation "the behaviour the firmware has always had". But
`M,`'s `totalPulses` now saturates, and §5 sells `snapshots`/`events` and the pulse
columns to clients as a **truncation check**; two columns of one count in two
different arithmetics would fail a check the spec publishes. The pinned test was
rewritten to pin saturation and say why, and the unsigned subtraction is now
signed before narrowing, so a counter that moved backwards reports `0` instead of a
huge count. Widest legal window delta is ~50 injections (25% duty of a 10 s window
at a 50 ms pulse), so this is unreachable in a real dive. Documented in §5 and §8.

**§8/§6 documentation added:** the `ndl` rule for pictureless rows, the saturation
rule and its direction, the `pulses` column being a window (event rows have none),
and the seven cross-key ordering clamps with what each one does to the diver's
numbers — including that `GET <key>` answers the typed value while the chain runs
the clamped one, because nothing on the wire carries a clamp verdict.

---

#### Still open then — superseded by §1; kept as the 2026-11-27 snapshot

1. **The 3 s TWDT trip has never been measured**, and
   `CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU0` watches an idle task nobody feeds.
   A detector whose trip time is unknown is a claim, not a guarantee.
2. **The clamp verdict is console-only.** `GET GF_LOW` answers what was typed while
   the chain runs the clamped pair. Fixing it properly means a protocol field,
   which is a decision rather than a fix.
3. **Flag labels are duplicated three times** — `web_page.h`, `data/index.html`,
   §4 of the spec — with nothing checking that they agree. The M-3 fix edited all
   three by hand.
4. **`pulses` on event rows is always 0** (`Telemetry::pulsesWindow` is read and
   written nowhere). Making it real moves a byte on an existing column: a protocol
   decision, documented as one in §8 rather than taken as a side effect.
5. **`LOG EXPORT` dive-lock policy** remains undecided (Batch A left it open).
6. **`src/log/continuity.cpp:135,144` still rounds with `+ 0.5`** while the repo's
   stored-number rule is `numfmt::scaled` (nearest, ties to even, decided on the
   exact product). Both sites are range-gated so nothing wraps; the residue is that
   a stored CNS or tissue count can sit one count away from the digits
   `numfmt::fixed` printed for the same float, on an exact tie. It changes bytes in
   a stored record, so it wants its own commit.

**Done after this write-up, in `2c4f6fe`:** the stale air-calibration prose —
`BENCH.md`, the console line, the two enum comments, the web page's verdict
caption and the bench harness's hint still said "spread band" /
"spread-limited", the rule `66694f9` replaced. The wire was untouched (code 5 is
still 5); `BENCH.md`'s dated record keeps the old words with "as it was then",
because that entry is a measurement made under the old rule.

**Done after this write-up, in `e662b69`:** `graphify-out/` is ignored — regenerated
tool output, nothing in the repo reads it.

**Done after this write-up, on the bench:** this batch's code was flashed to the
controller with an explicit `--upload-port /dev/ttyUSB0` (two identical CP2102
boards: controller `ttyUSB0`, handset bridge `ttyUSB1` — `tools/port_id.py`) and
`tools/hw_accept.py --expect-web --handset /dev/ttyUSB1 --cal-air` ran green — exit
0, 126 PASS, `stk=` worst 512, `u2stk=` worst 3088, worst control cycle 443 ms
against the 1500 ms stall budget. `logs/accept_20261127_075435_*.log`. (`stk=` at
exactly the 512 threshold is what the next paragraph's stack finding turned on.)

**Done after this write-up, in `896fca8`:** the `g_ctrlCfg` double-buffering item
above. It became a published generation rather than a double buffer — a reader
needs one whole config per use, not one of two alternating ones — and the applier's
carried fields came with it. See §Round C in this file.

**Done after this write-up, in `2c4f6fe`:** the stale air-calibration prose —
`BENCH.md`, the console line, the two enum comments, the web page's verdict
caption and the bench harness's hint still said "spread band" /
"spread-limited", the rule `66694f9` replaced. The wire was untouched (code 5 is
still 5); `BENCH.md`'s dated record keeps the old words with "as it was then",
because that entry is a measurement made under the old rule.

### Round C — the applied rules as one generation, not a global four tasks share

Scope: the finding Batch B left open as its item 2 — *"`g_ctrlCfg` double-buffering:
`postConfig()` copies a struct while ControlTask reads it; the ordering clamps and
the settings apply path both touch that one object"*. Bench state: base `e662b69`
(Batch B, pushed) with `896fca8` (this batch) on top. Native suite **412/412** (was
406), `pio run -e esp32` and `pio run -e esp32_stalltest` SUCCESS with no warnings
from the touched sources, and — unlike Batch B — **the bench ran this image**:
`tools/hw_accept.py --expect-web --handset /dev/ttyUSB1 --cal-air`, exit 0, 126 PASS.

---

#### 1. Two things were wrong with the global, and only one of them is obvious

`ctrl::Config` — setpoint ladder and its depth bands, gradient factors, alarm edges,
the injection walls, the max-on fuse, the proof window, the pre-dive patience —
lived in one global, `g_ctrlCfg`. The settings path wrote it field by field on the
command task while three other tasks read it: SensorTask (`deco.waterDensity`, which
converts the pressure reading into the depth every screen and every dive row shows),
SupervisorTask (`inj.maxOnMs`, the fuse that forces the solenoid LOW when ControlTask
has stopped cutting it) and ControlTask (present mask, gradient pair, setpoint ladder,
pre-dive grace).

**Coherence.** On a 32-bit core no single word is torn, so this is not the race
people reach for. What was torn was the *pair*, and the pairs are precisely what
`settings_apply.cpp` exists to make impossible: a new `ALLO_HIGH` beside the old
`ALLO_CUTOFF`, a lowered `GF_LOW` beside the old `GF_HIGH`, a sorted setpoint ladder
beside the old depth edges. The applier clamps those combinations over a complete
set; the global handed a reader a state the applier guarantees cannot exist. A dive
row written in that window reports a gradient pair that no accepted `SET` ever
produced, and the file is the artifact a diver or an investigator reads later.

**The applier's own dependency.** `applySettings()` compares and clamps against
fields it does not write — `inj.highWallBar`, `inj.maxOnMs`, `inj.windowMs`,
`pulseTest.pulses` (`src/comms/settings_apply.cpp:74-93`, the alarm-edge,
pulse-under-fuse and duty-wall rules). Those four exist only because
`buildControlConfig()` set them at boot. Applying *onto* the object it reads made
that dependency invisible: nothing
said which generation the carried fields came from, nothing stopped a second apply
pass from deciding against a config another pass was mid-update on, and a reader
could watch the applier's intermediate state. Two `hookSettings` calls cannot
overlap today (the session lock keeps commands off each other), so this half is not
a live race — it is the reason the next writer would silently inherit it.

Both halves are fixed by the same change: apply onto a private copy, publish the
finished result as one generation, and have readers take a whole generation per use.

#### 2. The box — `src/control/configbox.h`, `.cpp`

```
void     configPublish(const Config&);   // the settings path and setup() only
bool     configRead(Config& out);        // one whole generation, or false
uint32_t configGeneration();             // 0 = nothing published yet
```

**A mutex, not the seqlock `deco/view.h` uses.** The payload is a struct copy: 284
bytes measured on host (`sizeof(ctrl::Config)`), in and out, and the writer's slow
work — the registry walk and the ordering clamps — happens on the caller's own copy
*before* it takes the lock. A seqlock reads the payload while it may be being
written and decides afterwards; that data race is free to accept for a deco picture,
where a failed retry means a slightly older picture, and is not free to accept for
the number a solenoid fuse judges an output by. Blocking a control cycle for a
284-byte copy is nothing beside the `schedule()` call a few lines later; the tick
budget is 1500 ms.

**A read before the first publish returns false and leaves the caller's struct
exactly as it was.** That rule is the whole point of the callers' fallbacks: a
value-initialised `ctrl::Config` is `presentMask = 0` and `maxDutyPct = 0`, which
reads as "no cells fitted, no oxygen ever" far more convincingly than "nothing
published yet". SensorTask seeds `WATER_DENSITY_KGL` (a density of 0.0 divides the
depth conversion to infinity, and an infinite depth reads as a sensor reading rather
than as a bug); ControlTask and SupervisorTask seed the shipping walls; `hookSettings`
refuses and says `settings: NOT APPLIED — no configuration published yet` on the
console rather than apply onto zeros. Every one of those branches is unreachable by
construction, and each comment says why the alternative is worse than unreachable.

#### 3. Ordering, and which way each bound cuts

* **`setup()` publishes before it creates any task** (`src/main.cpp:1433`, 44 lines
  before the first `xTaskCreatePinnedToCore`), and the chain is built from the same
  struct (`src/main.cpp:1447`). That is what makes the fallbacks above genuinely
  unreachable, and it is pinned as text rather than asserted in prose.
* **`hookSettings` publishes BEFORE `postConfig`.** ControlTask reads the generation
  at the top of its cycle and the chain takes the queued one in `cycle()`'s step 0,
  so a tightened limiter reaches the pin fuse no later than it reaches the engine.
  The worst case is the 100 ms command latency `loop.h` already states — this change
  adds no new bound — but the direction depends on the SET, so the comment names
  both: a max-on **tightened** can be judged once by the entry fuse against the
  looser old value (that fuse is the backstop for a ControlTask that is not reaching
  `cycle()` at all; the fuse *inside* `cycle()` runs on the chain's own copy and cuts
  under the new number the same tick), and a max-on **loosened** is judged against
  the older, stricter value, which cannot miss anything. Either way the entry fuse is
  policing the HIGH interval this iteration inherited from the previous one — which
  is the interval it exists to police.
* **Every task re-reads inside its loop**, so a `SET` reaches the sensor's ruler, the
  fuse and the dive row on the next tick. A single read outside the loop would pass a
  "does it ever read" scan and leave the task running on whatever boot handed it for
  the rest of the dive; the test therefore looks for the read *after* `for (;;)`.

#### 4. Where the copy lives — and the bench result that decided it

The readers' snapshots are **task-private statics** (`g_sensorRules`,
`g_controlRules`, `g_supervisorRules`), not locals. The reason is a measurement, not
taste: with a generation on the stack, the first acceptance run on this code failed
its own headroom check —

```
[FAIL] stk= headroom >= 512 (worst 320)     # 896fca8's first run, locals on the stack
[PASS] stk= headroom >= 512 (worst 608)     # the same image after moving them
```

The supervisor runs on a 3072-byte stack whose measured headroom was *exactly* the
bench's 512-byte warning threshold before this batch, so a 284-byte copy on it
pushed the minimum below the gate. A static written and read by exactly one task is a
per-task snapshot; what made the old global dangerous was that someone else wrote it
mid-flight. The cost is DRAM, and it is measurable on the build report: 54372 B at
16.6 % on the Batch B image, 56284 B at 17.2 % here (+1912 B — the published copy
is 284 of it, the three snapshots 852). Note the direction: moving the copies off
the stack made the RAM number *worse* and the stack number *better*, which is why
the RAM line alone would never have caught this and `stk=` did.

#### 5. Tests — `test/test_configbox/test_configbox.cpp` (6 cases)

* Nothing published: `configRead` returns false and leaves the caller's seeded values
  untouched (both fields asserted — this is the "zeros look plausible" rule).
* A publish **replaces** the whole generation rather than merging field by field; the
  partial-update case is asserted on a specific field (`inj.maxOnMs`), because that is
  the old global's behaviour.
* Writer thread plus reader thread, 4000 generations, every generation a
  deterministic function of one seed: a read that blended two publishes cannot decode
  to a single seed, and the seed sequence is checked monotone. This is the evidence the
  mutex does its job, in the shape of the real thing (settings task writing, control
  task reading once per iteration).
* `hookSettings` order as text: `configRead < applySettings < configPublish <
  postConfig`, and `postConfig(cfg)` — the queued struct must be the one that was
  published, not a re-read that could pick up someone else's generation.
* The old global is banned in the four sources that used it: `g_ctrlCfg.` and
  `extern ctrl::Config g_ctrlCfg` banned raw (comments included), the bare name banned
  in comment-stripped source. Comments are exempt from the broad ban because prose has
  to be able to say what the old thing was.
* Boot ordering as text: `buildControlConfig < applySettings < configPublish <
  new Loop < xTaskCreatePinnedToCore`.

**Mutation-checked**, each turning exactly one case red: publishing after
`postConfig`; publishing after the task creation; deleting SensorTask's in-loop read.
The third one is the interesting result — the first version of the scan only asked
whether the task ever calls `configRead`, and the pre-loop seed line satisfied it, so
the mutation stayed green. That is why the scan anchors on `for (;;)`.

#### 6. Unchanged, and what stays open — superseded by §1

**Nothing moved on the wire.** No row format, no column, no event id, no `SET`/`GET`
behaviour. The clamp verdict is still console-only, so `GET GF_LOW` still answers the
number the diver typed while the chain runs the clamped one — a protocol decision,
recorded in `docs/HANDSET_PROTOCOL.md` §6 and unchanged here.

1. **The published payload is the whole `ctrl::Config` (284 B), not the ~40 bytes the
   readers actually use.** Deliberate: a narrow `Applied` struct would duplicate the
   field list and any field a future reader wants would need a new publish path — the
   kind of gap that gets filled by reaching back for the global. The cost is DRAM, not
   stack.
2. **Nothing reports the skew between the chain's copy and the published generation.**
   They come from the same struct, and the bound is one tick, but `HB` carries no
   `cfggen=` field to make that visible on the bench. Adding one is a protocol change
   on the heartbeat line, which is append-only and worth doing only if someone is
   going to read it.
3. **`configPublish` has two callers by design** (`setup()` and `hookSettings`), and no
   test rejects a third. `configbox.h` states that the settings path is the only
   mid-flight writer; if a factory-reset path ever applies defaults mid-dive, it must
   go through the same read-apply-publish shape or it reintroduces the impossible pair.
4. Still open from Batch B and untouched by this one: the 3 s TWDT trip has never been
   measured, `CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU0` watches an idle task nobody
   feeds, flag labels live in three places with nothing checking they agree, event
   rows' `pulses` column is 0 by protocol decision, `LOG EXPORT`'s dive-lock policy is
   undecided, and `src/log/continuity.cpp:135,144` still rounds with `+ 0.5` (changes
   stored bytes, wants its own commit).

**Closed by Round D the same day:** items 2 and 3
(`HB` now carries `cfggen=<published>/<chain>`, and `test_configbox` counts publish
sites and refuses a third), and item 4's first three clauses — the TWDT trip is
measured on the board at **3011–3061 ms** (and a neighbour's feed does not mask a
stalled task), the idle-task claim turned out to be false in the other direction (no
idle handle is ever subscribed here), the flag labels are graded across all four
places that name them, and the continuity rounding moved to `numfmt::scaled`. Items
1, the `pulses` column and `LOG EXPORT`'s dive-lock policy are unchanged.

**Closed by Round E later the same day:** the
`pulses` column (event-driven `S,` rows now subtract the same base the grid rows do,
and §9 states that the two row kinds' windows OVERLAP — `M,` is the total), and
`LOG EXPORT`'s dive-lock policy (refused mid-dive with `ERR export locked in dive`;
`LOG LIST` stays open; the web's `/dive/N.csv` stays unlocked, and §2/§5 say why).
**Item 1 stays open and is measured:** `sizeof(ctrl::Config)` = **284 B** confirmed on
the batch E tree, `env:esp32` RAM 56292 B / 17.2 %, and the decision not to narrow it
is recorded with the numbers in batch E §7 rather than left implied. The clamp
verdict this section called console-only is protocol now: `E,<t>,19,<mask>`.

### Round D — the last five review findings, and one measured premise that was wrong

Batches Round A, Round B and
Round C closed the safety findings. This one closes the
remaining five items from that review's "code findings, no new rigging" list.
Every number below came off the controller or out of the repo's own logs, and
where a review claim did not survive checking, that is said with the evidence.

Bench state for the whole batch: controller on `/dev/ttyUSB0` (identified with
`tools/port_id.py` — two identical CP2102s are attached, the handset bridge is
`ttyUSB1`), pack unplugged (`vbat` ≈ 1.56 V, `batlow=1`), cells uncalibrated at
first boot, LPS28DFW depth chip reading.

---

#### 1. The 3 s task watchdog — measured at last, and the review's mechanism was wrong

**What the review said.** `esp_task_wdt_init(3, true)` is a 3 s timeout, `worst=`
had been "observed at 3254 ms", and `CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU0`
means the CPU0 idle task is subscribed and can be the thing that trips — with the
pinned priorities making that more likely, not less.

**What was true, and what had never been checked.** Nobody had measured the
stall→panic interval, and the one fixture that looks like it would —
`TEST_SENSOR_STALL` — deliberately calls `esp_task_wdt_reset()` while stalled,
because it grades the *supervisor*. A watchdog cannot be measured by a fixture
that keeps it fed. So two bench-only envs went into `platformio.ini`:

| env | what it changes | what it answers |
|---|---|---|
| `env:esp32_twdtmeasure` | SensorTask stalls at t=8 s **without** feeding TWDT; hud/control/uart2 are not subscribed; the supervisor's heartbeat reboot is compiled out | how long a stall takes to expire, with no other subscription in the way |
| `env:esp32_twdtmask` | same stall, **every** subscription kept | whether a healthy neighbour's feed re-arms the one hardware timer and hides the stalled task |

Both builds print the interval themselves. The `E (<ms>)` stamp ESP_LOG puts on
the panic line is **not** on the same epoch as `millis()` or
`esp_timer_get_time()` in this build — the first version of the probe subtracted
them and reported 14 s for a 3 s gap. So the probe records the expiry inside
`esp_task_wdt_isr_user_handler()` (the hook the SDK calls from `task_wdt_isr`)
into a `.noinit` record — the same trick the supervisor's fault record uses —
and the next boot prints the difference, measured on one clock on the board:

```
10:39:50.958 TWDTPROBE: sensor stalled at espMs=8006 (last fed millis=7995, that loop started 11 ms ago), sensor is the ONLY TWDT subscription: expect a task_wdt expiry
10:39:53.962 E (22347) task_wdt: Task watchdog got triggered. The following tasks did not reset the watchdog in time:
10:39:53.962 E (22347) task_wdt:  - sensor (CPU 0)
10:39:53.962 E (22347) task_wdt: Tasks currently running:
10:39:53.962 E (22347) task_wdt: CPU 0: IDLE0
10:39:53.962 E (22347) task_wdt: CPU 1: IDLE1
10:39:53.962 E (22347) task_wdt: Aborting.
10:39:53.962 abort() was called at PC 0x400fc830 on core 0
10:39:54.963 reset reason: TASK_WDT
10:39:54.963 TWDTPROBE: task_wdt expired 3061 ms after the last fed loop (stall->expiry interval, one clock, measured on the board)
```

Four boots, two builds (`logs/twdt_measure_1.log`, `logs/twdt_mask_1.log`):

| build | subscriptions | stall → expiry |
|---|---|---|
| `esp32_twdtmeasure` | SensorTask only | **3061 ms**, **3011 ms** |
| `esp32_twdtmask` | sensor, hud, control, uart2 | **3059 ms**, **3019 ms** |

Two results, and the second one is the useful one:

* **The timeout is 3 s plus the console dump.** ~3011–3061 ms against the 3000 ms
  `esp_task_wdt_init` asks for. Stage 3 (the `RESET_SYSTEM` stage at 2× the
  timeout) never fired: the reset reason is `TASK_WDT`, not `WDT`, and the next
  boot is forced into SAFE — which is the chain the review predicted, now seen
  four times rather than argued.
* **A neighbour's feed does not mask a stalled task.** Keeping all four
  subscriptions alive changed the interval by tens of milliseconds, not by
  seconds. `esp_task_wdt_reset()` sets the bit of the task that called it; the ISR
  runs on the timer's own period and names the subscriptions whose bits were not
  set — which is exactly what the dump shows (only `sensor` missed, while both idle
  tasks were running). The naive worry was that hud/control/uart2 would re-arm the
  countdown on the sensor task's behalf; they only account for themselves. That
  dump is the diagnostic the review asked the watchdog to provide, working.

**What the review got wrong.** No idle task is subscribed in this build. Not
"subscribed but not the one you'd expect" — subscribed at all:

* the SDK this env compiles against
  (`framework-arduinoespressif32@3.20017…/tools/sdk/esp32/qio_qspi/include/sdkconfig.h:343-346`)
  sets `CONFIG_ESP_TASK_WDT 1`, `..._PANIC 1`, `..._TIMEOUT_S 5` and
  `..._CHECK_IDLE_TASK_CPU0 1`, and does **not** define `CONFIG_ESP_TASK_WDT_INIT`;
* disassembling the linked image, `esp_task_wdt_init` (0x400fc840..0x400fc957)
  calls `esp_intr_alloc` and `periph_module_enable` — no
  `xTaskGetIdleTaskHandleForCPU` (0x4008deec), no `esp_task_wdt_add`. The
  idle-hook machinery exists, but `esp_task_wdt_add` reaches it only when the
  handle passed *in* is an idle handle, and every registration in `src/` passes
  `NULL` for a real task.

Batch A's own comment was also too strong, and is corrected in the source: it
claimed no SDK archive references `esp_task_wdt_init`. `libfreertos.a`'s
`port_common.c.obj` does (as an undefined symbol). What is true, and what
matters, is that the linked image has exactly **one** call site, inside
`setup()` — checked by disassembling `firmware.elf` and searching for calls to
the symbol. So whatever the SDK's 5 s says, the timeout in force is the one this
firmware passes, and a review premised on "the idle task trips it when a pinned
task hogs a core" described a mechanism this firmware does not have.

**The 3254 ms figure has no source here.** Every `worst=` sample this repo keeps
— 639 of them, across every acceptance and soak log under `logs/` — tops out at
**505 ms** (`logs/accept_20261127_122109_watch.log`, this batch's own acceptance
run; the previous maximum was 457 ms in `logs/accept_20261126_190333_watch.log`).
The 3 s watchdog has ~2.5 s of margin against the slowest control cycle ever
recorded on this bench, not −0.25 s. The review's number may have come from a
board or a build outside this tree; nothing in this repo supports it, so it is
treated as unmeasured rather than as a finding.

**What was loaded, and what that bought.** `tools/web_storm.py` is new: it floods
the HTTP surface the dashboard actually uses (`/`, `/style.css`, `/app.js`,
`/surface.csv`, `/dive/N.csv` — the `.csv` routes are LittleFS reads on the same
flash the dive log writes to) while reading the console, so the firmware's own
`worst=` is collected *during* the load. Four configurations, two passes each,
25 s windows (the second sweep: `logs/storm_final_c4.log`, `..._c8.log`, `..._c16.log`,
`..._c24.log`; the first sweep at the same settings was overwritten by it, and its
client-side numbers are quoted below as observations). The numbers taken off the
controller's own heartbeat:

| clients | half-open held | max `worst=` | max HB gap | `cfggen=` | fatals |
|---|---|---|---|---|---|
| 4 | 0 | 4–6 ms | ~5.0 s | 3/3 unchanged | none |
| 8 | 0 | 4–9 ms | ~5.0 s | 3/3 unchanged | none |
| 16 | 0 | 4 ms | ~5.0 s | 3/3 unchanged | none |
| 24 | 120 | 4–8 ms | ~5.0 s | 3/3 unchanged | none |

The control cycle did not move: **`worst=` never left single digits**, the HB beat
kept arriving about every 5 s, and no panic, reset or SAFE entry appeared in any
pass. AsyncTCP and the WiFi driver are pinned to core 0, the control chain owns
core 1, and the network work never reached the cycle-to-cycle span the watchdog
measures. That is the premise measured rather than argued.

The client-side counts are reported without being credited to the controller, and
the reason is worth stating: the same 8-client setting answered 101 requests
(60×200, 23×404, 10×503, 8×302, 636 KB) in one pass and **nothing** in the next,
with 38 connects timing out. A spread that large is the 2.4 GHz link and the bench
PC's own association, not the board — an earlier run caught NetworkManager keeping
`ESP-CCR-3828` "activated" while ARP for 192.168.4.1 went `INCOMPLETE`. So the tool
prints every outcome including the errno of each failed connect, and grades the
answer count only against `--min-ok` (whose default assumes a wired link), while
the safety claim rests on the board-side columns above.

> *(2026-11-28, annotation on the record above.)* That 101/0 spread was partly the tool,
> not the link: the version that produced it bounded each client's read by the whole
> window and refused to count an answer that was followed by silence, so "N clients" was
> N requests and a keep-alive answer was tallied as a read timeout. The numbers in this
> paragraph are what that code printed and are kept as printed; §1 P3's 2026-11-28 table
> and docs/REVIEW.md §5 have the corrected instrument and its counts.

One client-side answer that *is* the controller's: 10 of those 101 were
`503 "no memory for export"` (`web_server.cpp:307` — re-pointed 2026-11-28: this sentence
was written when the refusal sat at `:288`, and the dive-lock change in `6a83dd9` pushed
it down; the surface-CSV route's identical refusal is `:339`) — the web layer refusing to
build an export it cannot hold in RAM, which is the designed degradation and now
has a bench observation behind it. It has been seen under load since: 6 of 62 answers in
`logs/storm_twotransport_20261128_c8c.log`, which is what queued §1 P12.

What the storm does *not* cover, said plainly: the board was at the surface (no
dive, so no dive rows were being written while the exports were read), and the
flood is HTTP-only — the live telemetry stream is a WebSocket this tool does not
speak. Flash contention *during a dive*, with exports running, is still unmeasured;
the `--expect-depth` leg needs a thumb on the pressure sensor and is the natural
next step for that number.

The tool also refuses the easiest false pass: it polls with a real `GET` until the
server answers (a bare TCP connect is not enough — while the box is saturated its
listener still completes SYNs and sends nothing), can re-join the access point with
`--nmcli-profile`, measures how long the listener takes to answer again after the
window, and fails the run if the flood never reached the controller. A load test
that quietly loads nothing is the easiest false PASS there is.

`tools/hw_accept.py` now quotes the measured expiry in the `worst=` check, so the
margin sits next to the threshold instead of in a comment:

```
[PASS] worst= cycle margin <= 800 ms (worst 505, reboot budget 1500, measured TWDT expiry 3011..3061 ms)
```

**Deliberately not done:** raising the timeout to 5 s. That would have made the
finding disappear on paper by trading a measured 3 s detection of a wedged
control task for a 5 s one, on a machine that injects oxygen, to fix a margin
that the measurements above put at ~2.5 s.

---

#### 2. Flag labels — one fault, one name, in all four places that name it

Finding M-3 (bit 6 labelled `SENSOR` on a cell-proof failure) had been fixed by
hand-editing three files, which re-breaks the next time one of them is touched.

The projection is now **one function**: `src/comms/flags.h` →
`comms::flagsFromAlarmWord(alarmBits, proofFail)`, called by both transports —
`UartLink::emitT` for the pushed `T,` stream and `cmd_router`'s `telemetryFlags`
for `GET T` and the web. It used to be two inline copies with the same body on
two files, which is how the original defect happened: `CNS_HIGH` was dropped by
*both* under a comment that believed the bits 3/6/7/9 aggregate covered it, and
fixing one copy would have been invisible on the bench.

`test/test_flaglabels/` (new, 5 cases) grades the **agreement**, not the wording:

| case | what it reddens on |
|---|---|
| flashed page vs source page | `data/index.html`'s `FLAGNAMES` differs from `src/comms/web_page.h`'s — someone forgot `tools/sync_webdata.py` |
| one pill per published bit | a pill whose label doesn't contain its bit's keyword (bit 6 = `proof`), or two pills sharing a name |
| §4 publishes bits 0..7 once each | the spec's FLAGS table missing / duplicating / reordering a row |
| every alarm condition lands where the docs say | an alarm-word bit dropped, doubled, or projected to a row that no longer names it (all four aggregate members named individually) |
| nothing invented | an empty alarm word lighting a pill, or a bit set outside the published byte |

Verified by mutation, in both directions:

```
pill 6 renamed back to "SENSOR FAIL":
  the flashed page's pill names differ from the source page's: regenerate data/index.html …  FAILED
  pill 6 is labelled "SENSOR FAIL" and does not name the fault §4 publishes for bit 6       FAILED
§4's bit-3 row shortened so it stops naming stuck-open and hypoxia:
  BIT_STUCK_OPEN projects to FLAGS bit 3, whose §4 row never says "stuck"                   FAILED
```

`test/test_uartlink` also gained `test_every_published_flag_bit_is_reachable_and_names_exactly_one_fault`:
every published bit reached by name, exactly one bit per condition, alarm bits
3/6/7/9 collapsing to wire bit 3, CNS to bit 7, cell proof to bit 6, the union
coming to `0xFF`, and `0xFFFF` + proof still never setting a bit outside the byte.

One stale comment fell out of the same pass: `handset/handset_link.h`'s
`UNSETTLED` said "the spread band" where the code uses per-window **stability**
bands (`spread` is the `CALAIR,` reply's own field — a different quantity, and the
sentence that first explained it confused the two).

---

#### 3. Dive-log rounding — the stored count and the printed digits share one rule

`continuity.cpp` stored tissue and CNS with hand-written `* SCALE + 0.5`, while
the row formatter printed through `numfmt` and `printf` rounds half-to-even on
floats. A disagreement in the last stored unit, for exact ties only — and
`test_numfmt`'s own comment claimed no production file hand-rolls the pattern,
because its anchor scan listed three files and `continuity.cpp` was not one of
them. **The rule was right; the file list was the weak half**, so the scan now
covers `src/log/continuity.cpp` too.

Continuity now calls `numfmt::scaled()` / `numfmt::narrow<int32_t>()`, and the
scale factors and the decimals are one pair in the header
(`CONT_TISSUE_DECIMALS`, `CONT_CNS_DECIMALS`, `contPow10()` with `static_assert`s
pinning that the literal scale equals `10**decimals`). New cases assert both
halves of the claim — the stored count, and that the stored count prints as the
formatted value: `0.03125 bar → 312` (not 313), `0.09375 → 938`, `1.23456 →
12346`, CNS `0.25 % → 2`, `0.75 % → 8`, `42.7 → 427`, and
`fixed(v,d) == fixedScaled(stored,d)` in every case. CNS is also range-checked on
the **float before** scaling, because `numfmt::scaled(NaN)` returns 0 and 0 % is
a legal CNS — a NaN would otherwise have been stored as a plausible zero.

Restoring either `+ 0.5` turns it red, both the behaviour and the scan:

```
test_stored_values_go_through_the_helper: src/log/continuity.cpp:146 scales or rounds by hand (+ 0.5); go through numfmt::scaled  FAILED
test_an_exact_tissue_tie_goes_to_the_even_side_like_the_printed_digits: Expected 312 Was 313 …                                FAILED
test_an_exact_cns_tie_goes_to_the_even_side_like_the_printed_digits: Expected 2 Was 3 …                                         FAILED
```

No record-version bump: the layout is unchanged, only the arithmetic, so records
written before this still read. This is the item that changes stored bytes, so it
is its own commit.

---

#### 4. Config generation — a third publisher is refused, and the skew is a number on HB

Batch C's rule ("the settings path is the only mid-flight writer") lived only in
a comment. `test_configbox` now counts `configPublish(` call sites across the
source and fails with three, with a message that says what a new writer must do
instead — read the published generation, apply onto that copy, publish the
result:

```
test_only_the_boot_and_the_settings_path_publish: Expected 2 Was 3. the number of configPublish call sites moved: the single-writer rule is the box's contract   FAILED
```

For the skew itself, HB gained `cfggen=<published>/<chain>` — appended after
`contskip=`, per the append-only rule:

```
HB st=0 … stk=2176 u2stk=3864 worst=5 logskip=0 surfskip=0 contskip=0 cfggen=1/1
```

Equal means the chain is running exactly what the last `SET` produced. One apart
is normal and bounded — a `SET` lands between ControlTask's read and the solenoid
pin fuse of the next cycle. Two behind means a control cycle stopped reading,
which is the failure the supervisor reboots for, now visible a beat earlier. The
chain half comes from the *same* `configRead` that carried the values
(`configRead(cfg, &gen)`), never from a later `configGeneration()` call — that
would report what the settings path published *by now*, the same half-pair
problem the box exists to remove. `configRead(Config*, uint32_t*)` is the
overload that keeps them together, and a test pins that pair, the call-site
count, and the fact that `cfggen=` sits after `contskip=`.

`hw_accept.py` grades it on the wire — field present, chain never ahead, chain at
most one behind — with four lying-capture cases in `--selftest` (missing field;
one behind is normal; two behind; chain ahead of published). On the flashed
board:

```
[PASS] cfggen= chain never ahead of published (worst 0)
[PASS] cfggen= chain at most one generation behind (worst 0)
```

Mutations: dropping the `g_chainCfgGen = cfgGen` assignment reddens
`controlTask no longer records which generation it applied`; adding a third
publisher to `session_wiring.cpp` reddens the count check.

---

#### 5. The design's mock wire lines are graded as wire lines

`design/handset-screen/screens/*.svg` is 41 panels, each publishing the protocol
lines it depicts inside its `<desc>`. Those lines were typed by hand from the
spec, and a hand-typed wire literal rots in three ways that all look fine on
screen: it stops parsing (the `T,` battery field, the `L,` fourth field and the
`DIVE,` v3 date all moved during 2026); it becomes impossible (a `FLAGS0x80`
beside a 12 % CNS gauge); or it contradicts the firmware's projection (an `E,`
alarm row naming a fault the panel's own FLAGS byte leaves clear).

`test/test_designwire` (new, 5 cases) reads every panel's `<desc>`, decodes
entities, splits the payload, and feeds each protocol line to
`handset/handset_link.h` — the same client library the conformance suite grades —
then checks the parsed values against the firmware's own rules. Measured on the
tree: **82 protocol lines across the 41 panels**, all parsing, with a per-prefix
floor (10 `T,`, 10 `D,`, 5 `E,`, 5 `CALAIR,`, 8 `TIME,` …) so the suite cannot
pass by finding nothing.

| case | rule |
|---|---|
| every line parses on the client library | grammar drift, caught by the parser a real handset uses |
| the `M,` totals row matches the spec template | the panel's column count vs the count `docs/HANDSET_PROTOCOL.md` publishes |
| `T,` field shapes | 10 fields, depth 2 decimals, ppO2/cells/setpoint 3, battery 2, MODE in STANDBY/AUTO/MANUAL/SAFE |
| panels describe reachable states | every FLAGS byte is producible by `comms::flagsFromAlarmWord`; a panel lighting the CNS bit must show CNS ≥ `CNS_ALARM_PCT`; every `E,` alarm row must be visible in that panel's FLAGS byte |
| the design invents no commands | the retired `PULSE` verb must not appear; `CAL O2` must be drawn answering `ERR not implemented` |

The design's bit-7 caveat (§6 of the design sheet) is now *executed* rather than
asserted in prose: `alarm-cns-high.svg`'s `FLAGS0x80` is checked against the
projection and against the deco row printed beside it. That closes the open
question the earlier docs-only commit left: the protocol in use carries bit 7,
`CNS_ALARM_PCT` is 80.0, and `test_uartlink` / `test_router` pin the byte
(`0x80`, `0x08`, `0x88`, `0xC0`, and `GET T` = `0x80`).

What the suite enforces is a count, not a feeling: a per-prefix floor (14 `T,` and
13 `D,` mocks, 15 `TIME,`, 10 `E,` alarm rows, 6 `CALAIR,`, 6 `K,` schema rows, 4
`DS,`, 3 each of `L,`/`PRE,`/`WIFI,`, 2 `PROOF,`, 1 `CELLS,`, 1 `DIVE,`, 1 `M,`)
so it cannot pass by finding nothing.

The scan lesson from item 2 applies here too and is worth repeating because it
nearly cost a day: the first version of the **`test_flaglabels`** §4-table scanner
hung forever — it advanced to the newline it had just consumed instead of past it,
so a 600 s timeout was what exposed it. That is the same family of fault as the
`test_configbox` scan matching a comment about a rule instead of the rule: an
anchor satisfied by the wrong thing. Every scan in this batch therefore asserts a
minimum count of what it actually graded.

---

#### Verification, Round D

| step | result |
|---|---|
| native suite | **429 cases, 429 passed** across 33 suites (33 directories in `test/`, all built) |
| `esp32`, `esp32_stalltest`, `esp32_twdtmeasure`, `esp32_twdtmask` | SUCCESS, no new warnings from the touched sources |
| flashing image (`env:esp32`) → controller | `pio run -e esp32 -t upload --upload-port /dev/ttyUSB0`; boot `reset reason: POWERON`, mode CTRL, `TWDT: 3 s timeout, panic on (registered: sensor, hud, control, uart2)`, `[CELLS UNCALIBRATED: run CAL AIR]`, no `rst:0xc` |
| full acceptance, `--expect-web --handset /dev/ttyUSB1 --cal-air` | **0 failures**, against the image built from this tree (boot banner names all four TWDT subscriptions and `cfggen=` on HB). Over its 30 HB beats: `worst=` max 505 ms, `u2stk=` floor 3096 B, `cfggen=` 1/1 → 2/2 → 3/3 through the run's three SETs, never a generation skewed. `logs/accept_20261127_122109_*.log` |
| `stk=` headroom | 512 B — the graded floor exactly, hit during the `CAL AIR` leg. It passes, and the number sits exactly on the line rather than comfortably above it; that is recorded here rather than rounded away |
| the review's claim, measured | stall → TWDT expiry **3061 / 3011 ms** (sensor only) and **3059 / 3019 ms** (all four tasks subscribed); panic text names `sensor (CPU 0)`; `abort() was called at PC 0x400fc830 on core 0`; next boot `reset reason: TASK_WDT` → SAFE. `logs/twdt_measure_1.log`, `logs/twdt_mask_1.log` |
| the review's CPU0-idle mechanism | **absent in this build** — `esp_task_wdt_init` in the linked image references neither `xTaskGetIdleTaskHandleForCPU` nor `esp_task_wdt_add`; batch A's "no archive references `esp_task_wdt_init`" was too strong (`libfreertos.a`'s `port_common.c.obj` does) and is corrected in the comment, alongside the fact that the linked image has one call site, in `setup()` |
| the 3254 ms figure | no support in this tree: 639 `worst=` samples across `logs/`, maximum **505 ms** — and that maximum is this batch's own run, 295 ms below the graded 800 ms line and ~2.5 s below the measured watchdog expiry |
| web load (`tools/web_storm.py`, 4/8/16/24 clients, 24+120 with half-open held, 25 s windows, two passes each) | board-side: `worst=` stayed at **4–9 ms**, HB gap ~5.0 s, `cfggen=` unmoved, no panic/reset/SAFE in any pass. Client-side counts vary from 101 answered requests (636 KB, 10 of them honest `503 "no memory for export"`) to zero at the same setting, so they are reported, not credited to the board. `logs/storm_final_c*.log`. Not covered: exports while a dive is writing rows, and the WebSocket stream |
| the storm's own first runs | found the PC believing it was joined while ARP was `INCOMPLETE` → 0 replies, and a connect-only preflight that called that "reached". The tool now polls with a real `GET`, can re-join via `--nmcli-profile`, times how long the listener takes to answer again, and fails loudly when the flood never reached the controller |
| mutations | continuity `+0.5` restored → 3 failed; pill 6 renamed → 2 failed; §4 bit-3 row shortened → 1 failed; `g_chainCfgGen` assignment dropped → 1 failed; third `configPublish` added → `Expected 2 Was 3`; design panel's `FLAGS0x80` → `FLAGS0x10` → "shows an alarm event for alarm bit 8 while its T, line leaves the matching FLAGS bit clear"; `CAL O2 → ERR not implemented` changed to a success → refused; `M,` row loses a column → `Expected 15 Was 14`; `T,` field 2 to 2 decimals → `Expected 3 Was 2`; `hw_accept.py --selftest` → 0 failures with the four new `cfggen=` lies among the lying captures |
| board left in | the `env:esp32` shipping image, verified by boot banner rather than assumed — both probe builds stall on purpose and must never be the image an acceptance run starts from. Bench state after the run: cells **calibrated** (the run's `CAL AIR` committed, `cal air: OK raw cell0=1546 cell1=1556 cell2=1580`, surface record 193), pack still unplugged (`vbat=1.56`, `batlow=1`) |

#### Still open then — superseded by §1; kept as the 2026-11-27 snapshot

- Flash contention **during a dive**: exports read while the dive log writes, with
  the depth sensor squeezed, is the unmeasured case behind the review's slow-cycle
  worry. `worst=` peaked at 8 ms at the surface, so the margin question is now
  about that configuration specifically. **Partly closed by
  Round E §3:** `LOG EXPORT` is refused mid-dive
  (`ERR export locked in dive`), so the handset path cannot contend at all; the
  web's `/dive/N.csv` deliberately still can, and remains the unmeasured case.
- `worst=` is graded against 800 ms; the measured watchdog expiry (3011..3061 ms)
  and the supervisor's 1500 ms budget are printed beside it, but nothing yet
  *stress-tests* the control cycle toward those numbers on purpose.
- The `CAL O2` / `CAL DEPTH` sequencers are still `ERR not implemented`;
  `cal::O2Sequencer` is host-tested and still never instantiated, and
  `test_designwire` now pins that the design shows the refusal, not a success.
- C3 bench items unchanged: MS5837 swap/potting, battery measurement, mechanical
  solenoid inhibit, fails-closed rig.
- The handset UI itself is still unimplemented: the design is a handoff, and the
  example handset board has never been flashed.

### Round E — Round D's "still open" list, and one fix that was itself a bug

Batches Round A, Round B,
Round C and Round D left seven
named loose ends. All seven are dealt with here: six are closed with a witness, the
seventh (the config box's 284-byte payload) is measured and deliberately left alone,
with the reason written down. Two of the seven turned out to be bigger than the
review thought: item 4's earlier fix was wrong in a second way, and item 5's claim
cannot be witnessed on this host at all — both are reported with the measurement
rather than smoothed over.

Bench state for the whole batch: controller on `/dev/ttyUSB0`, handset bridge on
`/dev/ttyUSB1` (ports named with `tools/port_id.py` — two identical CP2102s), pack
**unplugged** (`vbat` 1.56 V, `batlow=1`), cells calibrated, LPS28DFW depth chip.
Nothing was flashed without `--upload-port /dev/ttyUSB0`, and no pio build ran while
a bench reader held a port.

| commit | item |
|---|---|
| `e0c3b25` | 6 — dead `DiveStore::exportRaw` removed |
| `2521df3` | 4 — the warm-up gate latches; the clock arithmetic it replaced was wrong twice |
| `12fdba5` | 3 — `LOG EXPORT` is dive-locked |
| `acedcf3` | 1 — the settings clamp verdict is protocol: `E,<t>,19,<mask>` |
| `6caf839` | 2 — event-driven dive rows report real injections |
| `9e83d82` | 5 — `env:native_o2`, and the measured answer about the seqlock fences |
| `2ba5757` | 1 — the clamp verdict's handset-side test and acceptance-matrix leg |

---

#### 1. The clamp verdict became a protocol event, not a console line

**What was open** (batch A's open list, item 2, restated by batch C §6): the
settings applier enforced an ordering and the wire said nothing. `SET GF_LOW=90`
answered `OK SET GF_LOW`, `GET GF_LOW` went on answering **90**, and the chain ran
**85**. The only trace of the clamp was `settings: CLAMPED GF_ORDER …` on the
console, which nobody keeps.

**What landed.** A new `E,` id, **19 `EVT_SETTINGS_CLAMPED`**, whose `value` is the
applier's `comms::ApplyClamp` bitmask — 1 ALLO_HIGH, 2 CUTOFF, 4 PULSE_MS, 8 DUTY,
16 SP_ORDER, 32 GF_ORDER, 64 BAND_ORDER — documented in §4's table and §6. Ids 11
and 12 stay what they always were (the cell-proof setpoint clamp); nothing was
renumbered, the new id was appended, `T,`/`HB` field order untouched, FLAGS bits
untouched. That is the append-only rule doing its job: a 2026-11-24 handset parser
(`handset_link.h parseEvent`) is id-agnostic and needed no change at all.

The publishing path is the part worth recording. The event ring is **SPSC**: only
ControlTask may push. The clamp happens on the command task, inside `hookSettings`.
So the command task never touches the ring — it latches
`std::atomic<uint16_t> g_clampPending` with `fetch_or`, and ControlTask drains it
with `exchange(0)` inside its existing staged `beginTx`/`commitTx` block and calls
`bridge::publishClampVerdict`. Boot-time clamping in `setup()` feeds the same latch,
so a settings blob that arrives clamped is reported the same way. A `SET` that
clamped nothing publishes nothing — same rule the CAL AIR progress rows follow, and
for the same reason: a row per SET would bury the dive in rows for a fact that did
not happen.

**Witnessed both directions.**

* `test/test_uartlink/test_uart_link.cpp` (`2ba5757`): mask 0 publishes no row; mask
  0x20 arrives as id 19 with value 0x20 at the right `t_s`; a multi-bit mask (0x21)
  arrives intact (dropping a bit would name one enforced ordering and hide another,
  and the diver would fix half the pair); the row reaches the handset downlink as
  `E,7,19,32` and drags a snapshot row into the dive file beside it.
* `hw_accept.py`: the surface matrix sends `SET GF_LOW=90` (the GF keys are
  dive-locked, and a refused SET clamps nothing, so this has to be at the surface),
  expects `OK`, then `GET GF_LOW` → **90** — the gap itself, proved on the wire,
  because the chain is running 85 — and `grade_stream` then demands **exactly one**
  `E,<t>,19,<mask>` naming GF_ORDER alone. Zero rows means the verdict is
  console-only again; two means something publishes for SETs that needed no clamp; a
  wrong mask names an ordering that was never enforced. Five lying captures in
  `--selftest` (missing row, doubled row, SP_ORDER instead of GF_ORDER, GF_ORDER
  plus an invented bit, honest stream): **131 cases, 0 failures**.
* Hardware, the same day: `logs/accept_20261127_151848_*.log` —
  `~ [26.55s] settings: CLAMPED GF_ORDER — ordering enforced over what was set` on
  the console and
  `[PASS] the clamp verdict arrived unprompted as E,<t>,19,<mask>` /
  `[PASS] the clamp row names GF_ORDER and nothing else` on the handset link.
* `web_page.h eventName()` decodes the mask for the surface page, and
  `data/index.html` was regenerated with `tools/sync_webdata.py`, so the two label
  lists batch A's open item 5 warns about stayed in step.

#### 2. `pulses` in an event-driven dive row stopped being a hard-wired zero

**What was open.** Every event-driven `S,` row has recorded `0` in its `pulses`
column since that column existed. Not "no injections at this moment" — the value
was never computed. `Telemetry::pulsesWindow` was declared, read by the capture, and
written by nobody, while the 30 s grid rows beside it carried real windows. §9 has
always told a reader not to sum the column across row kinds; the zeros did not save
a reader either, because they looked like measurements.

**What landed.** One pulse base, owned by the task that counts:

* ControlTask publishes `pulsesWindow = pulseCount() - lastPulseBase` **every**
  cycle, next to the total it already published (the field widened to `uint32_t`).
  `lastPulseBase` still advances in exactly one place — the 30 s grid block — and the
  publisher statics moved above the scalar block so it can read them without moving
  the base;
* `captureEdge` copies both scalars into `EdgeSnap::pulsesNow/Prev`, one instant,
  like every other number in the capture, so eight edges drained together still
  describe one control cycle and one injection window;
* `hookAppendSnap` passes them to rowfill. Grid and event rows now subtract the same
  base, which means their windows **OVERLAP by design** — an event row reports the
  span the following grid row also covers. §9 was rewritten to say that out loud with
  the one rule that keeps a reader honest: the dive's total is `M,`'s pulses, never a
  column sum. A single window larger than the total remains the case that cannot
  happen if both kinds read one base.

`row_format` stays 3 and `DIVE_VERSION` stays 3: the column set and the on-flash
record layout did not move. One column's value stopped being a placeholder, and §9
records the date that happened — the only thing a reader of an old dive file needs.

**Witnessed, and then a hole found in the witness.**

* `test/test_uartlink`'s drain-batch coherence test pins the capture's pulse pair: a
  row of one batch that captured a later count fails, and a moved window base fails.
  The values are pinned too — total 120, base 113, read back off the published
  scalars.
* `hw_accept.py`'s dive-file grader now parses every window, rejects a wall of zeros
  beside a non-zero total, and rejects any window over `M,`'s total. Two new lying
  captures in `--selftest` — the honest dive with every window zeroed, and an event
  row claiming 40 of 16 — each fail; the honest corpus stays green.
* **The live half was vacuous, and saying so is the finding.** In
  `logs/accept_20261127_151848_*`, the dive the acceptance run drove never injected:
  `M,` total **0**, every `S,` window **0**, `HB` `pulses=0` across the run. So those
  three checks passed without witnessing anything — a wall of zeros cannot tell a
  placeholder from a measurement. The reason is a gate worth remembering: the
  injector only ever wants a pulse in **AUTO** (`control/injector.cpp`), AUTO is
  locked out until PREDIVE PASSes, and PREDIVE's BATTERY step refuses below
  `vbatMin` = 10.5 V (`control/predive.h`). With the pack unplugged
  (`vbat=1.56`, `batlow=1`) **no injecting dive is reachable at all** — verified on
  the wire: `AUTO` → `ERR predive required`. So the grader now prints an explicit
  note when `M,` total is 0 instead of letting a PASS imply a witness, and
  `tools/pulse_witness.py` drives the injecting dive properly — reads `vbat` off
  `T,`/`HB`, refuses with exit 2 and the pack explanation (run and confirmed:
  `power: vbat=1.56 V … an injecting dive is unreachable here`), otherwise grades the
  export with `hw_accept`'s own `grade_dive_file` rather than a second copy of the
  arithmetic. **The non-vacuous witness is still owed**: it needs the pack connected,
  and that is listed under Still open.

#### 3. `LOG EXPORT` is dive-locked

**What was open.** `LOG EXPORT` read a flash file while the live dive file was being
written to the same flash, mid-dive — the slow-cycle worry batch D's acceptance
table had measured at the surface only (`worst=` 4–9 ms at the surface under a web
storm, exports during a dive explicitly listed as not covered).

**What landed.** `cmd_router.cpp` refuses it while a dive is open:
`ERR export locked in dive`. `LOG LIST` deliberately stays open — it is a bounded
scan of the index, it does not read a dive's contents, and a diver needs to see what
is stored. The web's `/dive/N.csv` is deliberately **not** locked: `async_tcp` is
unregistered from the watchdog by design, the export path there already returns
`503 "no memory for export"` under load, and locking it would take the surface's one
way to fetch a dive away from the diver's own client. That divergence — handset
refuses, web does not — is stated in §2 and §5 of `docs/HANDSET_PROTOCOL.md` rather
than left for a reader to discover.

**Witnessed both directions.** `test/test_router`: a mid-dive `LOG EXPORT` expects
the refusal line; removing the lock line from `cmd_router.cpp` gives exactly 1
failure, restoring it gives green. On hardware, mid-dive in the acceptance matrix:

```
[PASS] LOG EXPORT 1: want ^ERR export locked in dive, got ERR export locked in dive
       — no export mid-dive: the flash belongs to the live dive file
```

#### 4. The warm-up gate: batch A's fix was wrong, and wrong twice

**What was open** (batch A's open list, item 4): "CAL AIR warm-up arithmetic lives
in `main.cpp` with no native coverage. An extraction into `src/util/warmup.h` was
implemented but did not survive concurrent edits."

**What was actually there was worse than untested.** Batch A's extraction computed
the remaining time as a **signed difference** — roughly `int32_t(120000 - now)`. That
is correct for 24.9 days and then wraps: past `millis()` ≈ 2³¹, the expression turns
**positive** again, so `warmupLeft` looked nonzero, the gate refused a calibration
forever, and `warmup_left_s` printed a number that had no relation to the 120 s
window. On a dive controller that boots, dives, and is left powered for weeks, that
is a real date, not a corner case. The bug had never been seen because the bench
reboots every flash.

**What landed.** No clock arithmetic in the refusal path at all: `util::WarmupGate`
latches. `update()` is called once per ControlTask cycle with `now`; the gate opens
when it has *seen* `now` pass its own start, and the refusal path only asks
`elapsed()` / `remainingSeconds()`. A counter that only ever compares a monotonic
clock against a latched start cannot wrap into a lie.

**Witnessed, including the two wrong forms.** `test/test_warmup` pins the old
arithmetic's failure shape (the plain subtraction and an off-by-one variant both fail
as tests, so a future "cleanup" back to subtraction is caught), pins the latched
gate's open/closed edges, and anchors a **scan** that bans comparing a warm-up window
against `millis()` inside `src/main.cpp` — the same class of anchor batch D's item 2
lesson is about: a scan must assert a minimum count of what it actually graded, or it
passes by matching nothing.

#### 5. The seqlock fences: an `-O2` gate now exists, and it says the claim is unprovable here

**What was open** (batch A's m-4 residual, its open list item 3): the fences around
the `deco/view.h` seqlock were called load-bearing, and "x86 `-O0` never reorders",
so no gate could see them.

**What landed.** `env:native_o2` in `platformio.ini`: `env:native` with `-O2` added,
flags interpolated so the only variable is the optimization level, all 34 suites.
The comment in the file carries the measurement. Measured on this tree, today, on
x86-64 with the host GCC:

| run | result |
|---|---|
| baseline, both levels | **437/437 at `-O0`, 437/437 at `-O2`** (874 together, same tree, same day) |
| both fences commented out in `src/deco/view.h` | **874/874 still green** — `-O0` and `-O2` both |
| fences restored | `git diff src/deco/view.h` empty; 437/437 at `-O2` again |

So the gate has **no teeth against fence removal on x86-64**, which is m-4's own
reading confirmed rather than dodged: `fetch_add(acq_rel)` lowers to `lock xadd` — a
full hardware barrier — and this compiler does not sink plain loads and stores across
an atomic RMW. No host run can demonstrate those fences are load-bearing.

What the target actually does with them **is** visible, and it is the other half of
the answer. `tools/fence_probe.cpp` is a checked-in probe: the same seqlock pattern
as shipped, the same pattern with each fence removed, and the sequence reads relaxed.
`tools/fence_probe_report.py` builds it with the toolchain `env:esp32` links with
(**xtensa-esp-elf-g++ 14.2.0**, crosstool-NG esp-14.2.0_20260121), disassembles it,
and counts `memw` — Xtensa's memory barrier — into
`logs/m4_fence_probe_20261127_disasm.txt`:

| function | `memw` count |
|---|---|
| probe: publish with the release fence | 3 |
| probe: same, release fence removed | 2 |
| probe: read with the acquire fence | 4 |
| probe: same, acquire fence removed | 3 |
| `publishView` as compiled into the shipping `firmware.elf` | 3 |
| `viewSnapshot` as compiled into the shipping `firmware.elf` | 5 |

Each explicit fence costs one real Xtensa `memw` on the target — the target compiler
does **not** fold them away the way x86 does. That is the honest boundary: the fences
are observable instructions on the weakly-ordered core and invisible to any test on
this host. What remains unprovable anywhere in this repo's gates is the *necessity*
claim — that removing them would let a reader pair a payload with the wrong sequence
number on ESP32. That stays an open residual, and it is written in `platformio.ini`,
in this document, and in batch A's open list.

What `env:native_o2` does prove, and why it stays in the gate: the whole host suite
survives the optimizer. No undefined behaviour hiding under `-O0`, and no
timing-graded case (the `viewScalar` budget, the seqlock reader-liveness loop) breaks
when its loop is optimized.

#### 6. `DiveStore::exportRaw` deleted

Dead: nothing called it, and a second export path in a store whose whole contract is
"one reader at a time" is the kind of surface that gets used by accident three
commits later. `e0c3b25`. The suite went green without it — the honest test that a
function is dead is deleting it and running everything.

#### 7. The config box publishes all 284 bytes — measured, and left alone

Batch C's open list item 1. Measured on this tree:

```
sizeof(ctrl::Config) = 284          # compiled probe against src/control/configbox.h
RAM 56292 B / 327680 = 17.2 %       # pio run -e esp32, this tree
Flash 1037513 B / 1310720 = 79.2 %
```

Batch C's numbers for the same change were 54372 B (16.6 %) before and 56284 B
(17.2 %) after, with the published copy 284 B of the difference and the three
per-task snapshots 852 B. Nothing here changes that arithmetic, and the reasons
batch C gives still hold: a narrow `Applied` struct duplicates the field list, and a
field a future reader wants then needs a new publish path — the gap that gets filled
by reaching back for the global, which is the bug the box exists to prevent. The cost
is DRAM, and DRAM has 271 KB free; the constraint that matters on this build is the
supervisor's **stack**, and that is why the copies live where they do (batch C §4,
`stk=` measured at exactly the 512 B gate floor).

Deliberately deferred, per the review directive to do this last: the honest way to
shrink it is a reader-side subset with a test that keeps the subset in step with the
consumers, which is a new anchor to maintain for 240 bytes of DRAM that is not
causing anything. Recorded here so the number is tracked and the decision to not
spend on it is on the record.

**Scheduled for the next session** (the user's call: record it now, do it next
session). The facts that session needs, measured on this tree rather than guessed:

* What the three readers actually touch — every field reference to the per-task
  snapshots in `src/main.cpp`: SensorTask `deco.waterDensity` (1 field);
  SupervisorTask `inj.maxOnMs` (1); ControlTask `presentMask`, `inj.maxOnMs`,
  `predive.depthGraceMs`, `deco.gfLow`, `deco.gfHigh`, `sp.sp[4]` (6, of which the
  GF pair is only read to publish `M,`/`T,` fields — the *applier's* pair coherence
  lives in the box, not in that reader). ControlTask also seeds
  `inj.maxDutyPct` in its unreachable-before-first-publish branch.
* What the writer needs: the whole struct. `hookSettings`
  (`src/comms/session_wiring.cpp:341`) does read-published → `applySettings` →
  `configPublish` → `postConfig`, and `applySettings` reads carried fields it never
  writes (the injection wall, max-on, proof-window pulses). A narrow *published*
  payload breaks that path; only the three reader snapshots can shrink.
* The cost either way: one published copy (284 B) + three snapshots (852 B) ≈ 1.1 KB
  of 327 KB DRAM. Narrowing the snapshots recovers roughly 850 B. `stk=` is unaffected
  — those copies are statics since batch C §4 precisely so they are not on the
  supervisor's stack.
* Three shapes, in increasing diff: per-reader typed accessors under the same mutex
  (re-lists the fields in `configbox.h`, which is exactly the duplication batch C
  avoided); one ~40 B `Applied` struct published alongside the `Config` and read by
  all three (no per-reader duplication, bigger diff: `test_configbox`'s publish-site
  and `configRead` anchors, `HB cfggen=` semantics, §8's "the applied config"
  wording); or leave it as measured and stop spending thought on it.

Whichever shape is chosen, the anchor that must come with it is a test that fails when
a reader consumes a field the published payload does not carry — the failure mode of
every narrow-payload design is a future reader quietly reaching back for `g_ctrlCfg`,
which is the global this box was built to remove.

---

#### Verification, Round E

| step | result |
|---|---|
| native suite | **437 cases, 437 passed** (34 suites, every directory in test/). At both levels: `pio test -e native -e native_o2` → **874/874** |
| `pio run -e esp32` | SUCCESS — RAM 56292 B (17.2 %), Flash 1037513 B (79.2 %) |
| flash | `pio run -e esp32 -t upload --upload-port /dev/ttyUSB0`, then `tools/port_id.py` and `fuser` checked both ports free first |
| full acceptance — `hw_accept.py --expect-web --handset /dev/ttyUSB1 --cal-air --dive-persist` | **158 PASS, 0 failures**, against the image built from this tree. `logs/accept_20261127_151848_{console,handset,framing,calair,watch}.log`. New legs: `LOG EXPORT 1` mid-dive → `ERR export locked in dive`; `SET GF_LOW=90` → `OK`, `GET GF_LOW` → `90`, and exactly one `E,<t>,19,32` naming GF_ORDER alone; dive-file pulses grader and the vacuity note. Over its HB beats: `worst=` max **5 ms**, `u2stk=` floor **4144 B**, `cfggen=` 1/1, one `surface: record DEFERRED - store busy` followed by `record 195 id 17 (delayed write)` — the bounded surface gate retrying, not dropping |
| `hw_accept.py --selftest` | **131 cases, 0 failures**, including 5 new clamp-verdict lies and 2 new dive-file pulse lies |
| mutations | router lock line removed → 1 failure, restored → green; both `view.h` fences removed → 874/874 (**the negative result**, §5), `view.h` byte-identical afterwards; fence probe rebuilt for the target: `tools/fence_probe.cpp` → `tools/fence_probe_report.py` → `logs/m4_fence_probe_20261127_disasm.txt` |
| dive-file window checks on hardware | **passed vacuously** — the run's dive injected nothing (`M,` total 0, `HB pulses=0`), which the grader now prints as a note. `tools/pulse_witness.py` refuses with exit 2 for the same reason: `AUTO` is gated by PREDIVE's BATTERY step, `vbat=1.56` |
| harness hygiene | two acceptance launches were interrupted by the harness (a SIGTERM'd run and one partial console log, `logs/accept_20261127_151346_console.log`, 28 lines). That file is an interrupted launch, not a verdict; the verdict is `151848` |
| board left in | the `env:esp32` image from this tree; cells calibrated, pack unplugged |

#### Still open then — superseded by §1; kept as the 2026-11-27 snapshot

1. **The non-vacuous pulse witness on hardware.** Item 2's window arithmetic is
   witnessed by native tests and by two lying captures in `--selftest`, but not yet
   by a dive this board actually injected — unreachable with the pack unplugged.
   Connect the pack and run `tools/pulse_witness.py /dev/ttyUSB1`: exit 0 means the
   dive file's windows are real on metal. (Both halves of that sentence have moved
   since: the bridge answers `/dev/ttyACM1` from 2026-11-28, the pack is plugged in,
   and the witness is now vacuous for the other reason — the pre-dive stops at the
   SOLENOID step with no pressure source. §1 P5 carries the current wording.)
2. **m-4's necessity claim.** The fences are one `memw` each on xtensa (measured) and
   invisible on x86 (measured). Nobody has demonstrated a payload/sequence pairing
   that breaks without them; that would need either a weakly-ordered host run or a
   targeted stress on the ESP32 itself.
3. **`worst=` toward the watchdog**, unchanged from batch D: nothing stress-tests the
   control cycle toward the measured 3011–3061 ms expiry on purpose. Item 3 removed
   one mid-dive flash contender; it did not measure the remaining ones.
4. **`CAL O2` / `CAL DEPTH`** still `ERR not implemented` — unchanged by this batch,
   and `test_designwire` still pins that the design shows the refusal.
5. **Flag labels in two places** (batch A open item 5) — **WRONG WHEN WRITTEN, not
    open.** Batch D closed it: `test/test_flaglabels` parses all four places that name
    a FLAGS bit — `comms/flags.h`, `FLAGNAMES` in `src/comms/web_page.h`, the flashed
    copy `data/index.html`, and §4's table in this spec — and grades their agreement,
    asserting §4 publishes exactly bits 0..7 in order and that each row carries the
    keyword the page's pill is built on. Re-verified on this tree: that case reads
    `docs/HANDSET_PROTOCOL.md`, asserts the row count and the keywords, and batch D's
    mutation table shows shortening §4's bit-3 row reddens it. Batch E regenerated the
    page for id 19 and the suite stayed green. The line is kept with the correction so
    batch A's item 5 is not read as still open.
6. **The config box's 284-byte payload** — §7 above: measured, deliberately not done.
7. C3 bench items unchanged: MS5837 swap/potting, battery measurement, mechanical
   solenoid inhibit, fails-closed rig, and the handset UI itself.

---

## 4. Closed without a fix, and remedies that were measured and rejected

An item leaves §1 in two ways other than being fixed: it is closed because the thing it
worried about was deleted, or it is closed as a **decision not to change anything**, with
the measurement that justified leaving it. Both are recorded here so nobody re-opens them
from the summary alone, and so nobody "fixes" them by accident.

### 4.1 `DiveStore::exportRaw` — deleted rather than repaired (Round E item 6)

It was dead: nothing called it, and a second export path in a store whose whole contract
is "one reader at a time" is the kind of surface that gets used by accident three commits
later. The honest test that a function is dead is deleting it and running everything — the
suite went green without it. Round A's residual 6 listed it as dead code; it is gone.

### 4.2 The config box's 284-byte payload — measured, and left exactly as it is (Round E item 7)

The original worry ("a few hundred bytes duplicated per reader") was a guess, so it was
measured: `sizeof(ctrl::Config) = 284`, three readers, ~1.1 KB against 327 KB of free
DRAM and ~0 against flash. Size is not the cost. The cost is that the box has to cover the
union of every surface that can change a setting, or it becomes the silent gap Round A's
M-3 closed. Three implementation shapes and the reader field lists are written out in
Round E item 7; the decision, taken on the bench, was to leave it and pick a shape in a
later session. **Still open as §1 P8** — the measurement closed the worry, not the item.

### 4.3 `/dive/N.csv` — left unlocked (Round E item 3), **reversed 2026-11-28**

`LOG EXPORT` (the handset path) is refused mid-dive; the web's dive export was not, and
that asymmetry is a decision, not an oversight: the handset path was the one the bench
could drive during a dive, and the refusal is witnessed. The web route's exposure during a
dive is **still open as §1 P2** and needs a number before it gets a policy.

That paragraph is what this section said until 2026-11-28, and it stays here because the
reasoning in it was the reasoning of the day. The direction has changed and a premise
fell out while driving it: the exposure was real but **tiny, and bounded only by a radio
teardown**. `DIVE START` flips the dive gate and only then raises the radio action, so a
station associated at the dive edge is answered for a few hundred milliseconds —
measured: 409s at +146/+251/+309 ms, no answer by +710 ms
(`logs/webprobe_exportlock_20261128_run4.log`). Before the lock, those were requests
that read the flash the live dive file is being written to. What stood between a
diver's browser and that read was an asynchronous radio policy in another module, whose
`WIFI OFF DEPTH` latch is a user setting and which never claimed to guard a dive file.
So the number §1 P2 asked for is not hard to measure, it is unmeasurable **on purpose**,
and the item closes the same way Round E closed the handset half: by policy, now at the
route itself. `GET /dive/<n>.csv` answers
`409 export locked in dive`, the same sentence as the handset's `ERR export locked in
dive`, and `src/comms/export_lock.h` is the single owner of that rule and that wording;
`test/test_exportlock` grades it on the host and `web_probe --export-lock` on metal. What Round E decided — policy rather than an
unobtainable number — is what this follows. Only the direction changed.

### 4.4 The seqlock fences — kept, with the necessity claim withdrawn (Round E item 5)

Two arguments that used to justify them are both dead: "they cost nothing" (each is a real
`memw` on xtensa — measured by difference: fences out removes exactly one) and "the suite
is green with them, so they must matter" (the suite is also green with them **deleted**, at
both optimisations, on this host). They stay because a cheap correct default on the target
is the right place to sit when the necessity claim cannot be witnessed here — not because
anything proved they are needed. **§1 P4.**

### 4.5 `VBAT_CAL` stays at `1.00f`, untrimmed, on purpose

There is no meter reading behind any trim, and the sense path is now known to be
untrustworthy (§1 P1). Trimming a divider ratio to make a saturated ADC look plausible
would destroy the only evidence there is about which side of the divider the 5 V is on.
The knob is untouched until BENCH.md C3-c is done with a meter.

### 4.6 `CAL O2` / `CAL DEPTH` — the refusal was the feature for now, and "now" ended 2026-11-30 (Round D item 5)

Two decisions live here, and the older one is kept on purpose because it is
why the wire looks the way it does.

**2026-11-24 — refuse, do not ack.** `CAL O2` and `CAL DEPTH` had answered
`OK CAL O2 ARMED` / `OK CAL DEPTH` while nothing on the board performed them:
the sequencer was host-tested and never instantiated, and the depth command
raised a request flag no code read. On a rebreather an `OK` there reads as
"calibrated", so both were changed to `ERR not implemented`, and
`test_designwire` was made to assert that the design sheet shows the refusal —
a graded mock line that shows a refusal cannot be mistaken for a promise. That
is why the retired action bits 5..8 are burnt and the 2026-11-30 arm/confirm
bits are 13/14: a client that once saw `OK` for those commands must not be
able to see it again for a different meaning.

**2026-11-30 — wire one, delete the other (§1 P6).** `CAL O2` is instantiated
in ControlTask and answers with real receipts and real verdicts
(`GET CALO2`, `E,<t>,8,<code>`, a surface record), the four `CAL_O2_*`/
`CAL_SLOPE_BAND` keys gained a consumer and a clamp, and the design sheet now
shows the working grammar (`cal-o2-ok`; `cal-unsupported` was deleted, not
repainted — a panel whose subject no longer parses should not survive as a
file). `CAL DEPTH` stays refused, one step further: it no longer parses at all
(`ERR unknown CAL target`), because no depth trim was ever built and none is
planned — the pre-dive DEPTH step is the health check, and the depth chain runs
uncalibrated by design. Both halves, the anchors, and the one thing still not
witnessed (the gas: nine lines in BENCH.md's "The span calibration's own leg")
are under §1 P6's closed entry.

### 4.7 Human-readable labels in the web Settings page — investigated, **not doing it**

Asked and answered on 2026-11-27 without touching a file: the page's field label is the
wire key itself (`lab.innerHTML = key + …`, `data/index.html:467`), so all 36 settings keys
reach the diver as `GF_LOW`, `D1`, `SP_HYST`, `CELLPROOF_MAXSP` with unitless range lines.
Renaming keys is not available anyway — they are NVS keys under a hard 15-char limit, the
wire keys on `SET`/`GET` and in the `K,` schema, and what the dive file's clamp rows and the
console use — so it would have been a display-side map: ~2 KB over a 38,525 B page against
273 KB of free flash, no RAM, no protocol change, with `tools/sync_webdata.py` plus
`web_probe.py`'s page graders as the gate.

**Decision: not doing it.** Recorded so it is not re-proposed from the observation alone.
The keys stay as they are on screen — which is defensible on its own terms: they are the
same strings a diver meets in a toast, in an `E,` clamp row, on the console and in the spec,
so the UI currently names things the way every other surface does.

---

## 5. Corrections: claims that did not survive checking

Kept deliberately, with the evidence, because a consolidated document that only records
what is true now hides how the wrong claims were caught — and the next reader is the one
who has to catch the next one.

| claim, where it was written | what checking found | where the correction lives |
|---|---|---|
| "the watchdog trips at 3 s; `-DCONFIG_ESP_TASK_WDT_INIT=0` avoids double-init" (the review's fix for M-2) | `CONFIG_ESP_TASK_WDT_INIT` is a **phantom on this toolchain** — no such symbol in the SDK the `env:esp32` build compiles against, so the flag would have done nothing. The init is explicit in code instead | Round A M-2 |
| "3 s is now real… the trip is not measured on hardware" (Round A residual 1) | still unmeasured a day later, and measured after that: **3011–3061 ms** against the 3000 ms asked for by `esp_task_wdt_init(3, true)` (`CONFIG_ESP_TASK_WDT_TIMEOUT_MS` is not even this SDK's symbol — it uses `CONFIG_ESP_TASK_WDT_TIMEOUT_S 5`, which decides nothing here); and the mechanism the review assumed is not just wrong in detail, it is absent: `esp_task_wdt_init` in this build subscribes **no idle task at all** | Round D item 1 |
| "the warm-up extraction was implemented but did not survive concurrent edits" (Round A residual 4) | the code **was** on disk, and its arithmetic wrapped: a signed `120000 - millis()` turns positive past ~24.9 days, so the gate refused calibration forever and printed an unrelated countdown. Wrong once in the review's framing, wrong twice in the fix | Round E item 4 |
| "nothing tests that the doc table and the JS array agree" (Round A residual 5, repeated verbatim into Round E's open list) | false when Round E wrote it: Round D had landed `test/test_flaglabels`, which parses `comms/flags.h`, `FLAGNAMES` in `src/comms/web_page.h`, the flashed `data/index.html` **and** §4's table in `docs/HANDSET_PROTOCOL.md`, asserting §4 publishes exactly bits 0..7 in order with each pill's keyword. Batch D's mutation table shows shortening §4's bit-3 row reddens it | Round E item 1's follow-up; commit `b9922fd` |
| "the fences are compiler-level guarantees, unobservable natively; only an ARM compiler at `-O2` could show the difference" (Round A residual 3) | the honest version is narrower and worse: an `env:native_o2` gate on **x86-64** shows **874/874 green with both fences commented out**, at `-O0` and `-O2`. So this host cannot witness them at all; on the target each fence is one `memw` | Round E item 5, `tools/fence_probe.cpp` |
| "`vbat` is a pack voltage; `batlow=0` means the pack is above `vbatMin`" (implicit in the alarms, predive and the dive snapshot) | the bench drove the sense pad to its clamp and `vbat=34.71` **cleared the dive-blocking battery step on a 5 V feed**. No upper bound or validity check existed anywhere in `src/ include/ test/` at the time it was measured | §1 P1 — the bound exists now (`VBAT_IMPLAUSIBLE_V`, `Battery::implausible()`); the claim is still not safe as a *measurement* until the divider is metered, and `vbat` still says nothing about the 12 V rail — that rail has been judged on its own since 2026-12-03 by a fire witness (`VRAIL_SENSE=1` ships; see §1 P9 for what it does and does not prove) |
| "a dive that is open has no web client under it, so flash contention during a dive is simply unmeasured here" — BENCH.md's storm section, and P3's "obvious lever", both written before 2026-11-28 | the steady state was right and the edge was wrong: `startDive` posts the dive gate *before* raising `ACT_WIFI`, so an associated station is answered for a few hundred ms (`409`s at +146/+251/+309 ms, silence by +710 ms). And once §1 P2 closed by locking the route, P3's named lever stopped existing, which is why that item had to be re-pointed at a load the bench can still build | §1 P2's §4.3 reversal and the dive-lock rows below; §1 P3's measurement table |
| `web_storm.py`'s client-side counts — a run reported as "24 clients" of load, and another as "0 answered requests, 240 connect timeouts" against a controller whose control cycle had not moved by a millisecond | three defects in one file. (1) The read loop was bounded by the **window** instead of by the four seconds the tool's own description promised, so every client asked **once** for the whole run: "24 clients" was 24 requests. (2) An answer followed by silence — which is what HTTP/1.1 keep-alive on a 40 915-byte page always is — fell into the read-timeout branch and was **not counted as an answer**, with a comment asserting the opposite ("the except branch means nothing was ever answered"): one run printed `answered-200 2` next to `read-timeout 21`. (3) `--min-ok` was an absolute 50, unreachable at 8 clients × 40 s, so a sound run failed as "the flood answered nothing" on a floor that had nothing to do with its shape | `classify_exchange()` counts the answer and the socket's fate as the two facts they are; `REQUEST_HOLD_S` bounds the hold per request; the floor is derived (`expected_requests`/`min_ok_default`) and the answered/attempted ratio is its own not-evaluated claim. `web_storm.py --selftest` went from no such mode to 39 cases, 14 of them on counting and the floor, and `logs/stormgrade_mutation_20261128.log` names 28 mutations with the red each produced — E1 re-inserts the keep-alive bug and reddens exactly the two counting cases. BENCH.md keeps the historical client-side counts, labelled as that code's output |
| the handset export half of `web_storm --handset-port` printed "13/13 acked, **0 rows streamed**" for exports that had streamed 160 lines | the leg acked `LOG EXPORT 10` at +6.32 s and read `DIVE,10,` at +6.36 s — inside the ack's own window — then looked for rows in a *second* window with nothing left in it. It reached a table only as a FAIL, because the check written for it ("an ack with no rows means the flash read was commanded, not performed") is what caught it | counting moved into every read window in `HandsetFlash.cmd`; `logs/storm_twotransport_20261128_c8.log` (the defective run, kept) against `..._c8c.log` (13 acks, 104 rows) |
| "the listener answers again after the flood stops" — FAIL, "still not answering 90 s after the flood stopped: the dashboard did not come back on its own" (`web_storm.py`, run `logs/storm_twotransport_20261128_c8c_console.log`) | not established, and the tool was structurally unable to establish it. It stopped reading the console *before* the recovery probe (that run's log ends at 48.7 s of a 130 s run), and its probe collapsed EHOSTUNREACH, ECONNREFUSED and a silent listener into one `None`, in a window that had already printed 51 connect timeouts. The same board answered `GET /` in 0.04 s half an hour later, so the sentence accused firmware of a bench radio | `probe_outcome()` returns the status **and the errno name**; the console reader is held open through the recovery leg; the leg re-arms the bench's association once and says so (`answered again after 13.4 s (after re-arming the bench's association)`, `logs/storm_twotransport_20261128_c8d.log`); and an all-bench-side-unreachable leg is **not evaluated** instead of failed. Four new grader cases and mutations R1–R6 (R1 re-inserts the shipped branch and reddens the "NOT a firmware failure" case) |
| two bench findings from chasing that failure: "the listener never came back after a clean boot" and "never joined (11 attempts), last probe ConnectionRefusedError", with a ping answering in 0.02 ms as supposed proof the board was alive | both probes used `192.168.4.2`, which is **the PC's own address** (wlan0's lease from the board's AP); the board is `192.168.4.1`. Refusals came from nothing listening on the PC's port 80, and the 0.02 ms ping was the PC answering itself. The claim "opening the console pulses a reset" also failed to reproduce: the heartbeat's monotone `smp=` counter ran straight through the "reboot" (55 082 → 62 063), and `c0=`/`c1=`/`c2=` are per-window loop counts, not uptime, so they cannot witness a boot either | the two artifacts are kept and labelled invalid here rather than deleted: `logs/cap_probe_20261128.log`, `logs/recover_probe_20261128.log`. `web_storm.py`'s own `--host` default (`192.168.4.1`) was never wrong, and its `http_probe` docstring's reason for probing with a GET rather than a connect is what finally caught this |
| a P3 table row citing `logs/storm_twotransport_20261128_c8c.log` with "54 answered of 102, answered again after 1.4 s" | the file on disk says 62 / 119 and a failed recovery leg: a later run of the same configuration was started with the same `--log` name and silently overwrote the artifact the table cited, and the `_console.log` twin with it | the P3 table now has one row per surviving file and names the overwritten measurement as unbacked; the lesson is written where the next run will read it — a re-run of a cited configuration gets a new artifact name (`_c8d`), never the cited one |
| six citations **this file itself** carried when the five documents were merged — `esp_task_wdt_reconfigure()`, `eventInstant`/`commitEvents`/`abortEvents`, `test_cfgparity`, `__atomic_thread_fence`, "all four fences deleted", and `CONFIG_ESP_TASK_WDT_TIMEOUT_MS=3000` — plus two numbers, "every measured `worst=` sits at 4–9 ms" and "CPU0 idle monitored" (2026-11-27, the audit run after the merge) | none of those identifiers exist in this tree: the real call is `esp_task_wdt_init(3, true)`, the staging pair is `beginTx()`/`commitTx()`, the fences are `std::atomic_thread_fence` and `src/deco/view.h` has **two**, and the parity anchors are in `test_configbox` and `test_settings`. "4–9 ms" described only the storm runs: the repo's 639 `worst=` samples peak at **505 ms**. And "CPU0 idle monitored" repeated, in the very section about verifying claims, the exact premise Round D had disproved. All corrected in place. The finding for the reader: a citation copied out of a summary is not a citation — **grep the identifier before you put it in a sentence** | §1 and §2 as they now stand |
| a dive-file grader that printed **PASS** while the file contained `M,` total 0, and a pulse witness that would have reported a PASS on a dive that injected nothing | both now say so: `tools/hw_accept.py` prints a vacuity note when the total is 0, and `tools/pulse_witness.py` exits **2** rather than print a vacuous PASS. A check that cannot witness anything must say so | Round E item 2's follow-up |
| "`tools/float_audit.py` is in the gate" (BENCH.md's gate list, where it has been since the float bug came back the first time) | the list was true and the practice was not: the battery build was flashed on 2026-11-28 carrying `floor %.2f V, ceiling %.2f V` in a **SensorTask** `printf` — a violation of the rule, produced while the rule was open in the same session. The audit was run *after* the flash, when it found the violation; nothing had stopped the flash. `vbat=34.71` on this very bench is the reason that task's stack matters. What closed it is a hook, not a reminder: `tools/upload_gate.py` runs the audit as a pre-action on the upload target, witnessed reddening a planted `%.2f` with **no `Wrote` line** while the same tree still built | C2, "And the flash does it for you" |
| "the settings table in `docs/HANDSET_PROTOCOL.md` §6 documents the keys the board has" | it documented 30 of 36 keys, and published `VBAT_MIN` as type F with default 10.5 and band 3.0 to 30.0 after that key had been re-derived from the chemistry — a table a handset builder would build against and the parser would refuse. Nothing graded it, even though §4's flags table has had a doc-vs-code join since Round D | `test_the_published_settings_table_matches_the_registry_it_documents`, mutation-checked by editing the doc (old row, drifted registry default, deleted row — each reddens it by key name) |
| "the web's `/dive/N.csv` is deliberately **not** locked: that transport never blocks the handset pump, `async_tcp` is unregistered from the watchdog by design" (HANDSET_PROTOCOL.md §5, REVIEW §2 and §4.3, BENCH.md's dive-CSV item, and `cmd_router.cpp`'s own comment — the same sentence carried in four places) | three things fell out of going to measure the thing that sentence excused. (1) The reason is about the handset pump; the cost of an export is the SPI flash the live dive file is being written to, and that cost lands on whichever task asks. (2) The exposure it called a decision was **bounded by the wrong thing**: `DIVE START` does `wifiOn_ = false` (`cmd_router.cpp::startDive`) and `WIFI ON` is itself refused mid-dive, so the only client that can ask is one associated at the dive edge, and only until the radio teardown lands — measured at +146/+251/+309 ms answered, silent by +710 ms. Those requests would have read the live dive file's flash. The boundary was an asynchronous radio policy three modules away, one whose `WIFI OFF DEPTH` latch is a user setting and that never claimed to guard a dive file. (3) That retires the premise of §1 P2's owed number: no harness here can put a web export inside a dive, so every storm row in BENCH.md is a surface storm, and the item closes by policy rather than waiting for a measurement that cannot be taken | closed 2026-11-28: `src/comms/export_lock.h` owns the rule and the sentence for both transports; `GET /dive/<n>.csv` answers `409 export locked in dive` before it allocates or seeks; `test/test_exportlock` (6 cases, 936/936 host suite at `-O0` and `-O2`) plus `logs/exportlock_mutation_20261128.log` — eleven named mutations, one of which turned out to mutate nothing and is recorded saying so rather than quietly dropped |
| "a mid-dive 409 has no metal artifact and cannot be given one: the radio is down for the whole dive" — written earlier on 2026-11-28 into BENCH.md, REVIEW §2 and §4.3, and `export_lock.h`'s own header, in the same session as the lock itself | the socket does die, and the claim came straight out of `web_probe --dive-cycle` printing `unreachable after 0.5s`. But **0.5 s is that tool's polling period, not a bound on the board**. Racing the teardown instead of polling it — open the dive on UART2, fetch immediately — answers: `409` at +146, +251 and +309 ms, silence by +710 ms. The gap is real because `startDive` posts the dive gate *before* raising `ACT_WIFI` | the `--export-lock` leg of `tools/web_probe.py` (4 checks: `logs/webprobe_exportlock_20261128_run4.log`; the first drive of it, before it was a leg, is `logs/race_dive_exportlock_20261128.log`), and the four places that said "cannot be witnessed" rewritten around the measured window. The lesson is §1's, aimed at this file: a number that came from a poll interval is a resolution, not a fact |
| "`surface.csv names unknown ids instead of hiding them` — a FAIL the bench reported against firmware that was right" | `tools/web_probe.py` carried its own `{"7": cal_air, "13": pre_dive_pass, "16": pre_dive_fail}` table while the firmware had appended 17 and 18 (`EVT_CONT_RESTORED`, `EVT_CONT_LOST`): the board labelled the row correctly, the tool called it unnamed, and the check had been green for months because the bench had no continuity records to label. Third occurrence of the same shape in this repo — the settings table, the FLAGS pills, now this | `surface_id_names()` parses the firmware's two tables (`divelog.h`'s `EVT_* = n`, `divelog.cpp::surfaceName`'s `case` arms) instead of copying them; `--selftest` feeds the stale three-id table back and it reddens, so the class is graded and not just fixed; the FAIL line is gone from the live run (`logs/webprobe_exportlock_20261128_run4.log`: 83 checks, 4 failures, none of them the vocabulary) |
| a date the bench's own clock contradicts | six doc lines written today — four in REVIEW.md, two in BENCH.md — read **2026-11-29**. `date` here says 2026-11-28, and so do all three commits those lines describe (`702067e`, `666b852`, `56256ab`). Nothing checks a date, so the error would have outlived the session that made it — the same family as the `src/main.cpp:1373` citation that had drifted onto a comment while the constant it named lives at `include/config/defaults.h:223` | corrected in place: all six dates to 2026-11-28, and the drifted citation replaced with the two lines that actually enforce the budget (`defaults.h:223`, `main.cpp:1524`/`:1543`). Found by running `date` before quoting the notes, which is the rule in §1 applied to my own working memory |
| "the console cries `requestFrom(): … Error -1` every ~6 s on a healthy bench" — said in this session, and nearly repeated into a doc draft | counted instead of reasoned: the repo's four acceptance captures carry the line **once per boot** (the LPS28 two-address probe, `src/sensors/lps28.cpp:15`, on a board whose chip sits at `0x5D`), and the only recurrence anywhere is pairs every ~25 s in `logs/soak_20261122_094738.log` — a run from the day before the LPS28DFW was fitted, where an unlocked arbiter recirculating is correct behaviour. No log shows a ~6 s cadence, and the `i2cerr=0 fresh=111` half of the sentence came from a tail that was never captured | §1 P10 rewritten around the counts, and the claim marked as an observation the bench owes a capture for rather than a finding it owes a fix for. Two other attributions fell out of the same count: the line is not the removed depth chip (`firmware.map` has 0 `BMP085` symbols), and `Wire.cpp:532` was the wrong core line — this core logs it at `Wire.cpp:499` |
| the reply-window rule recorded as **closed** — "nine host cases grade two consecutive windows and five planted mutations each reddened a case" (this file's own §2 row, `240652a`) | the rule's first live drive disproved the sufficiency of that evidence, not the rule: the drain's only exit was a silent line and a bench with 2 Hz telemetry never goes silent, so `GET *`'s drain ran 801 s without ending (`logs/stall_repro_run2_stdout.log`, last console line `[801.32s]`; two earlier full batteries killed with the console log frozen at its 2260 B boot flush and no phase log written at all). The host suite is **structurally** blind to this class: every fixture is a finite list, so its last read answers `""` — the exact courtesy a live bench never extends | `a7fa5b1`: the drain bounded twice (the window's deadline re-checked inside the loop, and at most 10 consecutive stepped-over non-family lines — a family is ONE `write()`, so at 2 Hz ten volunteered lines means it is over), plus a 4000-line never-quiet fixture whose bound is asserted as a literal so widening the constant cannot mutate the test green. Three further mutations reddened exactly their named cases. §2's row rewritten to say what the nine cases could not see |
| "`M,` total 0 beside zero `S,` windows" had been passing the wall-of-zeros check for weeks, read as the chain honestly injecting nothing | the input was never non-zero: this bench's pack sat unplugged, so the injector counter never left 0 and the shape the check hunts was **unreachable**, not absent. Plugging the pack in for the battery leg is what made the defect visible — `M,` total 3, every `S,` window 0 | §2's new row plus `cd82d4b`: `DiveTotals.totalPulses` was fed the boot-cumulative counter, so the pre-dive solenoid test's pulses were charged to the first dive. Both directions witnessed on hardware: pre-fix reddens (`logs/accept_20261128_183319_*`, `_184225_*`), post-fix 181 checks 0 failures (`logs/accept_20261128_185837_*`). The general lesson is §1's: a green check on an input that cannot move is not evidence |
| "the refused 10.5 is **not** written back, so that line repeats every boot until a `SET VBAT_MIN` replaces it" (BENCH.md, battery item) | half right and the wrong half load-bearing. `nvs_store.cpp::load()` does not write back — but `Store::save` rewrites **every** key from the in-force registry, so the first settings write of **any** key buries the stale string. Seed run, 2026-11-28: boot read `settings: 35 keys from NVS` beside `settings: NVS VBAT_MIN="4.400" refused (out of range) - …`; the matrix's own `SET SP2=0.55`/`SET GF_LOW=90` saved the registry; the next boot read `settings: 36 keys from NVS` with no refusal and `GET VBAT_MIN` already `3.400`, with no `SET` ever aimed at that key | BENCH.md's battery item rewritten around the mechanism, `hw_accept.py`'s finding text now says it, and the footprint is arithmetic rather than prose: the seeded matrix is 123 checks (`logs/accept_20261128_nvs_migration_seed_123p_0f.log`), the same matrix on a clean NVS is 118 (`logs/accept_20261128_after_seed_clean_118p_0f.log`) — 123 − 118 = 5 checks that exist only because a refusal existed |
| "§1 P13 — after a flood, the biggest free block **never came back** for the rest of that boot", with a table row saying the exports "stayed refused until the board was reset" — written on 2026-11-29 from four logs | the next storm run of the same afternoon contradicted it, and the tool's own line was the witness: in a fresh boot the block went 38 900 → 77 812 → 57 332 → 65 524 → 65 524 → 110 580 → 65 524 → 86 004 → 110 580 beat by beat **while the flood was still running**, and the last beat of that window reads 110 580 (`logs/p12_storm_8c_d_20261129.log`). What survives is narrower and still worth having: in the earlier boot the same quantity sat between 31 732 and 36 852 for twenty minutes with both exports refused, and a near-idle boot held 73 716 throughout — so the question is why the recovery is not predictable, not why it never happens. The item was rewritten around the four-boot table before it was ever committed | §1 P13's table and its three findings; the `heapbig` sequence above is the contradicts-it artifact |
| `tools/heap_fragment.py`'s unwind and AP answers keyed on a phase's **minimum**, and its report contradicted itself | `logs/p13_fragment_20261129_d_stdout.log` prints "does it unwind when the load stops: NO: still under the ruler with no client connected: min 61 428 over 21 beats" and "does taking the AP down free it: YES" **eleven lines after** its own edge table prints `after:end (180 392, 63 580, 86 004, 58)`, and after the beat log shows the last four beats of that window at 110 580 — a phase minimum can sit under the ruler while the whole end of the window is above it, which is the opposite answer to the one printed. The same defect made leg B's capture (after pinned at 42 996) the only one where the AP claim is actually available, and leg D's the one where it is not | the phase table now carries `block tail` (highest block in the phase's last four beats) next to the extremes, and Q2/Q3 are keyed on it; on leg D the tail is a reconstruction from its beat log — its report has no tail column — and with it the two answers become YES and NOT EVALUATED. Pinned by a planted fixture with leg D's own numbers and by mutations M26/M27/M28 in `logs/p13_mutation_20261129.log` |
| `tools/heap_fragment.py`'s load claim keyed on the failure **errno names**, so a window that answered 96 of 280 was reported as having reached nobody | `logs/p13_fragment_20261129_c_stdout.log` prints `[NOT EVALUATED] the flood actually reached the controller: 24 connects failed with EHOSTUNREACH … the bench's radio was re-armed 1 time(s)` over a counters line reading `answered-200=34, answered-302=18, answered-404=32, answered-503=12` — 96 answers, against `web_storm.py`'s floor of 32 for that shape, whose own docstring says "the floor's only job is to catch the run that reached nobody" | the delivery verdict is keyed on that same floor (imported, not copied), and the errno counts and the re-arm count are printed as what happened inside the window rather than as the verdict. Re-graded on that floor, `c`'s 96 of 280 grades PASS today and `b`'s 32 of 545 — 368 of them `EHOSTUNREACH` — still reddens for missing the floor, not for the errno list (`logs/p13_fragment_20261129_b_stdout.log`). Mutations M20/M21 |
| the leg's beats and its console lines were stamped by **two different clocks**, and a new check caught it on metal before any answer was drawn from it | `logs/p13_fragment_20261129_f_stdout.log` and `..._g_stdout.log` both print `[FAIL] the ap-down window lies between the console's own radio lines: console says down at 286.32s … ap-down beats taken with the radio back up: [118548.09…, 118553.10…]` — the beats carried raw `time.monotonic()` (33 h of machine uptime) while the log's own stamps were seconds since the reader started. Both legs then answered their two AP questions `NOT EVALUATED`, which is the correct output from wrong input | the beat and the stamp share the reader's zero (`time.monotonic() - t0`), a check scans the reader for it, and mutation M35 puts the raw call back and reddens. The two legs stay as they ran: their load, refusal and phase numbers are good, and their AP answers are not |
| "both web export routes malloc one contiguous 64 KiB block before reading any flash" — true wherever it was written on 2026-11-29 (§1 P12's and P13's prose, BENCH.md's ruler section, `docs/HANDSET_PROTOCOL.md` §4) | it was true when written and stopped being true the same day: §1 P15 made the routes stream the handset's chunk walk, and the block is now a ruler no allocation asks for. The dated sections keep their sentences as records of what the P12/P13 legs measured; the protocol document and BENCH.md — the live instructions — were re-pointed, and a test now reddens any export route that names `kExportBlock` | §1 P15 |
| "under a storm shape the board's access point stops answering this PC" (§1 P14 as filed 2026-11-29, and its "nothing on the board says so") | the side that stopped answering is this PC's Wi-Fi: `iwlwifi` (Intel 9260) logged 209 `Microcode SW error` + `Queue … stuck for 10000 ms` restarts on 2026-11-29, each a ~10 s TCP blackout while the association and ICMP survive — which is also why the station counter kept claiming one station | §1 P16 |
| a scan written inside the file it scans passed on the broken file | a whole-file `sed` over `tools/heap_fragment.py` replaced the imported `FIRMWARE_EXPORT_BLOCK` with the literal `65536` — which broke the rule that the ruler has one owner — and the tool's own scan, which was checking that same file, was rewritten by the same `sed` and reported **0 failures**; the leg still ran and graded memory against a retyped constant | the durable guard lives on the other side of the language boundary: `test/test_heapwatch` greps both bench tools and reddens if one stops importing the heap-tail regex, stops applying it, grows a `heapmin=(` regex of its own, or grades memory without `FIRMWARE_EXPORT_BLOCK`. Mutations X1/X3 are probed by that C++ test, not by the tool, and both reddened; the in-file scans that survived now build their needles at runtime so a scan cannot contain the code it looks for
| "the 64 KiB coredump partition has seen exactly one crash since it was flashed — this one", and "a dump read from that partition is decodable against the ELF already on disk" (§1 P17's step 1, written 2026-12-02) | the read itself: the partition **outlives reflashes** (`pio upload` never writes `0x3f0000`), and the intact dump inside it names build `8ac1bbe42a35f2ee` in `ESP_CORE_DUMP_INFO` while the flashed app's own descriptor at `0x10020` names `07c296f1b8a2f13a` — a different build wrote it, and the Nov-30 crash's own write never started. Decoding that dump against the staged ELF would have produced a confidently wrong backtrace; espcoredump's app-SHA refusal is what caught the inference | §1 P17 |
| "the [control-task stack] floor is reached before the bench sends anything … so it is a **boot path**" (§1 P21 as filed 2026-12-04, read off `stk=`'s once-per-5-s samples) | the probe build says the opposite on two legs: an idle boot floors at **1520 B** with every drop inside the first 0.4 s and no drop afterwards, while the deep crossings land **0.4–0.5 s after console answers** — 592 B tagged `aircal:gate` beside a CAL AIR gate refusal, 384 B tagged `predive:record+console`. And in the very capture the claim was filed from (`logs/airpoint_predive_20261204_run2.log`), the bench's CAL AIR-in-gate command went out at **t+6.0 s**, before the first shout at t+15.5 s — the "first command at t+46 s" was phase C; the phase-B send was in the same log the claim cited. The 5 s sampling window let a t+6 s event masquerade as boot | §1 P21 (attributed 2026-12-04) |
| "the control task's free-stack floor stays at or above the 512 B shout line" — the wording `bench_airpoint_predive.py` and the P21 finding used for HB's `stk=` row | `stk=` is `stackwatch::worstFree()`: the **minimum over all six task slots** (`src/main.cpp:576`), not the control task's own number. It read correctly for every capture on file because control *was* the tightest task — the probe proved it by matching the two floors to the byte — but it stopped being the same quantity the moment control's stack went to 6144 B: HB's floor then belongs to another task (2164 B) while control sits at 2440 B. A row labelled by the task it *happened* to be grading would have reddened the fix as a regression, and `bench_bootstack`'s equality join did exactly that until the semantics were read out of the firmware | §1 P21; rows relabelled "the tightest task", join re-specified one-directional (both directions mutation-checked) |
| "at a metered 11:1, the 38 `railstate=2 rmax=3155` beats in `logs/airpoint_predive_20261204_*.log` are ≈34.7 V at the coil node, which makes the rail HIGH-side judgement metal-witnessed" (written 2026-12-05 into BENCH.md's dated section and §1 P9, from a log re-read, not from the bench) | the owner's bench knowledge voids the number: those runs had the divider **not installed correctly**, so 3155 is an instrument fault, not a node voltage — the pad was **pinned at the 11 dB top**, so the ×11 step was invalid regardless — and no reading, margin or constant may be built on it. The judgement is back to where its witness actually is — the host test `test_overvolt_window_is_a_divider_fault` — and the metal side still needs a real over-volt or starved-node leg on a correctly fitted divider | §1 P9's 2026-12-05 update; BENCH.md's 2026-12-05 section, which now says the divider metering covers readings taken **as fitted now** and nothing before it |
| "every surface record written before the reset survived it: … want at least 260", "surface log: the verdict is filed under the right id: verdict `('pre_dive_fail', 5)`, names: [… `pre_dive_pass`]", and "that sampling run ended with a streamed verdict (`E,<t>,7,2`)" — three of the six red rows the C2 battery printed on 2026-12-04, re-printed on 2026-12-05 as if they described the board | all three are grader arithmetic that cannot describe a healthy board. (1) the surface log is a **ring capped at 256** (`SURFACE_MAX_RECORDS`, `src/log/divelog.h:411`): asking for `boot count + records written` asks for 260 of a 256-record log that was already full, while the number that matters — the newest `seq` still present — was satisfied (`seq 115..370` covering the run's 367..370). (2) the verdict join scanned **the whole export** for "some row named `pre_dive_pass` with value 0", and the ring spans boots, so an older boot's PASS row answered for a run that had just written a FAIL; the join is on the `seq` the console printed. (3) the CAL AIR check demanded code 2 (OK) whatever the console said: the matrix's own `DIVE START` pre-empts its own `CAL AIR`, the console says `cal air: FAILED (diving: CAL AIR is a pre-dive act)` and the wire answers correctly with `E,<t>,7,4` — and the check called the right answer a missing verdict. Fixed in `tools/hw_accept.py` (capacity now read from `divelog.h` rather than typed, `grade_verdict_row`, `calair_console_ending` + `CALAIR_ENDING_CODE` read from the firmware's own `why` strings and code domain), each side graded: **5 planted grader faults reddened `--selftest` (exit 1, `applied=1 landed=1` each), every restore byte-identical with the clean run back at exit 0, 352 selftest cases** | BENCH.md's 2026-12-05 C2 section; §1 P25 is the row that still legitimately reddens the battery |
| "the 258 `does not exist, no permits for creation` lines are the core complaining the web layer asked for `/littlefs/app.js`/`style.css`, which this build does not carry — noise with a name" (§1 P10's classifier write-up, 2026-12-04) | re-counted from the bytes today, the number in those nine captures is exactly right: 136 `app.js` + 122 `style.css` = **258**. But the classifier's needle (`FS_MISSING_RE`, `tools/soak_logger.py:142`) is **path-agnostic**, so one bucket covers three different events across `logs/`: 226 `app.js` + 207 `style.css` (page files, benign), ~20 each for `/littlefs/diveN.bin` (the web listing asking for dive files that do not exist), and **23 `/littlefs/surface.tmp`** — which is not the web at all but `SurfaceStore::compact()`'s staging file (`surface_store.h:89`), i.e. a store-side event, and the fingerprint that identified §1 P25's full-ring compactions | §1 P10's write-up is unchanged where it is true; the bucket's meaning is narrowed here, and a soak's `nofile=` count must be read as "the VFS could not open a file", not as page noise |


| "`pio test -e native -e native_o2` → **1284 PASSED** (and **1266 at `994025d`**)", quoted in this document's P25 entry and in BENCH.md's gate table | never metered at any commit: the totals are the arithmetic of deltas (`1266 + 7 + 1 + 2 = 1276`, written as 1284). Re-measured 2026-12-06 in throwaway worktrees: **564** native-only at `7869755`, **555** at `994025d`; today **native 568, `native_o2` 568** (**1136** total, exit 0). The individual cases were always real — only the total was invented | this section's P4 entry, BENCH.md's gate table, and `tools/docs_audit.py --native`, which now re-measures the gate on every run and reddens a stale total
| `logskip=`/`surfskip=`/`contskip=` are "CUMULATIVE lost-record counters since boot" (`soak_logger.
| "a WDT-class panic therefore arrives with no bytes, on every build flashed to date" (§1 P27 as filed 2026-12-07) | the class splits: a `task_wdt` **abort** runs the panic handler and the writer — the 2026-12-08 pre-upload read found the reproduction crash's intact core named to the flashed app (`fc661f85…`), decoded exit 0 with full symbols (same-directory ELF rebuild of `2e92077`); only `TG0WDT_SYS_RESET` (P17's class) truly leaves nothing | §1 P27 (12-08 correction), §1 P28's attribution |
| "the stall is ONE inline `LOG LIST` parked 3 s in the flash handshake" (§1 P28 attribution, written 2026-12-08 the same day) | a snapshot cannot price one call: **3 single-command probes at the dive edge came back clean (exit 0)**; the shape is the **pump batch** — the drain loop processes all backlog between the once-per-pump feeds, and at 4–8 Hz one batch crosses 3 s; every rate datapoint (2 Hz clean, 4 Hz jam, gated-image jam inside the burst-10 allowance) fits the batch arithmetic | §1 P28 follow-up (correction), `logs/p28_single_20261208_221836_*` |
| "it **subscribes no idle task at all** … a hogged core tripping the watchdog through a CPU0 idle subscription is machinery this build does not run" (§1 M-2 as closed) | falsified by a live crash banner 2026-12-09: `IDLE0 (CPU 0)` named un-fed by the task_wdt — the CPU0 idle task IS subscribed, and hogged-core-0 is now a witnessed crash class (§1 P29); the §D line that said idle0 is subscribed and a web response hogging core 0 for >3 s panics into SAFE was the accurate one | §1 P29, M-2 entry (correction in place) |
| "a crash on a boot-less stretch of log cannot pass the clean gate" (the `panic_lines` rationale, 2026-11-30) — and by extension "the soak gate reddens on any crash" | the 2026-12-09 capture passes **every** old gate term: the crash boot was the ONLY boot in the logger's window (the startup boot predated the port-open, so `boots<=1` consumed it), and the task_wdt abort class printed no `panic'ed`/`Guru Meditation` line (`panic_lines` 0). Now hardened: `twdt_lines` (the banner, which a probe's deliberate `abort()` cannot print) and `safe_boots` join the gate; the real capture grades `--want twdt_lines=1` exit 0 / `--want twdt_lines=0` exit 1; selftest 56 exit 0, mutations both directions reddened by name | §1 P29 (instrument gap, closed same morning) |py`'s own comment, and the three fields the review names as the loss signal) — implying the soak watched them | true of the wire and of `hw_accept`, false of the 24 h grader: `soak_logger` never folded the tail, so the soak summary printed no loss figure and the replay had no such key — the one loss class that needs no client to trigger it was invisible to the long-run witness. Now folded (maxima + an era split) and joined the exit-code gate; **46 fixtures exit 0**, three mutations reddened, real-capture passes both eras | this section's P25 entry; BENCH.md's soak section

---

## 6. Consolidation log — what happened to the five documents

**Merged:** `docs/REVIEW_BATCH_A_2026-11-27.md` (282 lines), `_B_` (188), `_C_` (195),
`_D_` (385), `_E_` (355) — 1405 lines — into this file, then deleted. They were removed
rather than kept as a trail, because two open lists in one repo is how an item gets worked
twice or never; git history and the artifacts in `logs/` hold the evidence, and the last
commit holding them whole is named below.

**What was changed in the merged text, and only this:**

* each file's H1 dropped, replaced by a `### Round X — …` header inside §3;
* every `##` heading in a body demoted to `####` (and `###` to `#####`) so the section
  numbering of this file is unambiguous;
* each round's own "Still open" / "Residual risks" heading marked **superseded by §1**, so
  a stale list cannot be mistaken for the current one — the text underneath is unchanged,
  because it is what the §1 items were derived from;
* intra-document links to `REVIEW_BATCH_X_2026-11-27.md` retargeted to the round's section
  in this file. No other sentence was edited: the symptom/fix/test/verdict prose, every
  measured number, and every table is carried through verbatim.

**References rewritten to point here:** `BENCH.md` (the §C4 copy-size finding, and the
battery/warm-up/cross-check mentions), `PLAN.md` (§1's pin-table note and the review
pointer), `platformio.ini` (the `native_o2` gate comment), `tools/fence_probe.cpp` (the
m-4 residual citation), and the `hw_accept.py` / `pulse_witness.py` header comments that
cited batch letters. Nothing in `test/` read a review document, so no test changed.

**Re-run after the merge, on this tree, 2026-11-27:** `pio test -e native` **437/437**;
`pio test -e native -e native_o2` **874/874** — the two suites that read a *document*
(`test_flaglabels` parses §4 of the spec, `test_designwire` parses the design sheet) stayed
green, which is what shows nothing in `test/` depended on a removed review file;
`pio run -e esp32` SUCCESS at **RAM 56292 B (17.2 %)** and **Flash 1037513 B (79.2 %)**,
byte-identical to the pre-merge build, as expected when the only source change is a
comment; `pio run -e esp32_stalltest` SUCCESS; `tools/hw_accept.py --selftest` **131 legs,
0 failures**; and `tools/fence_probe.cpp`, whose citation was rewritten, recompiles clean.

Then a repo-wide grep for the removed paths:
`grep -rn 'REVIEW_BATCH' --include='*.md' --include='*.h' --include='*.cpp' --include='*.py' --include='*.ini' .`
returns nothing outside this file. The only mentions of the old filenames anywhere are
the five in §6 and the one in the header above — prose about the merge, not paths anything
has to resolve. `grep -rn 'docs/REVIEW'` resolves to this file everywhere it appears.

**Recovered from:** the five documents exist intact in git at the commit before the removal
(`git log --diff-filter=D --name-only -- 'docs/REVIEW_BATCH_*'` names it), and in
`docs/` history since `0eabfdd`. If this file ever contradicts a number in those
documents, **the documents are the primary record and this file is wrong** — fix it here
and say so in §5.

