#!/usr/bin/env python3
"""build.py — run the screen set, write screens/*.svg and index.html.

Checks enforced at render time (all collected, not first-fail):
 * every <text> fits the cell it is drawn in, measured from DejaVu advances;
 * selection cursors are legible: full-pitch strips, inside the body band,
   at most one per screen — and screens with focusable rows must have one;
 * no selectable row has pitch < 20 px;
 * the reply band's left line never crosses the hint it shares the band with.
"""
import html as html_mod
import os

import bld
from bld import Screen, TOKENS, BODY_TOP, BODY_BOT
import screens_a, screens_b, screens_c

HERE = os.path.dirname(os.path.abspath(__file__))
ALL = screens_a.A + screens_b.B + screens_c.C

ERRS = []


def patch_checks(cls):
    orig_text = cls.text

    def text(self, *a, **k):
        try:
            return orig_text(self, *a, **k)
        except AssertionError as e:
            ERRS.append(str(e))

    cls.text = text


patch_checks(Screen)

GROUP_ORDER = ['MENU', 'DIVE HUD', 'ALARM & LINK', 'SURFACE CHECKS',
               'CALIBRATION', 'CELLS & PROOF', 'COMMANDS', 'SETTINGS',
               'SYSTEM', 'REFUSALS']

# screens that must show the selection cursor (they have focusable rows)
NEEDS_CURSOR = {
    'hud-standby', 'hud-auto', 'hud-manual', 'hud-held-depth',
    'hud-ndl-unknown', 'hud-ndl-unlimited', 'check-list', 'predive-pass',
    'predive-fail', 'cal-air-receipt', 'cal-air-failed', 'cal-o2-armed',
    'cal-o2-refused', 'cells-test', 'cellproof', 'menu', 'cmd-menu',
    'confirm-dive-start', 'settings-list', 'settings-group', 'settings-edit',
    'settings-bool', 'settings-string', 'system-radio-held', 'log-list',
    'reply-err-predive',
}
# screens that must NOT show one (read-only / overlay / alarm-bound states)
FORBIDDEN_CURSOR = {
    'hud-held-ppo2', 'deco-detail', 'alarm-ppo2-low', 'alarm-sensor-fail',
    'link-lost', 'safe-mode', 'predive-running', 'cal-air-warmup',
    'cal-air-sampling', 'cal-air-ok', 'cal-o2-ok', 'system',
    'system-held-depth', 'clock-unset', 'dive-summary',
    'reply-err-dive-locked', 'unknown-states',
}

CARDS = []


def build_screens():
    out = os.path.join(HERE, 'screens')
    os.makedirs(out, exist_ok=True)
    wanted = {f'{sid}.svg' for sid, *_ in ALL}
    for stale in os.listdir(out):
        if stale.endswith('.svg') and stale not in wanted:
            os.remove(os.path.join(out, stale))
    for sid, title, desc, group, state, cadence, path, note, draw in ALL:
        s = Screen(sid, title, desc)
        draw(s)
        n = len(s.cursors)
        if n > 1:
            ERRS.append(f'{sid}: {n} cursors on one screen — exactly one '
                        'control is focused')
        if sid in NEEDS_CURSOR and n == 0:
            ERRS.append(f'{sid}: focusable screen drawn without a cursor')
        if sid in FORBIDDEN_CURSOR and n > 0:
            ERRS.append(f'{sid}: cursor drawn where keys are inert or bound')
        with open(os.path.join(HERE, 'screens', f'{sid}.svg'), 'w') as f:
            f.write(s.svg())
        CARDS.append(dict(sid=sid, title=title, desc=desc, group=group,
                          state=state, cadence=cadence, path=path, note=note))


def svg_inline(path):
    return open(path).read()


# the keystroke table, stated once on the sheet and in DESIGN.md §:
KEYSTROKES = [
    ('DECO PICTURE', 'DOWN', 1),
    ('COMMANDS submenu', 'UP', 1),
    ('MENU hub', 'ENTER', 1),
    ('ACK a critical alarm, any screen', 'ENTER', 1),
    ('SURFACE CHECKS submenu', 'ENTER ENTER', 2),
    ('PRE-DIVE / CAL AIR / SPAN / CELLS / CELLPROOF', 'ENTER ENTER ENTER', 3),
    ('SETTINGS groups', 'ENTER DOWN ENTER', 3),
    ('DIVE LOG directory', 'ENTER DOWN DOWN ENTER', 4),
    ('SYSTEM', 'ENTER DOWN DOWN DOWN ENTER', 4),
    ('a settings group (key list)', 'ENTER DOWN ENTER ENTER', 4),
    ('a key editor / a dive summary', 'the rows above + ENTER', 5),
    ('back to the HUD from anywhere', 'BACK 1..4 times', 4),
]


def build_index():
    groups = {}
    for c in CARDS:
        groups.setdefault(c['group'], []).append(c)
    order = [g for g in GROUP_ORDER if g in groups]
    cards_html = []
    for g in order:
        cards_html.append(f'<h2 class="grp">{html_mod.escape(g)} '
                          f'<span>· {len(groups[g])} screens</span></h2>')
        cards_html.append('<div class="grid">')
        for c in groups[g]:
            svg = svg_inline(os.path.join(HERE, 'screens', f'{c["sid"]}.svg'))
            cards_html.append(f"""
<figure class="card">
  <div class="frame">{svg}<span class="kbd">{html_mod.escape(c['path'])}</span></div>
  <figcaption>
    <p class="cid">{html_mod.escape(c['sid'])}</p>
    <p class="state">{html_mod.escape(c['state'])} · <span class="cad">{html_mod.escape(c['cadence'])}</span></p>
    <p class="wire">{html_mod.escape(c['desc'])}</p>
    <p class="note">{html_mod.escape(c['note'])}</p>
  </figcaption>
</figure>""")
        cards_html.append('</div>')
    nav = ''
    navpath = os.path.join(HERE, 'nav.svg')
    if os.path.exists(navpath):
        nav = f'<div class="navbox">{svg_inline(navpath)}<p>The four-button ' \
              f'state machine: ENTER opens and activates, BACK escapes and ' \
              f'cancels, and a critical FLAGS bit rebinds ENTER to ACK ' \
              f'everywhere.</p></div>'
    kbd_rows = ''.join(
        f'<tr><td>{html_mod.escape(a)}</td><td class="kk">{html_mod.escape(b)}'
        f'</td><td class="kn">{n}</td></tr>' for a, b, n in KEYSTROKES)
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ESP-CCR handset · 320 x 240 · UP/DOWN/ENTER/BACK — {len(CARDS)} screens</title>
<link rel="stylesheet" href="tokens.css">
<style>
  /* Chrome for the sheet only. Nothing here is part of a screen. */
  body {{ margin: 0; padding: 24px 20px 60px; background: #0a0f15; color: var(--ink);
         font-family: var(--font-ui); }}
  h1 {{ font-size: 20px; margin: 0 0 4px; letter-spacing: .3px; }}
  .sub {{ color: var(--dim); font-size: 13px; margin: 0 0 18px; max-width: 82ch; }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
               margin: 0 0 14px; padding: 10px 12px; background: var(--panel);
               border: 1px solid var(--line); position: sticky; top: 0; z-index: 2; }}
  .controls span {{ font-size: 11px; color: var(--dim); letter-spacing: .4px; }}
  .controls button {{ font-family: var(--font-ui); font-size: 11px; letter-spacing: .4px;
                      padding: 5px 9px; background: var(--bg); color: var(--dim);
                      border: 1px solid var(--line); border-radius: 0; cursor: pointer; }}
  .controls button[aria-pressed="true"] {{ background: var(--live); color: var(--onfill);
                                          border-color: var(--live); }}
  .legend {{ font-size: 11px; color: var(--dim); margin: 0 0 22px; max-width: 96ch; }}
  .legend b {{ color: var(--ink); }}
  .grp {{ font-size: 14px; letter-spacing: .4px; margin: 30px 0 12px; }}
  .grp span {{ color: var(--dim); font-weight: 400; }}
  table.kbds {{ border-collapse: collapse; margin: 0 0 26px; font-size: 12px; }}
  table.kbds td {{ padding: 4px 14px 4px 0; border-bottom: 1px solid var(--line);
                   color: var(--dim); }}
  table.kbds td:first-child {{ color: var(--ink); }}
  table.kbds .kk {{ font-variant-numeric: tabular-nums; color: var(--live); }}
  table.kbds .kn {{ text-align: right; color: var(--ink); }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
           gap: 22px; }}
  .card {{ margin: 0; }}
  .frame {{ width: 320px; height: 240px; border: 1px solid var(--line);
            background: var(--bg); position: relative; }}
  .frame svg {{ display: block; width: 320px; height: 240px; }}
  .kbd {{ display: none; position: absolute; left: 0; bottom: 0; max-width: 100%;
          padding: 3px 6px; background: var(--bg); color: var(--live);
          border-top: 1px solid var(--live); border-right: 1px solid var(--live);
          font-size: 10px; letter-spacing: .4px; }}
  body.kbd-on .kbd {{ display: block; }}
  .zoom-2 .frame, .zoom-2 .frame svg {{ width: 640px; height: 480px; }}
  .zoom-3 .frame, .zoom-3 .frame svg {{ width: 960px; height: 720px; }}
  figcaption {{ padding: 8px 2px 0; }}
  .cid {{ margin: 0; font-size: 12px; color: var(--live); letter-spacing: .4px; }}
  .state {{ margin: 2px 0 6px; font-size: 11px; color: var(--dim); }}
  .cad {{ color: var(--held); }}
  .wire {{ margin: 0 0 5px; font-size: 11px; color: var(--dim); line-height: 1.45;
           font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }}
  .note {{ margin: 0; font-size: 12px; color: var(--ink); line-height: 1.45;
           max-width: 66ch; }}
  /* The three lighting states a diver reads this panel in. An IPS LCD with a
     backlight washes differently from OLED: "sunlight" keeps some black floor
     (backlight bleed) and cuts contrast; it is not a pure-black test. */
  .mode-sun .frame svg {{ filter: brightness(1.45) contrast(.82) saturate(.75); }}
  .mode-low .frame svg {{ filter: brightness(.5) contrast(1.06); }}
  .mode-grey .frame svg {{ filter: grayscale(1) contrast(1.12); }}
  .navbox {{ margin: 0 0 26px; padding: 16px; background: var(--panel);
             border: 1px solid var(--line); }}
  .navbox svg, .navbox img {{ display: block; max-width: 100%; height: auto; }}
  .navbox p {{ margin: 10px 0 0; font-size: 12px; color: var(--dim); }}
</style>
</head>
<body class="zoom-1">
<h1>ESP-CCR wired handset · 320 × 240 · UP DOWN ENTER BACK — {len(CARDS)} screens</h1>
<p class="sub">Waveshare 2.8&Prime; IPS (ILI9341-class), display only: the touch
layer is not operable underwater. Four sealed buttons, gloves, ESP32-S3, LVGL as
the implementation target. Every frame is a real screen file inlined unchanged:
<code>screens/*.svg</code>, each exactly <code>viewBox="0 0 320 240"</code>,
drawn from <code>docs/HANDSET_PROTOCOL.md</code> bench values. The live-outlined
strip inside each screen is the selection cursor — exactly one control is
focused at a time.</p>
<div class="controls">
  <span>ZOOM</span>
  <button data-zoom="1" aria-pressed="true">1:1 (true panel size)</button>
  <button data-zoom="2" aria-pressed="false">2×</button>
  <button data-zoom="3" aria-pressed="false">3×</button>
  <span>LIGHT</span>
  <button data-mode="" aria-pressed="true">normal</button>
  <button data-mode="sun" aria-pressed="false">bright sunlight</button>
  <button data-mode="low" aria-pressed="false">low light</button>
  <button data-mode="grey" aria-pressed="false">no colour</button>
  <span>NAVIGATION</span>
  <button id="kbdbtn" aria-pressed="false">keystroke paths</button>
</div>
<p class="legend">Colour is meaning only: <b>live</b> = the controller reported
this now, and marks the selection cursor · <b>ok</b> = a verdict the controller
passed · <b>warn</b> = degraded, not alarming · <b>crit</b> = alarm severity as
the controller states it, or a refusal of something the diver could otherwise
do · <b>held</b> = not this cycle's number. Every meaning is also a word and a
shape, so the no-colour toggle must leave every screen readable — including
<em>which row is selected</em> (outline + 3 px bar, not tint alone). The
keystroke-path badge shows how many presses reach the screen from the HUD.</p>
<table class="kbds">
<tr><td>destination</td><td>keys</td><td>presses</td></tr>
{kbd_rows}
</table>
{nav}
{''.join(cards_html)}
<script>
  const body = document.body;
  function press(group, btn) {{
    group.forEach(b => b.setAttribute('aria-pressed', String(b === btn)));
  }}
  const zoom = [...document.querySelectorAll('[data-zoom]')];
  zoom.forEach(b => b.addEventListener('click', () => {{
    body.classList.remove('zoom-2', 'zoom-3');
    if (b.dataset.zoom !== '1') body.classList.add('zoom-' + b.dataset.zoom);
    press(zoom, b);
  }}));
  const mode = [...document.querySelectorAll('[data-mode]')];
  mode.forEach(b => b.addEventListener('click', () => {{
    ['mode-sun', 'mode-low', 'mode-grey'].forEach(c => body.classList.remove(c));
    if (b.dataset.mode) body.classList.add('mode-' + b.dataset.mode);
    press(mode, b);
  }}));
  const kbd = document.getElementById('kbdbtn');
  kbd.addEventListener('click', () => {{
    const on = body.classList.toggle('kbd-on');
    kbd.setAttribute('aria-pressed', String(on));
  }});
</script>
</body>
</html>
"""
    with open(os.path.join(HERE, 'index.html'), 'w') as f:
        f.write(page)


if __name__ == '__main__':
    build_screens()
    build_index()
    if ERRS:
        print(f'{len(ERRS)} CHECK FAILURES:')
        for e in ERRS:
            print(' *', e)
        raise SystemExit(1)
    print(f'OK: {len(CARDS)} screens, all text fits, one legible cursor per '
          f'focusable screen')
