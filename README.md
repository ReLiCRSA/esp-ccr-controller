# espRebController — closed-circuit rebreather controller (ESP32)

Firmware and hardware for a diving rebreather controller: it votes
three galvanic O₂ cells, holds a setpoint by pulsing a 12 V solenoid, tracks depth
from an LPS28DFW/MS5837 on a separate I²C bus, runs a deco model, logs dives to
flash, and talks to a wired handheld handset over a documented ASCII protocol.
A mobile-first web UI (no framework, no CDN) serves the dashboard and CSV exports
over the board's own access point.

The safety skeleton is the point of the project: a pre-dive refusal sequence gates
`AUTO`, alarms latch, the handset outranks the machine (`ACK`), and every
number the firmware judges has a measurement behind it. The honest history of
those measurements lives in:

| document | what it is |
|---|---|
| `PLAN.md` | the design: architecture, safety decisions, wire protocol summary |
| `docs/HANDSET_PROTOCOL.md` | the published handset wire contract |
| `docs/REVIEW.md` | adversarial review: findings, fixes, and what is *still* not proven (§1 is what is open today) |
| `BENCH.md` | the bench checklist: every hardware claim with its measured evidence |
| `handset/README.md` | handset boards, link wiring, build envs |

## Build & test

```
pio run  -e esp32                 # the shipping image (board: esp32dev, espressif32@6.12.0)
pio test -e native -e native_o2   # host suite, 1146 cases (re-measured 2026-12-06 evening:
                                 # native 573 + native_o2 573), same sources at -O0 and -O2
```

Do **not** run `uploadfs`: the `spiffs` partition holds the dive logs and the
upload erases them. The web page ships inside the app image. Never run
`pio test` and `pio run` concurrently, and never open the console port while
`tools/soak_logger.py` holds it.

## The board

Classic **ESP32 WROOM-32** (PlatformIO `esp32dev`), Arduino framework. No PSRAM:
the boot line's heap (`~180–200 KB`) is the cross-check. A D\*WDH8-style 8 MB
module would claim GPIO 16/17/26/32/33 — including the handset UART — which is
why the module stamp matters before any swap.

**`include/config/pins.h` is the only place GPIOs are defined.** The tables below
mirror it (and today's fitted state); if they ever disagree, `pins.h` wins.

### Pinout

| GPIO | Function | Notes |
|---|---|---|
| 1 / 3 | USB-serial console (UART0) | prints `HB` beats and boot banners. This is **not** the protocol — the carrier's TX/RX silkscreen leads people to type protocol at the wrong port |
| 21 / 22 | I²C bus 0 — `SDA`/`SCL` | **O₂ cell chain only** (ADS1115 @0x48). 100 kHz, external 4.7 k pull-ups. Never raise the clock: a faster bus eats noise as ppO₂ errors |
| 19 / 18 | I²C bus 1 — `SDA`/`SCL` | **depth only** (LPS28DFW @0x5C/0x5D; MS5837 @0x76 planned). Deliberately a separate bus: a wet depth harness can never wedge the bus feeding ppO₂, and bus recovery stays local. Pull-ups are per-bus (the 21/22 pair does *not* serve this one) |
| 27 | Solenoid drive | external MOSFET; the circuit **must be gate-low = valve closed**. Held `INPUT_PULLDOWN` until the control task proves it is alive — a dead brain leaves the valve shut. Bench adds a monitoring LED on the same net |
| 2 / 4 / 5 | HUD LEDs (HB / ERR / DECO) | active-high, 330 Ω series |
| 17 → handset, 16 ← handset | Handset UART, 115200 | the in-water transport (`docs/HANDSET_PROTOCOL.md`). On WROOM these are free; on PSRAM-mapped modules they are not |
| 35 | Pack sense `PIN_VBAT_SENSE` | ADC1 (ADC2 is unusable while Wi-Fi runs). Divider below; attenuation compiled at `ADC_6db` and printed by the boot banner |
| 36 | Series midpoint `PIN_VBAT_MID_SENSE` | **2S only** — compiled out entirely while `VBAT_CELLS = 1` (the 1S bench leaves it unwired, on purpose). ADC1, input-only, no internal pull. When built for 2S, an unwired tap is a **refusal**, not a pass: pack volts alone cannot see one dead cell (6.80 V = 4.00 + 2.80) |
| 39 | Coil-rail sense `PIN_VRAIL_SENSE` | ADC1, input-only. **Divider fitted and read**: `VRAIL_SENSE = 1`, so the firmware brackets every commanded drive window and publishes the verdict in HB (`railstate=`, with `rfires=/rmiss=/rmax=/rblind=`). An unwired or unread pin is still a **refusal**, not a pass: `railstate=3` says "no reading yet" instead of letting silence read as a pass |
| — | ADS1115 `DRDY` | not wired: `PIN_ADS_DRDY = -1` |

### Power architecture (what feeds what)

```
 protected 18650 (1S, VBAT_CELLS = 1)
   ├── dedicated 5 V regulator ──► board 5 V / 3 V3   (the brain)
   └── relay ──► boost module input ("TEAYUEW mini boost 0260508", chip unidentified)
          └── ~12 V ──► valve coil ONLY  (Heschen 2V025-08, AirTAC 2V family, DC12)
```

The relay is upstream of the boost: **not engaged = the boost has no input = no 12 V
anywhere**, which is how a dead brain (GPIO27 `INPUT_PULLDOWN` in SAFE) leaves the valve
shut twice over. *(Owner-reported 2026-12-03; earlier drawings of this tree showed the
boost on the pack directly — the rail legs of BENCH.md verify the exact device and what
drives it, and the planned rail verdict must be qualified by the drive window: with a
relay-fed boost the rail is legitimately 0 V between pulses.)*

The split is the whole reason GPIO39 exists: a pack at 3.9 V with a dead boost
passes every battery check while the coil gets nothing (`docs/REVIEW.md` §1 P9).
Coil DC resistance and the boost's real limits are **recorded unknowns**, not
guesses (PLAN.md §1).

### The pack sense divider (fitted)

```
 PACK(+) ────[ 100 kΩ ]────●──── GPIO35 (ADC1) ────[ 10 kΩ ]──── GND
                           │
                    pin ≈ pack / 11.0
```

- Assumed ratio `(100k+10k)/10k = 11.0`; the resistors meter **11.01** (100.1 k /
  10.0 k). The 1 % is carried inside a metered fit, not trimmed. `VBAT_CAL` is
  `1.00f` — **DO-NOT-TRIM**: the conversion error is a constant at the pin, and a
  ratio cannot cancel a constant.
- Attenuation ships at **`ADC_6db`** (chosen by measurement, not inheritance — a 1S
  pack puts only ~240–420 mV on the pin; `env:esp32_adatten` restores 11 dB for A/B).
- **`vbat=` reads ~0.25 V optimistic, at every pack voltage** — metered 2026-11-30
  (offset +18.4 mV and gain +1.2 mV at the pin, ×11). The correction deliberately
  lives in the *threshold*, not in the number: `VBAT_CELL_MIN_V = 3.40 (true floor)
  + 0.25 (sense optimism) = 3.65`, rounded up so the residue fails closed. Displays
  are required to say the pack volts are optimistic (protocol §6).

Band, per cell (pack = ×`VBAT_CELLS`):

| quantity | value | meaning |
|---|---|---|
| floor `VBAT_CELL_MIN_V` | **3.65 V** | two terms, both named; below → `batlow=1`, alarm bit, pre-dive refuses |
| plausibility ceiling | **4.60 V** | above → the *reading* is the fault (divider fell open, pinned pin): `IMPLAUSIBLE`, never a pass |
| writable `VBAT_MIN` band | 2.80–4.50 V/cell | also the migration that refuses a stale stored 10.5 V out of NVS |

### The rail divider (planned, not fitted)

Same ratio as the pack, so one metering procedure serves both:

```
 BOOST(+) ───[ 100 kΩ ]────●──── GPIO39 (ADC1) ────[ 10 kΩ ]──── GND
                            │
                     pin ≈ rail / 11.0   (12.00 V → ~1.09 V)
```

What is judged is a **fire witness**, not a standing band (owner decision, 2026-12-03,
PLAN.md "Rail verdict"): the boost is fed *through* the injection relay, so an idle node
at 0 V is correct and no standing level can pass a rated band. Every commanded drive
window must reach `VRAIL_FIRE_MIN_MV = 800` **at the pin** or the fire is witnessed as a
miss; the rated numbers survive only as a diagnostic ceiling (`VRAIL_OVERVOLT_MAX_MV`) and
as the stuck-output check. Verdict codes `railstate=` 0-4 ride the pre-dive solenoid step,
`BIT_BATTERY` (raised only by a *witnessed* fault, never by "not read"), and HB. Fitting
the divider without flipping `VRAIL_SENSE` to 1 is how a sense input becomes a decoration
— BENCH.md's rail legs order that. Both legs were metered with a DMM on 2026-12-05; what
the meter could not settle (the ADC's gain, the 142 mV idle floor, whether 11.0 is the
ratio to assume) is written up there and in `defaults.h`. One asymmetry to know about:
the rail pin's ADC range is **not set by this firmware** — only `PIN_VBAT_SENSE` gets an
explicit `analogSetPinAttenuation()` (`src/main.cpp:2464`), so GPIO39 runs on the Arduino
core's default (11 dB), which is the range the 142 mV floor was metered on. A change to
global attenuation would move that floor, and then `VRAIL_ADC_FLOOR_MV` has to be re-metered.

### Handset link, per board

Controller side never moves: **TX 17 → handset RX, handset TX → controller RX 16**
(never the GPIO1/3 console silkscreen). Handset side, as flashed today:

| handset board | env | link pins | other holes |
|---|---|---|---|
| classic ESP32 | `handset` | D16 ↔ D17 cross | — |
| ESP32-S3 (QFN56, octal flash → `opi_opi`) | `handset_s3` | rx 13 / tx 14 | btns ack4 auto5 man6 chk7 dive15 · buzzer 16 · led 21 |
| Waveshare ESP32-C6-LCD-1.47 (ST7789 welded on 6/7/14/15/21/22, native USB) | `handset_c6` (espressif32@8.0.0) | rx 10 / tx 11, UART1 behind one `HS_UART` define (Serial2 is the LP UART) | btns ack0 auto1 man2 chk3 dive16 · buzzer 17 · led 8 |
| bench bridge (same S3 board, different role) | `bridge_s3` | `/dev/ttyACM1` on the handset's 13/14 holes | what `tools/hw_accept.py` and the bench tools speak through |

Wiring gotchas that cost real afternoons are recorded in `handset/README.md`
(crossed vs straight pair, buzzer-hole TX, octal-flash loader, LP-UART pads).

## Repo map

```
src/            firmware: control loop, sensors, comms (console/handset/web), logging
include/config/ defaults.h (every judged number + its provenance), pins.h (every GPIO)
test/           Unity host suites (native + native_o2), simulator rig (test_sim)
tools/          bench instruments: hw_accept.py, soak_logger.py, pulse_witness.py,
                web_probe/web_storm, bench_blindhalf_episode.py, float_audit.py, ...
handset/        handset firmware (classic/S3/C6) + bench bridge + link library
data/           data/index.html is a generated reference copy: src/comms/web_page.h
                holds the only served page, and tools/sync_webdata.py writes it
                out here; web_probe.py fails unless repo / flash / served bytes match
docs/           REVIEW.md (findings ledger), HANDSET_PROTOCOL.md (wire contract)
PLAN.md/BENCH.md  design and bench evidence
```
