"""screens_b.py — surface checks: the CHECKS submenu, pre-dive, CAL AIR,
CAL O2, cells, cellproof. 14 screens.

The receipt/verdict split is the whole story here: `OK <X>` is a receipt that
a request landed, drawn in ink; the verdict comes from CALAIR, / CALO2, /
CELLS, / PROOF, / PRE,, and only a passed verdict is green.

Starting or retrying a run is always a labelled action strip with the cursor
on it — ENTER starts it, BACK leaves. Nothing starts on a stray UP/DOWN.
"""
from bld import (Screen, status, cond, reply, keymap, action, track, row,
                 TOKENS, LM, RM, BODY_TOP, W)

B = []  # (sid, title, desc, group, state, cadence, path, note, draw)


def step_rows(s, statuses, y0=48, pitch=20, names=None):
    """PRE, five steps in wire order, status 0..3. Table rows: pitch 20."""
    names = names or ['WARM-UP', 'AIR', 'SOLENOID', 'DEPTH', 'BATTERY']
    st = {0: ('PENDING', 'dim'), 1: ('RUNNING', 'live'),
          2: ('PASS', 'ok'), 3: ('FAIL', 'crit')}
    for i, (n, v) in enumerate(zip(names, statuses)):
        y = y0 + i * pitch
        s.text(LM + 4, y + 14, n, 'f13 ink')
        t, c = st[v]
        s.text(RM, y + 14, t, f'f13 {c}', anchor='end', minx=180)
        s.line(LM, y + pitch - 0.5, RM, y + pitch - 0.5, 'line')


def check_head(s, title, right):
    status(s, 'AUTO', '3.92 V')
    cond(s, 'title', title, right)


def draw_check_list(s):
    check_head(s, 'MENU · CHECKS', '5 ROWS · ALL VISIBLE')
    row(s, BODY_TOP, 'PRE-DIVE CHECK', 'GET PRE · POLLS 1 Hz WHILE OPEN',
        right='5 STEPS', sel=True)
    row(s, BODY_TOP + 26, 'AIR CALIBRATION', 'VERDICT ON CALAIR, · 8 FIELDS',
        right='BENCH')
    row(s, BODY_TOP + 52, 'SPAN CALIBRATION', 'VERDICT ON CALO2, · OCTAL MASKS',
        right='BENCH')
    row(s, BODY_TOP + 78, 'CELL PULSE TEST', 'VERDICT ON CELLS, · PASS + FAIL',
        right='OCTAL')
    row(s, BODY_TOP + 104, 'CELLPROOF', 'PROOF, · THE CLAMP SOURCE',
        right='OVERRIDE')
    keymap(s, LM, 196, 'UP/DOWN MOVE · ENTER OPEN · BACK MENU')
    reply(s, 'CTRL · PRE,2,2,2,2,2,1', hint='5 OF 5 ON SCREEN')


B.append(('check-list', 'SURFACE CHECKS — submenu',
          'GET PRE -> PRE,2,2,2,2,2,1 · five checks live here',
          'SURFACE CHECKS', 'checks submenu', 'polled while open',
          'ENTER › ENTER (2)',
          'Five rows fit the body outright — with the touch regime gone the '
          '48 px rows went back to the old 26 px pitch and this list lost '
          'its scroll entirely. The cursor is a full-pitch live strip.',
          draw_check_list))


def draw_predive_running(s):
    check_head(s, 'MENU · CHECKS · PRE-DIVE', 'POLL 1 Hz')
    step_rows(s, [2, 2, 1, 0, 0])
    keymap(s, LM, 164, 'THIS TABLE HAS NO CURSOR · NO ACTION YET')
    s.text(LM, 182, 'STEPS IN WIRE ORDER · VERDICT LAST FIELD',
           'f11 dim', maxx=RM)
    reply(s, 'CTRL · PRE,2,2,1,0,0,0', hint='BACK · CHECKS')


B.append(('predive-running', 'PRE-DIVE · step 3 running',
          'GET PRE -> PRE,2,2,1,0,0,0 · poll 1 Hz while open',
          'SURFACE CHECKS', 'PRE step 2 = RUNNING', 'GET PRE 1 Hz',
          'ENTER › ENTER › ENTER (3)',
          'Per-step status, never a single vague OK. RUNNING is live, '
          'PENDING is grey — the screen never claims progress the wire has '
          'not reported. The table itself has no focusable control.',
          draw_predive_running))


def draw_predive_pass(s):
    check_head(s, 'MENU · CHECKS · PRE-DIVE', 'passed=1')
    step_rows(s, [2, 2, 2, 2, 2])
    s.text(LM, 158, 'PASSED · AUTO NO LONGER REFUSED', 'f13s ok', maxx=RM)
    action(s, 164, 'AUTO · ENTER', sub='COMMAND AUTO · ANSWER: OK AUTO')
    keymap(s, LM, 204, 'ENTER RUNS IT · BACK LEAVES, NOTHING SENT')
    reply(s, 'CTRL · PRE,2,2,2,2,2,1', hint='CURSOR ON ACTION')


B.append(('predive-pass', 'PRE-DIVE · passed',
          'GET PRE -> PRE,2,2,2,2,2,1',
          'SURFACE CHECKS', 'PRE passed=1', 'GET PRE 1 Hz',
          'ENTER › ENTER › ENTER (3)',
          'The green is the controller verdict (passed=1), not a receipt. '
          'The cursor sits on the action the pass unlocked — AUTO — so the '
          'fastest "start diving" path from this screen is one ENTER.',
          draw_predive_pass))


def draw_predive_fail(s):
    check_head(s, 'MENU · CHECKS · PRE-DIVE', 'REFUSED')
    step_rows(s, [2, 3, 0, 0, 0])
    s.text(LM, 158, 'PRE,2,3,0,0,0,0 · AIR STEP FAILED', 'f11 crit', maxx=RM)
    action(s, 164, 'RUN PRE-DIVE · ENTER', sub='SEND: CHECK · RESTARTS AT STEP 1')
    keymap(s, LM, 204, 'ENTER RUNS IT · BACK · CHECKS')
    reply(s, 'CTRL · ERR predive required', kind='crit', hint='RUN ON ENTER')


B.append(('predive-fail', 'PRE-DIVE · failed at the air step',
          'GET PRE -> PRE,2,3,0,0,0,0 | AUTO -> ERR predive required',
          'SURFACE CHECKS', 'PRE air = FAIL', 'GET PRE 1 Hz',
          'ENTER › ENTER › ENTER (3)',
          'The refusal sits beside the failure: the same fact twice, in the '
          'strip and verbatim in the reply. The cursor is on RUN, so retry '
          'is one ENTER, no navigation.', draw_predive_fail))


def cal_head(s, right):
    check_head(s, 'MENU · CHECKS · AIR CAL', right)


def draw_cal_air_receipt(s):
    cal_head(s, 'POLL 1 Hz')
    s.text(LM, 68, 'NO CAL AIR SINCE POWER-UP', 'f16s held')
    s.chip(LM, 92, 'RECEIPT · NOT A VERDICT', 'warn')
    s.text(LM, 120, 'SAMPLES — · SPREAD — · CELLS —', 'f13 held', maxx=RM)
    s.text(LM, 138, 'CODE 0 GETS NO TICK, EVER', 'f11 dim', maxx=RM)
    action(s, 160, 'START CAL AIR · ENTER', sub='SEND: CAL AIR · ANSWER: OK CAL AIR')
    keymap(s, LM, 200, 'OK IS THE RECEIPT · THE VERDICT IS CALAIR,')
    reply(s, 'CTRL · OK CAL AIR', hint='CURSOR ON ACTION')


B.append(('cal-air-receipt', 'CAL AIR — receipt, nothing run',
          'CAL AIR -> OK CAL AIR | GET CALAIR -> CALAIR,0,0,0,0,0,0,0,0',
          'CALIBRATION', 'CALAIR code 0', 'on demand',
          'ENTER › ENTER › DOWN › ENTER (4)',
          'OK CAL AIR is a receipt. The chip says NOT A VERDICT in amber; '
          'code 0 renders NO CAL AIR SINCE POWER-UP with no tick. START is '
          'a labelled strip, so no accidental key starts a calibration.',
          draw_cal_air_receipt))


def draw_cal_air_warmup(s):
    cal_head(s, 'POLL 1 Hz')
    s.text(LM, 68, 'WARMING UP · CODE 3', 'f16s warn')
    s.text(LM, 100, '9 s LEFT', 'f26 warn')
    s.text(RM, 100, 'POLARISATION', 'f11 dim', anchor='end', minx=170)
    s.text(LM, 126, '120 s POLARISATION AFTER POWER-ON', 'f11 dim', maxx=RM)
    s.text(LM, 144, 'COUNTDOWN = WARMUP_LEFT_S ON THE WIRE', 'f11 dim', maxx=RM)
    s.text(LM, 176, 'THE MACHINE SAID WAIT · WITH A REAL NUMBER', 'f11 held',
           maxx=RM)
    reply(s, 'CTRL · CALAIR,3,4,0,0,0,0,0,9')


B.append(('cal-air-warmup', 'CAL AIR — warm-up gate',
          'GET CALAIR -> CALAIR,3,4,0,0,0,0,0,9',
          'CALIBRATION', 'CALAIR code 3', 'GET CALAIR 1 Hz',
          'ENTER › ENTER › DOWN › ENTER (4)',
          'The warm-up refusal is a warning, not an error: the machine said '
          'wait, with a real countdown. No action strip — ENTER on a '
          'polled screen opens the menu, nothing else.', draw_cal_air_warmup))


def draw_cal_air_sampling(s):
    cal_head(s, 'POLL 1 Hz')
    s.text(LM, 68, 'SAMPLING · 7 / 12', 'f16s live')
    s.gauge(LM, 76, 304, 8, 7 / 12, 'live')
    s.text(LM, 104, 'SPREAD 12 / BAND 40 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 124, 'CELL 1 1450 · 2 1454 · 3 1468 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 146, 'EVERY CELL VS ITS OWN TREND · 90 s PATIENCE', 'f11 dim',
           maxx=RM)
    s.text(LM, 176, 'THE BAR GREW ONCE PER SAMPLE · NO PULSE',
           'f11 dim', maxx=RM)
    reply(s, 'CTRL · CALAIR,1,2,7,12,1450,1454,1468,0')


B.append(('cal-air-sampling', 'CAL AIR — sampling window',
          'GET CALAIR -> CALAIR,1,2,7,12,1450,1454,1468,0',
          'CALIBRATION', 'CALAIR code 1', 'GET CALAIR 1 Hz',
          'ENTER › ENTER › DOWN › ENTER (4)',
          'Progress out of 12, spread against the band, raw running counts: '
          'the evidence arrives while the window runs.', draw_cal_air_sampling))


def draw_cal_air_ok(s):
    cal_head(s, 'POLL 1 Hz')
    s.text(LM, 68, 'VERDICT: CALIBRATED · CODE 2', 'f16s ok')
    s.text(LM, 98, 'SPREAD 27 / BAND 40 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 118, 'CELLS COMMITTED 1550 1554 1568 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 140, 'GREEN IS THE CODE 2 VERDICT · E,96,7,2', 'f11 dim',
           maxx=RM)
    s.text(LM, 176, 'LAST CAL STANDS UNTIL THE NEXT ONE PASSES',
           'f11 dim', maxx=RM)
    reply(s, 'CTRL · CALAIR,2,0,12,27,1550,1554,1568,0')


B.append(('cal-air-ok', 'CAL AIR — verdict: calibrated',
          'GET CALAIR -> CALAIR,2,0,12,27,1550,1554,1568,0 | E,96,7,2',
          'CALIBRATION', 'CALAIR code 2', 'GET CALAIR 1 Hz',
          'ENTER › ENTER › DOWN › ENTER (4)',
          'Green only at code 2, and the raw counts plus the spread are on '
          'the screen as the evidence for it.', draw_cal_air_ok))


def draw_cal_air_failed(s):
    cal_head(s, 'POLL 1 Hz')
    s.text(LM, 68, 'VERDICT: FAILED · CODE 5', 'f16s crit')
    s.text(LM, 96, 'SPREAD 48 OVER BAND 40 · CELL 3', 'f13 crit', maxx=RM)
    s.text(LM, 116, 'CELL 1 1550 · 2 1554 · 3 1442 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 138, 'COMMITTED NOTHING · OLD CALS STILL STAND', 'f11 dim',
           maxx=RM)
    action(s, 160, 'RETRY CAL AIR · ENTER', sub='SAME REQUEST · CODE 5 CLEARS ON START')
    keymap(s, LM, 200, 'BACK LEAVES THE FAILURE ON THE RECORD')
    reply(s, 'CTRL · CALAIR,5,6,12,48,1550,1554,1442,0', kind='crit')


B.append(('cal-air-failed', 'CAL AIR — verdict: failed',
          'GET CALAIR -> CALAIR,5,6,12,48,1550,1554,1442,0 | E,131,7,5',
          'CALIBRATION', 'CALAIR code 5', 'GET CALAIR 1 Hz',
          'ENTER › ENTER › DOWN › ENTER (4)',
          'A FAIL verdict the controller itself reported: red. The outlier '
          'cell is named, and the screen says nothing was committed.',
          draw_cal_air_failed))


def o2_head(s, right):
    check_head(s, 'MENU · CHECKS · SPAN CAL', right)


def draw_cal_o2_armed(s):
    o2_head(s, 'POLL 1 Hz')
    s.text(LM, 68, 'ARMED, NOT RUNNING · CODE 1', 'f16s live')
    s.chip(LM, 92, 'BOTH OK LINES ARE RECEIPTS', 'warn')
    s.text(LM, 120, 'AIR POINT OK · ENRICHMENT NOT STARTED', 'f13 ink', maxx=RM)
    s.text(LM, 138, 'THE ARM WAS ONE ENTER · THIS IS THE SECOND', 'f11 dim',
           maxx=RM)
    action(s, 160, 'CONFIRM CAL O2 · ENTER', sub='SEND: CAL O2 CONFIRM · ANSWER: OK CAL O2')
    keymap(s, LM, 200, 'BACK · ABANDONS THE ARM, NOTHING WRITTEN')
    reply(s, 'CTRL · OK CAL O2 ARMED', hint='ENTER TO RUN')


B.append(('cal-o2-armed', 'CAL O2 — armed (receipt + code 1)',
          'CAL AIR ok -> GET CALO2 -> CALO2,1,2,000,000,0,0,0',
          'CALIBRATION', 'CALO2 code 1', 'GET CALO2 1 Hz',
          'ENTER › ENTER › DOWN › DOWN › ENTER (5)',
          'Button confirmation: the arm is one ENTER, CONFIRM is a separate '
          'labelled strip, BACK abandons the arm, and neither OK is allowed '
          'to look like a verdict.', draw_cal_o2_armed))


def draw_cal_o2_refused(s):
    o2_head(s, 'POLL 1 Hz')
    s.text(LM, 68, 'REFUSED AT ARM · CODE 4', 'f16s warn')
    s.text(LM, 100, 'NO AIR POINT', 'f26 warn')
    s.text(LM, 126, 'RUN AIR CAL FIRST · GATE LIVES IN CONTROL', 'f11 dim',
           maxx=RM)
    action(s, 160, 'AIR CAL · ENTER', sub='UP/DOWN PICKS IT IN THE SAME SUBMENU')
    keymap(s, LM, 200, 'THE SUBMENU REMEMBERS THE CURSOR ROW')
    reply(s, 'CTRL · CALO2,4,1,000,000,0,0,0', kind='warn')


B.append(('cal-o2-refused', 'CAL O2 — refused at arm (code 4)',
          'CAL O2 -> OK CAL O2 ARMED (receipt) | GET CALO2 -> '
          'CALO2,4,1,000,000,0,0,0 | E,198,8,4',
          'CALIBRATION', 'CALO2 code 4', 'GET CALO2 1 Hz',
          'ENTER › ENTER › DOWN › DOWN › ENTER (5)',
          'The receipt said OK; the verdict says there was no air point. '
          'Amber: degraded, nothing alarming. The submenu keeps the cursor '
          'where it was, so "go do the air cal" is UP/DOWN + ENTER.',
          draw_cal_o2_refused))


def draw_cal_o2_ok(s):
    o2_head(s, 'POLL 1 Hz')
    s.text(LM, 66, 'VERDICT: DONE · CODE 3', 'f16s ok')
    s.text(LM, 90, 'PASS 003 · FAIL 004 · OCTAL BITS', 'f13 ink', maxx=RM)
    s.text(LM, 112, 'CELL 1 6900 · CELL 2 7100 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 132, 'CELL 3 REFUSED · RAW 0 · OLD CAL KEPT', 'f13 held', maxx=RM)
    s.text(LM, 152, 'A FAIL MASK IS NOT A BLANKET GREEN', 'f11 dim', maxx=RM)
    s.text(LM, 178, 'BIT0 = CELL 1 · THE MAP IS ON THE SCREEN', 'f11 dim',
           maxx=RM)
    reply(s, 'CTRL · CALO2,3,0,003,004,6900,7100,0')


B.append(('cal-o2-ok', 'CAL O2 — done, one cell refused',
          'CAL O2 -> OK CAL O2 ARMED | CAL O2 CONFIRM -> OK CAL O2 | '
          'CALO2,3,0,003,004,6900,7100,0 | E,214,8,3',
          'CALIBRATION', 'CALO2 code 3, fail 004', 'GET CALO2 1 Hz',
          'ENTER › ENTER › DOWN › DOWN › ENTER (5)',
          'Per-cell masks are shown octal with the bit mapping spelled out; '
          'the refused cell is named and shown WITHOUT a stored point.',
          draw_cal_o2_ok))


def draw_cells_test(s):
    check_head(s, 'CHECKS · CELL PULSE TEST', '1 Hz')
    s.text(LM, 66, 'STATE: PULSING', 'f16s live')
    s.text(LM, 90, 'CELL 1 PASSED', 'f13 ok', maxx=200)
    s.text(LM, 110, 'CELL 2 PASSED', 'f13 ok', maxx=200)
    s.text(LM, 130, 'CELL 3 FAILED', 'f13 crit', maxx=200)
    s.text(LM, 152, 'MASKS OCTAL · BIT0 = CELL 1', 'f11 dim', maxx=RM)
    s.text(LM, 168, 'PASS 003 · FAIL 004 · REQUESTED 7', 'f11 dim', maxx=RM)
    action(s, 182, 'TEST CELLS · ENTER', sub='SEND: TEST CELLS · ANSWER: OK TEST CELLS')
    reply(s, 'CTRL · CELLS,2,003,004,7')


B.append(('cells-test', 'CELL PULSE TEST · pulsing',
          'TEST CELLS -> OK TEST CELLS | GET CELLS -> CELLS,2,003,004,7 · '
          'OK TEST CELLS is a receipt; CELLS, is the test',
          'CELLS & PROOF', 'CELLS state 2', 'GET CELLS 1 Hz',
          'ENTER › ENTER › DOWN › DOWN › DOWN › ENTER (6)',
          'Wire bits are 0..2, labels are 1..3, and the mapping is printed '
          'on the screen: an off-by-one here is a diver trusting the wrong '
          'sensor.', draw_cells_test))


def draw_cellproof(s):
    check_head(s, 'MENU · CHECKS · CELLPROOF', 'CODE 5')
    s.text(LM, 64, 'VERDICT: FAIL · CODE 5', 'f16s crit')
    s.text(LM, 86, 'UNPROVEN 004 · EXCL 004 · TRY 2', 'f13 ink', maxx=RM)
    s.text(LM, 106, 'CLAMP ACTIVE · SETPOINT CAPPED', 'f13 warn', maxx=RM)
    s.text(LM, 130, 'ONE STRIP CARRIES THE CONSEQUENTIAL ACT',
           'f11 dim', maxx=RM)
    action(s, 148, 'CELLPROOF OVERRIDE · ENTER',
           sub='LIFTS CLAMP · A FAIL NEVER REARMS IT')
    keymap(s, LM, 192, 'BACK LEAVES THE CLAMP EXACTLY AS IT IS')
    reply(s, 'CTRL · OK CLAMP LIFTED', hint='E id 12')


B.append(('cellproof', 'CELLPROOF — FAIL, clamp lifted',
          'GET PROOF -> PROOF,5,004,004,2 | CELLPROOF OVERRIDE -> '
          'OK CLAMP LIFTED | E,318,12,1',
          'CELLS & PROOF', 'PROOF state 5', 'GET PROOF on demand',
          'ENTER › ENTER › DOWN › DOWN › DOWN › DOWN › ENTER (6)',
          'One labelled strip carries the consequential act, cursor on it; '
          'the event names who lifted the clamp (value 1 = the diver).',
          draw_cellproof))
