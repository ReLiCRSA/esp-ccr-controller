# Handset client package

Everything you need to build a handset (or any other client) that talks to the
ESP-CCR controller and stays compatible as the controller evolves.

| file | what it is |
|---|---|
| `../docs/HANDSET_PROTOCOL.md` | the contract: framing, every command, every downlink line, refusal strings, compatibility rules, known limits. **Read this first.** |
| `handset_link.h` | header-only C++17 client library: line assembly, parsers for every record, builders for every command, link-health watchdog. No OS dependency, no allocation on the protocol path. |
| `example_esp32_handset/` | complete working handset firmware (ESP32, ESP32-S3 **and** ESP32-C6 + Arduino, one source, three pin maps): wiring, buttons, buzzer alarm, link-loss alarm; the C6 env also drives that board's on-board ST7789. Use it as a starting point or as a reference reading. |
| `../test/test_handset/test_handset.cpp` | conformance suite: the library's parsers fed the *firmware's* exact wire literals. Run it (`pio test -e native`) to prove the library still matches the controller. |

## 60-second orientation

The controller pushes telemetry at you continuously — a handset is passive by
default and never needs to poll to have a live display:

```
controller ──GPIO17(TX)──▶ handset RX      115200 8N1, 3.3 V, common GND
controller ◀─GPIO16(RX)─── handset TX
```

Downlink you receive unprompted: `T,` every 500 ms, `D,` every 2 s, `E,` on
every state change. Uplink is one text line per command (`AUTO`, `ACK`,
`DIVE START`, `SET GF_LOW=40`, …); the answer is always `OK`, `OK <NOTE>` or
`ERR <reason>` — never silence.

The **same** protocol runs over the controller's web socket (`ws://…/ws`), so
client code written against this library drives both transports. (The socket
adds one extra convention: a `#<n>` marker after each answer. UART never sees
it. The library treats it as an unrecognised line, which is harmless.)

## Using the library

```cpp
#include "handset_link.h"

static hs::Link link;

static void putLine(const char* line, void*) {   // your transport
    Serial2.println(line);                      // controller accepts \n or \r\n
}

void setup() {
    Serial2.begin(115200, SERIAL_8N1, /*RX=*/17, /*TX=*/16);  // see example
    hs::Handlers h;
    h.ctx = nullptr;                 // your state, handed back to every callback
    h.onTelemetry = [](const hs::Telemetry& t, void*) { /* redraw */ };
    h.onDeco      = [](const hs::Deco& d, void*)      { /* NDL / stops */ };
    h.onEvent     = [](const hs::Event& e, void*)     { /* alarm edges */ };
    h.onErr       = [](const char* why, void*)        { /* show it, don't hide it */ };
    h.onLinkDown  = [](void*) { /* ALARM: diver has no display */ };
    link.begin(putLine, nullptr, h);
}

void loop() {
    while (Serial2.available()) link.feedByte(Serial2.read());
    link.tick(millis());             // link-health watchdog; call it often
}
```

Rules that matter for a diver-safety device:

* **`tick(nowMs)` every loop iteration.** The controller sends `T,` at 2 Hz;
  more than 3 s of silence is `onLinkDown`. A handset that stays quiet when
  its cable fails is worse than no handset.
* **You are the controller's clock.** It has no RTC chip and its access point
  has no uplink, so wall time is something a surface client hands it — see
  "The wall clock" below. A dive logged while the clock is unset is still
  logged, and says so (`Clock::epoch == 0`, `clock-unset` in the export).
* **`Deco::ndlMin == -1` means unknown** (no valid cell vote yet) — render
  `---`. `480` means effectively unlimited. Never print `-1` or `0` for it.
* **`Telemetry::flags` bit 0 (low ppO2) and bit 3 (major fault) demand an
  audible alarm**, not a colour change. `ACK` silences an acknowledged alarm;
  a condition that persists keeps alarming.
* **Unknown downlink lines are ignored**, by the library and by you. The
  protocol is append-only (`../docs/HANDSET_PROTOCOL.md` §7): new fields are
  added after the documented ones, event ids are never renumbered, so a parser
  that reads the prefix it knows and ignores the rest never breaks against a
  newer controller.
* **Refusals are part of the safety model**, not errors to swallow:
  `ERR predive required` (AUTO before the pre-dive check passed),
  `ERR dive locked` / `ERR cal locked in dive` (setpoints and calibration are
  frozen mid-dive). Match the leading words, not whole sentences.

## Building the settings UI from the controller, not from a table

Do not hard-code the settings list. Ask `getSchema()` (`GET SCHEMA`): the
controller answers one `K,<key>,<type>,<min>,<max>,<flags>,<default>` line per
key, including types and ranges. A handset built from the schema stays correct
when keys are added. Useful details:

* `type`: `F` float, `I` int16, `U` uint8, `B` bool (`ON`/`OFF`), `S` string
  (then `min`/`max` are lengths).
* `flags` bit 0 → dive-locked: grey the control out while a dive is running.
  bit 1 → safety: log the change locally, the controller replies `OK SAFETY`.
* Send the `K,` line's own limits, and **never truncate a value on the client side
  to make it fit**. The controller carries a value up to 39 characters and answers
  `ERR value too long` past that; the registry answers the same words when a value
  exceeds a key's declared length (`AP_PASS` is 8..31 characters). Until
  2026-11-24 the controller's own parser carried 23, so a longer passphrase was
  stored short and answered `OK` — a client that shortened it first would be
  recreating that defect, and a diver would be locked out of his own access point.
  When you need to know whether a refused write took effect, read the key back.
* If your handset **displays depth**, read `WATER_DENSITY` back instead of
  assuming 1.025: it is the single density behind the metres in `T,`, the
  setpoint tiers and the deco plan, so a dive file's depths mean whatever that
  setting was during the dive. It is dive-locked (bit 0) precisely because
  changing it mid-dive would move the ruler under the diver.

## The wall clock: a surface client is the time source

The controller has **no RTC chip**, and its access point has no internet
uplink, so there is nothing for it to take time from. `TIME SET <epoch>` hands
it one, and `GET TIME` reads it back (`TIME,<epoch>,<source>,<age_s>` →
`onClock`). If your handset can keep time — an RTC chip, a phone, a GNSS
module — it *should* set the controller's clock at every link-up:

```cpp
h.onClock = [](const hs::Clock& c, void*) {
    if (c.epoch == 0) { /* show it: dives from this power-up will be undated */ }
    // c.source: 0 never set, 1 set by a command, 2 carried across a reset the
    // controller performed on itself. It does NOT survive the EN pin or a
    // battery pull — on this board EN is a power-down (measured 2026-11-24).
};

if (myRtc.hasTime()) hsLink.timeSet(myRtc.unixTime());
hsLink.getTime();                 // and show the answer to the diver
```

What the library does for you, and what it refuses to do:

* `timeSet(epoch)` returns **false without sending** if the epoch is outside
  2000-01-01 .. 2100-01-01 — the same window the controller enforces. A
  handset whose own timekeeping has failed should find out from its own code,
  not from an `ERR epoch out of range` it has to be listening for. The
  controller still refuses too; this is a second gate, not a replacement.
* `Clock::epoch == 0` is an answer, not a date. Render it as "no clock", never
  as 01/01/1970.

Set it at the surface, after **every** power-up (and after an EN cycle): an
undated dive is honest — the log records an `E,,15` row and exports
`clock-unset` where the date would be — but it is useless to a diver who wants
to know which day it was. A dive that is already running keeps the stamp it was
opened with, so a late `TIME SET` fixes the *next* dive, never the current one.

### Calibration: the reply is a receipt, the verdict is a separate fact

`CAL AIR`'s `OK CAL AIR` says the request was accepted. Nothing more. The cells
must polarise for 120 s after power-on before an air point means anything, the
window is 12 samples at 1 Hz, and any of those can fail — so the verdict arrives
on its own:

```cpp
h.onCalAir = [](const hs::CalAir& c, void*) {
    // code: 0 none since power-up, 1 sampling, 2 calibrated,
    //       3 refused (warming up), 4 aborted (diving), 5 unsettled, 6 no cells
    Serial.printf("air cal: %s", hs::calAirText(c.code));
    if (c.code == hs::CalAir::OK)
        Serial.printf("  raw %d/%d/%d  worst spread %.0f  %d samples, %lus ago",
                      (int)c.rawAvg[0], (int)c.rawAvg[1], (int)c.rawAvg[2],
                      c.spreadWorst, c.samples, (unsigned long)c.ageS);
    else if (c.code == hs::CalAir::WARMUP)
        Serial.printf("  %lu s left", (unsigned long)c.warmupLeftS);
    Serial.println();
};

hsLink.calAir();        // receipt only — never show "calibrated" from onOk()
hsLink.getCalAir();     // and the live `E,*,7,<code>` event tells you unprompted
```

Those raw ADC counts are the useful part: they tell an installer whether a cell
is dead (no counts), fouled (counts but huge spread) or fine. `hs::CalAir::OK` is
the only code that means the ppO2 readings on the display can be trusted.

`CAL O2` is wired since 2026-11-30, and its two replies are receipts exactly
like `CAL AIR`'s — `OK CAL O2 ARMED` and `OK CAL O2` only say a request landed.
The verdict is the `CALO2,` line or the `E,<t>,8,<code>` event, and a
`DONE` verdict can still be half a lie to draw green: `passMask`/`failMask` say
which cells accepted the new span point and which **kept their old
calibration**, and a refused cell's `rawAvg` reads 0.

```cpp
h.onCalO2 = [](const hs::CalO2& c, void*) {
    show(hs::calO2Text(c.code));                 // words, not a bare code
    if (c.code == hs::CalO2::DONE && c.failMask)
        show("some cells refused - they kept their old calibration");
};
hsLink.calO2Arm();        // receipt only — the arm can still be refused (code 4)
hsLink.calO2Confirm();    // receipt only — this is the step that opens the valve
hsLink.getCalO2();        // the verdict, on demand; the E, row brings it unprompted
```

`CAL DEPTH` no longer exists: the verb was deleted from the grammar on
2026-11-30 (no depth trim was ever built and none is planned), the library
dropped its builder, and the controller answers `ERR unknown CAL target`. A
handset built against the old refusal must re-read: an `OK` for the two
`CAL O2` commands is NEW and means "request accepted", never "calibrated".


### Depth: which chip produced it, and whether it is being used

```cpp
h.onDepthSource = [](const hs::DepthSource& d, void*) {
    char txt[96];
    if (hs::depthSourceText(d, txt, sizeof(txt))) show(txt);
};
hsLink.getDepthSource();          // once at link-up, then every ~10 s
```

The `T,` line always carries a depth, and it carries it the same way whether a
chip measured it 0.4 s ago or the controller has been **holding** the last good
value for half a minute. There is no stale-sensor bit in `T,`'s FLAGS byte either.
So a handset that shows metres cannot tell a diver which of the two he is looking
at unless it asks:

```
DS,<locked>,<used>,<healthy>,<age_s>,<identity>
DS,1,1,1,0,LPS28DFW @0x5D        measuring, last read under a second ago
DS,1,0,1,12,LPS28DFW @0x5D       **HELD** — no reading from that chip for 12 s
DS,0,0,0,0,none                  nothing owns depth: no metres are being made
```

**Read `used`, not `locked`.** `locked` is the boot decision — the controller picks
its depth sensor by identity at power-up and keeps it until the next power cycle,
because swapping the source of depth mid-dive is not a thing a diver can survive
being surprised by. So `locked` never changes under water; `used` is the live one,
and `locked=1, used=0` is the case that matters.

Three client rules:

* **`ERR unknown key` is not "no sensor".** Older controllers do not know the
  command. That answers "this controller cannot say", which is a different fact
  from `DS,0,0,0,0,none`. Show nothing in the first case; the second is the one
  that deserves a warning.
* **`identity` is text, not an enum.** It is the driver's own wording and includes
  the I2C address it was found at (`@0x5D`); a future controller may reword it.
  Display it; do not `switch` on it.
* **One line per query, not one per sample.** Do not ask at 2 Hz. 10 s is plenty —
  the controller's own staleness gate is far tighter, and if you only need to know
  at link-up, ask once.

### The radio: is the AP up, and who is holding it down

```cpp
h.onWifiState = [](const hs::WifiState& w, void*) {
    char txt[96];
    if (hs::wifiStateText(w, txt, sizeof(txt))) show(txt);
};
hsLink.getWifiState();            // once at link-up, then every ~10 s
```

Since 2026-11-26 the AP is a **policy**, not just whatever `wifiOn()`/`wifiOff()`
left it at. The controller drops the radio by itself past `WIFI_OFF_DEPTH`
(default 2 m) — dive started or not — and after `WIFI_IDLE_MIN` minutes with no
station associated (default 10, `0` = never), and brings it back on its own once
depth stays below `WIFI_ON_DEPTH` (default 1 m) for `WIFI_ON_HOLD_S` straight
(default 60 s). A handset that assumes "I turned it on, so it is on" is wrong at
depth, on a bench, and ten minutes after anyone walked away — and the phone
trying to join has no other way to learn why it cannot.

```
WIFI,<on>,<held_by>,<idle_left_s>,<stations>
WIFI,1,0,597,0                    up, nobody connected; idle-off fires in 597 s
WIFI,1,0,600,2                    up; two stations connected (window keeps rewinding)
WIFI,0,1,0,0                      off: the diver's WIFI OFF
WIFI,0,2,0,0                      off: dive in progress
WIFI,0,3,0,0                      off: depth hold (even after WIFI ON — intent set, held anyway)
WIFI,0,4,0,0                      off: idle; WIFI ON restores it
```

`stations` is the policy's input on the wire (`WifiState::stations`, `-1` = an
older controller that never sent it — never read it as 0). A countdown frozen
at the full window with `stations > 0` is the idle rule **working**: someone is
connected. The bench learned this the sharp way, from its own laptop's wlan0.

Client rules, same family as `DS,`:

* **Act on `on`, not on what you typed.** `WIFI ON` at depth answers `OK` — that
  is the intent, honestly accepted — while the radio stays down and `GET WIFI`
  says so. Read it back.
* **`held_by` IS an enum to switch on** (unlike `identity` in `DS,`) — but it is
  **append-only**: handle unknown numbers as "a reason this firmware predates";
  `wifiStateText()` already prints those as numbers instead of lying.
* **Words vs holds:** `WIFI ON|OFF` never clears a DEPTH hold (only depth
  does); it does clear an IDLE hold. Auto never overrides a diver's `WIFI OFF`.
* **10 s polling is plenty** — the policy's clocks are minutes and dives.

### Reading the dive log from a handset

`logList()` answers one `L,<slot>,<epoch>,<seq>` row per stored dive,
**newest-written first**. `seq` is the field that makes that order verifiable
when the clock is missing: ten dives that all carry `epoch == 0` still have ten
different sequences. `seq == 0` means "this dive predates the field", and such
dives list last. `logExport(slot)` then streams the dive, whose first row is
`DIVE,<slot>,<epoch>,<dive_ver>,<row_ver>,<iso>` → `DiveHeader::iso` is the
date (`2026-11-24T10:40:36Z`) or the literal `clock-unset`. Rows are append-only
(older controllers give you four fields and `iso == ""`; never assume a field
is there because the current firmware sends it).

## Verifying your handset against real firmware

`../tools/hw_accept.py` drives the controller over the handset UART with the
same commands this library emits, and checks the replies — including the
refusals, which are the part that must not be implemented twice and drift:

```
/home/wernervg/.local/share/pipx/venvs/platformio/bin/python \
    tools/hw_accept.py --expect-web --handset /dev/ttyACM1
```

(`--handset` is a USB-UART adapter on the controller's GPIO17/16 — on the S3
bench bridge that is `/dev/ttyACM1`; omit it to
run only the boot checks. Exit 0 = every check passed.)

**No adapter in the drawer?** A second ESP32 *is* one. Since 2026-11-28 the
bench bridge runs on the spare ESP32-S3 (the same board the example handset
runs), standing in for the classic dev module the bridge used to live on. One
sketch, one file, per-board pin map chosen by the board define — never edit
the sketch to switch boards:

```
pio run -d handset/bridge_esp32 -e bridge_s3 -t upload --upload-port /dev/ttyACM0
```

On the S3 the PC side is the board's 1a86 UART bridge (`/dev/ttyACM1`) — a
plain UART, which is what `hw_accept`'s timing is built against — and the
controller wire stays exactly where the handset had it: bridge GPIO13 ←
controller GPIO17, bridge GPIO14 → controller GPIO16, GND common. Do not put
the pipe on `/dev/ttyACM0`: that is native USB-Serial-JTAG, for flashing and
ROM logs only. Then `--handset /dev/ttyACM1`. Opening that port resets the
S3 through its auto-reset circuit the same way it did the classic bridge, so
keep the 1.5 s settle.

The S3 build differs in one visible way: **no status LEDs**. 25/26 do not
exist on the S3 and the onboard RGB (GPIO48) has no driver in this platform's
core (2.0.17, no `rgbLedWrite`). So the S3 pipe build prints its boot-time
uart2 self-test verdict on the PC port instead of blinking it: two boot lines
only, arriving right after the port opens — which is exactly the window
`hw_accept`'s settle and flush already exists for. Steady-state pipe output
would corrupt the stream being graded, then as now. Tap mode is unchanged and
works on both boards: an observe-only console (`-DBRIDGE_TAP=1`), never to be
driven by `hw_accept`.

**Silent link?** Pipe mode is silent by design, so don't guess — bisect with
`tools/port_id.py`: `--loopback <port>` with a jumper on the bridge's own link
pins (classic: D16 ↔ D17; S3: D13 ↔ D14) answers "is the bridge itself
working?" with the controller completely out of the picture. The tap build
also prints the uart2 verdict in words.
The firmware always streams `T,` (first pump, then every 500 ms, no handshake),
so a missing downlink is a wiring question: controller end must be **GPIO17**,
not the silkscreen `TX` pin.

Two bench rules that bite: **never run two readers on one port** (stop
`tools/soak_logger.py` first), and **opening the USB-CDC console resets the
board** — pyserial asserts DTR/RTS, and on this board DTR=IO0, RTS=EN, so the
`open()` is a reset pulse. Open the console once, or use
`tools/hw_accept.py --replay FILE` to grade a saved capture without touching
hardware.

If you change anything in `handset_link.h` or in the firmware's protocol code,
`pio test -e native` fails loudly — `../test/test_handset/` pins the library
against the wire literals both sides promise.

## Two Arduino `.ino` traps that cost a real compile failure here

* **Don't name a global `link`.** `Arduino.h` pulls in `<unistd.h>`, which
  declares `int link(const char*, const char*)`; a global object called `link`
  collides with it (`redeclared as different kind of symbol`). The example uses
  `hsLink`; `hs::Link` itself is fine.
* **The Arduino build auto-generates prototypes for top-level functions and
  inserts them before your type declarations.** A top-level
  `bool pressed(Button&, uint32_t)` therefore fails with "Button was not
  declared in this scope" even though the struct sits above it in the file.
  Keep top-level signatures over Arduino/library types, or make the function a
  member — the example's debounce is `Button::pressed`.

## Example firmware

`example_esp32_handset/example_esp32_handset.ino` — ESP32 handset: text
readout on the handset's own USB serial (swap in your display), five buttons
(ACK / AUTO / MANUAL / CHECK / DIVE, the dive one being a two-press START↔END
toggle), buzzer patterns per alarm class, a link-loss alarm that outranks
everything, and a `GET SCHEMA` at boot so the settings picture comes from the
controller. It is deliberately boring code: no RTOS tricks, no dynamic memory,
and everything you must not get wrong is in comments.

## The board: ESP32, ESP32-S3, or ESP32-C6

All three boards build from the same source — `pio run -d handset/example_esp32_handset
-e handset`, `-e handset_s3`, `-e handset_c6` — and the pin map is one `#if` inside
the .ino rather than three files, because the protocol half is identical and only
the metal moves. The numbers do **not** port: the S3 has no GPIO22-25 at all,
GPIO26-32 are its SPI flash bus, GPIO19/20 are its native USB port, and GPIO0/3/45/46
are strapping pins. The module the S3 handset is built on now also reported
`Embedded PSRAM 16MB (AP_1v8)` and 32 MB flash (esptool, 2026-11-27), and 16 MB
of embedded PSRAM is octal — which spends GPIO33-37 too. The C6 (a Waveshare
ESP32-C6-LCD-1.47, fitted 2026-11-29, measured as `ESP32-C6FH4 (QFN32) rev v0.2,
crystal 40 MHz`) moves even the link pair, because its GPIO12/13 are the native
USB its only connector runs on and its GPIO14 is the on-board LCD's chip-select.

| what | ESP32 | ESP32-S3 | ESP32-C6 | why the number moved |
|---|---|---|---|---|
| link RX, from controller GPIO17 | 13 | 13 | 10 | C6: 13 is USB D-, 14 is the LCD CS — the link pair itself moved |
| link TX, to controller GPIO16 | 14 | 14 | 11 | (same reason) |
| ACK / AUTO / MANUAL / CHECK | 25 / 26 / 27 / 32 | 4 / 5 / 6 / 7 | 0 / 1 / 2 / 3 | S3: 25 missing, 26-32 are SPI flash |
| DIVE (two-press START↔END) | 33 | 15 | 16 | S3: 33-37 are octal PSRAM |
| buzzer | 19 | 16 | 17 | classic: 19/20 are native USB |
| link LED | 21 | 21 | 8 | C6: 8 is the board's WS2812 bead — a plain HIGH/LOW drives it as one long bit, colour needs a WS2812 driver, and it is a boot-strap pin (quiet during reset) |

Buttons are `INPUT_PULLUP` to GND; the buzzer is active-high. 3.3 V logic on the
link and **common GND is not optional** — the two boards have no other reference
between them. Nothing on a handset GPIO may see 5 V.

C6 rules the other two do not have, each from the datasheet or from the metal:

* **The C6 needs Arduino core 3.x**, and core 2.0.17 — what every other env in
  this repo pins — has no C6 target. Only the handset_c6 env moves
  (`espressif32@8.0.0`, Arduino core 3.3.12); controller and S3 envs stay on
  6.12.0 with their measured gates.
* **Board id: `waveshare_esp32_c6_zero`**, the vendor's other C6FH4 board: 4 MB
  qio and the native-USB flags. `esp32-c6-devkitc-1` is wrong here — it reserves
  8 MB. (Same lesson as the S3 octal note below: read the module, not the id.)
* **`Serial2` on the C6 is the LP UART** and its pads are only LP GPIO4/5, which
  this board sold to the TF card. The link rides UART1 there — the .ino names it
  through one `HS_UART` define rather than editing the link code per board.
* Strapping pins are GPIO8/9 plus MTMS/MTDI (which on this chip are GPIO4/5) and
  GPIO15 (JTAG source); they are latched at reset, so using them **after** boot
  is fine and driving anything on them **during** reset is not.
* The `handset_c6` env also builds the on-board 1.47" ST7789 (`-DHS_HAS_DISPLAY=1`,
  Arduino_GFX, the library's own 172×320 recipe with 34-column offsets). Verified
  on the metal 2026-11-29: `display: ST7789 172x320 up` at boot. The screen is
  `design/handset-screen/` on the panel — `handset_hud.h` draws the §4 band grid
  (status / condition / heroes / deco / stops / reply) with the §2 token colours
  and the honesty rules that need no buttons: `--.--` not `0.00` before the first
  `T,`, `--` for NDL -1, `>480` never `480min`, heroes to `held` grey-blue on
  FLAGS bit 3 or `DS,used=0` (with the age), `NO CLOCK` never a 1970 date, SAFE's
  `NO DECO PICTURE · CONTROL OFF`, filled red band (not a blink) for critical and
  for link loss — which counts the seconds: `HANDSET · NO LINE 4 s` — and the
  reply band keeps the `CTRL ·` answer verbatim, separable from `HANDSET ·`
  sentences. Two honest deviations, both in the header's comment: the face is an
  8x16 bitmap at integer scale (the 44 px hero draws at scale 3, and every string
  is capped to the §9 widths), and only the HUD home panel draws — the sheet's
  other 33 states need the UP/DOWN/ENTER buttons, which are pinned (0/1/2/3, 16)
  but not wired. One trap for anyone who moves this code: the Arduino prototype
  injector scans the .ino for function signatures **without honouring #if
  guards**, so guarded display functions inline in the .ino get prototypes in the
  classic/S3 builds where they are never defined — -Wunused-function. It lives in
  a header for exactly that reason.

Left free on the S3 on purpose: 8/9 are the core's I2C defaults, which is where a
display goes, and 10/11/12 are the rest of its default SPI bus. Note that GPIO13
is that bus's default MISO and the link claims it: an SPI display has to be given
explicit pins rather than taking the core's defaults. On the C6 the question is
moot — the display is soldered on at 6/7/14/15/21/22 and the link took what was
left over.

**An octal module needs `board_build.arduino.memory_type = opi_opi`, and the
`esp32-s3-devkitc-1` board id does not carry that.** The first image flashed
here boot looped on `assert failed: do_core_init startup.c:328 (flash_ret ==
ESP_OK)` while the mask ROM printed `Octal Flash Mode Enabled` — the ROM learns
that only from eFuses, so this module's flash is wired octal and the core's
default quad loader could not bring up the flash the image sits on. The board id
describes an 8 MB quad part. Assume nothing about a module's flash from its
board id: read it with `esptool flash_id` and believe the ROM banner.

A flashed image says which map it carries, on its own first lines:

```
ESP-CCR handset up
pins (ESP32-S3): link rx13 tx14 (controller is tx17 rx16) | btns ack4 auto5 man6 chk7 dive15 | buzzer 16 | led 21
```

The C6 build reports its display verdict too, before either line (measured
2026-11-29, the first flash onto the Waveshare board):

```
display: ST7789 172x320 up
ESP-CCR handset up
pins (ESP32-C6): link rx10 tx11 (controller is tx17 rx16) | btns ack0 auto1 man2 chk3 dive16 | buzzer 17 | led 8
```

### Three console keys that find a dead link without a scope

The controller pushes `T,` on its handset port immediately and forever, with **no
handshake** (§1), so a correctly wired handset facing a running controller is
never silent. That makes `*** LINK DOWN ***` next to a beating controller console a
statement about copper, and three keys on the handset's own console localise it:

| key | what it does | what the answer means |
|---|---|---|
| `t` | sends `GET T` on the link and prints every byte that comes back for 1.5 s, plus a running count of bytes ever seen on the link RX pin | bytes back = both directions work. Nonzero count with the link down = data arrives, protocol problem. **Zero bytes while the controller pushes = an open circuit**, not noise: bad baud or a missing ground gives garbled *bytes*, silence gives nothing |
| `u` | detaches the UART and holds each link pin through a 45 kΩ pull-up then a pull-down for 20 ms, counting highs | follows whichever pull = **floating**: open wire or wrong hole. High against both = a real idle-high driver. Zero against both = shorted low |
| `a` | the same test on every pin that board may legally use (S3 skips 26-37: flash and PSRAM; C6 skips the LCD bus, USB and flash), and prints what the firmware uses each hole for | finds the wire that is in the wrong hole. A driven pin the table also drives is a **collision** — two outputs on one wire — and the sweep says so |

The sweep found two real instances of that on 2026-11-27, both copper and not
firmware, and each reading moved when the wiring did — which is why the sweep is
run twice rather than once:

1. Zero bytes on the link, both link holes floating, and **GPIO16 — the buzzer
   output in the S3 map — read as actively driven, with dips consistent with a
   115200 bit stream** (12096/14347 high under pull-up, 14035/14035 high under
   pull-down). The controller's TX was in the buzzer hole, so both boards were
   driving the same copper and neither could read anything.
2. After a rewiring, **GPIO14 — the handset's own link TX — read as driven from
   outside**, with GPIO13 floating: the data pair was straight through (handset
   13 to controller 16, handset 14 to controller 17) instead of crossed. Two
   outputs on one wire, two inputs wired to each other.

A floating pin and a wrong hole both look like "nothing arrived", and the fix is
different for each; that is the whole reason `u` and `a` exist. Once the pair was
crossed the right way, the same keys showed it: GPIO13 driven high with the note
"correct hole", GPIO14 no longer driven from outside, and 1154 bytes of `T,` and
`D,` in the self-test's 1.5 s window.

The sweep leaves the pins it borrowed back as `setup()` had them (buttons
pull-up, buzzer and LED outputs), because a diagnostic that silences the buzzer
until the next reboot is a worse bug than the one it was hunting.

That line is worth reading on a board with two USB connectors, because they are
not interchangeable: flashing went in through the native USB-Serial-JTAG
(`/dev/ttyACM0`) while the readout came out of the UART bridge (`/dev/ttyACM1`),
because with this board profile `Serial` is UART0 on GPIO43/44 — which is also
why the handset link is not wired to 43/44.
