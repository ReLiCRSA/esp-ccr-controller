"""screens_b.py — surface checks: CHECK list, pre-dive, CAL AIR, CAL O2,
cells, cellproof. 14 screens.

The receipt/verdict split is the whole story here: `OK <X>` is a receipt that
a request landed, drawn in ink; the verdict comes from CALAIR, / CALO2, /
CELLS, / PROOF, / PRE,, and only a passed verdict is green.
"""
from bld import (Screen, status, cond, reply, dock, rail, list_row,
                 big_target, TOKENS, LM, RM, ROW_W, ROW_W_R,
                 BODY_TOP)

B = []


def step_rows(s, statuses, y0=52, pitch=20, names=None):
    """PRE, five steps in wire order, status 0..3."""
    names = names or ['WARM-UP', 'AIR', 'SOLENOID', 'DEPTH', 'BATTERY']
    st = {0: ('PENDING', 'dim'), 1: ('RUNNING', 'live'),
          2: ('PASS', 'ok'), 3: ('FAIL', 'crit')}
    for i, (n, v) in enumerate(zip(names, statuses)):
        y = y0 + i * pitch
        s.text(LM + 8, y + 14, n, 'f13 ink')
        t, c = st[v]
        s.text(RM, y + 14, t, f'f13 {c}', anchor='end', minx=180)
        s.line(LM, y + pitch - 1, RM, y + pitch - 1, 'line')


def check_head(s, title, right):
    status(s, 'AUTO', '3.92 V')
    cond(s, 'title', title, right)


def draw_check_list(s):
    check_head(s, 'SURFACE CHECKS', 'TAP A ROW TO OPEN')
    rail(s, 3, 5, 0)
    list_row(s, BODY_TOP, 'PRE-DIVE CHECK', 'GET PRE · POLLS 1 Hz',
             right='5 STEPS')
    list_row(s, BODY_TOP + 48, 'AIR CALIBRATION', 'VERDICT ON CALAIR,',
             right='BENCH')
    list_row(s, BODY_TOP + 96, 'SPAN CALIBRATION', 'VERDICT ON CALO2,',
             right='BENCH', peek=True)
    reply(s, 'CTRL · PRE,2,2,2,2,2,1')
    dock(s, 'CHECK')


B.append(('check-list', 'CHECK tab — the checks list',
          'GET PRE -> PRE,2,2,2,2,2,1 · five checks live here; rows 4 and 5 '
          '(CELL PULSE TEST, CELLPROOF) are one scroll down',
          'SURFACE CHECKS', 'checks list', 'polled while open',
          'The old three-button RAIL becomes a scrollable list with 48 px '
          'rows and big arrow targets — no swipe-only scrolling.',
          draw_check_list))


def draw_predive_running(s):
    check_head(s, 'PRE-DIVE · RUNNING', 'GET PRE · 1 Hz')
    step_rows(s, [2, 2, 1, 0, 0])
    s.text(LM + 8, 166, 'STEPS IN ORDER · VERDICT LAST FIELD',
           'f11 dim', maxx=RM)
    reply(s, 'CTRL · PRE,2,2,1,0,0,0', hint='SOFTKEY: CMD')
    dock(s, 'CHECK')


B.append(('predive-running', 'PRE-DIVE · step 3 running',
          'GET PRE -> PRE,2,2,1,0,0,0 · poll 1 Hz while open',
          'SURFACE CHECKS', 'PRE step 2 = RUNNING', 'GET PRE 1 Hz',
          'Per-step status, never a single vague OK. RUNNING is live, '
          'PENDING is grey — the screen never claims progress the wire '
          'has not reported.', draw_predive_running))


def draw_predive_pass(s):
    check_head(s, 'PRE-DIVE · PASSED', 'passed=1')
    step_rows(s, [2, 2, 2, 2, 2])
    s.text(LM + 8, 166, 'PASSED · AUTO NO LONGER REFUSED',
           'f13s ok', maxx=RM)
    reply(s, 'CTRL · PRE,2,2,2,2,2,1', hint='AUTO = SOFTKEY')
    dock(s, 'CHECK', slot={'label': 'AUTO', 'style': 'act', 'sub': 'MODE'})


B.append(('predive-pass', 'PRE-DIVE · passed',
          'GET PRE -> PRE,2,2,2,2,2,1',
          'SURFACE CHECKS', 'PRE passed=1', 'GET PRE 1 Hz',
          'The green is the controller verdict (passed=1), not a receipt. '
          'The softkey offers the act that the pass unlocked: AUTO.',
          draw_predive_pass))


def draw_predive_fail(s):
    check_head(s, 'PRE-DIVE · FAILED', 'AUTO REFUSED')
    step_rows(s, [2, 3, 0, 0, 0])
    s.text(LM + 8, 164, 'PRE,2,3,0,0,0,0 · AIR STEP FAILED', 'f11 crit',
           maxx=RM)
    reply(s, 'CTRL · ERR predive required', kind='crit',
          hint='SOFTKEY: RUN')
    dock(s, 'CHECK', slot={'label': 'RUN', 'style': 'act', 'sub': 'CHECK'})


B.append(('predive-fail', 'PRE-DIVE · failed at the air step',
          'GET PRE -> PRE,2,3,0,0,0,0 | AUTO -> ERR predive required',
          'SURFACE CHECKS', 'PRE air = FAIL', 'GET PRE 1 Hz',
          'The refusal sits beside the failure: the same fact twice, in the '
          'band and verbatim in the reply. RUN re-arms the sequence.',
          draw_predive_fail))


def cal_head(s, right):
    check_head(s, 'AIR CALIBRATION', right)


def draw_cal_air_receipt(s):
    cal_head(s, 'GET CALAIR · 1 Hz')
    s.text(LM, 70, 'NO CAL AIR SINCE POWER-UP', 'f16s held')
    s.chip(LM, 96, 'RECEIPT · NOT A VERDICT', 'warn')
    s.text(LM, 126, 'SAMPLES — · SPREAD — · CELLS —', 'f13 held', maxx=RM)
    s.text(LM, 146, 'CODE 0 GETS NO TICK, EVER', 'f11 dim', maxx=RM)
    s.text(LM, 162, 'ALL ZERO = NOTHING HAS RUN', 'f11 dim', maxx=RM)
    reply(s, 'CTRL · OK CAL AIR', hint='START = SOFTKEY')
    dock(s, 'CHECK', slot={'label': 'START', 'style': 'act', 'sub': 'CAL AIR'})


B.append(('cal-air-receipt', 'CAL AIR — receipt, nothing run',
          'CAL AIR -> OK CAL AIR | GET CALAIR -> CALAIR,0,0,0,0,0,0,0,0',
          'CALIBRATION', 'CALAIR code 0', 'on demand',
          'OK CAL AIR is a receipt. The chip says NOT A VERDICT in amber; '
          'code 0 renders NO CAL AIR SINCE POWER-UP with no tick.',
          draw_cal_air_receipt))


def draw_cal_air_warmup(s):
    cal_head(s, 'GET CALAIR · 1 Hz')
    s.text(LM, 70, 'WARMING UP · CODE 3', 'f16s warn')
    s.text(LM, 100, '9 s LEFT', 'f26 warn')
    s.text(RM, 100, 'POLARISATION', 'f11 dim', anchor='end', minx=170)
    s.text(LM, 126, '120 s POLARISATION AFTER POWER-ON', 'f11 dim', maxx=RM)
    s.text(LM, 144, 'COUNTDOWN = WARMUP_LEFT_S ON THE WIRE', 'f11 dim',
           maxx=RM)
    reply(s, 'CTRL · CALAIR,3,4,0,0,0,0,0,9')
    dock(s, 'CHECK')


B.append(('cal-air-warmup', 'CAL AIR — warm-up gate',
          'GET CALAIR -> CALAIR,3,4,0,0,0,0,0,9',
          'CALIBRATION', 'CALAIR code 3', 'GET CALAIR 1 Hz',
          'The warm-up refusal is a warning, not an error: the machine said '
          'wait, with a real countdown.', draw_cal_air_warmup))


def draw_cal_air_sampling(s):
    cal_head(s, 'GET CALAIR · 1 Hz')
    s.text(LM, 70, 'SAMPLING · 7 / 12', 'f16s live')
    s.gauge(LM, 78, 304, 8, 7 / 12, 'live')
    s.text(LM, 106, 'SPREAD 12 / BAND 40 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 126, 'CELL 1 1450 · 2 1454 · 3 1468 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 148, 'EVERY CELL VS ITS OWN TREND · 90 s PATIENCE', 'f11 dim',
           maxx=RM)
    reply(s, 'CTRL · CALAIR,1,2,7,12,1450,1454,1468,0')
    dock(s, 'CHECK')


B.append(('cal-air-sampling', 'CAL AIR — sampling window',
          'GET CALAIR -> CALAIR,1,2,7,12,1450,1454,1468,0',
          'CALIBRATION', 'CALAIR code 1', 'GET CALAIR 1 Hz',
          'Progress out of 12, spread against the band, raw running counts: '
          'the evidence arrives while the window runs.',
          draw_cal_air_sampling))


def draw_cal_air_ok(s):
    cal_head(s, 'GET CALAIR · 1 Hz')
    s.text(LM, 70, 'VERDICT: CALIBRATED · CODE 2', 'f16s ok')
    s.text(LM, 100, 'SPREAD 27 / BAND 40 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 120, 'CELLS COMMITTED 1550 1554 1568 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 142, 'GREEN IS THE CODE 2 VERDICT · E,96,7,2', 'f11 dim',
           maxx=RM)
    reply(s, 'CTRL · CALAIR,2,0,12,27,1550,1554,1568,0')
    dock(s, 'CHECK')


B.append(('cal-air-ok', 'CAL AIR — verdict: calibrated',
          'GET CALAIR -> CALAIR,2,0,12,27,1550,1554,1568,0 | E,96,7,2',
          'CALIBRATION', 'CALAIR code 2', 'GET CALAIR 1 Hz',
          'Green only at code 2, and the raw counts plus the spread are on '
          'the screen as the evidence for it.', draw_cal_air_ok))


def draw_cal_air_failed(s):
    cal_head(s, 'GET CALAIR · 1 Hz')
    s.text(LM, 70, 'VERDICT: FAILED · CODE 5', 'f16s crit')
    s.text(LM, 100, 'SPREAD 48 OVER BAND 40 · CELL 3', 'f13 crit', maxx=RM)
    s.text(LM, 120, 'CELL 1 1550 · 2 1554 · 3 1442 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 142, 'COMMITTED NOTHING · OLD CALS STILL STAND', 'f11 dim',
           maxx=RM)
    reply(s, 'CTRL · CALAIR,5,6,12,48,1550,1554,1442,0', kind='crit')
    dock(s, 'CHECK', slot={'label': 'RETRY', 'style': 'act', 'sub': 'CAL AIR'})


B.append(('cal-air-failed', 'CAL AIR — verdict: failed',
          'GET CALAIR -> CALAIR,5,6,12,48,1550,1554,1442,0 | E,131,7,5',
          'CALIBRATION', 'CALAIR code 5', 'GET CALAIR 1 Hz',
          'A FAIL verdict the controller itself reported: red. The outlier '
          'cell is named, and the screen says nothing was committed.',
          draw_cal_air_failed))


def o2_head(s, right):
    check_head(s, 'SPAN CALIBRATION', right)


def draw_cal_o2_armed(s):
    o2_head(s, 'GET CALO2 · 1 Hz')
    s.text(LM, 70, 'ARMED, NOT RUNNING · CODE 1', 'f16s live')
    s.chip(LM, 96, 'BOTH OK LINES ARE RECEIPTS', 'warn')
    s.text(LM, 126, 'AIR POINT OK · ENRICHMENT NOT STARTED', 'f13 ink',
           maxx=RM)
    s.text(LM, 146, 'CONFIRM RUNS THE ENRICHMENT', 'f11 dim', maxx=RM)
    reply(s, 'CTRL · OK CAL O2 ARMED')
    dock(s, 'CHECK', slot={'label': 'CONFIRM', 'style': 'act', 'sub': 'CAL O2'})


B.append(('cal-o2-armed', 'CAL O2 — armed (receipt + code 1)',
          'CAL O2 -> OK CAL O2 ARMED | GET CALO2 -> CALO2,1,2,000,000,0,0,0',
          'CALIBRATION', 'CALO2 code 1', 'GET CALO2 1 Hz',
          'Touch confirmation: the arm is one act, CONFIRM is a separate '
          'labelled softkey, and neither OK is allowed to look like a verdict.',
          draw_cal_o2_armed))


def draw_cal_o2_refused(s):
    o2_head(s, 'GET CALO2 · 1 Hz')
    s.text(LM, 70, 'REFUSED AT ARM · CODE 4', 'f16s warn')
    s.text(LM, 100, 'NO AIR POINT', 'f26 warn')
    s.text(LM, 126, 'RUN AIR CAL FIRST · GATE LIVES IN CONTROL', 'f11 dim',
           maxx=RM)
    reply(s, 'CTRL · CALO2,4,1,000,000,0,0,0', kind='warn')
    dock(s, 'CHECK', slot={'label': 'AIR CAL', 'style': 'act'})


B.append(('cal-o2-refused', 'CAL O2 — refused at arm (code 4)',
          'CAL O2 -> OK CAL O2 ARMED (receipt) | GET CALO2 -> '
          'CALO2,4,1,000,000,0,0,0 | E,198,8,4',
          'CALIBRATION', 'CALO2 code 4', 'GET CALO2 1 Hz',
          'The receipt said OK; the verdict says there was no air point. '
          'Amber: degraded, nothing alarming.', draw_cal_o2_refused))


def draw_cal_o2_ok(s):
    o2_head(s, 'GET CALO2 · 1 Hz')
    s.text(LM, 68, 'VERDICT: DONE · CODE 3', 'f16s ok')
    s.text(LM, 92, 'PASS 003 · FAIL 004 · OCTAL BITS', 'f13 ink', maxx=RM)
    s.text(LM, 114, 'CELL 1 6900 · CELL 2 7100 RAW', 'f13 ink', maxx=RM)
    s.text(LM, 134, 'CELL 3 REFUSED · RAW 0 · OLD CAL KEPT', 'f13 held',
           maxx=RM)
    s.text(LM, 154, 'A FAIL MASK IS NOT A BLANKET GREEN', 'f11 dim', maxx=RM)
    reply(s, 'CTRL · CALO2,3,0,003,004,6900,7100,0')
    dock(s, 'CHECK')


B.append(('cal-o2-ok', 'CAL O2 — done, one cell refused',
          'CAL O2 -> OK CAL O2 ARMED | CAL O2 CONFIRM -> OK CAL O2 | '
          'CALO2,3,0,003,004,6900,7100,0 | E,214,8,3',
          'CALIBRATION', 'CALO2 code 3, fail 004', 'GET CALO2 1 Hz',
          'Per-cell masks are shown octal with the bit mapping spelled out; '
          'the refused cell is named and shown WITHOUT a stored point.',
          draw_cal_o2_ok))


def draw_cells_test(s):
    check_head(s, 'CELL PULSE TEST', 'GET CELLS · 1 Hz')
    s.text(LM, 68, 'STATE: PULSING', 'f16s live')
    s.text(LM, 92, 'CELL 1 PASSED', 'f13 ok', maxx=200)
    s.text(LM, 112, 'CELL 2 PASSED', 'f13 ok', maxx=200)
    s.text(LM, 132, 'CELL 3 FAILED', 'f13 crit', maxx=200)
    s.text(LM, 152, 'MASKS OCTAL · BIT0 = CELL 1', 'f11 dim', maxx=RM)
    s.text(LM, 168, 'PASS 003 · FAIL 004 · REQUESTED 7', 'f11 dim', maxx=RM)
    reply(s, 'CTRL · CELLS,2,003,004,7', hint='TEST = SOFTKEY')
    dock(s, 'CHECK', slot={'label': 'TEST', 'style': 'act', 'sub': 'CELLS'})


B.append(('cells-test', 'CELL PULSE TEST · pulsing',
          'TEST CELLS -> OK TEST CELLS | GET CELLS -> CELLS,2,003,004,7 · '
          'OK TEST CELLS is a receipt; CELLS, is the test',
          'CELLS & PROOF', 'CELLS state 2', 'GET CELLS 1 Hz',
          'Wire bits are 0..2, labels are 1..3, and the mapping is printed '
          'on the screen: an off-by-one here is a diver trusting the wrong '
          'sensor.', draw_cells_test))


def draw_cellproof(s):
    check_head(s, 'CELLPROOF', 'GET PROOF · ON DEMAND')
    s.text(LM, 66, 'VERDICT: FAIL · CODE 5', 'f16s crit')
    s.text(LM, 88, 'UNPROVEN 004 · EXCL 004 · TRY 2', 'f13 ink', maxx=RM)
    s.text(LM, 108, 'CLAMP ACTIVE · SETPOINT CAPPED', 'f13 warn', maxx=RM)
    big_target(s, LM, 124, 304, 48, 'CELLPROOF OVERRIDE',
               sub='LIFTS CLAMP · FAIL NEVER REARMS')
    reply(s, 'CTRL · OK CLAMP LIFTED', hint='DIVER LIFTED IT')
    dock(s, 'CHECK')


B.append(('cellproof', 'CELLPROOF — FAIL, clamp lifted',
          'GET PROOF -> PROOF,5,004,004,2 | CELLPROOF OVERRIDE -> '
          'OK CLAMP LIFTED | E,318,12,1',
          'CELLS & PROOF', 'PROOF state 5', 'GET PROOF on demand',
          'A full-width 48 px target for the consequential act, and the '
          'event names who lifted the clamp (value 1 = the diver).',
          draw_cellproof))
