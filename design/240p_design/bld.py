#!/usr/bin/env python3
"""bld.py — drawing framework for the 320x240 touch-handset mockups.

Design tooling, not firmware: it renders SVG screens from the protocol's own
bench values and checks them. Text advance widths are read straight out of the
DejaVu face the renderer uses (Regular for weight<=500, Bold for 600/700, the
mapping CSS picks for this family), plus a pessimistic 0.70 em for any glyph
the table lacks. Every string must fit the cell it is drawn in or the build
fails. Touch hit-areas are recorded in a hidden `hit` layer and asserted >= 44.
"""

from fontTools.ttLib import TTFont

_REG = TTFont('/usr/share/fonts/TTF/DejaVuSans.ttf')
_BLD = TTFont('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf')

def _widths(font):
    upem = font['head'].unitsPerEm
    cmap = font.getBestCmap()
    hm = font['hmtx']
    return {chr(c): hm[cmap[c]][0] / upem for c in cmap}

_W = {400: _widths(_REG), 700: _widths(_BLD)}

def text_w(s, size, weight=500, tracking=0.4):
    table = _W[700 if weight >= 600 else 400]
    total = sum(table.get(ch, 0.70) for ch in s)
    return total * size + tracking * max(0, len(s) - 1)

# ------------------------------------------------------------------ geometry
W, H = 320, 240
STATUS_H = 22          # y 0..22   mode chip, link chip, battery, clock
COND_H   = 26          # y 22..48  the condition strip / screen title
BODY_TOP = 48
REPLY_Y  = 172         # reply band y 172..192
REPLY_H  = 20
DOCK_Y   = 192         # dock y 192..240, five 64x48 cells
DOCK_H   = 48
LM, RM   = 8, 312      # standard left/right inset for text
RAIL_X   = 264         # scroll-rail column x 264..312 when a list scrolls
ROW_W_R  = 248         # row width when the rail is present (x 8..256)
ROW_W    = 304         # row width without the rail (x 8..312)
MIN_HIT  = 44          # absolute touch floor; 48 is the drawn standard

TOKENS = {
    'bg': '#05080C', 'panel': '#101A24', 'track': '#16232F', 'line': '#263645',
    'ink': '#EAF1F8', 'dim': '#8DA2B4', 'live': '#3ED0E6', 'ok': '#35D6A0',
    'warn': '#FFB020', 'crit': '#FF4B4B', 'held': '#6D8397', 'onfill': '#05080C',
}

STYLE = (
    "text{font-family:'DejaVu Sans','Noto Sans','Helvetica Neue',Arial,sans-serif;"
    "letter-spacing:.4px;font-variant-numeric:tabular-nums;"
    "font-feature-settings:'tnum' 1,'lnum' 1}"
    ".f44{font-size:44px;font-weight:600;letter-spacing:-.5px}"
    ".f26{font-size:26px;font-weight:600;letter-spacing:-.3px}"
    ".f16s{font-size:16px;font-weight:700;letter-spacing:.2px}"
    ".f16{font-size:16px;font-weight:600;letter-spacing:.2px}"
    ".f13{font-size:13px;font-weight:500}"
    ".f13s{font-size:13px;font-weight:700}"
    ".f11{font-size:11px;font-weight:500}"
    + ''.join(f'.{k}{{fill:{v}}}' for k, v in TOKENS.items())
    + ".hit{display:none}"
)

_SIZE = {'f44': (44, 600, -0.5), 'f26': (26, 600, -0.3), 'f16s': (16, 700, 0.2),
         'f16': (16, 600, 0.2), 'f13': (13, 500, 0.4), 'f13s': (13, 700, 0.4),
         'f11': (11, 500, 0.4)}


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


class Screen:
    def __init__(self, sid, title, desc):
        self.sid, self.title, self.desc = sid, title, desc
        self.el, self.hits, self.texts = [], [], []
        self.rect(0, 0, W, H, 'bg')

    # ------------------------------------------------------------- fragments
    def rect(self, x, y, w, h, fill, stroke=None, sw=1, dash=None):
        a = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{TOKENS[fill]}"'
        if stroke:
            a += f' stroke="{TOKENS[stroke]}" stroke-width="{sw}"'
            if dash:
                a += f' stroke-dasharray="{dash}"'
        self.el.append(a + '/>')

    def line(self, x1, y1, x2, y2, stroke='line', sw=1, dash=None):
        a = (f'<path d="M {x1} {y1} L {x2} {y2}" fill="none" '
             f'stroke="{TOKENS[stroke]}" stroke-width="{sw}"')
        if dash:
            a += f' stroke-dasharray="{dash}"'
        self.el.append(a + '/>')

    def text(self, x, y, s, cls='f11 ink', anchor='start', minx=None, maxx=None,
             pad=0.0):
        """Draw text and assert it fits [minx..maxx] (default 0..320 canvas).
        cls is 'fSIZE COLOR'. Returns its drawn width."""
        fc, cc = cls.split(' ')
        size, weight, track = _SIZE[fc]
        wd = text_w(s, size, weight, track)
        x0 = x if anchor == 'start' else (x - wd if anchor == 'end' else x - wd / 2)
        x1 = x0 + wd
        lo = LM if minx is None else minx
        hi = RM if maxx is None else maxx
        if x0 < lo - pad or x1 > hi + pad:
            raise AssertionError(f'{self.sid}: "{s}" [{x0:.1f}..{x1:.1f}] '
                                 f'exceeds [{lo}..{hi}]')
        self.texts.append((self.sid, s, x0, x1, y))
        self.el.append(f'<text x="{x}" y="{y}" class="{cls}" '
                       f'text-anchor="{anchor}">{esc(s)}</text>')
        return wd

    def chip(self, x, y, label, color, filled=False, size_cls='f11'):
        """11 px chip, 1 px outline in its meaning colour, word mandatory.
        y is the text baseline; returns the chip width."""
        size, weight, track = _SIZE[size_cls]
        wd = text_w(label, size, weight, track)
        cw = wd + 10
        rect_y = y - size * 0.78
        h = size * 1.25 + 3
        fill = TOKENS[color] if filled else TOKENS['panel']
        self.el.append(f'<rect x="{x}" y="{rect_y:.2f}" width="{cw:.2f}" '
                       f'height="{h:.2f}" fill="{fill}" '
                       f'stroke="{TOKENS[color]}" stroke-width="1"/>')
        self.text(x + 5, y, label, f'{size_cls} {"onfill" if filled else color}',
                  minx=x + 3, maxx=x + cw - 3)
        return cw

    def gauge(self, x, y, w, h, frac, color):
        self.rect(x, y, w, h, 'track')
        if frac > 0:
            self.rect(x, y, max(2, int(w * frac)), h, color)

    def hit(self, x, y, w, h, note=''):
        """Record a touch hit-area (hidden layer; the sheet's inspection
        toggle shows it). Hit-areas are >= 44 px by rule; partial rows are
        flagged with note and must be listed in DESIGN.md."""
        if note != 'peek' and (w < MIN_HIT or h < MIN_HIT):
            raise AssertionError(f'{self.sid}: hit area {w}x{h} < {MIN_HIT}')
        self.hits.append((x, y, w, h, note))

    # ------------------------------------------------------------- render
    def svg(self):
        hits = ''.join(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" '
            f'stroke="#8DA2B4" stroke-width="1" stroke-dasharray="3 2"/>'
            f'<text x="{x + 2}" y="{y + 10}" font-size="8" fill="#8DA2B4" '
            f'letter-spacing="0">{w}&#215;{h}</text>'
            for x, y, w, h, _ in self.hits)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
            f'width="{W}" height="{H}" role="img" aria-labelledby="t-{self.sid} '
            f'd-{self.sid}"><title id="t-{self.sid}">{esc(self.title)}</title>'
            f'<desc id="d-{self.sid}">{esc(self.desc)}</desc>'
            f'<style>{STYLE}</style>'
            + ''.join(self.el)
            + f'<g class="hit">{hits}</g></svg>'
        )


# ------------------------------------------------------------ shared scaffold
def status(s, mode, batt, clock='12:38', batt_cls='dim', link_ok=True):
    """y 0..22: mode chip, link chip, battery, clock. `T,` supplies all four."""
    mw = s.chip(LM, 15, mode, 'warn' if mode == 'SAFE' else 'live',
                filled=(mode != 'STANDBY'))
    if link_ok:
        s.chip(157, 15, 'LINK OK', 'live')
    if batt:
        s.text(268, 15, batt, f'f11 {batt_cls}', anchor='end')
    s.text(RM, 15, clock, 'f11 dim', anchor='end')
    return mw


def cond(s, kind, left, right=None):
    """y 22..48. The strip a diver reads first: the alarm, the warning, the
    held-state, the refusal, or the screen's title when nothing is wrong."""
    # the strip is shared: the right caption is measured first, and the left
    # string gets whatever is left with >= 8 px between them (old rule 17).
    rsize, rweight = (11, 500)
    rwd = text_w(right, rsize, rweight, 0.4) if right else 0
    rmin = RM - rwd
    if kind == 'crit':
        s.rect(0, STATUS_H, W, COND_H, 'crit')
        s.text(LM, 39, left, 'f13s onfill', maxx=rmin - 8 if right else RM)
        if right:
            s.text(RM, 39, right, 'f11 onfill', anchor='end', minx=LM + 100)
    elif kind in ('warn', 'held'):
        c = kind
        s.rect(0, STATUS_H, W, COND_H, 'panel')
        s.line(0, STATUS_H + 0.5, W, STATUS_H + 0.5, c)
        s.line(0, 47.5, W, 47.5, c)
        s.text(LM, 39, left, f'f13s {c}', maxx=rmin - 8 if right else RM)
        if right:
            s.text(RM, 39, right, f'f11 {c}', anchor='end', minx=LM + 100)
    elif kind == 'title':
        s.rect(0, STATUS_H, W, COND_H, 'panel')
        s.line(0, 47.5, W, 47.5, 'line')
        s.text(LM, 41, left, 'f16s ink', maxx=rmin - 10 if right else RM)
        if right:
            s.text(RM, 41, right, 'f11 dim', anchor='end', minx=LM + 100)
    else:  # none
        s.text(LM, 39, left, 'f11 dim', maxx=rmin - 8 if right else RM)
        if right:
            s.text(RM, 39, right, 'f11 dim', anchor='end', minx=LM + 100)


def reply(s, text, kind='ink', hint=None, hint_cls='dim'):
    """y 172..192. `CTRL ·` is the controller's own line, verbatim;
    `HANDSET ·` is a sentence the handset made up. Never paraphrased."""
    s.rect(0, REPLY_Y, W, REPLY_H, 'panel')
    s.line(0, REPLY_Y + 0.5, W, REPLY_Y + 0.5, 'line')
    hint_w = text_w(hint, 11, 500, 0.4) if hint else 0
    s.text(LM, 186, text, f'f13 {kind}', maxx=RM - hint_w - 12 if hint else RM)
    if hint:
        s.text(RM, 186, hint, f'f11 {hint_cls}', anchor='end')


TABS = ['DIVE', 'PLAN', 'CHECK', 'SETUP']

def dock(s, active, slot=None, hidden_reason=None):
    """y 192..240: four tabs + one context slot, every cell 64x48.
    slot = None (CMD), or dict(label=, style='ack'|'restart'|'act'|'none')."""
    s.rect(0, DOCK_Y, W, DOCK_H, 'bg')
    s.line(0, DOCK_Y + 0.5, W, DOCK_Y + 0.5, 'line')
    for i, t in enumerate(TABS):
        x = i * 64
        if t == active:
            s.rect(x + 1, DOCK_Y + 1, 63, DOCK_H - 1, 'panel')
            s.rect(x, DOCK_Y, 64, 3, 'live')
        s.text(x + 32, 221, t, 'f11 ink' if t == active else 'f11 dim',
               anchor='middle')
        s.hit(x, DOCK_Y, 64, DOCK_H)
    x = 4 * 64
    style = (slot or {}).get('style', 'cmd')
    label = (slot or {}).get('label', 'CMD')
    if style == 'ack':
        s.rect(x, DOCK_Y, 64, DOCK_H, 'crit')
        s.text(x + 32, 223, label, 'f16s onfill', anchor='middle',
               minx=x + 3, maxx=x + 61)
    elif style == 'restart':
        s.rect(x, DOCK_Y, 64, DOCK_H, 'warn')
        s.text(x + 32, 221, label, 'f11 onfill', anchor='middle',
               minx=x + 3, maxx=x + 61)
    elif style == 'act':
        s.rect(x + 1, DOCK_Y + 1, 63, DOCK_H - 1, 'panel', stroke='ink')
        s.text(x + 32, 216, label, 'f11 ink', anchor='middle',
               minx=x + 3, maxx=x + 61)
        if (slot or {}).get('sub'):
            s.text(x + 32, 231, slot['sub'], 'f11 dim', anchor='middle',
                   minx=x + 3, maxx=x + 61)
    elif style == 'cmd':
        if active == 'CMD':
            s.rect(x + 1, DOCK_Y + 1, 63, DOCK_H - 1, 'panel')
            s.rect(x, DOCK_Y, 64, 3, 'live')
        else:
            s.rect(x + 1, DOCK_Y + 1, 63, DOCK_H - 1, 'panel', stroke='line')
        s.text(x + 32, 221, label, 'f11 ink', anchor='middle',
               minx=x + 3, maxx=x + 61)
    s.hit(x, DOCK_Y, 64, DOCK_H)


def rail(s, shown, total, first=0):
    """Right-edge scroll column x 264..312: 48x48 up target, viewport track,
    48x48 down target. No swipe is ever the only way. The 'n of m' caption
    sits in the track band, right of the track, so it never shares a line
    with the condition strip."""
    s.hit(RAIL_X, BODY_TOP, 48, 48)
    s.hit(RAIL_X, BODY_TOP + 76, 48, 48)
    s.rect(RAIL_X, BODY_TOP, 48, 48, 'panel', stroke='ink')
    s.el.append(f'<path d="M 276 78 L 300 78 L 288 58 Z" fill="{TOKENS["ink"]}"/>')
    s.rect(RAIL_X, BODY_TOP + 76, 48, 48, 'panel', stroke='ink')
    s.el.append(f'<path d="M 276 138 L 300 138 L 288 158 Z" fill="{TOKENS["ink"]}"/>')
    s.rect(RAIL_X, BODY_TOP + 48, 18, 28, 'track')
    th = max(6, int(28 * shown / total))
    ty = BODY_TOP + 48 + int(28 * first / total)
    s.rect(RAIL_X + 3, ty, 12, min(th, 28 - (ty - BODY_TOP - 48)), 'ink')
    s.text(RM, BODY_TOP + 66, f'{first + 1}/{total}', 'f11 dim',
           anchor='end', minx=RAIL_X + 22, maxx=RM)


def list_row(s, y, main, sub, right=None, right_cls='dim', w=ROW_W_R,
             main_cls='f13 ink', locked=False, peek=False):
    """A 48 px-pitch list row. The drawn strip is 48 tall with a 1 px bottom
    separator; the hit-area is the whole pitch."""
    s.line(LM, y + 47, LM + w, y + 47, 'line')
    mc = 'f13 held' if locked else main_cls
    s.text(LM + 8, y + 20, main, mc, maxx=LM + w - 60)
    if sub:
        s.text(LM + 8, y + 37, sub, 'f11 held' if locked else 'f11 dim',
               maxx=LM + w - 40)
    if right:
        # on a peek row only y..y+24 is visible above the reply band: lift
        # the right chip into the visible strip instead of hiding it.
        ry = y + 16 if peek else y + 28
        s.text(LM + w, ry, right, f'f11 {held_or(right_cls, locked)}',
               anchor='end', minx=LM + 120)
    s.hit(LM, y, w, 48 if not peek else 24, note='peek' if peek else '')


def held_or(cls, locked):
    return 'held' if locked else cls


def big_target(s, x, y, w, h, label, sub=None, style='act'):
    """A primary action: drawn >= 48 tall, word label, optional sub-line."""
    if style == 'crit':
        s.rect(x, y, w, h, 'crit')
        s.text(x + w // 2, y + (h // 2 if not sub else 10), label, 'f13s onfill',
               anchor='middle', maxx=x + w - 4)
    else:
        s.rect(x, y, w, h, 'panel', stroke='ink')
        s.text(x + w // 2, y + (28 if not sub else 20), label, 'f13s ink',
               anchor='middle', maxx=x + w - 4)
    if sub:
        s.text(x + w // 2, y + h - 9, sub, 'f11 dim', anchor='middle',
               maxx=x + w - 4)
    s.hit(x, y, w, h)
