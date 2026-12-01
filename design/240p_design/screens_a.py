"""screens_a.py — HUD family, alarm/link states. 15 screens.

Shared HUD skeleton: DEPTH and ppO2 sit in the SAME pixels in every state
(label y63, value y106, provenance y123); the alarm band never covers them;
the dock stays put, only the context slot changes.
"""
from bld import (Screen, status, cond, reply, dock, TOKENS,
                 LM, RM, W, H)

A = []  # (sid, title, desc, group, state, cadence, note, draw)

T_OK_BATT = '3.92 V'   # 1S Li-ion bench, VBAT_CELLS=1 (see DESIGN.md §7)


def hud_body(s, depth, dcls, dprov, ppo2, pcls, pprov,
             ceil, ndl, ncls, cns, ccls, cns_frac, stops, sccls='dim'):
    s.text(LM, 63, 'DEPTH m', 'f11 dim')
    s.text(LM, 106, depth, f'f44 {dcls}')
    s.text(LM, 123, dprov, 'f11 dim', maxx=150)
    s.text(164, 63, 'ppO2 BAR', 'f11 dim')
    s.text(164, 106, ppo2, f'f44 {pcls}')
    s.text(164, 123, pprov, 'f11 dim', maxx=RM)
    # deco band y 124..156
    s.text(LM, 137, 'CEILING m', 'f11 dim')
    s.text(72, 152, ceil, f'f26 {("live" if ceil != "—" else "held")}')
    s.text(160, 152, 'NDL', 'f11 dim', maxx=185)
    s.text(186, 152, ndl, f'f26 {ncls}', maxx=RM)
    s.text(240, 137, f'CNS {cns} %', f'f11 {ccls}', maxx=RM)
    s.gauge(240, 142, 72, 6, cns_frac, ccls)
    # stops / provenance line 156..172
    if isinstance(stops, tuple):
        a, b = stops
        s.text(LM, 167, a, f'f11 {sccls}', maxx=170)
        s.text(RM, 167, b, f'f11 {sccls}', anchor='end', minx=175)
    else:
        s.text(LM, 167, stops, f'f11 {sccls}', maxx=RM)


def draw_hud_standby(s):
    status(s, 'STANDBY', T_OK_BATT)
    cond(s, 'none', 'NO ALARMS · ON THE SURFACE', 'T, 2 Hz · D, 0.5 Hz')
    hud_body(s, '0.11', 'live', 'MEASURED · MS5837', '0.219', 'live',
             'VOTED · SP 0.400', '0.00', '—', 'held', '0.0', 'ink', 0.0,
             ('NDL -1 SHOWN AS DASH', 'NEVER ZERO'))
    reply(s, 'CTRL · OK TIME', hint='SOFTKEY: CMD')
    dock(s, 'DIVE')


A.append(('hud-standby',
          'HUD · STANDBY (no dive running)',
          'T,0.11,0.219,0.219,0.219,0.219,0.400,STANDBY,FLAGS0x00,3.92 | '
          'D,-1,0.0,0.00,0.0 | TIME,1795523937,1,0',
          'DIVE HUD', 'STANDBY, FLAGS0x00', 'T, 2 Hz · D, 0.5 Hz',
          'NDL -1 drawn as a dash, never 0. No dive open: the CMD softkey '
          'offers DIVE START.', draw_hud_standby))


def draw_hud_auto(s):
    status(s, 'AUTO', T_OK_BATT)
    cond(s, 'none', 'NO ALARMS · FLAGS0x00', 'T, 2 Hz · D, 0.5 Hz')
    hud_body(s, '18.35', 'live', 'MEASURED · MS5837', '0.712', 'live',
             'VOTED · SP 0.700', '6.00', '17', 'live', '12.3', 'ink', 0.123,
             'STOPS 6m/4.5 · 3m/20.0 · TOTAL 24.5 min')
    reply(s, 'CTRL · OK AUTO', hint='SOFTKEY: CMD')
    dock(s, 'DIVE')


A.append(('hud-auto',
          'HUD · AUTO (dive running, reference state)',
          'T,18.35,0.712,0.708,0.715,0.711,0.700,AUTO,FLAGS0x00,3.92 | '
          'D,17,24.5,6.00,6|4.5,3|20.0,12.3 | DS,1,1,1,0,MS5837-30BA @0x76 | '
          'TIME,1795523937,1,0',
          'DIVE HUD', 'AUTO, FLAGS0x00', 'T, 2 Hz · D, 0.5 Hz',
          'The reference state: FLAGS0x00 and the strip says NO ALARMS. '
          'Battery is the 1S pack this firmware ships with (VBAT_CELLS 1).',
          draw_hud_auto))


def draw_hud_manual(s):
    status(s, 'MANUAL', T_OK_BATT)
    cond(s, 'none', 'NO ALARMS · MANUAL', 'T, 2 Hz · D, 0.5 Hz')
    hud_body(s, '18.35', 'live', 'MEASURED · MS5837', '0.712', 'live',
             'VOTED · SP 0.700', '6.00', '17', 'live', '12.3', 'ink', 0.123,
             'MANUAL · INJECTION IS YOURS · E id 3 value 2')
    reply(s, 'CTRL · OK MANUAL', hint='SOFTKEY: CMD')
    dock(s, 'DIVE')


A.append(('hud-manual', 'HUD · MANUAL',
          'T,18.35,0.712,0.708,0.715,0.711,0.700,MANUAL,FLAGS0x00,3.92 | '
          'D,17,24.5,6.00,6|4.5,3|20.0,12.3 | E,612,3,2 | TIME,1795523937,1,0',
          'DIVE HUD', 'MANUAL', 'T, 2 Hz',
          'MANUAL implies nothing about injection: the strip says '
          'injection is the diver’s.', draw_hud_manual))


def draw_hud_held_ppo2(s):
    status(s, 'AUTO', T_OK_BATT)
    cond(s, 'crit', 'CRITICAL · SENSOR FAILURE', 'BIT 3')
    hud_body(s, '18.35', 'live', 'MEASURED · MS5837', '0.712', 'held',
             'HELD · FLAGS BIT 3', '6.00', '17', 'live', '12.3', 'ink', 0.123,
             'ppO2 IS LAST BELIEVED · NOT THIS CYCLE')
    s.rect(246, 52, 66, 14, 'panel', stroke='held')
    s.text(279, 63, 'HELD 4 s', 'f11 held', anchor='middle')
    reply(s, 'CTRL · OK', hint='ACK = RED SOFTKEY')
    dock(s, 'DIVE', slot={'label': 'ACK', 'style': 'ack'})


A.append(('hud-held-ppo2', 'HUD · ppO2 HELD (FLAGS bit 3)',
          'T,18.35,0.712,0.708,0.715,0.711,0.700,AUTO,FLAGS0x08,3.92 | '
          'TIME,1795523937,1,0 | D,17,24.5,6.00,6|4.5,3|20.0,12.3',
          'DIVE HUD', 'AUTO, FLAGS0x08', 'T, 2 Hz',
          'Bit 3 flips the hero to held AND raises the critical band: the '
          'dock softkey becomes ACK, one tap, from wherever you are.',
          draw_hud_held_ppo2))


def draw_hud_held_depth(s):
    status(s, 'AUTO', T_OK_BATT)
    cond(s, 'held', 'DEPTH HELD · AGE 12 s', 'USED 0 · 12 s')
    hud_body(s, '18.35', 'held', 'HELD · NOT MEASURED', '0.712', 'live',
             'VOTED · SP 0.700', '6.00', '17', 'live', '12.3', 'ink', 0.123,
             ('METRES ARE LAST GOOD', 'DS used=0'))
    reply(s, 'CTRL · DS,1,0,1,12,LPS28DFW @0x5D')
    dock(s, 'DIVE')


A.append(('hud-held-depth', 'HUD · DEPTH HELD (DS, used=0)',
          'T,18.35,0.712,0.708,0.715,0.711,0.700,AUTO,FLAGS0x00,3.92 | '
          'DS,1,0,1,12,LPS28DFW @0x5D | TIME,1795523937,1,0 | '
          'D,17,24.5,6.00,6|4.5,3|20.0,12.3',
          'DIVE HUD', 'AUTO, depth held', 'GET DS ~10 s',
          'T, cannot tell held from measured; only DS,used does. The metres '
          'go held with the literal age.', draw_hud_held_depth))


def draw_hud_ndl_unknown(s):
    status(s, 'AUTO', T_OK_BATT)
    cond(s, 'none', 'NO ALARMS', 'T, 2 Hz · D, 0.5 Hz')
    hud_body(s, '6.20', 'live', 'MEASURED · MS5837', '0.610', 'live',
             'VOTED · SP 0.600', '0.00', '—', 'held', '0.0', 'ink', 0.0,
             'NDL -1 ON THE WIRE · NOT ZERO MINUTES LEFT')
    reply(s, 'CTRL · D,-1,0.0,0.00,0.0', hint='SOFTKEY: CMD')
    dock(s, 'DIVE')


A.append(('hud-ndl-unknown', 'HUD · NDL unknown',
          'T,6.20,0.610,0.608,0.612,0.610,0.600,AUTO,FLAGS0x00,3.92 | '
          'D,-1,0.0,0.00,0.0 | TIME,1795523937,1,0',
          'DIVE HUD', 'D ndl = -1', 'D, 0.5 Hz',
          '-1 is "no valid vote", never a zero: drawn as a dash in held.',
          draw_hud_ndl_unknown))


def draw_hud_ndl_unlimited(s):
    status(s, 'AUTO', T_OK_BATT)
    cond(s, 'none', 'NO ALARMS', 'T, 2 Hz · D, 0.5 Hz')
    hud_body(s, '5.10', 'live', 'MEASURED · MS5837', '0.548', 'live',
             'VOTED · SP 0.500', '0.00', '>480', 'live', '1.4', 'ink', 0.014,
             'NDL 480 = UNLIMITED · NOT 8 h BOTTOM TIME')
    reply(s, 'CTRL · D,480,0.0,0.00,1.4', hint='SOFTKEY: CMD')
    dock(s, 'DIVE')


A.append(('hud-ndl-unlimited', 'HUD · NDL effectively unlimited',
          'T,5.10,0.548,0.545,0.551,0.548,0.500,AUTO,FLAGS0x00,3.92 | '
          'D,480,0.0,0.00,1.4 | TIME,1795523937,1,0',
          'DIVE HUD', 'D ndl = 480', 'D, 0.5 Hz',
          '480 is the engine saying "unlimited"; drawn >480 so nobody reads '
          'eight hours of bottom time.', draw_hud_ndl_unlimited))


def draw_deco_detail(s):
    status(s, 'AUTO', T_OK_BATT)
    cond(s, 'title', 'DECO PICTURE', 'SOURCE D, · 0.5 Hz')
    s.text(LM, 64, 'CEILING m · ASCENT LIMIT', 'f11 dim')
    s.text(LM, 108, '6.00', 'f44 live')
    s.text(212, 64, 'NDL MIN', 'f11 dim', maxx=RM)
    s.text(212, 92, '17', 'f26 live', maxx=RM)
    s.text(212, 114, 'DECO MIN', 'f11 dim', maxx=RM)
    s.text(212, 142, '24.5', 'f26 live', maxx=RM)
    s.text(LM, 124, 'STOPS AS THE WIRE SENDS THEM', 'f11 dim', maxx=208)
    s.text(LM, 140, '6 m FOR 4.5 MIN · 6|4.5', 'f13 ink', maxx=205)
    s.text(LM, 158, '3 m FOR 20.0 MIN · 3|20.0', 'f13 ink', maxx=205)
    s.text(212, 158, 'CNS 12.3 %', 'f11 ink', maxx=RM)
    s.gauge(212, 162, 68, 6, 0.123, 'ink')
    reply(s, 'HANDSET · DECO SENT · NO OK', kind='dim')
    dock(s, 'PLAN')


A.append(('deco-detail', 'DECO DETAIL (PLAN tab)',
          'DECO -> D,17,24.5,6.00,6|4.5,3|20.0,12.3 | D, arrives at 0.5 Hz · '
          'no OK reply',
          'DIVE HUD', 'deco picture', 'D, 0.5 Hz',
          'DECO has no OK: the band says HANDSET · DECO SENT · NO OK, and '
          'stop pairs are printed exactly as the wire sends them.',
          draw_deco_detail))


def draw_alarm_ppo2_low(s):
    status(s, 'AUTO', T_OK_BATT)
    cond(s, 'crit', 'CRITICAL · ppO2 LOW', 'BIT 0')
    hud_body(s, '4.20', 'live', 'MEASURED · MS5837', '0.183', 'live',
             'VOTED · SP 0.700', '0.00', '11', 'live', '6.2', 'ink', 0.062,
             'ACK SILENCES BUZZER · BIT STAYS SET')
    reply(s, 'CTRL · OK', hint='ACK = RED SOFTKEY')
    dock(s, 'DIVE', slot={'label': 'ACK', 'style': 'ack'})


A.append(('alarm-ppo2-low', 'ALARM · CRITICAL ppO2 LOW (bit 0)',
          'T,4.20,0.183,0.181,0.185,0.183,0.700,AUTO,FLAGS0x01,3.92 | '
          'E,742,1,0 | D,11,0.0,0.00,6.2 | TIME,1795523937,1,0',
          'ALARM & LINK', 'FLAGS0x01', 'T, 2 Hz',
          'One tap on the red softkey from any screen. The band is above the '
          'heroes, never over them.', draw_alarm_ppo2_low))


def draw_alarm_sensor_fail(s):
    status(s, 'AUTO', T_OK_BATT)
    cond(s, 'crit', 'CRITICAL · SENSOR FAILURE')
    hud_body(s, '12.10', 'live', 'MEASURED · MS5837', '0.698', 'held',
             'HELD · FLAGS BIT 3', '5.50', '22', 'live', '9.1', 'ink', 0.091,
             ('CELL 1 OUT OF VOTE', 'BIT 3 AGGREGATES'))
    reply(s, 'CTRL · OK', hint='ACK = RED SOFTKEY')
    dock(s, 'DIVE', slot={'label': 'ACK', 'style': 'ack'})


A.append(('alarm-sensor-fail', 'ALARM · CRITICAL sensor class (bit 3)',
          'T,12.10,0.698,0.000,0.701,0.699,0.700,AUTO,FLAGS0x08,3.92 | '
          'E,812,1,3 | E,810,5,0 | D,22,9.0,5.50,5|9.0,9.1',
          'ALARM & LINK', 'FLAGS0x08', 'T, 2 Hz',
          'Bit 3 aggregates sensor, valve and hypoxia; the screen says there '
          'is no split to invent. FLAGS0x08 on the wire.',
          draw_alarm_sensor_fail))


def draw_alarm_cns_high(s):
    status(s, 'AUTO', T_OK_BATT)
    cond(s, 'warn', 'WARNING · CNS OVER LIMIT', 'BIT 7')
    hud_body(s, '21.40', 'live', 'MEASURED · MS5837', '0.842', 'live',
             'VOTED · SP 0.800', '5.50', '9', 'live', '96.4', 'warn', 0.964,
             'NO ACK FOR A WARNING · LIMIT 80 %')
    reply(s, 'CTRL · D,9,38.0,5.50,5|3.0,96.4')
    dock(s, 'DIVE')


A.append(('alarm-cns-high', 'ALARM · WARNING CNS high (bit 7)',
          'T,21.40,0.842,0.838,0.845,0.841,0.800,AUTO,FLAGS0x80,3.92 | '
          'D,9,38.0,5.50,5|3.0,96.4 | TIME,1795523937,1,0',
          'ALARM & LINK', 'FLAGS0x80', 'T, 2 Hz · D, 0.5 Hz',
          'Amber, not red: the controller raises CNS_HIGH as a WARNING. '
          'Warning-only panels get no ACK softkey because ACK silences '
          'nothing (alarms.cpp suppresses only CRITICAL).',
          draw_alarm_cns_high))


def draw_alarm_warn_batt(s):
    status(s, 'AUTO', '3.58 V', batt_cls='warn')
    cond(s, 'warn', 'WARNING · BATTERY', 'BIT 4')
    hud_body(s, '9.80', 'live', 'MEASURED · MS5837', '0.692', 'live',
             'VOTED · SP 0.700', '6.00', '18', 'live', '14.8', 'ink', 0.148,
             'GATE 3.65 V · READING ~+0.25 V OPTIMISTIC')
    reply(s, 'CTRL · T,9.80,…,FLAGS0x10,3.58', kind='warn')
    dock(s, 'DIVE')


A.append(('alarm-warn-batt', 'ALARM · WARNING battery (bit 4)',
          'T,9.80,0.692,0.689,0.695,0.692,0.700,AUTO,FLAGS0x10,3.58 | '
          'D,18,24.5,6.00,6|4.5,3|20.0,14.8 | TIME,1795523937,1,0',
          'ALARM & LINK', 'FLAGS0x10', 'T, 2 Hz',
          '3.58 V against the VBAT_MIN 3.65 gate. The design says out loud '
          'that the reading is ~+0.25 V optimistic (docs §8) and never '
          'subtracts it client-side.', draw_alarm_warn_batt))


def draw_alarm_warn_clamp(s):
    status(s, 'AUTO', T_OK_BATT)
    cond(s, 'warn', 'WARNING · SETPOINT CLAMP')
    hud_body(s, '12.30', 'live', 'MEASURED · MS5837', '0.900', 'live',
             'CLAMPED · SP 0.900', '6.50', '14', 'live', '31.0', 'ink', 0.31,
             ('CELL 3 FAIL CAPPED SP', 'LIFT ON CELLS SCREEN'))
    reply(s, 'CTRL · PROOF,5,004,004,2', kind='warn', hint='BIT 5')
    dock(s, 'DIVE')


A.append(('alarm-warn-clamp', 'ALARM · WARNING setpoint clamp (bit 5)',
          'T,12.30,0.900,0.895,0.902,0.899,0.900,AUTO,FLAGS0x20,3.92 | '
          'GET PROOF -> PROOF,5,004,004,2 | E,318,11,0 | '
          'D,14,23.0,6.50,6|3.0,5|20.0,31.0',
          'ALARM & LINK', 'FLAGS0x20', 'T, 2 Hz',
          'Says what capped the setpoint (cellproof FAIL, cell 3) and where '
          'the OVERRIDE action lives.', draw_alarm_warn_clamp))


def draw_link_lost(s):
    status(s, 'AUTO', '3.92 V', batt_cls='held', clock='12:38', link_ok=False)
    cond(s, 'crit', 'CRITICAL · LINK LOST', 'NO TAP DISMISSES IT')
    s.text(LM, 92, 'LINK LOST', 'f44 crit')
    s.text(LM, 112, 'NOTHING ARRIVING FOR 4 s', 'f13 held')
    s.text(LM, 132, 'LAST T, 18.35 m · AUTO', 'f13 held')
    s.text(LM, 150, 'DEPTH AND ppO2: HELD', 'f13 held')
    s.text(LM, 168, 'HOLD A SAFE DEPTH NOW', 'f13s ink')
    reply(s, 'HANDSET · NO LINE 4 s', kind='crit')
    s.rect(0, 192, W, 48, 'panel')
    s.line(0, 192.5, W, 192.5, 'line')
    s.text(LM, 212, 'DOCK HIDDEN · A TAP CANNOT REACH', 'f11 dim')
    s.text(LM, 228, 'A SILENT CONTROLLER', 'f11 dim')


A.append(('link-lost', 'LINK LOST · silence > 3 s',
          'no line arriving · kLinkTimeoutMs 3000 · last T, was 4 s ago: '
          'T,18.35,0.712,0.708,0.715,0.711,0.700,AUTO,FLAGS0x00,3.92',
          'ALARM & LINK', 'no line > 3 s', 'immediate',
          'The dock is hidden: every command would be a tap that lands '
          'nowhere. It leaves only when the link returns.', draw_link_lost))


def draw_safe_mode(s):
    status(s, 'SAFE', T_OK_BATT)
    cond(s, 'crit', 'SAFE MODE · CONTROL OFF')
    hud_body(s, '0.00', 'live', 'MEASURED · MS5837', '0.219', 'live',
             'VOTED · SP 0.400', '—', '—', 'held', '—', 'held', 0.0,
             ('NO DECO PICTURE', 'CONTROL OFF'), 'held')
    reply(s, 'CTRL · ERR safe mode', kind='crit',
          hint='SOFTKEY = RESTART', hint_cls='warn')
    dock(s, 'DIVE', slot={'label': 'RESTART', 'style': 'restart'})


A.append(('safe-mode', 'SAFE MODE (T, mode field)',
          'T,0.00,0.219,0.219,0.219,0.219,0.400,SAFE,FLAGS0x08,3.92 | '
          'DECO / GET D -> ERR no deco picture: control not running | '
          'TIME,1795523937,1,0',
          'ALARM & LINK', 'SAFE, FLAGS0x08', 'T, 2 Hz',
          'The softkey is labelled RESTART, never ACK: in SAFE, ACK means '
          'reboot. The deco band says NO PICTURE instead of plausible '
          'zeros. Restart opens a confirm first.', draw_safe_mode))
