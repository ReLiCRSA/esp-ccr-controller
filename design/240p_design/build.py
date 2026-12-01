#!/usr/bin/env python3
"""build.py — run the screen set, write screens/*.svg and index.html.

Checks enforced at render time (all collected, not first-fail):
 * every <text> fits the cell it is drawn in, measured from DejaVu advances;
 * every touch hit-area is >= 44 px (48 is the drawn standard);
 * the reply band's left line never crosses the hint it shares the band with.
"""
import html as html_mod
import os
import re

import bld
from bld import Screen, TOKENS
import screens_a, screens_b, screens_c

HERE = os.path.dirname(os.path.abspath(__file__))
ALL = screens_a.A + screens_b.B + screens_c.C

# -- collect errors instead of raising on the first one -----------------------
ERRS = []


def patch_checks(cls):
    orig_text = cls.text
    orig_hit = cls.hit

    def text(self, *a, **k):
        try:
            return orig_text(self, *a, **k)
        except AssertionError as e:
            ERRS.append(str(e))

    def hit(self, *a, **k):
        try:
            return orig_hit(self, *a, **k)
        except AssertionError as e:
            ERRS.append(str(e))

    cls.text = text
    cls.hit = hit


patch_checks(Screen)

GROUP_ORDER = ['DIVE HUD', 'ALARM & LINK', 'SURFACE CHECKS', 'CALIBRATION',
               'CELLS & PROOF', 'COMMANDS', 'SETTINGS', 'SYSTEM', 'REFUSALS',
               'SETUP']

CARDS = []


def build_screens():
    os.makedirs(os.path.join(HERE, 'screens'), exist_ok=True)
    for sid, title, desc, group, state, cadence, note, draw in ALL:
        s = Screen(sid, title, desc)
        draw(s)
        with open(os.path.join(HERE, 'screens', f'{sid}.svg'), 'w') as f:
            f.write(s.svg())
        CARDS.append(dict(sid=sid, title=title, desc=desc, group=group,
                          state=state, cadence=cadence, note=note))


def svg_inline(path):
    return open(path).read()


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
  <div class="frame">{svg}</div>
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
        nav = f'<div class="navbox">{svg_inline(navpath)}<p>The dock model: ' \
              f'four tabs, one context softkey, and the alarm overlay that ' \
              f"never moves anything the diver is reading.</p></div>"
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ESP-CCR handset · 320 x 240 touch — {len(CARDS)} screens</title>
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
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
           gap: 22px; }}
  .card {{ margin: 0; }}
  .frame {{ width: 320px; height: 240px; border: 1px solid var(--line);
            background: var(--bg); }}
  .frame svg {{ display: block; width: 320px; height: 240px; }}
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
  /* Touch-target inspection: the hit layer inside every screen SVG. It is a
     review overlay, not panel content: dashed neutral outlines + hit sizes. */
  body.hit-on .frame .hit {{ display: initial; }}
  .navbox {{ margin: 0 0 26px; padding: 16px; background: var(--panel);
             border: 1px solid var(--line); }}
  .navbox svg, .navbox img {{ display: block; max-width: 100%; height: auto; }}
  .navbox p {{ margin: 10px 0 0; font-size: 12px; color: var(--dim); }}
</style>
</head>
<body class="zoom-1">
<h1>ESP-CCR wired handset · 320 × 240 touch — {len(CARDS)} screens</h1>
<p class="sub">Waveshare 2.8&Prime; IPS (ILI9341-class) + resistive XPT2046, ESP32-S3,
LVGL as the implementation target. Every frame is a real screen file inlined
unchanged: <code>screens/*.svg</code>, each exactly <code>viewBox="0 0 320 240"</code>,
drawn from <code>docs/HANDSET_PROTOCOL.md</code> bench values. Zoom to 2× or 3×
to judge 1 px strokes and letterforms; toggle the lighting and the hit-area
overlay.</p>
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
  <span>TOUCH</span>
  <button id="hitbtn" aria-pressed="false">hit areas</button>
</div>
<p class="legend">Colour is meaning only: <b>live</b> = the controller reported
this now · <b>ok</b> = a verdict the controller passed · <b>warn</b> = degraded,
not alarming · <b>crit</b> = alarm severity as the controller states it, or a
FAIL verdict · <b>held</b> = not this cycle's number. Every meaning is also a
word and a shape, so the no-colour toggle must leave every screen readable.
The hit-area overlay shows the >= 44 px touch rectangles behind each control —
it is review chrome (neutral dashed outlines), never drawn on the panel.</p>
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
  const hit = document.getElementById('hitbtn');
  hit.addEventListener('click', () => {{
    const on = body.classList.toggle('hit-on');
    hit.setAttribute('aria-pressed', String(on));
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
    print(f'OK: {len(CARDS)} screens, all text fits, all hit areas >= 44 px')
