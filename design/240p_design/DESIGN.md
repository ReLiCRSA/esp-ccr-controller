# ESP-CCR wired handset — 320 × 240, four sealed buttons

46 screens for the IPS LCD variant of the handset: Waveshare 2.8″ 320×240
(ILI9341-class, **backlit IPS**, not OLED), driven by the same ESP32-S3
firmware over the same wire protocol (`docs/HANDSET_PROTOCOL.md`). The panel
has a touch layer on paper; **underwater it is unusable**, so this design
does not use it at all. Input is four sealed physical buttons —
**UP · DOWN · ENTER · BACK** — pressed with gloves. LVGL is the
implementation target; nothing here is firmware, but every decision below is
made to be buildable in it.

The predecessor (`design/handset-screen/`, 320×172, three buttons) stays the
reference for colour semantics, the honesty rules, the type contract — and
the navigation shape, because four buttons are that shape plus an escape
key. This document records what carries over, what the input change forces,
and why.

**Rebuilding the artefacts:** all 46 screen SVGs and `index.html` are
generated: `python3 build.py` (needs python3 + fontTools + DejaVu at
`/usr/share/fonts/TTF/`). `nav.svg` stays hand-authored. The build fails on
any text overflow measured from the real face, on any focusable row under
20 px pitch, and on any screen with zero, duplicate or out-of-band selection
cursors — the files in `screens/` are exactly what passes.

---

## 1. What the input change is, and what it isn't

| | old (reference) | touch draft (dead) | this design |
|---|---|---|---|
| canvas | 320 × 172 OLED (self-lit) | 320 × 240 IPS (backlit) | 320 × 240 IPS (backlit) |
| input | UP · DOWN · ENTER | resistive touch, gloves | **UP · DOWN · ENTER · BACK**, sealed, gloves |
| body height | 112 px of content | 124 px + 48 px dock | **168 px of content** |
| navigation | key cursor, ENTER context-bound | taps ≥ 44 px | key cursor + explicit BACK edge |
| alarm ACK | ENTER while critical | dedicated dock cell | ENTER while critical (1 press, anywhere) |

What does **not** change, and why:

- **Colour set and semantics.** `live / ok / warn / crit / held` mean exactly
  what they meant: measured-now, controller verdict, degraded, controller-
  stated critical, not-this-cycle. The contrast numbers are unchanged
  (weakest text pair 5.11:1; `held` still never runs as text on `panel`).
- **The type scale** 44 / 26 / 16 / 13 / 11 and the 11 px floor. Same ~320 px
  width, similar pitch; the sizes were chosen for a wet mask and glare, not
  for the old panel's height. The two 44 px heroes stay 44 px.
- **The font contract**: one family, uniform digit advances, `O` ≠ `0`.
  Verified again against `/usr/share/fonts/TTF/DejaVuSans*.ttf` for this
  build (all digits 0.6362 em advance).
- **Nothing blinks.** `T,` at 2 Hz and `D,` at 0.5 Hz is the frame budget;
  on a constant-backlight IPS a 2 Hz element is a visible strobe. Animation
  is one-shot only (a band switching, a bar growing once).
- **Stale is shown as stale.** Held values go `held` grey with the literal
  word and an age; a dash for `ndl = -1`, `>480` for unlimited, `NO CLOCK`
  for epoch 0. No zero is ever invented for "unknown".
- **The cursor style itself.** The old panel's selection strip — raised
  fill + 1 px `live` outline + 3 px `live` left bar — is reused at full
  pitch. It was proven readable behind a mask; there is no reason to
  reinvent it, and its shape (not just colour) survives the contact sheet's
  no-colour toggle.

The one hardware difference that earns a token note: **IPS is backlit**.
Black is not off; under sun it bleeds. The sheet's sunlight mode therefore
raises brightness *and* cuts contrast rather than testing pure-black OLED
behaviour, and `--bg` semantics (highest-contrast surface) are unchanged.

## 2. Band grid (sums to 240)

```
y   0.. 22  status    mode chip · LINK chip · battery · clock      (all from T,)
y  22.. 48  condition the strip a diver reads first: alarm, warning,
            held-state, refusal — or the breadcrumb TITLE when calm
y  48..216  body      168 px: HUD heroes, or six 26 px cursor rows,
            or eight 20 px table rows, editors, action strips
y 216..240  reply     last controller line verbatim (`CTRL ·`) or an
            honestly-labelled local notice (`HANDSET ·`), + key hint
```

The 48 px the touch draft spent on a dock go back to the body (124 → 168)
and 4 px to the reply band, which now carries the **key hint**: what ENTER
and BACK do on this screen, at 11 px, in `dim`. A key affordance line inside
the body repeats it wherever it differs from the default (UP/DOWN move the
cursor, ENTER activates, BACK escapes).

The strip doubles as the breadcrumb title on calm non-HUD screens
(`cond kind='title'`, e.g. `MENU · CHECKS · AIR CAL`): opening a screen
never moves the strip's layout — its job is "what is true right now", and
when nothing is wrong it says where you are instead. The HUD keeps the alarm
verdict even when calm (`NO ALARMS · FLAGS0x00`) — there the question is
never "which screen is this".

## 3. The input model: four buttons, one cursor, one escape

The 4-button budget versus the old 3-button panel:

- **UP / DOWN** walk the selection cursor, adjust values inside editors, and
  scroll lists as a consequence of cursor movement. Nothing else.
- **ENTER** activates the focused control: opens rows, fires labelled
  action strips, moves an editor's cursor from value to SEND. *Exception,
  and the same rule the old panel used:* while any **critical** FLAGS bit
  (0 ppO2 low, 1 ppO2 high, 3 sensor/valve/hypoxia) is set, ENTER is ACK on
  every screen (§5).
- **BACK** escapes one level up, abandons an armed confirm, discards an
  editor's edits. At the HUD it is **inert — with an honest reply**
  (`HANDSET · AT HOME · BACK INERT`).

**Why BACK is inert at home instead of doing something clever.** Every
alternative was a trap: BACK→a "lock/safe" screen invents a destination the
protocol has no command for; BACK→Hud-from-anywhere is already what BACK's
chain does; a mode switch on BACK is a key whose meaning changes without
the strip changing. The invariant kept: **BACK never lands the diver
somewhere new.** It only ever goes where they already were, and the reply
band answers even the inert press, because a silent key under gloves is a
key they will press again harder.

**What BACK buys over the old three-button design:**

| need | old (3 buttons) | this (4 buttons) |
|---|---|---|
| leave a submenu | walk UP past the top row, or ENTER-hold 1.5 s | one BACK press |
| leave the settings editor without writing | no clean exit (wait, or walk out) | BACK discards |
| cancel an armed DIVE START | wait out the 6 s window, or double-ENTER | BACK = CANCEL, stated on the screen |
| leave a refusal / ERR screen | ENTER-hold | BACK, with the cursor's row kept |

The old ENTER-held-1.5 s "get home" gesture is **gone**: a long-press is a
second meaning living in one switch, and with gloves its failure mode is a
press that looked like a plain ENTER. BACK makes the universal exit a
button with exactly one meaning.

**Why the touch dock was dropped.** The touch draft had four tabs + a
context slot. Tabs need LEFT/RIGHT to focus, or a mode to cycle them —
neither exists here; tab-cycling on UP/DOWN would make the most-used
navigation depend on knowing a trick. The four destinations of the dock
become rows in a MENU hub reached by ENTER, and the two destinations divers
actually reach mid-dive keep **one-press shortcuts from the HUD**:

- **DOWN = DECO PICTURE** (ceiling · NDL · stops · CNS),
- **UP = COMMANDS** (modes · DIVE START/END · WIFI…),
- **ENTER = MENU hub** (CHECKS · SETTINGS · LOG · SYSTEM · COMMANDS · DECO).

That is exactly where the old 3-button panel put them; the shortcut
survives the input change because the old panel proved divers want deco at
one keystroke. The hub remembers its cursor row; submenus remember theirs,
which turns "go do the air cal first" into UP/DOWN + ENTER, not
re-orientation.

**Keystroke cost from the HUD** (the same table `nav.svg` and `index.html`
carry; per-screen paths are on every contact-sheet card):

| destination | keys | presses |
|---|---|---|
| DECO picture | DOWN | 1 |
| COMMANDS submenu | UP | 1 |
| MENU hub | ENTER | 1 |
| ACK a critical alarm, any screen | ENTER | 1 |
| SURFACE CHECKS submenu | ENTER ENTER | 2 |
| a check screen (PRE / AIR / SPAN / CELLS / PROOF) | ENTER ENTER ENTER | 3 |
| SETTINGS groups | ENTER DOWN ENTER | 3 |
| a group's key list | ENTER DOWN ENTER ENTER | 4 |
| DIVE LOG list | ENTER DOWN DOWN ENTER | 4 |
| SYSTEM | ENTER DOWN DOWN DOWN ENTER | 4 |
| a key editor · a dive summary | the row above + ENTER | **5 (worst)** |
| back to the HUD from any leaf | BACK × 1..4 | ≤ 4 |

Nesting is capped: **the deepest leaf is 5 presses down, 4 BACK presses
out.** The deepest screens are surface screens (a GF editor, a log summary,
the clock), never dive-critical ones; everything dive-relevant is at 1–3
presses, and ACK is always 1.

## 4. Rows, scrolling, editors, confirms

- **Row pitch is 26 px** (13 px title + 11 px caption) or **20 px** for
  one-line/table rows — the old panel's proven pitch, back after the touch
  draft's 48 px gloved-hit rows. Six 26 px rows fit the body outright:
  CHECKS and the MENU hub no longer scroll at all.
- **The cursor is the row**: a full-pitch strip (panel fill, 1 px `live`
  outline, 3 px `live` left bar). Exactly one per screen; asserted.
- **No peek rows, no rail arrows.** Scrolling is a consequence of moving
  the cursor: when it reaches the last visible row the list scrolls one row.
  The focused row is therefore **never cut by the fold** — the touch
  draft's "partial target ≥ 24 px visible" exception simply cannot occur.
  Scroll position is a passive track at x 300..312 (no targets, nothing to
  hit); row text stops at x 296 while it shows.
- **Every action is a labelled strip** (`RUN · ENTER`, `START CAL AIR ·
  ENTER`, `CELLPROOF OVERRIDE · ENTER`, `SEND · ENTER`) with the expected
  controller answer quoted beside it. Nothing writes on a stray UP/DOWN;
  the cursor has to arrive and ENTER has to fire. Locked rows are greyed,
  never hidden, and still pressable — the cursor is never rejected, only
  the write is (`ERR dive locked` answers verbatim).
- **Numeric editors**: the focused value box (44 px, hero size) is a cursor
  target: UP/DOWN change the value, **hold to repeat**; ENTER moves the
  cursor onto the SEND strip; ENTER there is the only write (`WILL SEND:
  SET GF_LOW=35` printed before it happens); BACK discards. Step is the
  key's own last decimal (0.05 for SP\*, 1 for GF_LOW); both endpoints
  reachable.
- **Bool keys**: UP/DOWN flip ON/OFF — the only two steps of a binary key.
  The write is still the SEND strip, so browsing settings can never toggle
  a safety switch by accident.
- **String keys stay read-only on the handset.** Four sealed buttons and
  gloves are the whole argument: no on-screen keyboard exists on this
  panel, and the screen says so (`ENTER OPENS NO KEYBOARD · NONE EXISTS`).
  The cursor reaches `AP_SSID` to *read* it; the web owns writing
  `AP_SSID`/`AP_PASS`, and `AP_PASS` is never echoed anywhere.
- **Confirm flows** have three outcomes and three honest keys: cursor on
  the focused **SEND** strip, ENTER sends, **BACK = CANCEL** (the arm
  drops, stated on the screen), and the 6 s window also expires on its own.
  Nothing is on the wire while armed; the band says `HANDSET · ARMED, NOT
  SENT`.
- **Long-press rule, stated once:** hold-to-repeat exists on **UP/DOWN
  only** — value editing and long cursor walks, at the LVGL keypad defaults
  (~400 ms first, ~150 ms repeat). No long-press ENTER, no long-press
  BACK, no double-tap-era gestures, nowhere. A repeat that fires an action
  is a hazard on a dive controller; a repeat that moves a cursor or nudges
  a GF is arithmetic.

## 5. Alarms and link state never move the diver

The old rule — alarms override navigation, no key dismisses them — carries
over, restated for four keys:

- A critical bit adds the red condition strip **and rebinds ENTER to ACK
  everywhere**: the screen's action line becomes a full-width red strip
  (`ACK · ENTER · 1 PRESS`) that says `MENU WAITS` in the same line, and
  the reply hint reads `1 PRESS = ACK`. One press from any screen, no
  navigation, no mode, no long-press. It does not change which screen the
  diver is on, does not cover the heroes, does not remove the cursor: a
  diver in the DIVE LOG who gets FLAGS0x01 ACKs without leaving, and the
  log stays on screen. **The bit stays set** — ACK silences, not clears.
- **Warning bits (4 battery, 5 clamp, 7 CNS) get no ACK at all.**
  `alarms.cpp` suppresses the horn for CRITICAL only, so an ENTER-as-ACK
  press there would silence nothing; ENTER stays the menu key. Red-strip
  and key-rebinding are separate decisions — `reply-err-predive` proves it:
  a red refusal strip with ENTER behaving normally, because no critical
  bit is set.
- **Link lost makes all four keys inert** and says so: the action line is
  `KEYS INERT — UNTIL THE LINK RETURNS`, every press answers
  `HANDSET · NO LINE 4 s`. Even ACK is inert — the controller cannot hear
  it either. The heroes go `held` with their age and the panel says the one
  true instruction: hold a safe depth. Only the link's return restores the
  keys.
- SAFE mode keeps the keys live (they genuinely answer there — with
  `ERR safe mode`) and focuses **RESTART**, in amber, never labelled ACK:
  in SAFE the press reboots, and the label must say so. ENTER opens a
  confirm first; BACK leaves the screen without rebooting.
- The HUD skeleton is immovable: DEPTH and ppO2 sit in the same pixels
  (label y64, value y108, provenance y125) in all 7 HUD variants; the
  condition band is above them, never over them.

## 6. Honesty contract (carried forward unchanged)

All 17 rules of the old DESIGN.md apply. Restated where this panel puts
weight on them:

1. `CTRL ·` quotes a real controller line **verbatim**; `HANDSET ·` marks a
   sentence the handset invented. Every screen carries its exact wire lines
   in `<desc>`, and reply bands show real replies (`OK CAL AIR`,
   `ERR predive required`, `WIFI,0,3,0,0`) — not paraphrases. **Every press
   answers**, including the inert ones (BACK at home, any key while the
   link is down).
2. **Receipt vs verdict**, in colour and in words: `OK <X>` is ink (a
   receipt that a request landed); only `CALAIR,2`, `CALO2,3`, `PRE,…,1`,
   `CELLS,` verdicts and `PROOF,` states turn green. `cal-air-receipt`
   literally carries a `RECEIPT · NOT A VERDICT` chip.
3. `DECO` has no OK: the band says `HANDSET · DECO SENT · NO OK`.
4. Locked ≠ hidden: dive-locked keys and in-dive-locked commands stay
   selectable and answer with the controller's real `ERR dive locked` /
   `ERR cal locked in dive`. Hiding them would deny the key exists.
5. Unknown codes (a newer controller): one rendering — `held` grey beside
   the literal word UNKNOWN. Never 0, never OK, never a tick. `ERR unknown
   key` is shown as "cannot say", not as a red fault. Nothing unknown is
   ever selectable.
6. Battery honesty: the bench pack is **1S Li-ion** (`VBAT_CELLS 1`):
   healthy 3.92 V, warn 3.58 V against the `VBAT_MIN 3.65` gate. The old
   design's 12.41/10.42 numbers are legacy 12 V-style values that the
   current protocol's §6 schema (per-cell millivolts × cells) cannot even
   emit; this design quotes the current schema and says out loud, on
   `alarm-warn-batt`, that the reading runs ~+0.25 V optimistic (§8) —
   without ever subtracting it client-side. *(See open questions.)*
7. `DS,` provenance: `locked=1 used=0` gets a `held` hero with the literal
   age, and a SYSTEM screen that spells out that only `used` says whether
   the metres are live.
8. `WIFI,` intent vs actual: the band carries the *polled* line, never the
   older `OK` from a write; `held_by 3` is shown as the receipt for why the
   radio is down.
9. Cell bit mapping is printed on the panel (`octal masks · BIT0 = CELL 1`):
   an off-by-one between wire bits and labels is a diver trusting the wrong
   sensor.

## 7. Focus-legibility rules (what the build asserts)

The touch regime (≥ 44 px targets) is gone with the touch layer. What
replaces it is a set of assertions, enforced at render time, all collected:

- Every `<text>` fits the cell it is drawn in, measured from the real
  DejaVu advance tables (the family's actual weight mapping; pessimistic
  0.70 em for unknown glyphs). Overflow fails the build.
- **Row pitch ≥ 20 px** for any selectable row (26 two-line / 20 one-line).
- **Exactly one cursor per focusable screen, zero where keys are inert or
  bound** (alarm-bound, read-only, overlay screens): the build keeps a
  needs-cursor and a forbidden-cursor list and fails on either violation.
- Cursor geometry: full-pitch strip, **width ≥ 60 px, height ≥ 14 px**,
  inside the body band (never overlapping status / condition / reply).
- The cursor is drawn as shape *and* colour (outline + 3 px left bar), so
  the no-colour contact-sheet toggle must still show which row is focused.
- A focused row is never fold-cut: scrolling follows the cursor
  (structurally guaranteed — the cursor is only ever placed on fully
  visible rows).
- The keystroke table in §3 is the navigation contract; every card in the
  index shows its exact path from the HUD, and `nav.svg` shows the whole
  state machine with the BACK edges drawn.

## 8. LVGL mapping (ESP32-S3, LVGL v9, memory-sane)

Input is a keypad, not a pointer: register four GPIOs as one
`lv_indev` of type `LV_INDEV_TYPE_KEYPAD` mapping UP/DOWN/ENTER/BACK to
`LV_KEY_UP / LV_KEY_DOWN / LV_KEY_ENTER / LV_KEY_ESC`, and drive all focus
with `lv_group`. **The touch indev is not registered at all** — dead
hardware should not be an input source.

| element | LVGL | note |
|---|---|---|
| band grid (status/cond/body/reply) | four `lv_obj` rows in a flex column, fixed sizes | built once; state changes touch labels only |
| mode / LINK / verdict chips | `lv_label` with section styles, 1 px rect radius | no `lv_badge` — the word length varies |
| condition strip | one persistent `lv_obj`, style swap (`crit` fill / `warn` outline / `title`) | never re-created: no flash on transition |
| selection cursor | `lv_group` focus + focused style: panel bg, 1 px `live` outline, left border 3 px `live` (`lv_obj_set_style_border_*`, `pad_left`) | the group's scroll logic gives "focused row never cut" for free |
| lists | `lv_obj` scroller + one `lv_group`, one row per group member | `lv_group` scrolls focus into view: cursor-driven scroll, no arrows |
| scroll position | `lv_scale` (custom, no pointers) as the passive x300..312 track | nothing to press; style only |
| action strips | `lv_obj` row, group member, focused style + label pair | ENTER = `LV_KEY_ENTER` on the member |
| ACK override | one `lv_group` keypad event callback before the group: while critical bits set, swallow `LV_KEY_ENTER` → send ACK; while link down, swallow all four keys → draw the inert reply | the rebinding lives in one place, asserted by the reply band |
| numeric editor | value box + SEND strip as two group members; UP/DOWN adjust while the value box holds focus | repeat comes from the indev's key-repeat only for UP/DOWN — see below |
| bool editor | same as numeric; UP/DOWN toggle, no separate switch widget | one focus target, no half-row ambiguity |
| hold-to-repeat | `lv_indev_set_repeated_key(indev, LV_KEY_UP/DOWN...)` or filter ESC/ENTER repeat in the callback | ENTER/BACK must never repeat |
| confirm/armed screen | plain objects + one `lv_timer` for the 6 s window; `LV_KEY_ESC` drops the arm | window expiry redraws one label |
| gauges / CNS bar / sampling progress | `lv_bar` (no animation beyond one-shot) | |
| fonts | one static bitmap font at 44 / 26 / 16 / 13 / 11 px, tabular digits | five sizes only; static, in flash |
| invalidation budget | T, at 2 Hz redraws ~12 labels; D, at 0.5 Hz redraws the deco band region | partial redraws only; no full-screen invalidations on the wire clock |

Deliberately avoided: `lv_keyboard` (string keys are web-only by design),
`lv_tabview` (tabs would need a mode switch to reach with 4 keys — the hub
list replaced them), `lv_roller`, `lv_btnmatrix` (it exists to route
*pointer* focus), any animated theme transition, a second font family, and
registering the XPT2046 as an indev.

## 9. Screen inventory (46)

**HUD family · 15** — `hud-standby` `hud-auto` `hud-manual` `hud-held-ppo2`
`hud-held-depth` `hud-ndl-unknown` `hud-ndl-unlimited` (7 HUD variants),
`deco-detail` (DOWN shortcut), `alarm-ppo2-low` (bit 0) `alarm-sensor-fail`
(bit 3) `alarm-cns-high` (bit 7 — warn, no ACK) `alarm-warn-batt` (bit 4)
`alarm-warn-clamp` (bit 5) (5 alarm panels), `link-lost`, `safe-mode`.

**Surface checks · 14** — `check-list` `predive-running` `predive-pass`
`predive-fail` `cal-air-receipt` `cal-air-warmup` `cal-air-sampling`
`cal-air-ok` `cal-air-failed` `cal-o2-armed` `cal-o2-refused` `cal-o2-ok`
`cells-test` `cellproof`

**Menu / settings / system / refusals · 17** — `menu` (the hub — replaces
the touch draft's tab strip), `cmd-menu` `confirm-dive-start`
`settings-list` `settings-group` `settings-edit` `settings-bool`
`settings-string` `system` `system-held-depth` `system-radio-held`
`clock-unset` `log-list` `dive-summary` `reply-err-predive`
`reply-err-dive-locked` `unknown-states`

Every screen's `<title>`/`<desc>` names its state and the exact wire lines
rendered; the contact sheet repeats them per card, plus the keystroke path.

## 10. Decisions and open questions for the firmware owner

Decided 2026-12-02 by the firmware owner — these are settled, not open:

1. **Four buttons, no dedicated ACK switch. DECIDED.** The fastest
   silence path stays **ENTER, 1 press, from any screen** while a
   critical bit is set — the same count a physical ACK button would
   give. The 5th switch would remove only the mispress case at the cost
   of a sealed switch, a harness pin, and a button that must sit
   dead-looking during warnings and normal diving. Re-evaluate after
   wet-glove testing of the ENTER override.
2. **ENTER-as-ACK mispress risk. ACCEPTED (follows from 1).** While a
   critical bit is set, a diver who presses ENTER expecting the menu
   instead ACKs. The worst case is benign: the horn — which the
   controller just deemed worth a horn — goes quiet, the bit stays set,
   the red strip stays, and the menu is one more ENTER away. The
   rebinding is always stated inside the red strip. If testing says
   otherwise, the fallback is ACK = ENTER on the *focused* ACK strip
   (2 presses from non-HUD screens) at the cost of the 1-press
   guarantee.
3. **Battery schema: §6 is canonical. DECIDED.** `T,` field 10 is
   per-cell mV × `VBAT_CELLS` (1S bench: 3.92 / 3.58 V), and this
   design renders it that way. §4's example line showing `12.41` style
   values is a doc rot to fix in `docs/HANDSET_PROTOCOL.md` — the
   schema and the shipped code win over the example. If a 4S pack ever
   ships, only the battery column's format changes.
4. **SAFE grammar: reboot only. DECIDED.** Protocol says SAFE reboots
   (no exit command), and firmware will not add one now. The action
   strip stays labelled `RESTART` to keep the handset honest; if a SAFE
   exit ever ships, only that label changes.

Still open (none block implementation):
1. **`WILL SEND:` preview on editors** quotes the write the handset is
   about to send. If a schema min/max clamp is applied controller-side, the
   preview should quote what the *controller* will store — worth one line
   in the protocol doc.
2. **`ndl = 480`** is rendered `>480` so it cannot read as eight hours of
   bottom time. If the engine's cap ever moves, the caption text is the
   only change.
3. **Menu cursor memory across states.** The hub and submenus remember
   their rows within a dive. If firmware wants the hub to reset to row 1 on
   each entry (a different bet on glove memory), it changes no keystroke
   count, only which row is pre-focused — say the word.

## 11. Never-do list (inherits the old, plus four keys)

- Never invent a value for unknown (0, "OK", a dash where a number sits, a
  green tick on a receipt).
- Never hide locked or unknown things: grey + a word + a real ERR.
- Never blink, pulse, or animate on the wire clock.
- Never let an alarm change which screen the diver is on.
- Never put a red solid fill on anything the controller didn't call
  CRITICAL.
- Never write on anything but a focused, labelled strip; never repeat
  ENTER or BACK; never put an on-screen keyboard on this panel.
- Never let BACK land the diver somewhere new — and never leave a press
  unanswered, inert ones included.
- Never bind a key's meaning to a hidden mode: if a key changed meaning
  (ENTER = ACK), the loudest strip on the screen says so.
- never paraphrase the controller in the reply band — quote it or say
  `HANDSET ·`.
