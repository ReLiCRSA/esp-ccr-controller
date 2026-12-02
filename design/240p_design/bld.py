#!/usr/bin/env python3
"""bld.py — drawing framework for the 320x240 4-button handset mockups.

Panel: Waveshare 2.8" IPS 320x240 (display only — the touch layer is NOT
operable underwater). Input: four sealed physical buttons — UP DOWN ENTER
BACK — pressed with gloves.

Design tooling, not firmware: it renders SVG screens from the protocol's own
bench values and checks them. Text advance widths are read straight out of the
DejaVu face the renderer uses (Regular for weight<=500, Bold for 600/700, the
mapping CSS picks for this family), plus a pessimistic 0.70 em for any glyph
the table lacks. Every string must fit the cell it is drawn in or the build
fails.

The touch regime (>=44 px hit areas) is gone. What is asserted instead is
FOCUS LEGIBILITY:
 * every selectable row's pitch >= 20 px (the old panel's proven pitch);
 * the selection cursor is a full-pitch strip with a 1 px live outline and a
   3 px live left bar (shape, not colour alone), width >= 60, height >= 14;
 * at most one cursor per screen (exactly one focus, always visible);
 * the cursor never overlaps the status, condition or reply bands;
 * the row under the cursor is always fully inside the body band (a focused
   row is never cut by the fold — scrolling follows the cursor).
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
COND_H   = 26          # y 22..48  condition strip / breadcrumb title
BODY_TOP = 48
BODY_BOT = 216         # body y 48..216 (168 px: six 26 px rows or eight 20 px)
REPLY_Y  = 216         # reply band y 216..240
REPLY_H  = 24
LM, RM   = 8, 312      # standard left/right inset for text
RAIL_X   = 300         # scroll position track x 300..312 when a list scrolls
ROW_W    = 304         # row width without the rail (x 8..312)
ROW_W_R  = 288         # row width when the rail is present (x 8..296)
ROW_PITCH   = 26       # two-line list row (f13 title + f11 caption)
ROW_PITCH_1 = 20       # one-line row / table row (the old panel's pitch)
MIN_PITCH   = 20       # asserted floor for any selectable row
MIN_CUR_H   = 14       # asserted floor for a cursor strip's height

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
)

_SIZE = {'f44': (44, 600, -0.5), 'f26': (26, 600, -0.3), 'f16s': (16, 700, 0.2),
         'f16': (16, 600, 0.2), 'f13': (13, 500, 0.4), 'f13s': (13, 700, 0.4),
         'f11': (11, 500, 0.4)}


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


class Screen:
    def __init__(self, sid, title, desc):
        self.sid, self.title, self.desc = sid, title, desc
        self.el, self.cursors, self.texts = [], [], []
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
        """Draw text and assert it fits [minx..maxx] (default LM..RM).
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

    def sel(self, x, y, w, h, action=False):
        """The selection cursor: the old panel's proven selection style —
        raised fill + 1 px live outline + 3 px live left bar. Shape as well
        as colour, so it survives the no-colour toggle. Exactly one per
        screen, asserted."""
        if w < 60 or h < MIN_CUR_H:
            raise AssertionError(f'{self.sid}: cursor {w}x{h} illegible')
        if y < BODY_TOP or y + h > BODY_BOT:
            raise AssertionError(f'{self.sid}: cursor outside the body band')
        self.cursors.append((x, y, w, h))
        self.rect(x, y, w, h, 'panel', stroke='live')
        self.rect(x, y, 3, h, 'live')
        return (x, y, w, h)

    # ------------------------------------------------------------- render
    def svg(self):
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
            f'width="{W}" height="{H}" role="img" aria-labelledby="t-{self.sid} '
            f'd-{self.sid}"><title id="t-{self.sid}">{esc(self.title)}</title>'
            f'<desc id="d-{self.sid}">{esc(self.desc)}</desc>'
            f'<style>{STYLE}</style>'
            + ''.join(self.el) + '</svg>'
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
    held-state, the refusal, or the screen's breadcrumb title when nothing is
    wrong. Non-HUD screens carry their menu path here: 'MENU · CHECKS · …'."""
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
        s.text(LM, 41, left, 'f13s ink', maxx=rmin - 10 if right else RM)
        if right:
            s.text(RM, 41, right, 'f11 dim', anchor='end', minx=LM + 100)
    else:  # none
        s.text(LM, 39, left, 'f11 dim', maxx=rmin - 8 if right else RM)
        if right:
            s.text(RM, 39, right, 'f11 dim', anchor='end', minx=LM + 100)


def reply(s, text, kind='ink', hint=None, hint_cls='dim'):
    """y 216..240. `CTRL ·` is the controller's own line, verbatim;
    `HANDSET ·` is a sentence the handset made up. Never paraphrased.
    The hint is the current key affordance: what ENTER / BACK do here."""
    s.rect(0, REPLY_Y, W, REPLY_H, 'panel')
    s.line(0, REPLY_Y + 0.5, W, REPLY_Y + 0.5, 'line')
    hint_w = text_w(hint, 11, 500, 0.4) if hint else 0
    s.text(LM, 231, text, f'f13 {kind}', maxx=RM - hint_w - 12 if hint else RM)
    if hint:
        s.text(RM, 231, hint, f'f11 {hint_cls}', anchor='end')


def keymap(s, x, y, text, maxx=None):
    """A key affordance line inside the body: which of the four buttons does
    what on this screen. Always present where it differs from the default
    (UP/DOWN move, ENTER activates, BACK escapes)."""
    s.text(x, y, text, 'f11 dim', maxx=maxx or RM)


def track(s, shown, total, first=0):
    """Right-edge position track x 300..312 when a list scrolls: no arrows
    (scrolling is a consequence of moving the cursor), just where you are.
    Row text stops at x 296 so it never runs under the track."""
    s.rect(RAIL_X, BODY_TOP, 12, 168, 'track')
    th = max(8, int(168 * shown / total))
    ty = BODY_TOP + int(168 * first / total)
    s.rect(RAIL_X + 2, ty, 8, min(th, BODY_TOP + 168 - ty), 'live')


def row(s, y, main, sub=None, right=None, right_cls='dim', sel=False,
        locked=False, w=ROW_W, pitch=ROW_PITCH, key=None):
    """A selectable list row. sel=True draws the cursor over it. The cursor
    is the row: full pitch, outline, left bar — the old panel's selection."""
    if pitch < MIN_PITCH:
        raise AssertionError(f'{s.sid}: row pitch {pitch} < {MIN_PITCH}')
    if sel:
        s.sel(LM, y, w, pitch)
    else:
        s.line(LM, y + pitch - 0.5, LM + w, y + pitch - 0.5, 'line')
    mc = 'f13 held' if locked else 'f13 ink'
    if sub:
        s.text(LM + 8, y + 11, main, mc, maxx=LM + w - 66)
        s.text(LM + 8, y + 24, sub, 'f11 held' if locked else 'f11 dim',
               maxx=LM + w - 44)
    else:
        s.text(LM + 8, y + (11 if pitch >= 24 else 14), main, mc,
               maxx=LM + w - 66)
    if right:
        s.text(LM + w, y + (pitch // 2 + 4), right,
               f'f11 {"held" if locked else right_cls}',
               anchor='end', minx=LM + 120)
    if key:
        # which key reaches/does what from this row
        s.text(LM + w - 4, y + 24, key, 'f11 dim', anchor='end',
               minx=LM + 120, maxx=LM + w - 44)


def action(s, y, label, sub=None, w=ROW_W, sel=True, pitch=26):
    """A single primary action on a screen with no list (MENU, RESTART, SEND,
    RUN, OVERRIDE). Drawn as a selectable strip; sel marks it focused."""
    if sel:
        s.sel(LM, y, w, pitch)
    else:
        s.rect(LM, y, w, pitch, 'panel', stroke='line')
    s.text(LM + 10, y + (11 if sub else 17), label, 'f13s ink',
           maxx=LM + w - 8)
    if sub:
        s.text(LM + 10, y + 23, sub, 'f11 dim', maxx=LM + w - 8)
    return (LM, y, w, pitch)


def hud_action(s, label='MENU', sub='ENTER'):
    """The HUD's focus line at the bottom of the body: the one focusable
    control (the menu). The shortcut map line is drawn by the screen."""
    action(s, 188, label, sub=sub, w=120)
