# ESP-CCR wired handset — 320 × 240 touch design

46 screens for the IPS LCD variant of the handset: Waveshare 2.8″ 320×240
(ILI9341-class, **backlit IPS**, not OLED) with a resistive XPT2046 panel,
driven by the same ESP32-S3 firmware over the same wire protocol
(`docs/HANDSET_PROTOCOL.md`). LVGL is the implementation target; nothing here
is firmware, but every decision below is made to be buildable in it.

The predecessor (`design/handset-screen/`, 320×172, three buttons) stays the
reference for colour semantics, the honesty rules, and the type contract. This
document records what carries over, what touch forces to change, and why.

**Rebuilding the artefacts:** every file in `screens/`, `nav.svg` stays
hand-authored, but all 46 screen SVGs and `index.html` are generated:
`python3 build.py` (needs python3 + fontTools + DejaVu at
`/usr/share/fonts/TTF/`). The build fails on any text overflow measured from
the real face, or any hit area under 44 px — the files in `screens/` are
exactly what passes.

---

## 1. What the new panel changes, and what it doesn't

| | old | new |
|---|---|---|
| canvas | 320 × 172 OLED (self-lit) | 320 × 240 IPS (backlit) |
| input | UP · DOWN · ENTER | resistive touch, gloves |
| body height | 112 px of content | 124 px + a 48 px dock |
| navigation | key presses, cursor rows | taps on targets ≥ 44 px |
| alarm ACK | ENTER, context-dependent | one dedicated dock cell |

What does **not** change, and why:

- **Colour set and semantics.** `live / ok / warn / crit / held` mean exactly
  what they meant: measured-now, controller verdict, degraded, controller-
  stated critical, not-this-cycle. The contrast numbers are unchanged
  (weakest text pair 5.11:1; `held` still never runs as text on `panel`).
- **The type scale** 44 / 26 / 16 / 13 / 11 and the 11 px floor. Same ~320 px
  width, similar pitch; the sizes were chosen for a wet mask and glare, not
  for the old panel's height.
- **The font contract**: one family, uniform digit advances, `O` ≠ `0`.
  Verified again against `/usr/share/fonts/TTF/DejaVuSans*.ttf` for this
  build (all digits 0.6362 em advance).
- **Nothing blinks.** `T,` at 2 Hz and `D,` at 0.5 Hz is the frame budget;
  on a constant-backlight IPS a 2 Hz element is a visible strobe. Animation
  is one-shot only (a band switching, a bar growing once).
- **Stale is shown as stale.** Held values go `held` grey with the literal
  word and an age; a dash for `ndl = -1`, `>480` for unlimited, `NO CLOCK`
  for epoch 0. No zero is ever invented for "unknown".

The one hardware difference that earns a token note: **IPS is backlit**.
Black is not off; under sun it bleeds. The sheet's sunlight mode therefore
raises brightness *and* cuts contrast rather than testing pure-black OLED
behaviour, and `--bg` semantics (highest-contrast surface) are unchanged.

## 2. Band grid (sums to 240)

```
y   0.. 22  status    mode chip · LINK chip · battery · clock      (all from T,)
y  22.. 48  condition the strip a diver reads first: alarm, warning,
            held-state, refusal — or the screen's TITLE when calm
y  48..172  body      124 px: HUD heroes, or one 48 px-row list + rail
y 172..192  reply     last controller line verbatim (`CTRL ·`) or an
            honestly-labelled local notice (`HANDSET ·`)
y 192..240  dock      four tabs + one context slot, cells 64 × 48
```

The 68 px gained over the old panel are spent on the dock (48) and a taller
body (124 vs 112) — never on fatter chrome. The condition strip grows 24→26
only because f16s titles live there.

The strip doubles as the screen title on calm non-HUD screens
(`cond kind='title'`). That keeps its layout fixed: a diver's eye learns one
strip position that always answers "what is true right now", and when
nothing is wrong the screen says what *it* is instead. The HUD keeps the
alarm verdict even when calm (`NO ALARMS · FLAGS0x00`) — there the question
is never "which screen is this".

## 3. The dock: four tabs, one context slot

`DIVE · PLAN · CHECK · SETUP | slot` — 5 × 64 px cells at fixed pixels.

- Tabs are depth-1 destinations, one tap, no confirm. The active tab carries
  a 3 px `live` top bar (a shape, so it survives the no-colour toggle).
- **The context slot is the only control whose meaning changes** — the
  direct heir of ENTER's context-sensitivity, but now a separate labelled
  target instead of one key overloaded by mode:
  - `CMD` at rest — opens the command list for the current state;
  - `ACK` — appears, solid `crit`, **only** while a critical FLAGS bit
    (0 ppO2 low, 1 ppO2 high, 3 sensor/valve/hypoxia) is set. One tap from
    any screen, at the same pixels, without moving anyone off their screen.
    This replaces the old design's rule that ENTER *means* ACK while a
    critical bit is set. Warning bits (4 battery, 5 clamp, 7 CNS) get **no
    ACK cell**: `alarms.cpp` suppresses the horn for CRITICAL only, so an
    ACK button on a warning panel would be a tap that silences nothing —
    a button that lies;
  - `RESTART` — SAFE mode. Amber, opens a confirm. Never labelled ACK: in
    SAFE the press reboots, and the label must say so (the protocol note
    that SAFE reboots rather than exits is respected here as a wording
    rule);
  - the screen's **primary act** when one is live: `RUN · START · CONFIRM ·
    RETRY · SEND · TEST · OVERRIDE · WIFI ON · AUTO`. Panel fill with an ink
    outline — present, but never competing with red.

Red solid fill appears exactly twice anywhere: the critical condition strip,
and ACK. That is the entire alarm salience budget.

## 4. Navigation replaces UP/DOWN/ENTER

- **Tabs** reach the four destinations at depth 1. The old cursor-and-ENTER
  tree becomes: tap a tab → tap a row → (tap a row) → editor. **Nesting is
  capped at 3** (SETUP → SETTINGS → group → editor); everything deeper is
  a scroll, not a layer.
- **Scrolling lists** (CHECK list, CMD list, SETTINGS groups, SETPOINTS
  group, DIVE LOG, SETUP list) use a right-edge rail column x 264..312:
  a 48×48 up target, a viewport track with a thumb, a 48×48 down target, and
  an `n/m` position counter. Row text stops at x 256 so it never runs under
  an arrow. **Swipe is never the only way** — on a gloved resistive panel a
  gesture that can also be a mis-tap on the row beside it is not an input,
  and hidden scroll affordances hide content.
- **Peek rows**: a row cut by the reply band keeps its full 48 px pitch as
  its hit area, with ≥ 24 px visible; its right chip is lifted into the
  visible strip. Screens doing this on purpose: `setup-list`, `check-list`,
  `cmd-menu`, `settings-list`, `settings-group`, `log-list`. This is the
  only exception to "target fully visible", and the thumb + `n/m` make the
  cut legible.
- **Numeric editors**: two 64×56 steppers (− / +) flanking the 44 px value,
  hold-to-repeat, step = the key's own last decimal (0.05 for SP*, 1 for
  GF_LOW), both range endpoints reachable, and the exact line it will send
  (`WILL SEND: SET GF_LOW=35`) printed under the value. **Writes are the
  labelled SEND in the slot**, never a stray tap.
- **Bool keys**: the whole 304×56 row is the toggle. One target, no
  ambiguity about which half of a switch to hit with gloves.
- **String keys stay read-only on the handset.** Gloves + resistive touch +
  a 320 px keyboard is how you end up with an AP_PASS you can't join; the
  web owns `AP_SSID`/`AP_PASS`, and `AP_PASS` is never echoed on any
  screen. The screen says so instead of hiding the keys.
- **Confirm flows** replace double-ENTER with distinct targets: a DIVE START
  row tap *arms* (a separate screen, 6 s window, nothing on the wire yet),
  a 304×48 SEND target sends it, the slot offers CANCEL, and the timer
  ending or leaving the screen drops the arm silently. Three outcomes,
  three different ways to reach them, none of them a mis-tap.

## 5. Alarms and link state never move the diver

The old rule — alarms override navigation, no key dismisses them — carries
over, restated for touch:

- A critical bit adds the red condition strip and the red ACK slot. It does
  not change screens, does not cover the heroes, and does not remove tabs:
  a diver in the DIVE LOG who gets FLAGS0x01 can still ACK without leaving.
- **Link lost hides the dock.** A tap cannot reach a silent controller; a
  screen full of buttons that would do nothing is a lie told by chrome. The
  strip is red, the heroes go `held` with their age, and the panel says the
  one true instruction: hold a safe depth. Only the link's return restores
  the dock.
- SAFE keeps the dock (commands genuinely answer there — with `ERR safe
  mode`), and puts RESTART in the slot.
- The HUD skeleton is immovable: DEPTH and ppO2 sit in the same pixels
  (label y63, value y106, provenance y123) in all 7 HUD variants; the
  condition band is above them, never over them.

## 6. Honesty contract (carried forward, and what touch adds)

All 17 rules of the old DESIGN.md apply unchanged. Restated where the new
panel puts weight on them:

1. `CTRL ·` quotes a real controller line **verbatim**; `HANDSET ·` marks a
   sentence the handset invented. Every screen carries its exact wire lines
   in `<desc>`, and reply bands show real replies (`OK CAL AIR`,
   `ERR predive required`, `WIFI,0,3,0,0`) — not paraphrases.
2. **Receipt vs verdict**, in colour and in words: `OK <X>` is ink (a
   receipt that a request landed); only `CALAIR,2`, `CALO2,3`, `PRE,…,1`,
   `CELLS,` verdicts and `PROOF,` states turn green. `cal-air-receipt`
   literally carries a `RECEIPT · NOT A VERDICT` chip.
3. `DECO` has no OK: the band says `HANDSET · DECO SENT · NO OK`.
4. Locked ≠ hidden: dive-locked keys and in-dive-locked commands stay
   pressable and answer with the controller's real `ERR dive locked` /
   `ERR cal locked in dive`. Hiding them would deny the key exists.
5. Unknown codes (a newer controller): one rendering — `held` grey beside
   the literal word UNKNOWN. Never 0, never OK, never a tick. `ERR unknown
   key` is shown as "cannot say", not as a red fault.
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

## 7. Touch rules

- Every drawn target is ≥ 44 px on both axes; the drawn standard is 48
  (dock cells, row pitch, rail arrows, big targets). Steppers are 56 tall:
  a gloved thumb lands low on a tall row.
- Hold-to-repeat exists in exactly two places: the −/+ steppers and the
  rail arrows. Nowhere else, because nowhere else is a repeat a benefit —
  on a dive controller it is a hazard.
- No gesture-only affordance exists anywhere: no swipe-to-scroll-only, no
  long-press-only, no edge swipes, no double-tap.
- Touch targets are recorded inside every SVG as a hidden `<g class="hit">`
  layer with the size printed; the contact sheet's `hit areas` toggle shows
  it as neutral dashed chrome. The build **fails** if any recorded target
  is < 44 px (the six peek rows are the only exception, flagged `peek` and
  listed in §4 above).
- Text fit is not eyeballed: the generator measures every string against
  the actual DejaVu advance tables (the family's real weight mapping) and
  fails the build on overflow. 150 findings were fixed this way; the
  remaining render is what fits.

## 8. LVGL mapping (ESP32-S3, LVGL v9, memory-sane)

One screen object swapped at tab/slot level; the bands are persistent
objects so state changes never rebuild the tree:

| element | LVGL | note |
|---|---|---|
| band grid (status/cond/body/reply/dock) | five `lv_obj` rows in a flex column, fixed sizes | built once; state changes touch labels only |
| mode / LINK / verdict chips | `lv_label` with section styles, 1 px rect radius | no `lv_badge` — the word length varies |
| condition strip | one persistent `lv_obj`, style swap (`crit` fill / `warn` outline / `title`) | never re-created: no flash on transition |
| dock tabs | `lv_btnmatrix` (5 cells) + per-cell text/color map | one widget, one invalidation region |
| context slot | same btnmatrix cell, label + style rewritten | the only cell whose text changes |
| list rows | `lv_obj` rows inside an `lv_obj` scroller; `lv_label` pair + right chip | row click = whole 48 px cell |
| scroll rail | two `lv_button` arrows (48×48, `lv_indev` long-press repeat) + `lv_scale`/custom bar as track+thumb | swipe works because the container scrolls, but arrows always exist |
| gauges / CNS bar / sampling progress | `lv_bar` (no animation beyond one-shot) | |
| bool row | `lv_switch` **stretched to the full row**, or a row with a chip | one 304×56 hit either way |
| numeric editor | two `lv_button` + `lv_label` (no `lv_roller`: a roller's drag target fights gloves and its rows are < 44 px) | step from the K, schema line |
| confirm/armed screen | plain objects + one `lv_timer` for the 6 s window | window expiry redraws one label |
| fonts | one static bitmap font at 44 / 26 / 16 / 13 / 11 px, tabular digits | five sizes only; static, in flash |
| invalidation budget | T, line at 2 Hz redraws ~12 labels; D, at 0.5 Hz redraws the deco band region | partial redraws only; no full-screen invalidations on the wire clock |

Deliberately avoided: `lv_tabview` (its tab bar is < 44 px tall — the dock is
a custom btnmatrix instead), `lv_roller`, `lv_keyboard` (string keys are
web-only by design), any animated theme transition, a second font family.

## 9. Screen inventory (46)

**HUD family · 15** — `hud-standby` `hud-auto` `hud-manual` `hud-held-ppo2`
`hud-held-depth` `hud-ndl-unknown` `hud-ndl-unlimited` (7 HUD variants),
`deco-detail` (PLAN), `alarm-ppo2-low` (bit 0) `alarm-sensor-fail` (bit 3)
`alarm-cns-high` (bit 7 — warn, no ACK) `alarm-warn-batt` (bit 4)
`alarm-warn-clamp` (bit 5) (5 alarm panels), `link-lost`, `safe-mode`.

**Surface checks · 14** — `check-list` `predive-running` `predive-pass`
`predive-fail` `cal-air-receipt` `cal-air-warmup` `cal-air-sampling`
`cal-air-ok` `cal-air-failed` `cal-o2-armed` `cal-o2-refused` `cal-o2-ok`
`cells-test` `cellproof`

**Setup / system / refusals · 17** — `setup-list` `cmd-menu`
`confirm-dive-start` `settings-list` `settings-group` `settings-edit`
`settings-bool` `settings-string` `system` `system-held-depth`
`system-radio-held` `clock-unset` `log-list` `dive-summary`
`reply-err-predive` `reply-err-dive-locked` `unknown-states`

Every screen's `<title>`/`<desc>` names its state and the exact wire lines
rendered; the contact sheet repeats them per card.

## 10. Open questions for the firmware owner

1. **Battery schema vs example.** §6 defines `T,` field 10 as per-cell mV
   × `VBAT_CELLS`, and the bench pack is 1S; but §4's example line still
   shows `12.41` style values. This design uses the schema (1S: 3.92 /
   3.58 V). If a 4S pack ever ships, only the battery column's format
   changes — confirm which is canonical before implementation.
2. **SAFE grammar.** Protocol says SAFE reboots (no exit command). The
   slot is labelled `RESTART` to keep the handset honest; if firmware ever
   adds a SAFE exit, only that cell's label changes.
3. **`WILL SEND:` preview on editors** quotes the write the handset is
   about to send. If a schema min/max clamp is applied controller-side, the
   preview should quote what the *controller* will store — worth one line
   in the protocol doc.
4. **`ndl = 480`** is rendered `>480` so it cannot read as eight hours of
   bottom time. If the engine's cap ever moves, the caption text is the
   only change.
5. **Peek rows**: accepted here as the only partial-target exception. If
   real-glove testing hates them, the fallback is 2 visible rows + arrows
   everywhere, at the cost of list density.

## 11. Never-do list (inherits the old, plus touch)

- Never invent a value for unknown (0, "OK", a dash where a number sits, a
  green tick on a receipt).
- Never hide locked or unknown things: grey + a word + a real ERR.
- Never blink, pulse, or animate on the wire clock.
- Never let an alarm change which screen the diver is on.
- Never put a red solid fill on anything the controller didn't call
  CRITICAL.
- Never make a tap that writes something unlabelled; never make a gesture
  the only way; never make a target under 44 px (peek rows per §4);
  never put an on-screen keyboard on this panel;
- never paraphrase the controller in the reply band — quote it or say
  `HANDSET ·`.
