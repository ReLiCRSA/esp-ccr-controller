# ESP-CCR Handset Protocol — v1 (revised 2026-11-24)

Revision of 2026-11-24: uplink overflow is now dropped whole on both transports
(§1). No line, id or field was added, removed or renumbered, so the version stays
v1 — a v1 client needs no change; what changed is that the firmware now does what
this document always said a long line should do.

The complete contract between the ESP-CCR nitrox CCR controller and any client
that commands it: the wired **handset** (UART2) and the built-in **web page**
(WebSocket) speak the *identical* line protocol through *one* command router on
the controller — there is no second path, and no client gets a private bypass
of the safety lockouts. What follows was derived from the shipped code and is
kept exact on purpose: this file is the compatibility contract for building a
handset (a library is provided in `handset/`, see `handset/README.md`).

Sources of truth (read these if a detail below seems wrong — the code wins):
`src/comms/uart_proto.{h,cpp}` (grammar), `src/comms/cmd_router.{h,cpp}`
(commands, refusals, replies), `src/comms/uart_link.cpp` (downlink cadence,
log streaming), `src/comms/session.{h,cpp}` (one shared session), and the
host suites `test/test_proto/`, `test/test_uartlink/`, `test/test_session/`.

---

## 1. Physical / transport

| Property | Value |
|---|---|
| Port | UART2 on the controller: **GPIO17 = controller TX**, **GPIO16 = controller RX** |
| Settings | **115200 baud, 8N1**, idle-low, 3.3 V logic |
| Wiring | handset RXD ← GPIO17, handset TXD → GPIO16, **common ground mandatory** |
| Framing | plain text, one command or one record per line; `\n` or `\r` (or both) terminate |
| Uplink limit | **max 64 characters** per command line. The 65th answers `ERR line too long` (at most one per 2 s) and the **whole line is then discarded**, terminator included: neither its tail nor its truncated prefix is ever executed. Keep commands ≤64 chars — the library refuses longer ones before they reach the wire |
| Uplink rate | **max 3 commands/s sustained, burst 10** (token bucket). Over the limit a command is **dropped unexecuted** — it never reaches the command router; the first drop of each 2 s answers `ERR rate limit`, later drops in that window are silent. See the rule block under the line limit |
| Downlink size | every downlink line fits in **1024 bytes**; clients should buffer ≥1024 |
| Auth / handshake | none on UART. The link is passive: the controller starts pushing telemetry immediately and forever |

### Why this physical layer, and what would replace it

The layer above is transport-agnostic on purpose: everything is lines, and the
firmment's session object hands each line to a `sink(text, ctx)` callback, so the
handset port and the browser WebSocket run the identical command path and the
identical refusals. Changing the wire is therefore a new link, not a new
protocol — which is why the choice below is about connectors and conductors, not
about the message formats in this document.

| Option | Verdict |
|---|---|
| **UART2, 3 conductors** (chosen) | Full duplex, which the protocol assumes: the controller pushes `T,` at 2 Hz while a command may arrive at any instant. Three wires, no parts, 115200 baud is ~100× the traffic. Hazard: GPIO16/17 are also the WROVER PSRAM pins — the boot heap line is the cross-check (~200 KB means no PSRAM mapped, so the pair is free; ~5 MB would mean this port cannot live there). |
| RS-485, 2-wire half duplex | Differential and rugged, but **half duplex breaks this protocol**: unprompted downlink plus uplink-at-any-time needs turnaround and collision rules that do not exist here. A 4-wire full-duplex transceiver pair keeps the bytes and the protocol untouched, and is the cheap answer if the problem is cable length or noise. |
| CAN (TWAI) | The best of the wired alternatives, because CSMA/BA arbitration keeps both ends able to speak unprompted. Classic ESP32 has a TWAI controller and the IDF driver ships in this toolchain. Cost: 8-byte frames, so a 62-byte `T,` line becomes 8 frames and needs a framing annex — chunk header, sequence, end marker, and a rule that turns bus-off into a protocol-visible condition. Worth revisiting for **multiple nodes** (the point-to-point limit is permanent), a console **metres** away, or **galvanic isolation** through the housing. |
| Single-wire / current loop / optical | Fewer conductors and (for the loop) isolation, at the cost of half duplex again. |
| BLE | No penetration at all, but 2.4 GHz dies in about ten centimetres of water: this is a **surface** transport, the same class as the web AP, not a handset-on-the-counterlung transport. |

Two of the reasons people reach for CAN or 485 are already covered here:
link-fault detection (the 2 Hz `T,` stream is a heartbeat; a handset that stops
seeing `T,` knows within a second) and noise margin on a short hose.

### Un-terminated bytes (verified on the bench, 2026-11-23)

Bytes that arrive without a line terminator **stay in the line buffer** and are
parsed as part of the NEXT line. Sending `XY`, then `AUTO\r\n`, is answered
`ERR unknown command` because the controller saw `XYAUTO`; the following
`AUTO\r\n` answers correctly. So one bad line costs one error reply and the
parser recovers by itself - a handset does not have to resynchronise.

This matters on the bench more than in the water: opening the handset adapter's
serial port resets the bridge ESP32, and the boot banner it prints goes out
straight into the controller's RX. Unless the harness sends a newline first and
discards the reply, the first command of a run is glued to that banner and fails
for a reason that has nothing to do with the firmware. `tools/hw_accept.py` and
`tools/web_probe.py` both flush this way; a bare newline answered
`ERR unknown command` is the proof that bytes were pending.

Note also that the link is **passive in both directions**: downlink lines
(`T,` at 2 Hz, `D,` at 0.5 Hz, `E,` as raised) start arriving the moment the
port is open, before any command has been sent. A client must not treat those as
replies.

### Over-long lines (rule fixed 2026-11-24; the bench observations below are what
### the firmware did before the fix)

A line longer than `proto::MAX_LINE` (64 characters) is **dropped whole**:

* `ERR line too long` is sent **once**, when the limit is passed.
* Everything after that point on the same physical line is discarded, including
  the terminator — the line never reaches the command router, in any form. It is
  not split in two, and the truncated first 64 bytes are never executed.
* The error text is rate limited to **one per 2 s**, so a wall of junk cannot
  storm the 6 KB-stack UART task with error replies. The rate limit gates the
  *message* only: a suppressed overflow is still discarded, and the next line is
  processed normally.
* A line of exactly 64 characters is valid — 64 is a capacity, not a refusal.

Both transports take that verdict, so an over-long send gets the same answer over
UART2 and over `/ws` (verified: `web_probe.py` compares them byte for byte).

**Command rate limit (P28, ruled 2026-12-08).** The controller enforces a token
bucket on the handset link: capacity **10 commands**, refilled at **3 commands/s**.

* A command that arrives with no credit is **dropped without executing** — it
  never reaches the command router, the dive-log store, or flash.
* The **first** drop in any 2 s window answers `ERR rate limit`; further drops in
  the same window are **silent**. As with the line limit, the rate limit gates
  the *message*, never the verdict: a suppressed refusal is still refused.
* Ten commands in one instant are legal (key-burst headroom); after that the
  sustained 3/s applies. Idling banks nothing beyond the burst.
* The number sits above the handset's real envelope (human cadence, low
  single-digit Hz at worst) and at the metered jam bracket: a same-day ladder
  (BENCH.md, 2026-12-08) survived 2 Hz and jammed the bridge task at 4 Hz,
  twice, ~4 s in. A stream past the limit is out-of-spec **by construction** —
  the bridge no longer has to survive it.

**What this replaced, and why the rule is now strict.** Until 2026-11-24 the UART
task handled overflow as it happened rather than at the terminator: it reset the
buffer and kept reading, so the rest of one physical line became a *second*
command; and in the rate-limited case it did not reset the buffer at all, so the
terminator dispatched the truncated first 64 bytes. Observed on the bench
2026-11-23 (pre-fix firmware):

| Send (each 204 bytes) | Answer then | Effect |
|---|---|---|
| `GET SP2 ZZZ…` (fresh 2 s window) | `ERR line too long`, then `ERR unknown command` | refused, and its tail ran as a phantom command |
| the same line again inside that window | `SP2=0.700` | **executed truncated** |
| `SET SP2=0.33 YYY…` after arming the window | `OK SAFETY`, and `GET SP2` read back `0.330` | **the write landed** |
| the same `SET` after the window expired | `ERR line too long`, value unchanged | refused |

A handset library never sends more than 64 bytes, so reaching this needs a
corrupted or mangled stream — which is exactly why the rule is strict now. A
client that receives an over-long line from its own side should assume nothing
happened, and should not retry blindly if the command had an effect: it cannot
know whether the controller saw the bytes at all. `hw_accept.py`'s framing phase
proves the three properties above on real wires.

The web transport differs in framing only: a WebSocket frame arrives whole, so
the server answers `ERR line too long` once, marks that answer `#1 dropped`, and
discards the frame (`web_server.cpp:136-146`). Same session, same router, same
refusal text — and since 2026-11-24 the **same verdict**, which is why
`tools/web_probe.py` compares all nine state-neutral commands, the over-long case
included, **byte for byte**.

The web transport (`ws://<controller>/ws`) feeds the same lines; it adds
WebSocket-only conventions:

| Line | When | Meaning |
|---|---|---|
| `#<lines>` | after every command answer | answer is complete; `lines` = **exactly** the number of answer lines just sent |
| `#<lines> dropped` | same, when the **command** was over the frame limit | the reply is `ERR line too long`; the flag tells the page its own command arrived truncated, not that the reply was cut |
| `#boot <uptimeMs> <freeHeap>` | once, when a socket opens | hello: uptime lets a page that connects after a reboot say so; the free heap rides along. **Not** an answer marker |

`#` can never start a protocol line, so nothing collides. A UART handset never
sees `#`.

A client must match the marker shape exactly (`#\d+` with an optional
` dropped`). Treating *any* `#` line as the end of an answer means stopping at
the `#boot` hello, and then every reply is attributed to the command after the
one that produced it — which is how `tools/web_probe.py` reported nine
cross-transport disagreements on firmware that was answering correctly.

## 2. Downlink cadence (UART; what a handset receives unprompted)

| Line | Every | Meaning |
|---|---|---|
| `T,` | 500 ms (2 Hz) | live telemetry |
| `D,` | 2000 ms (0.5 Hz) | decompression picture |
| `E,` | on change | event (alarm edges, mode change, cell voting changes, …) |

**Link health rule for handsets:** `T,` arriving at 2 Hz means the controller
is alive and the UART is intact. A handset must alarm when no line at all has
arrived for >3 s (the provided library does exactly this). A silent handset
link is a safety problem, not a UI problem.

## 3. Command lines (uplink) and their exact replies

Replies are always one line: `OK`, `OK <NOTE>`, or `ERR <reason>`. Some
commands answer with a data line instead of, or before, `OK` (marked below).
Refusals are honest `ERR` lines — a handset should display them, not hide them.

### Mode & diver controls

| Command | Reply | Notes |
|---|---|---|
| `AUTO` | `OK AUTO` / `ERR predive required` | AUTO is **refused until the pre-dive sequence passed**. No client can bypass it. |
| `MANUAL` | `OK MANUAL` | always accepted |
| `ACK` | `OK` / `OK SAFE RESTART` | acknowledge/silence current alarms. The diver outranks the machine: the condition persists and keeps alarming if it persists, but the latch/silence is honoured. In **SAFE mode** it means something else and bigger — see "SAFE mode" below. |
| `CHECK` | `OK CHECK` / `ERR dive active` | run the pre-dive sequence |
| `TEST CELLS` | `OK TEST CELLS` / `ERR test running` | start the cell pulse test; watch it via `GET CELLS` |
| `DECO` | `D,` line (no OK) | ask for the deco picture now |
| `CELLPROOF OVERRIDE` | `OK CLAMP LIFTED` / `ERR no clamp active` | lift the setpoint clamp imposed by a failed cell proof |

### Calibration

| Command | Reply |
|---|---|
| `CAL AIR` | `OK CAL AIR` / `ERR cal locked in dive` — **a receipt, not a verdict**: it starts (or queues) a ~12 s sampling window (1 Hz × 12, each cell judged stable against its own trend — see the rule under the codes below). Read the outcome with `GET CALAIR` or from the `E,<t>,7,<code>` event |
| `CAL AIR CLEAR` | `OK CAL AIR CLEAR` / `ERR cal locked in dive` / `ERR CAL AIR takes CLEAR` — **a receipt** (added 2026-12-04, §1 P19): the stored air point is erased. Destructive and immediate — no confirmation step — so the grammar demands the full word: a truncated `CAL AIR CLEA` is refused and starts nothing |
| `GET CALAIR` | `CALAIR,<code>,<age_s>,<samples>,<spread>,<raw0>,<raw1>,<raw2>,<warmup_left_s>` |
| `CAL O2` | `OK CAL O2 ARMED` / `ERR cal locked in dive` — **a receipt, not a verdict** (wired 2026-11-30): it asks the control task to arm the span sequencer. The arm itself can still be refused there (code 4: no air point this power-up). Read the outcome with `GET CALO2` or from the `E,<t>,8,<code>` event |
| `CAL O2 CONFIRM` | `OK CAL O2` / `ERR cal locked in dive` — **a receipt**: it starts the enrichment. Whether anything was armed, and how the run ended, is `GET CALO2` / `E,<t>,8,<code>` |
| `GET CALO2` | `CALO2,<code>,<age_s>,<pass>,<fail>,<raw0>,<raw1>,<raw2>` — `<pass>`/`<fail>` are octal cell masks (the `CELLS,` convention), `<raw0..2>` the per-cell raw counts at the O2 point (0 where the cell was refused a point). `CAL DEPTH` no longer exists: it was deleted from the grammar 2026-11-30 and answers `ERR unknown CAL target` |

**`OK CAL AIR` means the request was accepted.** The warm-up gate (cells must
polarise for 120 s after power-on) and the sampling result live in the control
task, so the verdict arrives on its own, two ways:

* **unprompted**: `E,<t>,7,<code>` the moment it ends (see the event table in §4);
* **on request**: `CALAIR,<code>,<age_s>,<samples>,<spread>,<raw0>,<raw1>,<raw2>,<warmup_left_s>`
  — the last verdict since this power-up and its age in seconds. The numbers are
  raw ADC counts, not ppO2: `<raw0..2>` are the per-cell air averages that were
  committed and `<spread>` the worst per-cell spread across the window; unfitted
  channels read 0. `<warmup_left_s>` is meaningful only with code 3.

| `<code>` | meaning | sent as an `E,` id 7 value |
|---|---|---|
| 0 | no `CAL AIR` since this power-up (all other fields 0) | never |
| 1 | sampling; `<samples>` is progress out of 12 | never |
| 2 | calibrated: air point committed for every fitted cell | yes |
| 3 | refused: cells still warming up, `<warmup_left_s>` to go | yes |
| 4 | aborted: a dive started (CAL AIR is a pre-dive act) | yes |
| 5 | failed: no cell window stayed inside its stability band before the patience ran out (see the rule below) | yes |
| 6 | failed: no fitted cells to sample | yes |
| 7 | failed: **bad cells** — a fitted cell's window average is under the air floor (`CELL_AIR_MIN_MV`, 9 mV at PGA=16 = 1152 raw counts), so no air point was written (rule below the table) | yes |
| 8 | the stored point was **discarded** by `CAL AIR CLEAR`. Every number except `<code>` and `<age_s>` is 0: an erase has no samples, no spread and no raws to report — and the RAM overlay was reset with the flash record | yes |
| 9 | the discard **failed**: the flash record did not read back as gone, so a point may still be stored. Treat the calibration as present until a `CAL AIR` says otherwise (never observed on this bench — this is the refusal direction of a destructive act) | yes |
| 10 | **a state, not a verdict**: this boot loaded a valid air point from flash and nothing has run `CAL AIR` since power-up. `<raw0..2>` are the counts that were loaded — the same numbers the console's `cal air: loaded from flash` line prints — `<samples>`/`<spread>` are 0 because nothing was sampled this power-up, and `<age_s>` reads as **uptime** (the record's instant is the boot). Superseded by code 1/2/5/7 as soon as `CAL AIR` runs | **never** |

**The air floor (code 7, added 2026-12-03).** A calibration is a write, and a
write needs a gate: every fitted cell's window average must reach `CELL_AIR_MIN_MV`
(9 mV at the ADC input, which at PGA=16 is 1152 raw counts). A cell that cannot
make that in air is tired, shorted, not connected, or on the wrong input — and an
air point written from it would mis-scale every ppO2 this machine votes with and
injects against for the rest of the power-up. The response is to refuse with code 7
and **write nothing**: no clamping the reading up, no partial point for the good
cells, and no diver alarm — this is a gate on a calibration, not a verdict about
the loop. The `<raw0>,<raw1>,<raw2>` fields of the `CALAIR,` answer carry the
averages behind the refusal, so the client (and the console's `cal air: FAILED (...)
cellN=…` sentence) says which cell and by how much; an unfitted channel is never
judged by this floor. A healthy cell on this bench reads ~1490 counts (11.6 mV) in
air, so the floor sits at ~78% of a live air signal — it catches a dying cell, not a
cold one, and cold is what the warm-up gate (code 3) is for.

**What "settled" means** (rewritten 2026-11-26, because the old rule could not be
met by real cells). Every present cell is judged against **its own least-squares
trend across the window**, not against a flat line: samples must sit within
`spreadMax` raw counts (40 as shipped) of that trend, at most `outlierMax` (2) of
them per cell may step outside — a momentary excursion across a neighbour cell's
level is normal electrochemistry and is *counted, not discarded* — and the trend
itself may move at most `driftMaxPerS` (10 counts/s). A stability violation
restarts the count and the wall-clock patience is 90 s, so code 5 means "one cell
was genuinely unstable for a whole window", not "the cells are too noisy to ever
pass". `<spread>` is reported as the worst per-cell min-to-max range over the
window, so a client can see how far the accepted window actually wandered.

The codes are append-only: never renumbered, new outcomes are added on the right,
and an unrecognised code means "a verdict this client has no name for", not an
error. A client that renders code 0 as "no calibration since power-up" is telling
the truth; one that renders it as a green tick is not. With code 10 on the books, code 0
now means the narrower thing: no verdict this power-up **and** no point loaded off flash.

**`CAL AIR CLEAR`, and why a stored point needs an un-store (codes 8/9/10, added
2026-12-04, §1 P19).** A point that survives power-up is a stored belief, so there has to
be a way to stop believing it: a diver who swaps a cell pack must be able to discard the
old counts instead of running a 12 s calibration just to overwrite them. The act erases
the flash record **and** the RAM overlay together, then re-seats the cells to the factory
slope — which also drops the **O2 span** derived from that discarded air point, because
after a pack swap no number coming from the old cells should still be in the chain. It
cancels an in-flight `CAL AIR` window, refuses if a `CAL O2` arm is waiting, and is locked
mid-dive like every other calibration act. It is idempotent: a second CLEAR answers code 8
again, with the console saying there was no point to discard (and naming **no** raws, since
naming the reseed's floor counts beside a "discarded" verb would show numbers that were
never thrown away). The erase is verified by reading the record back through the same reader
a boot uses; if that read-back fails the answer is code 9, never a quiet 8. Code 10 is the
read side of the same append: a client can ask whether this boot is calibrated **from
flash**, and the answer carries the counts, so console and wire join by number — witnessed
on metal as boot line `raw cell0=1616 cell1=1608 cell2=1494` against
`CALAIR,10,8,0,0,1616,1608,1494,0`. The action bit behind the verb is **`1 << 15`**: bits
5..8 were retired by the calibration router and are never recycled, so an old handset's
bit map still means what it meant.

**`CAL O2` — the bench span point, wired 2026-11-30.** The two commands are arm
and confirm, and BOTH replies are receipts, exactly like `CAL AIR`. The arm's
real gate (an air point must exist for this power-up), the enrichment (the
control task paces the valve through the injector's own non-AUTO pulse path —
high wall, cutoff, duty and gap all enforced there, never re-implemented at the
call site) and the per-cell solver verdicts (`CAL_SLOPE_BAND`) all arrive as
the verdict, two ways:

* **unprompted**: `E,<t>,8,<code>` the moment it ends (see the event table in §4);
* **on request**: `CALO2,<code>,<age_s>,<pass>,<fail>,<raw0>,<raw1>,<raw2>`
  — the last verdict since this power-up and its age in seconds.

| `<code>` | meaning | sent as an `E,` id 8 value |
|---|---|---|
| 0 | no `CAL O2` since this power-up (all other fields 0) | never |
| 1 | armed, waiting for `CAL O2 CONFIRM` | never |
| 2 | running: enriching or settling | never |
| 3 | done: sampled and solved; the per-cell verdicts are in `<pass>`/`<fail>` | yes |
| 4 | refused at arm: no air point this power-up (run `CAL AIR`) | yes |
| 5 | refused at confirm: nothing was armed | yes |
| 6 | aborted: a dive started mid-run (CAL O2 is a bench act) | yes |
| 7 | aborted: ppO2 crossed `CAL_O2_MAX_PPO2` | yes |
| 8 | aborted: the loop never reached `CAL_O2_TARGET` in time | yes |

A cell in `<fail>` **keeps its old calibration**: the solver refuses a slope
outside `CAL_SLOPE_BAND` of the previous one, and a cell that barely rose
between the two points, because a lying calibration is worse than an old one.
`<rawN>` for a refused cell reads 0 — no O2 point was stored for it. The codes
are append-only, same rule as the CAL AIR table above.

`CAL DEPTH` was **deleted from the grammar** 2026-11-30 and answers
`ERR unknown CAL target`: no depth trim was ever built and none is planned —
the bench runs the depth chain accurately as-is, and the pre-dive DEPTH step is
what proves the sensor healthy (a health check, not a calibration). Following
the `PULSE` precedent (§8), a verb with no consumer and no plan gets deleted
rather than left parsing. The paragraph this one replaces — the 2026-11-24 rule
that both commands were refused, not acked, because nothing consumed them — is
kept in the changelog below as recorded; it still holds for `CAL DEPTH`, whose
replacement answer is a syntax error, and it is the reason the two new action
bits are 13/14 and never the retired 5/6.

### Dive lifecycle

| Command | Reply | Notes |
|---|---|---|
| `DIVE START` | `OK DIVE` / `ERR dive active` (+ `ERR LOG FAILED: dive unrecorded` if the dive file could not open) | starts logging; **also turns the WiFi radio off** and remembers to restore it at dive end — unless the diver had already turned WiFi off themselves. Since 2026-11-26 the *radio* returns when the depth hold clears (§4 `WIFI,`), not automatically at dive end: a dive ended at 8 m restores the intent and keeps the antenna off the loop |
| `DIVE END` | `OK DIVE` / `ERR no dive` | closes the dive file; restores the WiFi **intent** only if `DIVE START` dropped it; the radio itself follows the policy — read `GET WIFI` |
| `WIFI ON` | `OK` / `ERR wifi locked in dive` | the radio never comes back on during a dive. Out of the dive the word sets the **intent**: it answers `OK` and starts the radio when nothing holds it, and answers `OK` while a DEPTH hold keeps the radio down (`GET WIFI` then reads `WIFI,0,3,0` — the intent is on, the reason is depth). It also clears an IDLE hold — that is the word's exact answer to "nobody connected, so we sat down" |
| `WIFI OFF` | `OK` | diver's choice is remembered; dive end will not re-enable, and **no auto-on ever overrides it** — depth and idle only ever restore what the machine took |

### Status queries

| Command | Answer line(s) |
|---|---|
| `GET T` | one `T,` line (same format as periodic) |
| `GET D` | one `D,` line |
| `GET PRE` | `PRE,` line |
| `GET CELLS` | `CELLS,` line |
| `GET PROOF` | `PROOF,` line |
| `GET FAULT` | `FAULT,` line |
| `GET DS` | `DS,<locked>,<used>,<healthy>,<age_s>,<identity>` — which chip is producing the metres, and whether the controller is using it (see §4) |
| `GET WIFI` | `WIFI,<on>,<held_by>,<idle_left_s>,<stations>` — whether the radio is up, who is holding it down, and how many stations are on it (see §4) |
| `GET HIST` | 3 × `HIST,` lines / `ERR no histogram` |
| `GET CALAIR` | `CALAIR,<code>,<age_s>,<samples>,<spread>,<raw0>,<raw1>,<raw2>,<warmup_left_s>` — the air calibration's verdict (§3) |
| `GET CALO2` | `CALO2,<code>,<age_s>,<pass>,<fail>,<raw0>,<raw1>,<raw2>` — the span calibration's verdict; masks octal (§3) |
| `GET TIME` | `TIME,<epoch>,<source>,<age_s>` — wall clock (see Wall clock below) |
| `GET HEAP` | `HEAP,<free>,<min>,<big>,<refusals>,<aborts>` — the memory the web exports live or die by, how many of them it has refused this boot, and (appended 2026-11-29, §1 P15) how many download streams it cut mid-flight (see §4) |
| `GET SCHEMA` | one `K,` line per settings key |
| `GET <KEY>` | `<KEY>=<value>` for a settings key |
| `GET *` | one `<KEY>=<value>` line per settings key (36 keys today) |

### Settings

`SET KEY=VALUE` — VALUE is **the rest of the line** (may contain spaces;
important for `AP_SSID`/`AP_PASS`). Reply `OK`, or `OK SAFETY` when the key is
safety-relevant (the client should event-log these), or:
`ERR dive locked` (key is frozen while a dive runs), `ERR bad value`,
`ERR unknown key`, `ERR key too long`, and registry validation reasons
(`wants ON/OFF`, `value too long`, `value too short`).

A value is **never quietly shortened**: the parser carries up to 39 characters and
answers `ERR value too long` beyond that, so what the registry validates is exactly
what the client sent (§8 for the defect this replaced — a 23-character parser field
behind an 8..31-character published range). Whatever refused, the key's value did not
move; a client that needs certainty reads the key back.

The authoritative key list with types, ranges and flags is **self-describing at
runtime via `GET SCHEMA`** — build the handset settings UI from that, not from
a hard-coded table. Section 6 lists today's keys for reference.

### Wall clock (`TIME SET`)

The controller has **no RTC chip**, and its access point has no uplink, so
there is nothing to take time from: a client at the surface IS the time
source. This is a command, deliberately **not** a settings key — settings
live in NVS, and resurrecting a saved epoch after a battery pull would date
every dive in the log with a number from a previous life, in silence.

| Command | Reply |
|---|---|
| `TIME SET <epoch>` | `OK TIME` / `ERR epoch out of range` / `ERR safe mode` |
| `GET TIME` | `TIME,<epoch>,<source>,<age_s>` |

* `<epoch>` is unix seconds, decimal digits. The accepted window is
  **2000-01-01 .. 2100-01-01**; anything outside is refused and changes
  nothing (a plausible-looking wrong epoch is worse than no epoch — every
  reader of the log would believe it).
* `<source>`: `0` never set since this power-up, `1` set by a command,
  `2` carried across a reset the **firmware performed on itself** (panic,
  watchdog, SAFE-mode `ACK` — RTC no-init memory survives those). It does
  **not** survive the EN pin or a battery pull: on this board EN is a
  CHIP_PU power-down, measured on the bench 2026-11-24 — the next boot
  reports `rst:0x1 (POWERON_RESET)` and the clock is honestly `unset`, never
  a date from a previous life.
* `<age_s>`: seconds since the clock was set.
* Allowed during a dive: the dive header was stamped at `DIVE START`, so a
  mid-dive `TIME SET` cannot rewrite the running dive, and a surface client
  that has only now noticed the unset clock should fix it before the **next**
  dive rather than be refused. Refused in SAFE mode: the chain is not running,
  so no client may author anything.
* A battery pull **or an EN cycle** clears the clock. **Set it at the surface
  after every power-up.** A dive started with the clock unset is still
  recorded (epoch 0, an `E,,15` row inside the dive file, and `clock-unset`
  in the CSV date column) — refusing to log a dive over a calendar is the
  worse failure.

The built-in web page posts its own clock (`TIME SET`) every time its
WebSocket opens, so a phone at the surface is normally the one setting it.

### Dive log

| Command | Answer |
|---|---|
| `LOG LIST` | `OK` then zero or more `L,<slot>,<epoch>,<seq>` lines, **newest-written first** (by `<seq>`; unsequenced legacy dives list last, slot-descending) |
| `LOG EXPORT n` (n = 1..10) | `OK` then the dive as lines: `DIVE,<slot>,<startEpoch>,<codec_version>,<row_format>,<iso_utc>` followed by `S,` snapshot rows, `E,` event rows and one `M,` totals row (format §5). **Refused mid-dive**: `ERR export locked in dive` (decision 2026-11-27 — an export streams off the same flash the live dive file is being written to; see §5). `LOG LIST` stays open, and since 2026-11-28 the web's `/dive/N.csv` obeys the same rule — `409 export locked in dive` (§5) |

The fourth `L,` field, `<seq>`, is the dive sequence: the order dives were
written, 1 upward, `0` = unknown (files written before 2026-11-24). Without
it a full FIFO on a board with no clock is ten dives and no order — slot
numbers stop meaning anything once eviction rotates, and the epoch is 0 when
nobody set the clock. It is also the key eviction orders by (PLAN 16: with
every epoch 0, eviction hammered slot 1 and destroyed the newest dives).

### SAFE mode (what a handset can and cannot do)

The controller boots into SAFE when it cannot account for its own last reset
(supervisor-detected task stall, watchdog, brownout, panic). The control chain
is **not running** in that state, and the protocol divides cleanly:

| | behaviour in SAFE mode |
|---|---|
| downlink | `T,`/`E,` **keep streaming** and `T,` carries mode `SAFE`. `D,` **goes quiet**, and `DECO`/`GET D` answer `ERR no deco picture: control not running` (since 2026-11-28). That is deliberate: the `D,` line is the ControlTask-published deco picture, and a SAFE controller has no chain that ever computed one — printing zeros (the pre-change behaviour) put a fake "no stop, 0 NDL" plan on a diver-facing deco line, which is exactly what this protocol refuses to do. Treat a missing `D,` as the same fact `T,`'s mode field already states. The mode field is asserted by the link, not by the control chain: the chain is stopped in SAFE and would report whatever it last had, so the router's lockout is the source of truth. |
| every command except `ACK` | `ERR safe mode` |
| `ACK` | `OK SAFE RESTART`, then the controller restarts itself cleanly |

* `ERR safe mode` is a refusal like any other: match the `ERR` prefix, and treat
  the reason text as informational — wording may change, the refusal may not.
* `ACK` here is a **restart**, not an alarm silence, and a handset should label
  it that way. Why a restart rather than resuming control where it stands: SAFE
  is entered because a task died, and continuing on a task set that just lost
  its stack is a state nobody can reason about — a second failure mid-dive would
  find the diver already breathing from it. A clean boot is the state the
  firmware was designed to come up in, and it is the same recovery a power-cycle
  gives, reachable with a button instead of wet hands on a connector.
* That restart is a software reset: settings come back from NVS, the dive log is
  intact, and the boot is normal — the fault record is one-shot, so it does not
  re-latch into SAFE.
* A malformed line is still reported as a malformed line (`ERR unknown command`)
  even in SAFE mode: the reason says what is wrong, not merely that the machine
  is locked.
* The web AP stays offline in SAFE mode. The handset link is the only client
  that comes up, and it comes up for `ACK`.

A handset should detect SAFE from the `T,` line's mode field rather than from an
`ERR` — the downlink never stopped, so the state is visible before the diver
tries anything.

### The complete refusal vocabulary

The grammar, the router, the settings registry and the link layer between them
answer **exactly** these `ERR` strings — every one is published here, and a
handset may match on them verbatim. This list is graded **two ways** by
`tools/docs_audit.py`: a refusal quoted above that no code path emits is a
ghost, and a refusal the firmware answers that this section never names is
unpublished — a client coded from this document alone could not handle it.
The vocabulary is append-only like everything else here: a new refusal string
is a protocol decision and must land in this table in the same change that puts
it on the wire. Retired phrases (the 2026-11-24 not-implemented refusal)
keep their history in the §8 notes and are never re-issued with a new meaning —
which is why this table quotes only strings the firmware answers today.

| Refusal | Answers this | When it reaches the wire |
|---|---|---|
| `ERR empty` | parser | the line held nothing after trimming (§2) |
| `ERR line too long` | link/parser | an upline longer than MAX_LINE: dropped whole, never truncated-and-run (§1–2) |
| `ERR unknown command` | parser | no verb matches — where retired verbs like `PULSE` and `CAL DEPTH` land |
| `ERR bad command` | router | defensive fallback when the parser failed without naming a reason |
| `ERR reply overflow` | router | the full reply would not fit the send buffer: refuse rather than emit half a line |
| `ERR SET needs KEY=VALUE` | parser | `SET` with no payload |
| `ERR SET needs '='` | parser | `SET` payload with no `=` |
| `ERR key too long` | parser | the key does not fit the field; measured, never truncated (§2.1) |
| `ERR value too long` | parser/registry | the value exceeds the transport field or the key's own bound (§2.1 — the same phrase on both layers) |
| `ERR SET empty value` | parser | nothing after the `=` |
| `ERR bad key` | parser | the key is malformed (illegal characters) before the registry sees it |
| `ERR unknown key` | registry | well-formed key that no table entry has — for both `GET` and `SET` |
| `ERR empty value` | registry | a key that requires content got none |
| `ERR value too short` | registry | below the key's published minimum |
| `ERR not a number` | registry | a numeric key got non-numeric text |
| `ERR needs integer` | registry | an integer key got a decimal value |
| `ERR out of range` | registry | outside the key's published bounds |
| `ERR wants ON/OFF` | registry | a boolean key got neither ON nor OFF |
| `ERR bad value` | router | a rejected value whose registry reason was empty; the fallback phrase |
| `ERR CAL needs target` | parser | bare `CAL` |
| `ERR unknown CAL target` | parser | a target other than AIR / O2 — where `CAL DEPTH` lands since 2026-11-30 |
| `ERR CAL AIR takes CLEAR` | parser | a third `CAL AIR` word that is not exactly `CLEAR` — a typo is a syntax error, never a 12 s window (§1 P19) |
| `ERR TEST needs CELLS` | parser | `TEST` takes only CELLS |
| `ERR CELLPROOF needs OVERRIDE` | parser | `CELLPROOF` takes only OVERRIDE |
| `ERR DIVE needs START/END` | parser | bare `DIVE` |
| `ERR unknown DIVE action` | parser | a second `DIVE` word other than START / END |
| `ERR LOG needs LIST/EXPORT` | parser | bare `LOG` |
| `ERR unknown LOG action` | parser | a `LOG` action other than LIST / EXPORT |
| `ERR LOG EXPORT needs index` | parser | `LOG EXPORT` with no index |
| `ERR bad dive index` | parser | not a number, trailing characters, or outside 0..MAX_DIVE_SLOTS — measured, never clamped |
| `ERR TIME needs SET` | parser | bare `TIME` |
| `ERR unknown TIME action` | parser | a `TIME` action other than SET |
| `ERR TIME SET needs <epoch>` | parser | `TIME SET` with no value |
| `ERR TIME SET takes one value` | parser | trailing junk after the epoch |
| `ERR epoch must be digits` | parser | the value is not all digits |
| `ERR epoch out of range` | router | digits, but not a believable dive date — policy lives here, not in the grammar |
| `ERR WIFI needs ON/OFF` | parser | bare `WIFI` |
| `ERR WIFI wants ON or OFF` | parser | a `WIFI` word other than ON / OFF |
| `ERR bad cal` | router | defensive default of the CAL switch: every CalAction has an answer, so this is unreachable while the enum stays complete — published so no client ever has to guess it |
| `ERR predive required` | router | AUTO asked before the pre-dive sequence passed — no client bypass exists |
| `ERR dive active` | router | `CHECK` while a dive is open |
| `ERR no dive` | router | `DIVE END` with no open dive |
| `ERR test running` | router | `TEST CELLS` while a cell test already runs |
| `ERR no clamp active` | router | `CELLPROOF OVERRIDE` with no clamp to lift |
| `ERR cal locked in dive` | router | any CAL action mid-dive |
| `ERR wifi locked in dive` | router | `WIFI ON/OFF` while a dive is open |
| `ERR dive locked` | router | `SET` of a dive-locked key mid-dive |
| `ERR safe mode` | router | a command SAFE mode refuses — see SAFE mode above |
| `ERR no histogram` | router | `GET HIST` before any dive produced one |
| `ERR no deco picture: control not running` | router | `DECO` while the control loop is not answering |
| `ERR schema not primed` | router | `GET SCHEMA` before the schema is primed (early boot) |
| `ERR no such dive` | link | `LOG EXPORT n` names an empty slot or a file that will not open (index 0 answers this on purpose — the published v1 behaviour) |
| `ERR no log store` | link | `LOG LIST`/`LOG EXPORT` on a build with no store wired |
| `ERR LOG FAILED: dive unrecorded` | link | follows `OK DIVE`: the dive log could not be opened or closed — the dive ran, its record did not (§3 DIVE START) |
| `ERR settings not saved` | link | follows a SET receipt: values live in RAM, the flash write failed (saves happen between dives only) |
| `ERR clock not set` | link | follows `OK TIME`: the RTC write failed, the epoch did not move |
| `ERR export locked in dive` | export gate | `LOG EXPORT` (and `/dive/<n>.csv`, same phrase) while a dive is open |

## 4. Downlink line formats (exact)

### `T,` telemetry (2 Hz)

```
T,<depth_m>,<voted_ppo2>,<cell0>,<cell1>,<cell2>,<setpoint>,<MODE>,FLAGS0x<hex>,<batt_V>
e.g. T,18.35,0.712,0.708,0.715,0.711,0.700,AUTO,FLAGS0x10,12.41
```
Fields: depth 2 decimals, ppO2/setpoint/cells 3 decimals, battery volts 2
decimals. `<MODE>` ∈ `STANDBY | AUTO | MANUAL | SAFE`. **Today the firmware
emits only `STANDBY` (no dive running), `AUTO` and `MANUAL`** — `SAFE` is in
the grammar (a client must parse it, and a future build will use it) but the
supervisor's SAFE policy currently surfaces as a reset into standby with the
alarm flags set, not as `SAFE` on this line. **FLAGS byte bits:**

| bit | meaning |
|---|---|
| 0 | ppO2 low — the voted loop is under the low-oxygen alarm threshold (`ALLO_LOW`), **or** the loop is collapsing: alarm bit 9 (hypoxia: every still-trusted cell falling together faster than the dropout slope) lights this bit too since 2026-12-03, as well as bit 3. Two conditions, one marker, because from the diver's side they are the same instruction — breathe more / stop — and a handset that reacts only to the low marker was blind to the machine's own "your loop is falling" verdict. It also puts hypoxia at the level the controller raises it (critical), where bit 3 is only major. Both conditions remain distinct in the controller's alarm word, in `E,` alarm rows (id 9 = hypoxia, id 0 = low) and on the console |
| 1 | ppO2 high |
| 2 | cell drift (voting excluded a cell / disagreement) |
| 3 | sensor-class failure — aggregates sensor fail, sensor stale, stuck-open valve, hypoxia |
| 4 | battery — the power this machine runs on is not trustworthy: the pack below `VBAT_MIN`, **or** a pack reading this chemistry cannot produce (an open divider, a sense pad on its rail), **or** the coil rail **faulted under the fire witness** (a commanded drive window whose node never reached the pull-in line, or the rail above rating, or held high with nothing commanded — judged on builds with the rail sense fitted, `VRAIL_SENSE=1`, which is the shipping build since 2026-12-03; a build with `VRAIL_SENSE=0` says so on boot and in HB and never raises this half). One bit, because what the diver does is the same in every case; the console says which one it is |
| 5 | setpoint clamp active (cellproof ban) |
| 6 | cell proof currently FAIL |
| 7 | CNS over the diver's alarm limit (added 2026-11-27) |

The full controller alarm word has 10 bits, and the FLAGS byte is a
**projection** of it, not a copy: alarm bits 3, 6, 7 and 9 (sensor fail, stuck
open, sensor stale, hypoxia) arrive as bit 3 because from a handset's point of
view they are one fact — *the loop is not telling you what you need, act now*.
CNS was never in that group, and until 2026-11-27 the firmware **dropped it on
both transports** while its own comment claimed the aggregate covered bits 6..9.
That silence was the finding, not the grouping: a diver over his CNS limit is
not reading a sensor fault, and the two facts ask for different actions. Bit 7
is therefore **newly named**, not renumbered — the fault each of bits 0..6 means
has been published since v1, so this is an append inside the byte's free top bit
and no client needs to re-validate. A handset that ignores
bit 7 is exactly as correct as one that stops reading at FLAGS: it sees fewer
facts, never different ones. The controller's alarm word itself is untouched —
the `E,*,1/2` alarm rows still carry the same 10 bit ids — and the web page's
pill table now names bit 6 (proof FAIL) and bit 7 (CNS) for what they are.

One alarm condition lights **two** published bits, by the owner's decision of
2026-12-03: hypoxia (alarm bit 9) arrives as bit 3 as it always did **and** as
bit 0, the ppO2-low marker. That is a widening of bit 0's *membership*, not of
its meaning — bit 0 has always said "oxygen is low, act", and a collapsing loop
is that fact arriving at speed. The same kind of widening bit 4 has already been
through twice (an implausible pack reading, then the coil rail). What a client
must know: bit 0 can now be lit while `<voted_ppo2>` is still comfortably above
`ALLO_LOW`, because the verdict behind it is the **rate**, not the level — a
handset that asserted "bit 0 means the number is under the threshold" would be
making a claim the controller never made. Bit 3 keeps hypoxia, so a client that
already read bit 3 changes nothing; a client that reads only bit 0 stops missing
a falling loop. `test/test_flaglabels` grades the mapping as an EXACT set per
condition (dropped, narrowed, or a bit no row names all redden), and §4's bit-0
and bit-3 rows both have to name hypoxia for the join to pass.

A handset must treat bit 0 and 1 as critical (ppO2 low = act immediately), 3 as
major; bit 7 is a warning, the same level the controller raises it at.

`<voted_ppo2>` is the number the diver is shown, which while the vote has
**failed** is the last ppO2 the controller believed rather than this cycle's
measurement (a hard `0.00` there would be a hypoxia that never happened, argued
with the machine's own "I cannot see your loop" alarm) — **bit 3 is the marker
that says it is held**, exactly as `D,`'s `-1` NDL is its "no number" marker, and
the grammar above is unchanged either way.

### `D,` decompression (0.5 Hz)

```
D,<ndl_min>,<deco_total_min>,<ceiling_m>[,<stop_depth>|<stop_min>]...,<cns_pct>
e.g. D,17,24.5,6.00,6|4.5,3|20.0,12.3
```
`<ndl_min>`: integer; **480 = effectively unlimited; -1 = unknown (no valid
vote yet — show "—", never 0)**. Since 2026-11-28 the dive file's `ndl` column
uses the **same pair** (§5.1), so one parser table serves both surfaces. Stop
pairs appear between ceiling and CNS,
zero or more (max 8), depth integer metres, minutes 1 decimal. CNS % is last
(1 decimal). A client that ignores stop pairs must still find CNS as the
**last** field — new pairs are only ever inserted before it (append-only rule, §7).

### `E,` event (on change)

```
E,<t_s>,<id>,<value>
```
`t_s`: seconds since dive start. Before the first dive has ever started it is
seconds since controller boot (the reference is **not** reset at dive end, so
post-dive events keep counting from that dive's start).

`id`/`value` — the ids are protocol-visible and **never renumbered**, but note
the split: only the marked ids are actually published by today's firmware.

| id | event | value | published today? |
|---|---|---|---|
| 1 | alarm raised | alarm bit index (0..9 of the full alarm word) | yes |
| 2 | alarm cleared | alarm bit index | yes |
| 3 | mode change | 1 = AUTO, 2 = MANUAL | yes |
| 4 | setpoint change | setpoint × 100 (0.70 bar → 70) | yes |
| 5 | cell excluded from vote | channel 0..2 | yes |
| 6 | cell rejoined the vote | channel 0..2 | yes |
| 7 | air calibration verdict | the `CALAIR,` status code (2 OK, 3 warm-up, 4 diving, 5 unsettled, 6 no cells, 7 under the air floor, 8 point discarded by `CAL AIR CLEAR`, 9 discard failed — **code 10 never appears here**: a boot-loaded state is not an event, §3) | yes: one row per verdict, never one per sample |
| 8 | CAL O2 verdict (wired 2026-11-30) | the `CALO2,` status code (1 armed, 2 running, 3 done, 4 no air point, 5 not armed, 6 diving, 7 ceiling, 8 timeout — §3) | yes: one row per verdict, never one per tick (1 and 2 are not verdicts) |
| 9 | cellproof PASS | unproven-high mask (bit per cell) | yes |
| 10 | cellproof FAIL | 0 | yes |
| 11 | setpoint clamp ON (cellproof FAIL capped the setpoints) | 0 | yes (edge: once per clamp, not once per cycle) |
| 12 | setpoint clamp OFF | 1 = lifted by the diver's `CELLPROOF OVERRIDE` | yes |
| 13 | pre-dive PASS | 0 | **not on the wire**: recorded in the surface log instead (§5.1), where a pre-dive result is a fact about the machine rather than about a dive |
| 14 | controller reset | — | **no** (reserved) |
| 16 | pre-dive FAIL | the step that failed, by its **address**: 0 warm-up, 1 air, 2 solenoid/FIRE, 3 depth, 4 battery, 5 inject/rise — the same numbering as the `PRE,` fields, NOT the order they ran (which is 0,1,2,4,3,5 since the 2026-12-04 split) | **not on the wire**: surface log only (§5.1) |
| 15 | dive started with no wall clock | 0 | dive **file** only (written into the dive at `DIVE START`; not streamed live) |
| 19 | settings **clamp verdict**: a `SET` (or a stored pair at boot) was legal per key and clamped between keys on the way to the chain | the clamp bitmask: bit0 `ALLO_HIGH`, bit1 `CUTOFF`, bit2 `PULSE_MS`, bit3 `DUTY`, bit4 `SP_ORDER`, bit5 `GF_ORDER`, bit6 `BAND_ORDER` — the same seven names the console prints | yes: one row per apply that clamped anything, never a row when nothing was clamped; added 2026-11-27 (§6) |

Do not build a "pre-dive passed" *notification* on the remaining reserved ids —
it never arrives. Learn the same facts from what is live now: `GET PRE` (poll,
`PRE,` line), `GET PROOF` / the `T,` FLAGS clamp bit (5) for a clamp, and
`GET CALAIR` or `E,*,7,<code>` for the air calibration.

Ids 13 and 16 are the interesting middle case: the firmware **does** record a
pre-dive verdict durably, but in the surface log rather than on this stream,
because the dive a failure prevents never happens and so there is no dive file to
put the row in. A handset that wants that history today has no command for it
(§8); it can only poll `PRE,` while it is listening.

Ids 11/12 are published as **edges**: a FAIL lasts hundreds of control cycles,
and one row each is what the dive file needs (id 10 says the verdict, id 11 says
the consequence the diver can act on, id 12 says who lifted it — value 1, the
diver, because a FAIL never re-arms itself).

### Status answer lines

```
PRE,<warmup>,<air>,<solenoid>,<depth>,<battery>,<passed>,<inject>
```
step status ∈ 0 PENDING, 1 RUNNING, 2 PASS, 3 FAIL; `passed` 0/1.

**The step numbers are addresses, not the running order.** Fields 1-6 are what
they were before 2026-12-04 and are never renumbered or moved: five step
statuses, then `passed`. The sixth step (`<inject>`) was **appended after
`passed`** on 2026-12-04, exactly like a new trailing field on any other answer
line — a client that reads through field 6 sees byte-for-byte what it read then,
and inserting a status *before* `passed` would hand every existing client another
step's status as "this dive passed". `handset/handset_link.h::parsePre()` accepts
both the 7-field and the 8-field line; a step the shorter line never mentions
stays PENDING rather than being guessed.

What each step now answers (the 2026-12-04 sequence split, PLAN.md):

| field | step | answers |
|---|---|---|
| 1 | 0 warm-up | the cells have had `PREDIVE_WARMUP_MS` (30 s) to polarise — pure time, no sensor |
| 2 | 1 air | every fitted cell reads air, steadily, and they agree |
| 3 | 2 solenoid = **FIRE** | the valve fired the required pulses **and** the coil rail's fire witness accounts for every one of them (`src/sensors/rail.h`). Since 2026-12-03 there is no standing rail voltage to check: the boost is fed through the injection relay, so the node is 0 V whenever the valve is not being driven |
| 4 | 3 depth | on the surface, and the pressure bus is answering. A `1` here covers two waits the wire does not distinguish: the rig is off the surface, or the bus is not answering (the step grants `PREDIVE_DEPTH_GRACE_MS` of patience before FAILing, and the console names which). Deliberate — a handset that reads a long-running depth step as "not passed yet" is right either way — and a depth FAIL (3) never arrives until that grace has run |
| 5 | 4 battery | the pack is above its floor and its two halves agree. It no longer carries the rail question, which is what it did before the split because there was no room for a sixth status |
| 6 | — | `passed` 0/1: the whole sequence |
| 7 | 5 **INJECT** | the injected oxygen actually raised every fitted cell — the gas half, which is the one an open loop cannot answer (it FAILs on a bench with no sealed loop, on a rig whose coil is provably fine) |

The order the steps **run** in is warm-up → air → FIRE → battery → depth →
INJECT, i.e. field order 1,2,3,5,4,7. That schedule is a table
(`predive::kOrder` in firmware, `PREORDER` in the served page), deliberately
separate from the field numbers so the bench can reorder the sequence without
moving a field a shipped handset is reading. Depth stays before INJECT in the run
order so a bolus can never be injected anywhere but at the surface.

```
CELLS,<state>,<pass_mask>,<fail_mask>,<requested>
```
state ∈ 0 IDLE 1 BASELINE 2 PULSING 3 RECOVER 4 DONE; masks are **bitmask
printed in octal** (`%03o`, bit0 = cell0), so `007` = all three cells.

```
PROOF,<state>,<unproven_mask>,<exclusion_mask>,<attempts>
```
state ∈ 0 INACTIVE 1 IDLE 2 ARMED 3 RUNNING 4 PASS 5 FAIL; masks are octal
bitmasks as above (`004` = cell 2 only).

```
FAULT,<stuck_open_latched>,<output_fuse_tripped>,<solenoid_duty_pct>
```
duty 1 decimal, percent.

```
DS,<locked>,<used>,<healthy>,<age_s>,<identity>
```
Added 2026-11-25. Which chip the depth numbers came from, and whether it is
currently feeding the control path.

| field | meaning |
|---|---|
| `locked` | a depth source owns the slot. Chosen at boot by identity (the dive-rated `MS5837-30BA` is preferred, the `LPS28DFW` is the fallback) and **locked until the next power cycle** — nothing swaps the depth source while a diver is breathing from the machine's numbers |
| `used` | the control path is taking depth from it **right now**. `locked=1, used=0` means the metres in the `T,` row are **held** (the last good value), not measured |
| `healthy` | that chip's driver reports clean transactions (false = it is in backoff after consecutive bus faults) |
| `age_s` | whole seconds since that source's last good reading. `0` when there is no source, or it has never answered — never a number derived from "never" |
| `identity` | the driver's own string, including the I2C address it was found at: `LPS28DFW @0x5D`, `MS5837-30BA @0x76`, or `none` |

**Read `used`, not `locked`.** This is the whole reason the command exists. A
sensor can hold the slot, be identified, and be healthy, while its readings stop
arriving — and `T,` prints a plausible depth either way, because a held value and
a measured one are the same bytes on that line. A handset that shows depth without
asking this question cannot tell a diver which of the two he is looking at.

`identity` is **text to display, not a value to switch on**: it is the driver's
own wording, and a future controller may reword it. What is stable is the address
suffix (`@0xNN`) and the fact of `none`. An older controller that does not know
the command answers `ERR unknown key` — that means *"this controller cannot say"*,
not *"there is no depth sensor"*; show nothing rather than showing `none`.

The same facts are stated once at boot on the controller's console — `depth:
LPS28DFW @0x5D ready, 1016.7 hPa`, or `depth: ** … identified, no sane pressure
within 3 s` — and never again, which is why a client that connects after boot has
to ask. A client that can see both may compare them: they name the same chip or
the firmware is lying to one of them.

```
WIFI,<on>,<held_by>,<idle_left_s>,<stations>
```
Added 2026-11-26. Whether the radio is physically up, and if it is not, who is
holding it down. The radio stopped being just a switch that day: the controller
brings it down by itself past the dive depth and after long idle, and brings it
back on its own — and an autonomous action with no query behind it is unknowable
to the diver's phone. This line is that query.

| field | meaning |
|---|---|
| `on` | the AP is **up**. This is what the transport obeys — not what the diver last typed. `WIFI ON` can read `on=0` honestly |
| `held_by` | why it is down: `0` nothing (radio up), `1` diver (`WIFI OFF`), `2` dive in progress, `3` depth, `4` idle — no station associated for `WIFI_IDLE_MIN` minutes. **Append-only enum**: new causes append at the end, never renumber |
| `idle_left_s` | whole seconds until the idle hold would fire; `0` when the radio is down or `WIFI_IDLE_MIN=0` ("never off") |
| `stations` | stations associated on the AP as of the last policy tick (loopTask reads the driver's count every 250 ms; `0` while the radio is down). This is the idle rule's **input**, published for the same reason `used` is: a countdown that never counts down is a mystery until you can see someone is connected — then it is the feature working |

Unlike `DS,`'s `identity`, `held_by` **is** a value to switch on: these are
states this machine defines, not a driver's wording.

The rules a client may rely on:

* **Depth hold:** past `WIFI_OFF_DEPTH` the radio goes down immediately —
  commanded dive or not, because the milliamps and the antenna-on-the-loop
  argument does not care whether `DIVE START` was typed. It returns only after
  depth stays below `WIFI_ON_DEPTH` for `WIFI_ON_HOLD_S` *straight*: the
  `WIFI_ON_DEPTH`–`WIFI_OFF_DEPTH` band changes nothing, and a dip back into it
  restarts the timer, so a safety stop never flaps the AP.
* **Stale depth freezes the latch.** Read `used` in `DS,`: when it is 0, the
  controller is printing *held* metres, and this policy refuses to drive a radio
  from a number that is not being measured — no transition in either direction
  while depth is stale, and the straight-shallow timer starts when the source
  comes back, not at the last believed sample.
* **Idle hold:** radio up and no station associated for `WIFI_IDLE_MIN` minutes
  → down. Any associated station rewinds the window (the driver's station count
  — a phone connected with no page open IS here), and so does the radio coming
  up: a 14-minute dive never ends with the AP dying the instant dive end
  restores it. Only an intent event (`WIFI ON`/`WIFI OFF`) clears the hold —
  never depth, and never the hold releasing itself.
* **Auto never overrides the diver.** Depth and idle holds only ever restore
  what the machine itself took. A `WIFI OFF` survives every auto-on path.
* **SAFE outranks everything:** a controller in safe mode never brings its AP up
  (and `GET WIFI` itself answers `ERR safe mode`).
* **`WIFI_ON_DEPTH` above `WIFI_OFF_DEPTH` oscillates, by design** — the
  firmware does not silently correct settings (§6). Do not "fix" the flap
  client-side; show `held_by` and let the setting be seen wrong.

An older controller answers `ERR unknown key` — *"this controller cannot say"*
(§7 rule 6), which is not `WIFI,0,...`: show nothing about the reason, not
"held by nothing".

Each transition is also printed once on the controller's USB console —
`wifi: radio down (depth)`, `wifi: radio up (clear)` — in words, for the human
and the bench watcher. Those words are **not** protocol (§7 rule 5); the numbers
on this line are the stable thing to switch on.

```
HIST,<cell>,<window_s>,<windows>,<bin_width_centi>,<horizon_age_s>,<samples>,<bin0>,...,<bin37>
```
one line per cell (3 lines). 38 bins of 0.05 bar covering 0.00–1.90 bar
(bin width printed in centibar: 5). Counts per bin. Display-only.

```
L,<slot>,<epoch>,<seq>    dive directory entry (slot 1..10, seq 0 = unknown/pre-2026-11-24)
TIME,<epoch>,<source>,<age_s>  wall clock answer (GET TIME); epoch 0 = no clock, source 0 unset / 1 set / 2 carried across a reset
CALAIR,<code>,<age_s>,<samples>,<spread>,<raw0>,<raw1>,<raw2>,<warmup_left_s>  air calibration verdict (GET CALAIR); codes in §3, counts raw
CALO2,<code>,<age_s>,<pass>,<fail>,<raw0>,<raw1>,<raw2>                         span calibration verdict (GET CALO2); codes in §3, masks octal, counts raw
K,<key>,<T>,<min>,<max>,<flags>,<default>   settings schema; T ∈ F I U B S (STRING defaults are text)
HEAP,<free>,<min>,<big>,<refusals>,<aborts>  memory answer (GET HEAP): free bytes now, the lowest free seen since this boot, the biggest CONTIGUOUS free block, the web exports refused this boot, and — appended 2026-11-29 (§1 P15) — the export streams cut after their 200
<KEY>=<value>             settings GET answer
```

#### `HEAP,` — what a client may and may not conclude (added 2026-11-29, docs/REVIEW.md §1 P12)

The five numbers come from one owner, `src/comms/heapwatch.cpp`, sampled by the
controller's 5 s console beat, by the web layer at connect / after every command /
after every export, and **at every refused export** — so the moment of failure is in
the record rather than merely near it. Additive to the command vocabulary: an older
controller answers `ERR unknown key`, which per §7 rule 6 means *"this build cannot
say"*, not *"no memory"*. The `<aborts>` field was appended 2026-11-29 (review
§1 P15); a client built against four numbers reads its four and stops, which is only
safe because the new one goes on the right.

* **`big` was the field that predicted a refused download, and §1 P15 changed what
  it means.** Until 2026-11-29 both web export routes malloc'd one contiguous
  block — 64 KiB, `heapwatch.h`'s `kExportBlock` — before reading any flash, and a
  board with 150 KiB free in fragments refused the download that `free` said it
  could afford (`docs/REVIEW.md` §1 P12/P13, nine legs in
  `logs/p13_fragment_20261129_*.log`). The routes now stream
  (`beginChunkedResponse` over the same chunked row walk the handset's
  `LOG EXPORT n` uses): no export asks for that block any more. `kExportBlock`
  survives as the ruler every heap artifact is graded against, and `big` under it
  is headroom, not arithmetic. `503 "no memory for export"` can still appear — the
  chunked-response object itself not fitting — but the §1 P13 legs' class of
  refusal is gone rather than measured.
* **A refused download says its reason in words, and the two 503s are different
  facts.** `503 "no memory for export"` raises `refusals`; `503 "export already
  streaming"` is the stream-slot cap (two dive + two surface static streams; a
  third concurrent download is refused) and deliberately raises nothing — the
  board is out of slots, not out of memory. A client must not merge them.
* **`aborts` counts the downloads that half-arrived.** Since streaming, an export
  can also die *after* its `200`: the dive edge reaching a dive-file read
  (re-checked per chunk, `exportlock::csvStreamMayContinue` — unknown is diving)
  or a surface-log compaction moving records under a running download. The
  status code cannot be taken back, so the honesty lives on both sides: the
  file's identity/trailer row against the rows that arrived on the client, and
  this counter on the board. A client hanging up mid-download is *not* counted.
* **`min` is a floor of SAMPLES, not a record.** The lowest value between two
  samples is not reported, so a dip shorter than the beat can hide. `min` is also
  per boot: it restarts at a reboot, and a client that diffs two answers across a
  reboot is comparing different boots.
* **`refusals` and `aborts` are per boot too**, and only the two web routes can
  raise them. They are two counters because they are two failures: a download
  that never started, and one that started and was cut.
* A single line may briefly carry `min` above `free`: the samples are updated by
  several tasks without a lock, and a lower sample can be stored before its floor
  lands. Compare trends across lines, not one line against itself.

A client that shows this at all should show it as a *surface* diagnostic — the
diver's question is "why did my download fail", and on this bench the answer, twice
in each of two floods, was `503 "no memory for export"` with nothing else said
(`logs/webprobe_p11_flood_20261129.log`, `..._heavy_20261129.log`).

The same counters, in the same order, are appended to the controller's console
heartbeat (`HB … heap=<free> heapmin=<min> heapbig=<big> expref=<refusals>
expab=<aborts>`) so a bench log that never opens a socket still records them. That
line stays a debug line per §7
rule 5 — a handset reads `HEAP,`, a bench reads both, and both come from the one owner.

The surface ring's own state rides the same tail, appended after `stkslot=`:
`surfpend=<queued>` verdict records waiting for the writer task, `surfill=<records>` readable
records on the surface file (the store's **cached** count — `-1` until the first pass over the
file, and never a re-scan on the beat, because a full-ring scan costs 63–96 ms), and
`surfcomp=<rewrites>` full-ring compactions since boot. They exist so a capture can witness the
condition behind a late or lost verdict record — a full ring and the rewrite it forces — instead
of inferring it from a `surface.tmp` VFS complaint. Append-only as always: a client that does not
know these three ignores them, and `tools/hb_contract.py` refuses a firmware field that no reader
folds.

The coil rail's latch inputs ride the heartbeat tail too, appended after the surface
ring fields: `railumax=<mV>` is the highest node reading the controller has ever taken
while it had **nothing commanded** (drive-window samples never enter it). It exists
because the stuck-rail latch could never witness its own cause — the readings
that trip it were never published. It keeps that evidence even after the verdict
retires: the latch used to be write-once for the boot, and the 2026-12-09 ruling
(§1 P24 (ii)) retires it after 5 consecutive clean undriven sweeps — the peak stays
on the beat either way, so a retired latch is still nameable from the log. Append-only
as always: a client that does not know it ignores it, and `tools/hb_contract.py`
refuses a firmware field that no reader folds.

The surface ring's sequence range completes the tail, appended after `railumax=`:
`surflo=<seq>` is the lowest sequence still readable on the surface file, so a live
capture sees the ring's seq range beat by beat — with `surfill=` (the count) it gives
the whole live range, since the file is append-ordered and contiguous — instead of
only at boot, where the boot banner states the shed. `-1` means no pass over the file
yet: the tail is present, the measurement is not, and readers keep those facts apart.
The value rides the store's cache, seeded and maintained by passes the firmware already
makes — never a scan on the beat. Ruled 2026-12-07 as the seq-range half of the P25
closure item (c); captures from images flashed before that date simply have no tail
here, and the era counters report that as absence, not as a zero-claim.

## 5. Dive export rows (`LOG EXPORT n`)

One formatter produces these rows in the firmware (`logfmt::snapshotCsvLine` and
friends in `src/log/divelog.{h,cpp}`), and `GET /dive/<n>.csv` on the web sends
exactly the same bytes. They used to be two writers with two shapes;
`tools/web_probe.py` compares them on the bench now.

```
DIVE,<slot>,<start_epoch>,<codec_version>,<row_format>,<iso_utc>
S,<t_s>,<depth_m>,<voted>,<c0>,<c1>,<c2>,<sp>,0x<alarm16>,<cns>,<ceiling_m>,<ndl>,<deco_min>,<pulses>,<batt>,<mode>,<temp_c>,<flags>,<ceiling_cm>
E,<t_s>,<id>,<value>
M,<duration_s>,<max_depth_cm>,<min_ppo2>,<max_ppo2>,<pulses>,<cns_peak_pct>,<snapshots>,<events>,<gf_low>,<gf_high>,<sp1>,<sp2>,<sp3>,<sp4>
```

`0x<alarm16>` is the controller's 10-bit alarm word **as a fact about that instant,
not as the diver was hearing it**: a critical condition the diver has ACKed into
silence still appears here for as long as it is active, because "the diver asked for
quiet" says nothing about the sensor that stopped answering. The live word in
`T,` FLAGS (§2) does drop it on an ACK, and that is deliberate — two vocabularies,
defined in `src/control/alarms.h` — so an ACK shows up in the export as one
`E,<t>,2,<bit>` clear row with the marker still standing on the samples on both
sides of it.

The `S,` and `M,` rows carry the `row_format` version in the `DIVE,` line, and
columns are **append-only**: field 1 is always the tag, fields 2-15 of an `S,`
row are always the v1 set in the v1 order and units, and new information only
ever arrives on the right. A parser written against v1 reads the first fifteen
fields of a v2 row and gets what it got before.

| version | `S,` fields | `M,` fields | added |
|---|---|---|---|
| v1 (2026-11-22) | 14 | 8 | the original contract |
| v2 (2026-11-23) | 19 | 15 | `mode`, `temp_c`, `flags`, `ceiling_cm`; `gf_low`, `gf_high`, `sp1`…`sp4` |
| v3 (2026-11-24) | 19 | 15 | `DIVE,` line gains a 6th field: start as ISO-8601 UTC (`clock-unset` when the dive started with no clock). `S,`/`M,` unchanged |

The `iso_utc` field is **rendered from the stored epoch, never stored**: one
truth on the flash, and a dive written before v3 still exports a correct date.
The renderer is the firmware's own (`logfmt::isoUtc`, closed-form civil date)
— not newlib's `gmtime`/`strftime`, whose time and float tables do not belong
on the task that answers clients.

**The 2026-11-28 row-content changes did not bump `row_format`, and clients do
not need to re-validate.** The append-only rule guards field order, count and
units; none moved. What changed is that documented columns became *true*:
event rows fill their deco columns (they had always been documented), the
sentinel pair names a value the spec's own `D,` table has always listed, and
`flags` finally carries the layout v2 documented. A client that had learned
the old behaviour as fact — e.g. "event rows always show 0" — held a belief
that was never published; the v2→v3 precedent shows the bar for a bump is a
**new field**, and no field arrived here. The web page needed no change: its
dive view draws only t/depth/ppO₂ from the `S,` rows (no ndl, ceiling or
flags column anywhere), and its live `D,` handler already answers `—` for
`ndl < 0`.

**What the `M,` totals row says when there is nothing to total.** Pinned
2026-11-24, because every one of these was previously a lie on real flash:

* `snapshots` and `events` count the `S,` and `E,` rows **in the same export**,
  so a client can use them as a truncation check. A dive's event rows are the
  same bytes the controller pushed live during that dive (`E,<t_s>,<id>,<value>`,
  §2), including the verdicts a dive cannot otherwise be reviewed without:
  cellproof PASS/FAIL (9/10), clamp ON/OFF (11/12, value 1 on the OFF row meaning
  the diver lifted it), alarms (1/2), mode (3), setpoint (4). Before that date
  the firmware wrote **no** event rows into the dive file and both counts said 0
  beside a dozen samples — the effects of a decision survived, the decision did
  not.
* `min_ppo2`/`max_ppo2` are `0.000` when no vote ever arrived — not a sentinel.
  The max side used to publish its internal `-32768` verbatim, so a dive with no
  cells reading answered `max_ppo2 = -32.768`: an impossible ppO₂, printed with
  the same three decimals as a real one.
* `gf_low`/`gf_high` and `sp1`…`sp4` are the plan **the dive ran on** — the
  settings in force during it, not the ones on the board afterwards. `0` means
  the firmware had nothing to say: the settings schema will not let a legal
  configuration reach it (`GF_LOW` ≥ 10, `GF_HIGH` ≥ 50, setpoints ≥ 0.20).

Two corrections worth knowing, both of which were documentation errors rather
than wire errors:

* `max_depth_cm` — the field was always named `max_depth_m` in this document,
  but the firmware has always put **centimetres** there and the web page divides
  it by 100. The bytes never changed; the name was wrong.
* `ceiling_m` stays integer metres (a v1 parser reads it as an integer), which is
  why the exact value is the appended `ceiling_cm` instead of a reformat.
* `batt` is millivolts (`3900` = 3.90 V), not volts. The example follows the pack
  this firmware is built for — one 3.7 V Li-ion (`VBAT_CELLS` 1 in
  `include/config/defaults.h`). It is a unit note, not a range: a client must not
  assume a pack shape, only that the field is millivolts.

Snapshots land on a 30 s grid plus event-driven ones. Handsets can ignore the
export rows entirely (the web page renders them); the format is documented so
a handset *can* offer a dump-to-host feature.

**Both kinds of `S,` row carry the decompression picture, and they agree**
(pinned 2026-11-28). The grid row and the event-driven row read one published
value snapshot that ControlTask computes — the same generation the `D,` line
answers from — so an alarm-edge row and the `D,` the diver was shown at that
instant cannot state different deco numbers. Before this date event rows left
`ceiling_m`, `ndl` and `deco_min` at zero, so every alarm-edge row read as a
diver with no stop and no NDL left; those zeros are a defect, not a shape.
The freshness that comes with them: ceiling, NDL and CNS are computed every
100 ms control cycle; the deco **plan** (`deco_min`) is recomputed at the 30 s
grid and at every event edge, so an event row's plan is the plan of its edge.
A quiet dive's plan columns are at most 30 s old; measured drift over that
window at 45 m after 60 min is 1 cm of ceiling and +1 min of deco total
(staying at depth makes the obligation worse, so a stale plan reads slightly
permissive — the direction is named because the bound is only honest with it).

**Which rows have no picture at all, and what they say.** Only the rows written
before ControlTask's first cycle — the boot window — have no deco picture. Their
`ndl` column is `-1`, the same "no number" marker `D,` has always used (§4), and
not `0`: `0` means "your no-deco time is finished, you are obligated now", which
is a reading, and the most alarming one available on a row whose picture does not
exist. `ceiling_m`/`ceiling_cm`/`deco_min` stay `0` there because the row defines
no absence for them — a negative ceiling would read as a *shallower* obligation,
not as no picture. A client that shows these columns should render `-1` as "—" on
both surfaces with one rule.

**A number too big for its column saturates; it never wraps** (pinned
2026-11-27). Every field narrows into its column through one helper that clamps to
the field's own range, so an out-of-range value arrives as the column's extreme
(`ceiling_cm = 32767`) rather than the wrapped remainder of a larger number. That
direction is deliberate and it is the *conservative* one: a wrapped ceiling comes
back small or negative, which both this document and the web page read as "no
decompression obligation", and a wrapped deco total shortens the stop. It also
keeps the two columns of one quantity in the same arithmetic — `S,`'s window
`pulses` and `M,`'s `pulses` total now saturate alike, which is what makes the
sum-vs-total check above usable. Reproduced
on host with every tissue seeded at the widest value the loader accepts (100 bar,
a load no measurable dive produces — the sensor bottoms near 25 bar absolute):
the engine's ceiling is 953 m, and the int16 column held `29800` before the
guard, i.e. a plausible shallow ceiling read as permission to ascend. Nothing on
the wire changes for any value inside a column, so this is not a format change;
it is the rule that decides what a fault looks like.

**The `ndl` column's sentinel pair is one convention for file and wire**
(2026-11-28): `-1` = unknown (no valid vote, nothing to total — the value `D,`
has always answered, §2) and `480` = the engine's own "unlimited". Before this
date the *file* wrote 480 for both facts, so an unanswerable NDL and an
unlimited one read alike — and `-1` rows were indistinguishable from
impossible negatives. A row's zero deco columns now belong to exactly one
case: written in the boot window before the first control cycle published a
picture.

**The `flags` byte is written** (documented since v2, filled by nobody until
2026-11-28 — every file ever exported said "OK 3-cell, not clamped"). b0 =
the setpoint clamp was up at this instant; b1..2 = the voting mode the row
was taken under (0 ok 3-cell, 1 degraded 2-cell, 2 single, 3 failed — the
same vocabulary as `T,`'s held-ppO2 rule, §2). A row written while the chain
**held** a ppO2 across a failed vote says FAILED here, beside a `voted` column
showing the held number and an alarm word marking it: three bytes, one fact.
No format change; the bits and columns already existed.

**`LOG EXPORT` is dive-locked** (decision 2026-11-27): while a dive is open the
command answers `ERR export locked in dive`. An export streams a whole dive off
the same LittleFS flash the live dive file is being written to, on the task that
keeps the handset link pumped — `util/wdtfeed.h` carries the history of that
stream resetting a mid-dive controller once. The review asked how slow the
control cycle gets when exports race a dive's row writes; the answer chosen is
policy rather than a measured number: **that configuration is unreachable** —
a closed dive can be exported, a live one cannot. `LOG LIST` stays open (ten
slot headers, one bounded scan).

**The web's `GET /dive/<n>.csv` is dive-locked as well** (decision 2026-11-28,
which reverses what this section said until then — "the web's `/dive/N.csv`
route is deliberately not locked: `async_tcp` is unregistered from the
watchdog"). That excuse is about the handset pump; the cost of an export is the
SPI flash the live dive file is being written to, and that cost lands on
whichever task asks. A client on either transport now learns the same fact in
the same words: `GET /dive/<n>.csv` answers `409` with the body
`export locked in dive`, which is the body of `ERR export locked in dive`
without the `ERR `. One header, `src/comms/export_lock.h`, owns the rule and the
sentence; `test/test_exportlock` grades that neither caller re-types it and that
the web route refuses before it allocates or seeks. The route still refuses
honestly under load (`503 "no memory for export"`) — that is a different answer,
for a different reason, and it comes after the lock.

Be honest about what was reachable before: the window was **narrow, and bounded by
the wrong thing**. `DIVE START` does take the AP down (`cmd_router.cpp::startDive`)
and `WIFI ON` is itself refused mid-dive, but `startDive` posts the dive gate before
it raises the radio action, so a station associated at the dive edge is answered for
a few hundred milliseconds — measured 2026-11-28: `409` at +146, +251 and +309 ms,
no answer by +710 ms. Before this rule, those were reads of the flash the live dive
file is being written to, guarded by nothing but an asynchronous radio policy in
another module. That is why the lock now sits at the route: a route whose dive
safety is borrowed from a radio policy that is free to change is a route that
reopens the day it does. At the surface nothing changed, and that half is witnessed
too: the same URL answers 200 with the dive's rows immediately before the dive and
immediately after it (`tools/web_probe.py --dive-cycle --export-lock`, four checks,
`logs/webprobe_exportlock_20261128_run4.log`). `LOG LIST` stays open on the web too,
and the page greys a dive row's export controls while a dive is open, titling them
with the board's own words — clicking still gets the board's answer.

**`E,` rows are ambiguous inside an export, on purpose and by shape.** An
exported event row is `E,<t_s>,<id>,<value>` — byte-identical to the live event
the controller pushes unprompted (§2). A client that needs the exported event
list reads the file (`/dive/<n>.csv`), not the UART stream: on the stream there
is no marker that tells an exported row from a live one arriving beside it, and
that is a limit of the *reader's* position, not the controller disagreeing with
itself. The two sets are the same rows by construction — the file row and the
stream line come out of one publication — which is what `hw_accept.py
--dive-persist` now asserts: every `E,` row streamed while a dive was open is in
that dive's file, in order. `tools/web_probe.py` still counts exported `E,` rows
without putting them in its row-for-row cross-transport comparison, for the
reader-side reason above.

### 5.1 The surface log rows (`GET /surface.csv`) — web/HTTP only

Calibration verdicts and pre-dive results are recorded on the controller in
`/surface.bin`: fixed 24-byte records, each with its own version byte and CRC16,
read by a reader that stops at the first bad record. Same torn-write contract as
the dive files, for the same reason.

There is **no handset command for this log** — `LOG LIST` and `LOG EXPORT` mean
"the dives", their `L,` and `DIVE,` shapes are already published, and welding a
second class of record onto them would make every existing client re-validate a
shape it already consumes. The rows below are what `GET /surface.csv` answers over
the AP (see §8 for what that costs a wired handset). If a handset command pair is
added later (`SLOG LIST` / `SLOG EXPORT`), it arrives as new commands with new
line tags, never as a new field inside `L,`.

```
SURFACE,<row_format>,<count>,<seq_lo>,<seq_hi>
R,<seq>,<epoch>,<iso_utc>,<id>,<name>,<value>,<raw0>,<raw1>,<raw2>,<spread>,<samples>,<flags>
```

| field | meaning |
|---|---|
| `count`, `seq_lo`, `seq_hi` | records delivered, and the sequence range on the log. `seq_hi - seq_lo + 1 > count` **means history was shed** by capacity: the log admits the gap instead of presenting a short list as the whole story |
| `seq` | 1, 2, 3 … monotonic across reboots, derived from the log itself (this board has no clock to order records with). A compaction never renumbers |
| `epoch`, `iso_utc` | wall clock at the record; `0` and `clock-unset` when nothing had set one. `flags` bit 0 says the clock was carried across a reset, i.e. not verified since |
| `id`, `name` | the same event ids as §4 (`7` cal air, `8` cal o2, `13` pre-dive pass, `16` pre-dive fail) with a stable name beside them; an id this build cannot name is written `id<n>`, never dropped |
| `value` | id-specific: for 7, the `CALAIR,` code (§3); for 8, the `CALO2,` code (§3); for 16, the failing step's `PRE,` address (0-5, §3.1 — an address, not a position in the running order) |
| `raw0..2`, `spread`, `samples` | raw ADC counts, worst per-cell spread, samples in the window — the numbers that tell a dead cell from a fouled one. Zero for records that are not about the cells. They are integers because the protocol already publishes them as integers |
| `flags` | bit 0 = clock carried across a reset. Append-only like every other column |

Columns are append-only as everywhere in this document: nothing existing moves or
changes units, new information goes on the right of `R,`.

Capacity is 256 records; the oldest are shed first by rewriting the file without
them. That rewrite is staging-then-swap (`/surface.tmp` then rename), so an
interrupted compaction cannot leave a half-written log — at the cost of a small
window in which a power cut loses the surface history (never a dive).


## 6. Settings keys (today; the runtime truth is `GET SCHEMA`)

Type chars: F float, I int16, U uint8, B bool (accepts ON/OFF/YES/NO/TRUE/
FALSE/1/0), S string. Flags bit 0 = dive-locked (refused mid-dive), bit 1 =
safety (replies `OK SAFETY`).

| key | type | default | range | flags |
|---|---|---|---|---|
| SP1 SP2 SP3 SP4 | F | 0.40 0.70 1.00 1.30 | 0.20–1.60 | safety, dive-lock |
| D1 D2 | F | 30 50 | 5–100 / 10–150 | — |
| SP_HYST | F | 0.5 | 0.1–3.0 | — |
| ALLO_LOW | F | 0.18 | 0.05–0.40 | safety, dive-lock |
| ALLO_HIGH | F | 1.40 | 1.00–1.60 | safety, dive-lock |
| ALLO_CUTOFF | F | 1.60 | 1.50–1.80 | safety, dive-lock |
| CNS_ALARM | U | 80 | 10–100 | safety, dive-lock |
| CELL_DRIFT_BAR | F | 0.05 | 0.01–0.30 | — |
| INJ_PULSE_MS | I | 300 | 50–1000 | safety, dive-lock |
| INJ_MAX_DUTY | U | 10 | 1–25 | safety, dive-lock |
| CAL_O2_FI | F | 0.99 | 0.85–1.00 | — |
| CAL_O2_TARGET | F | 0.95 | 0.80–1.00 | — |
| CAL_O2_MAX_PPO2 | F | 1.00 | 0.90–1.10 | safety |
| CAL_SLOPE_BAND | U | 15 | 5–50 | — |
| CELLPROOF_EN | B | ON | — | — |
| CELLPROOF_DEPTH | F | 10 | 3–30 | — |
| CELLPROOF_SP | F | 1.10 | 1.00–1.40 | safety, dive-lock |
| CELLPROOF_MIN | F | 1.00 | 0.90–1.30 | safety, dive-lock |
| CELLPROOF_TMO | U | 60 | 20–120 | — |
| CELLPROOF_MAXSP | F | 0.90 | 0.60–1.00 | safety, dive-lock |
| GF_LOW | U | 30 | 10–95 | safety |
| GF_HIGH | U | 85 | 50–100 | safety |
| ASC_RATE | F | 6.0 | 3–18 | safety |
| ASC_RATE_SLOW | F | 1.0 | 0.5–3.0 | safety |
| WATER_DENSITY | F | 1.025 | 0.990–1.100 | dive-lock |
| VBAT_MIN | F | 3.65 | 2.80–4.50 | safety |
| AP_SSID | S | `ESP-CCR` | len 1–16 | dive-lock |
| AP_PASS | S | `diveonly` | len 8–31 | dive-lock |
| WIFI_IDLE_MIN | U | 10 | 0–240 (**0 = never off**) | — |
| WIFI_OFF_DEPTH | F | 2.0 | 0.5–30 | — |
| WIFI_ON_DEPTH | F | 1.0 | 0.2–20 | — |
| WIFI_ON_HOLD_S | U | 60 | 0–240 | — |

**`VBAT_MIN` is one knob, and its band is per-cell.** The default and both
endpoints come from the chemistry block in `include/config/defaults.h`: the
floor is `VBAT_CELLS × VBAT_CELL_MIN_V` and the band is `VBAT_CELLS ×`
2.80…4.50 V. A client must read the numbers from `GET SCHEMA` rather than
assume them, because they move with the pack and nothing else. The band being
tight is also a migration: the firmware range-checks what it loads out of NVS,
so a stored value outside the band falls back to the default instead of
outliving the change. What it used to publish — 10.5 with a 3.0–30.0 band — was
a 12 V-style number that a single 3.7 V cell could never satisfy, and it
refused the pre-dive BATTERY step on a charged pack. The plausibility ceiling
above which the *reading* is the fault (4.60 V per cell) is deliberately **not**
a key: a writable ceiling is a knob whose only effect is to re-arm the hole it
closes. `test_settings`' settings-table join is what keeps this paragraph and
the registry from drifting apart again.

**The default is 3.65, not 3.40, and the difference is a measurement, not a
stricter taste.** `vbat=` on this board reads HIGH: four points metered at the
ADC pin with a multimeter on 2026-11-30 (221 / 353 / 423 / 1114 mV) fit an
offset of +18.6 mV at the pin with 1.8 mV of residual — about **0.25 V at the
pack, at every voltage the pack occupies**. The divider is not at fault (its
resistors meter 11.01 against the 11.0 assumed), a `VBAT_CAL` ratio cannot
cancel a constant, and the ADC range only reduced the constant (+27.0 mV at
11 dB, +18.6 mV at the 6 dB that ships now). So the correction was put in the
THRESHOLD — `VBAT_CELL_MIN_V = VBAT_CELL_TRUE_MIN_V + VBAT_SENSE_OPTIMISM_V` —
and **the reading is left wrong on purpose**: a handset showing `vbat=` is
showing a number roughly a quarter of a volt more cheerful than the pack. A
client that displays pack volts must say so. What the *gate* does is correct: a
dive is refused when the pack is truly at 3.40 V, because the board sees 3.65.
Rounding is up (0.24 measured, 0.25 absorbed), so the remainder fails closed.
Re-run `tools/hw_accept.py --vbat-meter` / `--vbat-fit` on any bench that
doubts this number; both terms in that sum are named so a re-meter moves one of
them and nothing else.

**The four `WIFI_*` keys tune one state machine** (the radio policy behind
`GET WIFI`, §4). They are plain writable keys: `SET WIFI_IDLE_MIN=1` takes
effect within a tick, no reboot — that is how the bench proves the idle fire in
a minute instead of ten. `WIFI_ON_DEPTH` must stay **below** `WIFI_OFF_DEPTH`:
the schema bounds are per-key and cannot express a key-vs-key rule, and the
firmware will not silently clamp the inversion (silent correction is a settings
lie). Set inverted, the hold releases below `WIFI_ON_DEPTH` after
`WIFI_ON_HOLD_S` and immediately re-latches above `WIFI_OFF_DEPTH`, so the AP
flaps with period `WIFI_ON_HOLD_S` — visible on `GET WIFI`, and a host case
records that behaviour so it is a documented consequence, not an undefined one.
None of these keys are dive-locked (they tune the radio, which is *already*
dropped mid-dive, and the console/serial operator may want the idle rule off
before a surface) and none are safety-flagged.

Note: GF_* and ascent rates stay writable **during** a dive (normal diving:
the schedule moves, the gas plan does not); setpoints, alarms and injection do
not.

**A `SET` can be legal per key and still invert a rule between keys** (listed
2026-11-27, because nothing on the wire says it). Registry ranges are per-key;
the dangerous combinations are *between* keys, so one applier enforces the
ordering at the last moment before the numbers steer the valve and reports what
it changed on the USB console — at boot and at the `SET` that caused it:
`settings: CLAMPED GF_ORDER — ordering enforced over what was set`. Those words
are debug output, not protocol (§7 rule 5); what the protocol carries is the
verdict as an **event row: `E,<t>,19,<mask>`** (§4, id 19, added 2026-11-27
for exactly this gap), where `<mask>` is the bit-set of the names the console
prints. A client that wants "what is the chain actually running beside what I
stored" reads the event, not the read-back: the registry keeps what the diver
typed, so **`GET GF_LOW` answers the typed value while the chain runs the
clamped one** — that sentence is the whole reason id 19 exists. Client rule: a
read-back proves the key was *stored*, not that the pair was consistent — a
client that displays an ordered pair shows both keys, so the operator sees the
combination.

| pair | on inversion | why it does what it does |
|---|---|---|
| `GF_LOW` ≤ `GF_HIGH` | `GF_LOW` takes `GF_HIGH`'s value — both edges run the stricter number | the gradient line interpolates fast→slow across the tissue set, so a crossed pair hands the permissive factor to the fast tissues and shortens the stop a diver is allowed to miss. Swapping would put the strict factor on the slow tissues, where it does almost nothing |
| `D1` < `D2` | **swapped** | the edges are one ascending ladder (`d < D1` is the shallow band, `d > D2` the deep band); crossed edges select the *lowest* setpoint past the deeper edge. Equal edges, or closer than `2*SP_HYST`, leave the middle band empty — the engine steps from band 0 to band 2, which is not a runaway and is not repaired here |
| `SP1…SP4` ascending | **sorted** | a shuffled ladder would hand the deepest band the shallowest target gas |
| `ALLO_HIGH` below the injection wall | alarm lowered to wall − 0.05 | an alarm above the wall could never fire before the valve fuse did |
| `ALLO_CUTOFF` at/below the wall | cutoff raised to wall + 0.15 | a cutoff below the wall is not a cutoff |
| `INJ_PULSE_MS` ≥ the pulse wall | pulse shortened to wall − 100 | a pulse as wide as the stuck-valve fuse makes every legitimate pulse look like a failure |
| `INJ_MAX_DUTY` too small for the proof test | duty raised to cover it | the cell-proof pulse train has to fit inside the window the fuse allows |

**`WATER_DENSITY` is the ruler, not a cosmetic preference.** Since 2026-11-24 it
is the one density behind *every* depth this controller publishes: the metres in
the `T,` row, the setpoint tiers those metres select, and the ambient pressures
the deco engine models and derives its ceiling and NDL from. Before that they
disagreed — telemetry used a compile-time 1.025 while the deco engine used this
setting — which put a fresh-water diver's ceiling 2.5% away from the depth he was
reading. A handset that displays depth should therefore read the value back
(`GET WATER_DENSITY`) rather than assume 1.025, and a dive file's depths mean
whatever the setting was during the dive.

It carries the **dive-lock** flag (decided 2026-11-24): `SET WATER_DENSITY=…`
mid-dive answers `ERR dive locked`, because a legal change (0.990…1.100) moves the
diver's whole depth scale ~2.5% at a pressure that has not changed — displayed
depth, tier boundaries, ceiling and NDL together. Setpoints and alarms are locked
for less than that. The flag is bit 0 of the `K,` schema line, so a handset built
from `GET SCHEMA` greys the control out without knowing the key's name, and the
controller's own page disables the input while a dive is running.

**A refusal is not proof that nothing changed.** A client that needs to know
whether a locked write took effect must read the value back, in the same session,
while the state that caused the refusal still holds: `ERR dive locked` only says
what the router *said*. `hw_accept.py` demonstrates the shape — refused write,
then `GET WATER_DENSITY` mid-dive, then the value restored at the surface and read
again — because a post-dive read alone cannot see a value that leaked during the
dive and was rewritten afterwards.

## 7. Compatibility rules (how this protocol evolves)

1. **Append-only.** New `E,` ids, new settings keys, new stop pairs inside
   `D,`, new fields **after** the last documented field of a line: legal.
   Renumbering ids, reordering fields, or removing anything: not done. A
   parser that reads the documented prefix and ignores what it does not know
   never breaks.
2. **Unknown uplink** always answers `ERR unknown command` — never silent.
3. **Unknown downlink** lines must be ignored by clients (defensive: forward
   compatibility).
4. Refusal strings are stable words (`dive locked`, `predive required`,
   `wifi locked in dive`, `cal locked in dive`, `out of range`, `needs integer`,
   `not a number`, `value too long`, `key too long`, `unknown key`, `line too
   long`, …) — match the leading words, not full-sentence equality, when reacting.
   Words are per RULE, not per failure: reacting to `out of range` as if it were
   `dive locked` means waiting for a surface when the value was simply invalid.
5. The controller console heartbeat (`HB st=...`) is a debug line on the USB
   serial console, **not** part of this protocol — do not parse it from UART2.
6. **A command added later is refused, not ignored, by an older controller**:
   `GET <unknown>` answers `ERR unknown key`, and an unknown verb answers
   `ERR unknown command`. Both mean *"this controller cannot say"*, which is not
   the same fact as a state the controller reports as nothing (`DS,0,0,0,0,none`
   is "no depth source"; `ERR unknown key` is "no answer available"). A client
   that conflates them shows a diver "no sensor" on a machine that has one. A
   new query must therefore answer something on every build that has it, and
   never disappear behind a compile switch.

## 8. Known current limits (truthful as of this revision)

* **A `SET` value is never truncated** (fixed 2026-11-24; it was, and silently). The
  command parser carried 23 characters of value while `AP_PASS` published 8..31, so a
  passphrase of 24..31 characters answered `OK` and stored something SHORTER than the
  client sent: the access point then ran on a key the diver never typed, and the only
  clue was a `GET AP_PASS` read-back that came back short. Now a value of up to **39
  characters** is carried whole (the parser's field) and anything longer is refused —
  `ERR value too long`, the same phrase the registry uses when a value exceeds a key's
  own declared length, so a client matches one vocabulary at either layer. Client
  rule: send what the `K,` line publishes, and never shorten a value locally to fit —
  a client that truncates is recreating the defect. Both caps are pinned at compile
  time against the registry, and a host case walks every published key asserting that
  its maximum-length value survives the parser intact.
* **A stored number and a printed number never disagree** (fixed 2026-11-24; they
  could be one count apart). Dive rows store counts — centimetres, thousandths of a bar,
  millivolts — and print them, so the rounding happens where the value is **stored**. It
  used to happen nine different ways, and a row could carry `20.29` for a depth the same
  build published as `T,20.30`, or an `E,` setpoint payload a hundredth away from the
  `GET SP2` answer for the same setpoint; the ceiling column was worst (48% of centimetre
  values stored one low, because that site multiplied by a double literal). There is one
  rounding rule now, shared with the renderer. Client rule: the `S,`/`M,` numbers and the
  `T,`/`D,`/`E,` numbers describe the same samples and may be compared directly — if a
  client ever finds them a count apart, that is a firmware bug, not a rounding convention
  to work around. Do not "fix" it by tolerating a difference.
* **Refusal words name the rule that refused.** `ERR line too long` is the 64-character
  LINE cap (`proto::MAX_LINE`, whole line dropped, never truncated-and-run);
  `ERR value too long` is the FIELD cap inside a line. They are different rules and a
  check that accepts either is testing the wrong one. The same lesson in the other
  direction applies to range endpoints: `ERR out of range` is the registry refusing a
  value, not a lock refusing a key.
* **Numeric ranges are inclusive at both ends, and the endpoints are reachable**
  (fixed 2026-11-24; they were not before). Until then the value was parsed as a
  `double` and compared against a `float` bound, which promotes the bound and moves
  it by up to one ULP — and the published decimal bounds are not exact binary
  numbers. `SET WATER_DENSITY=0.990` answered `ERR out of range` against a declared
  minimum of `0.990`, and **13 of the 30 numeric keys** had an unreachable endpoint:
  SP1…SP4 (min 0.20), `SP_HYST` 0.1, `ALLO_LOW` 0.05, `CAL_O2_FI` 0.85,
  `CAL_O2_TARGET` 0.80, `CELLPROOF_MAXSP` 0.60, `WATER_DENSITY` 0.990 (mins), and
  `ALLO_CUTOFF` 1.80, `CELLPROOF_SP` 1.40, `CELLPROOF_MIN` 1.30 (maxes). Client rule:
  a handset or page may offer exactly the `K,` line's min and max, and a host case
  walks every key asserting both endpoints parse. Corollary for anyone writing a check
  about a *refusal*: do not pick a range endpoint as your probe value, or an unrelated
  refusal looks like the one you were testing for.
* `LOG EXPORT n`: `n` is the slot number itself, 0..10. `LOG EXPORT 0` answers
  `ERR no such dive` (deliberate: that is what v1 did). The upper bound is the
  firmware's own `logfmt::MAX_DIVE_SLOTS`, not a number copied into the parser:
  until 2026-11-23 the parser had a hard-coded 0..9, so slot 10 existed, showed up
  in `LOG LIST` and downloaded over the web, but a handset could not export it.
* `E,` ring is 32 deep: a burst can drop events (the controller counts drops);
  a handset should not treat `E,` as a reliable archive — the dive file is.
* **Uplink overflow is dropped whole** (fixed 2026-11-24, and a defect until
  then). At 65 characters the UART task answers `ERR line too long` and discards
  everything up to the next terminator, so neither the tail nor the truncated
  first 64 bytes reaches the command router. Before the fix it *did* resynchronise
  mid-word — a 100-character line could execute characters 66..100 as a command,
  and an overflow inside the error rate-limit window executed the truncated
  prefix (an over-long `SET SP2=0.33` wrote 0.330). Client rule unchanged: never
  send a line the library has not length-checked. (The library itself drops an
  oversized *downlink* line whole, which is the behaviour a handset wants from a
  corrupt stream — the firmware now behaves the same way.)
* **The surface log is web/HTTP only: a wired handset cannot read its own
  machine's history.** A calibration verdict and a pre-dive result are recorded
  durably (§5.1), and `GET /surface.csv` exports them; on UART2 the air-calibration
  verdict is live (`E,*,7,<code>`, §3) but a pre-dive verdict can only be polled
  (`GET PRE`) while something is listening, and nothing on either transport can
  ask "what did the checks say an hour ago". The reason is the append-only rule,
  not laziness: `LOG LIST`/`LOG EXPORT` already mean dives, and a second record
  class inside `L,` would force every published client to re-validate a shape it
  already consumes. Two costs follow and are not hidden: a handset in the water is
  the one client that cannot read them, and a record cannot say which power-up it
  belongs to (no session-start record is written, by the same decision).
* **`OK` means "the command was accepted", not "the effect happened"** — and for
  calibration the effect is now reported separately instead of being implied.
  Fixed 2026-11-24: `CAL O2` and `CAL DEPTH` answer `ERR not implemented` (they
  have no consumer on the board — the O2 sequencer is host-tested and never
  instantiated, and no depth trim exists), and `CAL AIR`'s verdict — including
  the warm-up refusal that used to appear only on the USB console — is on the
  wire as `CALAIR,` and as an `E,<t>,7,<code>` row (§3). Rule that survives:
  never infer an effect from `OK`. Prove it with a read-back of the state the
  command was supposed to change (`GET CALAIR`, `GET TIME`, `GET SP2`, `GET DS`, …).
* **The radio is a policy, not just a switch** (2026-11-26). `WIFI ON|OFF` is
  the diver's **intent**; the physical AP additionally refuses itself to depth
  (past `WIFI_OFF_DEPTH`, default 2.0 m) and to idleness (no associated station
  for `WIFI_IDLE_MIN` minutes, default 10, `0` = never off), and returns on its
  own only below `WIFI_ON_DEPTH` (default 1.0 m) for `WIFI_ON_HOLD_S` straight
  (default 60 s). Defaults as shipped: a pack that sits on a bench surfaces an
  AP for ten minutes and then goes quiet — that is the feature, not a fault.
  `GET WIFI` (§4) is the read-back that `OK` was never: the phone's question
  "can I connect, and if not why" is one line, `held_by` is an append-only
  enum, and the console prints every transition in words (`wifi: radio down
  (depth)`) which are debug output, not protocol (§7 rule 5). Auto never
  overrides a diver's `WIFI OFF`, stale depth freezes the depth latch rather
  than inventing a transition, SAFE outranks the whole machine, and no policy
  transition is ever persisted — the intent in NVS stays whatever the diver
  last typed.
* **`GET DS` says where the depth came from, not that it is accurate.** It answers
  which chip holds the slot, whether the control path is using it, and how stale
  its last reading is — the three things a depth number cannot show about itself.
  It does not correct the number. There is still **no surface tare**: `CAL DEPTH`
  is refused (no consumer on the board), so the absolute depth on `T,` and in a dive
  file carries whatever offset the sensor and the assumed surface pressure leave
  behind — measured at **about 0.04 m** on the 2026-11-24 bench, with the checks
  here therefore running a ±0.5 m tolerance rather than a centimetre one.
* **The `S,` row's `pulses` column is a window, and the two row kinds' windows
  overlap** (restated 2026-11-27, batch E: an event-driven row now carries a
  real window instead of `0`). A grid row's `pulses` is the injections since
  the previous grid row. An event-driven row's `pulses` is the injections
  since the previous **grid** row, sampled at the edge — the row marks a
  decision and reports what had been injected up to that decision inside the
  same interval. The two windows therefore cover overlapping spans: **do not
  sum the column across both row kinds** — the grid row already contains the
  event rows beside it. The dive's total is `M,`'s `pulses`. (Before this
  decision event rows carried `0`, which invited exactly the misreading that
  "nothing was injected at this moment"; a `0` there now genuinely means no
  pulses since the last grid row.)
* Event ids 7, 8, 11, 12, 13, 14 are reserved in the log format and **not
  published** (§4 table). Do not build notifications on them.
* `PULSE` is **retired** (2026-11-26). A handset has no manual injection path:
  adding diluent by hand is an analog act — a physical bypass of the loop, not
  a button — and anything the handset triggers mechanically must come from a
  clear decision the firmware itself made (the pre-dive solenoid step, `TEST
  CELLS`, closed-loop control under AUTO). Older controllers accepted `PULSE`
  mid-dive; current firmware does not parse the word, so it answers
  `ERR unknown command`, truthfully — the controller has no manual pulse path
  at all. A handset must not offer the button; if one was built against the
  older line, delete it rather than working around the refusal.

* **`CAL O2` is wired; `CAL DEPTH` is deleted** (2026-11-30, the §1 P6 decision).
  `CAL O2` / `CAL O2 CONFIRM` now reach a real sequencer on the control core:
  two receipts, and the verdict travels as `GET CALO2` and `E,<t>,8,<code>`
  (§3) plus a surface-log record (id 8). The four settings keys `CAL_O2_FI`,
  `CAL_O2_TARGET`, `CAL_O2_MAX_PPO2`, `CAL_SLOPE_BAND` gained a consumer and a
  cross-key clamp (`CALO2_ORDER`, the new bit 7 of the id-19 mask). `CAL DEPTH`
  no longer parses — `ERR unknown CAL target` — and the handset library dropped
  its builder, per the `PULSE` precedent above: no depth trim exists and none
  is planned. Clients written against the 2026-11-24 refusal must re-read: an
  `OK` for these two commands is NEW and means "request accepted", never
  "calibrated" — the verdict rule is unchanged, only the vocabulary grew.

* **`vbat=` in the `T,` row is a sense reading, not the pack.** Metered on 2026-11-30
  (`docs/REVIEW.md` §1 P1): four points at the ADC pin fit a **constant** of about
  +0.25 V at the pack — the same at 2.4 V as at 12 V — against a divider whose resistors
  measure 11.01 for the 11.0 the firmware multiplies by. The correction was put in the
  **alarm floor** (`VBAT_CELL_MIN_V` = 3.40 V chemistry + 0.25 V metered optimism =
  **3.65 V**), not in the number, so a client that shows pack volts is showing a figure
  roughly a quarter of a volt more cheerful than the cell. Say so in the UI. Do **not**
  subtract it client-side: the firmware's gates already carry it, and a second
  correction on top refuses a pack that is still good. The verdict a client can act on
  is `FLAGS` bit 4 / `batlow=`, which follows the meter, not the reading.

## 9. Building a handset

Start with `handset/handset_link.h` (transport-agnostic C++17, no OS
dependency) and `handset/example_esp32_handset/` (complete wiring + main
loop). Self-certification: the controller-side suites pin every format above,
and `tools/hw_accept.py` (host, Python) drives the same commands the handset
sends — run it with a handset wired to see the protocol from the other side.

The library carries the whole v1 surface, including the wall clock
(`timeSet`/`getTime`/`onClock`, §3), the dive-list sequence field
(`LogEntry::seq`, §4) and the dated export header (`DiveHeader::iso`, §5). If
your handset keeps time, it is the controller's time source: set the clock at
every link-up and show `epoch == 0` to the diver as "dives will be undated".
`handset/README.md` has the working snippets.
