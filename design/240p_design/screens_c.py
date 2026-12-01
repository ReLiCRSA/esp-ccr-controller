"""screens_c.py — SETUP tab: destinations, commands, settings editors, system,
log, refusals, unknown states. 17 screens.
"""
from bld import (Screen, status, cond, reply, dock, rail, list_row,
                 big_target, TOKENS, LM, RM, ROW_W, ROW_W_R,
                 BODY_TOP, W)

C = []


def head(s, mode, title, right=None, batt='3.92 V'):
    status(s, mode, batt)
    cond(s, 'title', title, right)


def draw_setup_list(s):
    head(s, 'STANDBY', 'SETUP', '3 DESTINATIONS')
    rail(s, 2, 3, 0)
    list_row(s, BODY_TOP, 'SETTINGS', '36 KEYS FROM GET SCHEMA',
             right='8 GROUPS')
    list_row(s, BODY_TOP + 48, 'SYSTEM', 'DEPTH SOURCE · RADIO · CLOCK',
             right='READ-ONLY')
    list_row(s, BODY_TOP + 96, 'DIVE LOG', 'LOG LIST · 10 SLOTS',
             right='', peek=True)
    reply(s, 'CTRL · OK', hint='ROW 3 IS CUT · SCROLLS')
    dock(s, 'SETUP')


C.append(('setup-list', 'SETUP tab — the three destinations',
          'GET SCHEMA -> 36 × K lines | GET DS | LOG LIST',
          'SETUP', 'setup list', 'on demand',
          'SETTINGS, SYSTEM and DIVE LOG sit at 48 px pitch; the third row '
          'is deliberately cut by the reply band to show it scrolls.',
          draw_setup_list))


def draw_cmd_menu(s):
    head(s, 'AUTO', 'COMMANDS · MID-DIVE')
    rail(s, 3, 6, 0)
    list_row(s, BODY_TOP, 'AUTO', 'ANSWER: OK AUTO', right='NOW',
             right_cls='live')
    list_row(s, BODY_TOP + 48, 'MANUAL', 'ANSWER: OK MANUAL')
    list_row(s, BODY_TOP + 96, 'DIVE END', 'ARMS FIRST · ONE FILE',
             peek=True)
    reply(s, 'CTRL · ERR wifi locked in dive', kind='crit')
    dock(s, 'CMD')


C.append(('cmd-menu', 'CMD softkey — commands, mid-dive',
          'CAL AIR -> ERR cal locked in dive | WIFI ON -> ERR wifi locked '
          'in dive | CHECK -> ERR dive active | rows 4..6: WIFI ON, CAL AIR, '
          'CHECK (locked, greyed, still pressable)',
          'COMMANDS', 'mid-dive command list', 'on demand',
          'Locked commands are greyed, never hidden — pressing one produces '
          'the controller’s real ERR. Retired commands (PULSE) do not exist '
          'on this panel at all.', draw_cmd_menu))


def draw_confirm_dive_start(s):
    head(s, 'STANDBY', 'DIVE START · ARMED', '4 s LEFT')
    s.text(LM, 66, 'HANDSET · ARMED, NOT SENT', 'f16s held')
    s.text(LM, 84, 'NOTHING ON THE WIRE · TARGET SENDS IT', 'f11 dim',
           maxx=RM)
    big_target(s, LM, 88, 304, 48, 'SEND · DIVE START',
               sub='OK DIVE · OR ERR dive active')
    s.text(LM, 152, 'LEAVING DROPS THE ARM · WINDOW 6 s', 'f11 dim', maxx=RM)
    s.text(LM, 168, 'ALSO TAKES RADIO DOWN · OPENS DIVE FILE', 'f11 dim',
           maxx=RM)
    reply(s, 'HANDSET · ARMED, NOT SENT', kind='dim')
    dock(s, 'CMD', slot={'label': 'CANCEL', 'style': 'act'})


C.append(('confirm-dive-start', 'DIVE START — armed confirm',
          '(nothing sent yet) · the SEND target sends DIVE START -> OK DIVE · '
          'CANCEL is the softkey · answer ERR LOG FAILED: dive unrecorded '
          'would also land here',
          'COMMANDS', 'armed 6 s', 'one-shot',
          'Touch replaces double-ENTER with two distinct targets: ARM was a '
          'row tap, SEND is a 304x48 target, CANCEL is the softkey, and the '
          'window expires without any tap at all.', draw_confirm_dive_start))


def draw_settings_list(s):
    head(s, 'AUTO', 'SETTINGS', 'FROM K, FLAGS BYTE')
    rail(s, 3, 8, 0)
    list_row(s, BODY_TOP, 'SETPOINTS', 'SP1..SP4 · 0.20..1.60 BAR',
             right='SAFETY', right_cls='warn')
    list_row(s, BODY_TOP + 48, 'DECO AND GF', 'GF_LOW GF_HIGH · ASC_RATE',
             right='SAFETY', right_cls='warn')
    list_row(s, BODY_TOP + 96, 'ALARMS', 'ALLO_* · CNS_ALARM',
             right='SAFETY', right_cls='warn', peek=True)
    reply(s, 'CTRL · K,SP1,F,0.200,1.600,3,0.400')
    dock(s, 'SETUP')


C.append(('settings-list', 'SETTINGS — 8 groups',
          'GET SCHEMA -> 36 × K,<key>,<T>,<min>,<max>,<flags>,<default>',
          'SETTINGS', 'group list', 'on demand',
          'The group list is built from the flags byte of each K, line, not '
          'from a hard-coded table; SAFETY chips come from flag bit 1.',
          draw_settings_list))


def draw_settings_group(s):
    head(s, 'AUTO', 'SETPOINTS', '4 LOCKED NOW')
    rail(s, 3, 4, 0)
    list_row(s, BODY_TOP, 'SP1  0.400', 'F 0.200..1.600 · STEP 0.05',
             right='LOCKED', locked=True)
    list_row(s, BODY_TOP + 48, 'SP2  0.700', 'F 0.200..1.600 · STEP 0.05',
             right='LOCKED', locked=True)
    list_row(s, BODY_TOP + 96, 'SP3  1.000', 'F 0.200..1.600 · TIER 3',
             right='LOCKED', locked=True, peek=True)
    reply(s, 'CTRL · ERR dive locked', kind='crit')
    dock(s, 'SETUP')


C.append(('settings-group', 'SETTINGS — SETPOINTS group, mid-dive',
          'GET SCHEMA -> K,SP1,F,0.200,1.600,3,0.400 | SET SP2=0.750 -> '
          'ERR dive locked | GET * -> SP1=0.400 SP2=0.700 SP3=1.000 SP4=1.300 '
          '· a locked row still sends, and gets the real ERR',
          'SETTINGS', 'group, dive running', 'on demand',
          'Dive-locked keys are greyed with a LOCKED chip and still '
          'pressable: hiding them would deny the key exists.',
          draw_settings_group))


def draw_settings_edit(s):
    head(s, 'STANDBY', 'GF_LOW · U · 10..95', 'DEFAULT 30')
    # stepper: two 64x56 targets either side of the working value
    s.rect(LM, 88, 64, 56, 'panel', stroke='ink')
    s.text(LM + 32, 126, '−', 'f26 ink', anchor='middle')
    s.hit(LM, 88, 64, 56)
    s.text(160, 128, '35', 'f44 live', anchor='middle')
    s.rect(248, 88, 64, 56, 'panel', stroke='ink')
    s.text(280, 126, '+', 'f26 ink', anchor='middle')
    s.hit(248, 88, 64, 56)
    s.text(LM, 156, 'STEP 1 · HOLD REPEATS · ENDS REACHABLE', 'f11 dim',
           maxx=RM)
    s.text(LM, 168, 'WILL SEND: SET GF_LOW=35', 'f13 ink', maxx=RM)
    reply(s, 'CTRL · OK SAFETY', hint='SEND = SOFTKEY')
    dock(s, 'SETUP', slot={'label': 'SEND', 'style': 'act'})


C.append(('settings-edit', 'SETTINGS — numeric editor (GF_LOW)',
          'GET SCHEMA -> K,GF_LOW,U,10,95,2,30 | SET GF_LOW=35 -> OK SAFETY',
          'SETTINGS', 'editor', 'one-shot write',
          'A stepper replaces UP/DOWN: 64x56 − and + targets, hold-to-repeat, '
          'the exact line it will send printed below the value, and the '
          'write is the labelled softkey, never a stray tap.',
          draw_settings_edit))


def draw_settings_bool(s):
    head(s, 'STANDBY', 'CELLPROOF_EN · B', 'DEFAULT ON')
    s.rect(LM, 88, 304, 56, 'panel', stroke='ink')
    s.text(LM + 12, 110, 'CELLPROOF_EN', 'f13 ink', maxx=200)
    s.text(LM + 12, 130, 'TAP ROW TO TOGGLE', 'f11 dim', maxx=200)
    s.text(300, 124, 'ON', 'f26 ink', anchor='end', minx=210)
    s.hit(LM, 88, 304, 56)
    s.text(LM, 162, 'WILL SEND: SET CELLPROOF_EN=ON', 'f13 ink', maxx=RM)
    reply(s, 'CTRL · CELLPROOF_EN=ON', hint='SEND = SOFTKEY')
    dock(s, 'SETUP', slot={'label': 'SEND', 'style': 'act'})


C.append(('settings-bool', 'SETTINGS — bool editor (CELLPROOF_EN)',
          'GET SCHEMA -> K,CELLPROOF_EN,B,ON | GET CELLPROOF_EN -> '
          'CELLPROOF_EN=ON',
          'SETTINGS', 'bool toggle', 'one-shot write',
          'One 304x56 target: the row IS the toggle. LVGL maps it to a '
          'switch with the full row as the hit area.', draw_settings_bool))


def draw_settings_string(s):
    head(s, 'STANDBY', 'AP_SSID · AP_PASS', 'NOT EDITED HERE')
    s.text(LM, 70, 'AP_SSID=ESP-CCR', 'f16 ink')
    s.text(LM, 90, 'K,AP_SSID,S,1,16,1,ESP-CCR · LIMITS 1..16', 'f11 dim',
           maxx=RM)
    s.text(LM, 116, 'AP_PASS · VALUE NOT ECHOED', 'f13 held', maxx=RM)
    s.text(LM, 136, 'NO BUSINESS ON A SCREEN ON AN OPEN DECK', 'f11 dim',
           maxx=RM)
    s.text(LM, 160, 'EDITING · NOT ON HANDSET · ON WEB', 'f13s ink', maxx=RM)
    reply(s, 'CTRL · AP_SSID=ESP-CCR')
    dock(s, 'SETUP')


C.append(('settings-string', 'SETTINGS — string keys, read-only',
          'GET SCHEMA -> K,AP_SSID,S,1,16,1,ESP-CCR | GET AP_SSID -> '
          'AP_SSID=ESP-CCR',
          'SETTINGS', 'string, read-only', 'on demand',
          'Touch does not rescue the on-screen keyboard: gloves on resistive '
          'touch over a 320 px panel is how you get a network you cannot '
          'join. The web owns both keys; AP_PASS is not echoed at all.',
          draw_settings_string))


def draw_system(s):
    head(s, 'AUTO', 'SYSTEM', 'POLL ~10 s')
    rows = [
        ('DEPTH SOURCE', 'MS5837-30BA @0x76', 'live'),
        ('USING IT', 'YES · AGE 0 s', 'live'),
        ('RADIO', 'AP UP · STATIONS 2', 'live'),
        ('IDLE RULE', 'DOWN IN 512 s · MIN 10', 'dim'),
        ('CLOCK', '12:38 UTC · SET · AGE 0 s', 'live'),
        ('HEAP', '96412 free · 88104 floor', 'ink'),
    ]
    for i, (a, b, c) in enumerate(rows):
        y = 62 + i * 18
        s.text(LM, y, a, 'f11 dim', maxx=100)
        s.text(RM, y, b, f'f13 {c}', anchor='end', minx=110)
    s.text(LM, 168, 'DRIVER TEXT IS DISPLAYED, NOT SWITCHED ON', 'f11 held',
           maxx=RM)
    reply(s, 'CTRL · DS,1,1,1,0,MS5837-30BA @0x76')
    dock(s, 'SETUP')


C.append(('system', 'SYSTEM — sources, radio, clock, heap',
          'GET DS -> DS,1,1,1,0,MS5837-30BA @0x76 | GET WIFI -> WIFI,1,0,512,2 '
          '| GET TIME -> TIME,1795523937,1,0 | GET HEAP -> HEAP,96412,88104,'
          '61200,0,0',
          'SYSTEM', 'system screen', 'DS/WIFI ~10 s',
          'HEAP is a surface diagnostic, kept small and last: the diver’s '
          'question is why a download failed, not the free-byte plot.',
          draw_system))


def draw_system_held_depth(s):
    head(s, 'DEPTH SOURCE', 'LOCKED ≠ USED')
    s.text(LM, 70, 'METRES HELD · NOT MEASURED', 'f16s warn')
    s.text(LM, 100, 'LOCKED 1 · USED 0 · HEALTHY 1 · AGE 12 s', 'f13 ink',
           maxx=RM)
    s.text(LM, 122, 'CHIP: LPS28DFW @0x5D', 'f13 ink', maxx=RM)
    s.text(LM, 144, 'ONLY USED SAYS IF METRES ARE LIVE', 'f11 dim', maxx=RM)
    s.text(LM, 160, 'HUD SHOWS LAST GOOD VALUE WITH AGE', 'f11 dim', maxx=RM)
    reply(s, 'CTRL · DS,1,0,1,12,LPS28DFW @0x5D')
    dock(s, 'SETUP')


C.append(('system-held-depth', 'SYSTEM — depth source owns the slot, unused',
          'GET DS -> DS,1,0,1,12,LPS28DFW @0x5D',
          'SYSTEM', 'DS locked=1 used=0', '~10 s',
          'locked=1 healthy=1 used=0 is the trap this whole command exists '
          'for: plausible metres on T, with nothing measuring behind them.',
          draw_system_held_depth))


def draw_system_radio(s):
    head(s, 'AUTO', 'RADIO POLICY', 'GET WIFI POLLED')
    s.text(LM, 70, 'AP DOWN · HELD BY DEPTH', 'f16s warn')
    s.text(LM, 96, 'INTENT (TYPED) ON · WRITE ANSWERED OK', 'f13 ink',
           maxx=RM)
    s.text(LM, 118, 'ON 0 · HELD_BY 3 · IDLE 0 · STN 0', 'f13 ink', maxx=RM)
    s.text(LM, 140, 'ON IS NOT WHAT YOU TYPED · 3 = RECEIPT', 'f11 dim',
           maxx=RM)
    s.text(LM, 156, 'BACK BELOW 1.0 m AFTER 60 s SHALLOW', 'f11 dim', maxx=RM)
    reply(s, 'CTRL · WIFI,0,3,0,0', hint='WIFI ON = SOFTKEY')
    dock(s, 'SETUP', slot={'label': 'WIFI ON', 'style': 'act'})


C.append(('system-radio-held', 'SYSTEM — intent on, radio actually down',
          'WIFI ON -> OK | GET WIFI -> WIFI,0,3,0,0',
          'SYSTEM', 'WIFI on=0 held_by=3', '~10 s',
          'The band carries the polled line, not the older OK from the '
          'write: intent is not the radio.', draw_system_radio))


def draw_clock_unset(s):
    head(s, 'STANDBY', 'CLOCK', 'NO RTC ON BOARD')
    s.text(LM, 96, 'NO CLOCK', 'f44 held')
    s.text(LM, 118, 'EPOCH 0 · NOT 1970 · NEVER SET', 'f13 held', maxx=RM)
    s.text(LM, 140, 'UNDATED DIVES STILL GET LOGGED', 'f13 ink', maxx=RM)
    s.text(LM, 162, 'SET IT ON THE WEB AFTER EVERY POWER-UP', 'f11 dim',
           maxx=RM)
    reply(s, 'CTRL · TIME,0,0,0', hint='UNDATED IS HONEST')
    dock(s, 'SETUP')


C.append(('clock-unset', 'CLOCK — epoch 0',
          'GET TIME -> TIME,0,0,0',
          'SYSTEM', 'TIME source 0', 'on demand',
          'Epoch 0 is no clock, not 1 January 1970. The screen says the '
          'consequence (undated dives) and where the fix lives (web).',
          draw_clock_unset))


def draw_log_list(s):
    head(s, 'STANDBY', 'DIVE LOG', '10 SLOTS')
    rail(s, 3, 10, 0)
    list_row(s, BODY_TOP, 'SLOT 3 · DIVE 7', '2026-11-24 12:38 UTC',
             right='NEWEST', right_cls='live')
    list_row(s, BODY_TOP + 48, 'SLOT 2 · SEQ 0', '2026-11-23 UTC · SEQ 0',
             right='OLD', right_cls='held')
    list_row(s, BODY_TOP + 96, 'SLOT 1 · DIVE 4', 'NO DATE · EPOCH 0',
             right='UNDATED', right_cls='held', peek=True)
    reply(s, 'CTRL · L,1,0,4', hint='SEQ DESC · NO-SEQ LAST')
    dock(s, 'SETUP')


C.append(('log-list', 'DIVE LOG — directory',
          'LOG LIST -> OK · L,3,1795523937,7 | L,2,1795437100,0 | L,1,0,4 · '
          'rows sort by seq descending, no-seq rows last',
          'SYSTEM', 'directory', 'on demand',
          'The footer states the sort in words: seq descending, no-seq rows '
          'last. A directory whose order is unexplained invites a diver to '
          'read the top row as the newest dive.', draw_log_list))


def draw_dive_summary(s):
    head(s, 'STANDBY', 'DIVE 7 · SLOT 3', 'M, TOTALS')
    rows = [
        ('MAX DEPTH', '34.10 m · CM FIELD 3410', 'ink'),
        ('DURATION', '30 min 42 s (1842 s)', 'ink'),
        ('ppO2 RANGE', '0.196 .. 1.320', 'ink'),
        ('CNS PEAK', '64 %', 'ink'),
        ('PULSES', '412 · SNAPS 1290 · EV 38', 'ink'),
        ('PLAN IT RAN', 'GF 30/85 · SP .400..1.300', 'ink'),
    ]
    for i, (a, b, c) in enumerate(rows):
        y = 62 + i * 18
        s.text(LM, y, a, 'f11 dim', maxx=110)
        s.text(RM, y, b, f'f13 {c}', anchor='end', minx=120)
    s.text(LM, 164, 'NO DEPTH GRAPH · 320 px IS DECORATION', 'f11 dim',
           maxx=RM)
    reply(s, 'CTRL · M,1842,3410,0.196,1.320,…')
    dock(s, 'SETUP')


C.append(('dive-summary', 'DIVE LOG — one dive',
          'LOG EXPORT 3 -> DIVE,3,1795523937,3,3,2026-11-24T12:38:57Z | '
          'M,1842,3410,0.196,1.320,412,64,1290,38,30,85,0.400,0.700,1.000,1.300',
          'SYSTEM', 'one dive', 'on demand',
          '0.196 and 64 % sit in ink, not amber: above LOW_BAR, under '
          'CNS_ALARM — the machine raised no alarm, so neither does colour. '
          'The cm-to-m conversion is named beside the number.',
          draw_dive_summary))


def draw_reply_err_predive(s):
    head(s, 'STANDBY', 'REFUSAL', 'AUTO REFUSED')
    s.text(LM, 84, 'AUTO REFUSED', 'f26 crit')
    s.text(LM, 106, 'PRE-DIVE NOT PASSED THIS POWER-UP', 'f11 dim', maxx=RM)
    big_target(s, LM, 116, 304, 48, 'RUN PRE-DIVE',
               sub='SENDS CHECK · OK OR ERR dive active')
    reply(s, 'CTRL · ERR predive required', kind='crit',
          hint='SOFTKEY: RUN')
    dock(s, 'CMD')


C.append(('reply-err-predive', 'REFUSAL — ERR predive required',
          'AUTO -> ERR predive required',
          'REFUSALS', 'ERR refusal', 'one-shot',
          'The refusal is shown at the eye line AND verbatim in the reply '
          'band. Red is right here: this is a refusal of something the '
          'diver could otherwise do, once the check passes.',
          draw_reply_err_predive))


def draw_reply_err_locked(s):
    head(s, 'AUTO', 'REFUSAL', 'SP2 REFUSED')
    s.text(LM, 84, 'SP2 UNCHANGED', 'f26 crit')
    s.text(LM, 108, 'READ BACK: GET SP2 -> SP2=0.700', 'f13 ink', maxx=RM)
    s.text(LM, 130, 'THE ERR SAYS WHAT THE ROUTER SAID', 'f11 dim', maxx=RM)
    s.text(LM, 150, 'WRITABLE NOW: GF_LOW · GF_HIGH · ASC_RATE', 'f11 dim',
           maxx=RM)
    reply(s, 'CTRL · ERR dive locked', kind='crit', hint='VALUE UNCHANGED')
    dock(s, 'SETUP')


C.append(('reply-err-dive-locked', 'REFUSAL — ERR dive locked',
          'SET SP2=0.750 -> ERR dive locked | GET SCHEMA -> K,SP2,F,0.200,'
          '1.600,3,0.400 | GET SP2 -> SP2=0.700',
          'REFUSALS', 'ERR dive locked', 'one-shot',
          'Says the value did not move, proves it with the read-back, and '
          'names a key that can be written while the dive runs.',
          draw_reply_err_locked))


def draw_unknown_states(s):
    head(s, 'AUTO', 'UNKNOWN STATE', 'NEWER CONTROLLER')
    rows = [
        'CALAIR,7 — UNKNOWN CODE',
        'WIFI,0,9 — UNKNOWN HELD_BY',
        'E,127,99,1 — UNKNOWN EVENT ID',
        'K,NEWKEY,Z — UNKNOWN TYPE',
    ]
    for i, r in enumerate(rows):
        s.text(LM, 66 + i * 20, r, 'f13 held', maxx=RM)
    s.text(LM, 146, 'ERR unknown key = CANNOT SAY, NOT none', 'f11 held',
           maxx=RM)
    s.text(LM, 166, 'NEVER 0 · NEVER OK · NEVER A TICK', 'f13s ink', maxx=RM)
    reply(s, 'CTRL · ERR unknown key', kind='held', hint='APPEND-ONLY IDS')
    dock(s, 'CMD')


C.append(('unknown-states', 'UNKNOWN STATES — a newer controller',
          'GET CALAIR -> CALAIR,7,3,0,0,0,0,0,0 | GET WIFI -> WIFI,0,9,0,0 | '
          'E,127,99,1 | GET SCHEMA -> K,NEWKEY,Z,0,1,0,0 | GET DS -> '
          'ERR unknown key',
          'REFUSALS', 'unknown ids/codes', 'any',
          'One rendering for every unrecognised code: held grey beside the '
          'literal words UNKNOWN. Codes and ids append; a client that does '
          'not know one says so, and invents nothing.', draw_unknown_states))
