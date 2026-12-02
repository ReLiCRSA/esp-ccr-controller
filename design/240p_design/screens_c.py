"""screens_c.py — the MENU hub and what hangs off it: commands, confirms,
settings editors, system, log, refusals, unknown states. 17 screens.

MENU is the hub (ENTER from the HUD). It replaced the four touch tabs: with
UP/DOWN/ENTER/BACK and no LEFT/RIGHT, a tab strip is a mode switch nobody
wants to fumble with gloves; a one-level menu tree with an explicit BACK
edge is the old panel's proven shape plus the escape key.
"""
from bld import (Screen, status, cond, reply, keymap, action, track, row,
                 TOKENS, LM, RM, ROW_W, ROW_W_R, BODY_TOP, W)

C = []  # (sid, title, desc, group, state, cadence, path, note, draw)


def head(s, mode, title, right=None, batt='3.92 V'):
    status(s, mode, batt)
    cond(s, 'title', title, right)


def draw_menu(s):
    head(s, 'AUTO', 'MENU · HUB', 'CURSOR REMEMBERS ITS ROW')
    row(s, BODY_TOP, 'SURFACE CHECKS', 'PRE-DIVE · CALS · CELLS · PROOF',
        right='5 ROWS', sel=True)
    row(s, BODY_TOP + 26, 'SETTINGS', '8 GROUPS FROM GET SCHEMA',
        right='SAFETY', right_cls='warn')
    row(s, BODY_TOP + 52, 'DIVE LOG', '10 SLOTS · CLOSED DIVES', right='LIST')
    row(s, BODY_TOP + 78, 'SYSTEM', 'DS · RADIO · CLOCK · HEAP',
        right='READ-ONLY')
    row(s, BODY_TOP + 104, 'COMMANDS', 'MODES · DIVE START / END · WIFI',
        right='ALSO: UP')
    row(s, BODY_TOP + 130, 'DECO PICTURE', 'CEILING · NDL · STOPS · CNS',
        right='ALSO: DOWN')
    reply(s, 'CTRL · OK AUTO', hint='UP/DOWN · ENTER · BACK')


C.append(('menu', 'MENU — the hub (ENTER from HUD)',
          'a handset-side list; its only controller line is whatever was '
          'replied last · groups mirror GET SCHEMA sections',
          'MENU', 'menu hub', 'on demand', 'ENTER (1)',
          'The touch design had four tabs; tabs need LEFT/RIGHT or a mode '
          'to cycle them. Four buttons say: hub list, cursor, BACK. The two '
          'most-used destinations (deco, commands) keep one-press shortcuts '
          'from the HUD, exactly where the old 3-button panel put them.',
          draw_menu))


def draw_cmd_menu(s):
    head(s, 'AUTO', 'MENU · COMMANDS', 'OFFERED BY STATE')
    row(s, BODY_TOP, 'AUTO', 'CURRENT MODE · ANSWER: OK AUTO',
        right='NOW', right_cls='live')
    row(s, BODY_TOP + 26, 'MANUAL', 'SEND: MANUAL · ANSWER: OK MANUAL')
    row(s, BODY_TOP + 52, 'DIVE END', 'ARMS FIRST · CLOSES THE DIVE FILE',
        right='CONFIRM', right_cls='warn')
    row(s, BODY_TOP + 78, 'WIFI ON', 'ANSWER: OK · POLICY DECIDES', right='LOCKED', locked=True, sel=True)
    row(s, BODY_TOP + 104, 'CAL AIR', 'LOCKED WHILE THE DIVE RUNS',
        right='LOCKED', locked=True)
    row(s, BODY_TOP + 130, 'CHECK', 'ERR dive active IF A DIVE RUNS',
        right='LOCKED', locked=True)
    reply(s, 'CTRL · ERR wifi locked in dive', kind='crit')


C.append(('cmd-menu', 'COMMANDS — submenu, mid-dive',
          'CAL AIR -> ERR cal locked in dive | WIFI ON -> ERR wifi locked '
          'in dive | CHECK -> ERR dive active',
          'COMMANDS', 'mid-dive command list', 'on demand', 'UP (1)',
          'Locked commands are greyed, never hidden — the cursor can sit on '
          'one, ENTER still sends, and the controller’s real ERR comes back '
          'in the reply band. Retired commands (PULSE) do not exist on this '
          'panel at all.', draw_cmd_menu))


def draw_confirm_dive_start(s):
    head(s, 'STANDBY', 'DIVE START · ARMED', '4 s OF 6 s')
    s.text(LM, 66, 'HANDSET · ARMED, NOT SENT', 'f16s held')
    s.text(LM, 84, 'NOTHING IS ON THE WIRE · THE STRIP SENDS IT', 'f11 dim',
           maxx=RM)
    action(s, 96, 'SEND DIVE START · ENTER',
           sub='ANSWER: OK DIVE · OR THE REAL ERR')
    s.text(LM, 140, 'BACK = CANCEL · THE ARM DROPS', 'f13s ink', maxx=RM)
    s.text(LM, 158, 'LEAVING OR THE TIMER DROPS THE ARM TOO', 'f11 dim',
           maxx=RM)
    s.text(LM, 178, 'ALSO TAKES RADIO DOWN · OPENS DIVE FILE', 'f11 dim',
           maxx=RM)
    reply(s, 'HANDSET · ARMED, NOT SENT', kind='dim')


C.append(('confirm-dive-start', 'DIVE START — armed confirm',
          '(nothing sent yet) · ENTER on the strip sends DIVE START -> '
          'OK DIVE · BACK cancels · the 6 s window expires on its own',
          'COMMANDS', 'armed 6 s', 'one-shot', 'UP › ENTER › ENTER (3)',
          'This is where BACK pays for itself: the old 3-button confirm had '
          'no cancel — you either double-ENTERed or waited out the timer. '
          'ARMED + focused SEND strip + BACK = CANCEL gives three distinct '
          'outcomes and an escape on every one.', draw_confirm_dive_start))


def draw_settings_list(s):
    head(s, 'AUTO', 'MENU · SETTINGS', '8 GROUPS · 6 SHOWN')
    track(s, 6, 8, 0)
    row(s, BODY_TOP, 'SETPOINTS', 'SP1..SP4 · 0.20..1.60 BAR',
        right='SAFETY', right_cls='warn', w=ROW_W_R, sel=True)
    row(s, BODY_TOP + 26, 'DECO AND GF', 'GF_LOW GF_HIGH · ASC_RATE · D1 D2',
        right='SAFETY', right_cls='warn', w=ROW_W_R)
    row(s, BODY_TOP + 52, 'ALARMS', 'ALLO_* · ALARM_CUTOFF · CNS_ALARM',
        right='SAFETY', right_cls='warn', w=ROW_W_R)
    row(s, BODY_TOP + 78, 'CALIBRATION', 'CELL TREND BAND · CELLPROOF_EN',
        right='BENCH', w=ROW_W_R)
    row(s, BODY_TOP + 104, 'NETWORK', 'AP_SSID · AP_PASS · WIFI_IDLE_MIN',
        right='WEB-ONLY', w=ROW_W_R)
    row(s, BODY_TOP + 130, 'THE REST OF THE SCHEMA', 'FROM THE K, FLAGS BYTE', right='2 MORE', w=ROW_W_R)
    reply(s, 'CTRL · K,SP1,F,0.200,1.600,3,0.400')


C.append(('settings-list', 'SETTINGS — groups (scroll by cursor)',
          'GET SCHEMA -> 36 × K,<key>,<T>,<min>,<max>,<flags>,<default>',
          'SETTINGS', 'group list', 'on demand', 'ENTER › DOWN › ENTER (3)',
          'No rail arrows: moving the cursor past the sixth row scrolls the '
          'list by one row — the focused row is never cut by the fold. The '
          'edge track + reply caption carry the position (6 of 8). Groups '
          'come from the K, flags byte, not a hard-coded table.',
          draw_settings_list))


def draw_settings_group(s):
    head(s, 'AUTO', 'SETTINGS · SETPOINTS', '4 LOCKED NOW')
    row(s, BODY_TOP, 'SP1  0.400', 'F 0.200..1.600 · STEP 0.05',
        right='LOCKED', locked=True)
    row(s, BODY_TOP + 26, 'SP2  0.700', 'F 0.200..1.600 · STEP 0.05',
        right='LOCKED', locked=True, sel=True)
    row(s, BODY_TOP + 52, 'SP3  1.000', 'F 0.200..1.600 · TIER 3',
        right='LOCKED', locked=True)
    row(s, BODY_TOP + 78, 'SP4  1.300', 'F 0.200..1.600 · TIER 4',
        right='LOCKED', locked=True)
    keymap(s, LM, 160, 'A LOCKED ROW STILL GETS THE REAL ERR')
    keymap(s, LM, 178, 'THE CURSOR IS NOT REJECTED, ONLY THE WRITE IS')
    reply(s, 'CTRL · ERR dive locked', kind='crit', hint='BACK · SETTINGS')


C.append(('settings-group', 'SETTINGS — SETPOINTS group, mid-dive',
          'GET SCHEMA -> K,SP1,F,0.200,1.600,3,0.400 | SET SP2=0.750 -> '
          'ERR dive locked | GET * -> SP1=0.400 SP2=0.700 SP3=1.000 SP4=1.300 '
          '· the cursor sat on SP2 and ENTER still sent',
          'SETTINGS', 'group, dive running', 'on demand',
          'ENTER › DOWN › ENTER › ENTER (4)',
          'Dive-locked keys are greyed with a LOCKED chip and still '
          'pressable: hiding them would deny the key exists.',
          draw_settings_group))


def draw_settings_edit(s):
    head(s, 'STANDBY', 'GF_LOW · U 10..95', 'DEF 30')
    # focused value control: cursor strip, UP/DOWN change it
    s.sel(LM, 84, 304, 44)
    s.text(LM + 10, 100, 'GF_LOW', 'f11 dim')
    s.text(90, 122, '35', 'f44 live')
    s.text(RM - 10, 100, 'UP / DOWN  ±1', 'f11 dim', anchor='end', minx=160)
    s.text(RM - 10, 118, 'HOLD REPEATS', 'f11 dim', anchor='end', minx=160)
    action(s, 140, 'SEND · ENTER', sub='WILL SEND: SET GF_LOW=35', sel=False)
    keymap(s, LM, 184, 'ENTER MOVES TO SEND · BACK DISCARDS')
    keymap(s, LM, 202, 'NOTHING IS ON THE WIRE UNTIL SEND')
    reply(s, 'CTRL · OK SAFETY', hint='CURSOR ON VALUE')


C.append(('settings-edit', 'SETTINGS — numeric editor (GF_LOW)',
          'GET SCHEMA -> K,GF_LOW,U,10,95,2,30 | SET GF_LOW=35 -> OK SAFETY',
          'SETTINGS', 'editor', 'one-shot write',
          'ENTER › DOWN › ENTER › ENTER › ENTER (5)',
          'UP/DOWN adjust the value (hold to repeat), ENTER moves the '
          'cursor to the SEND strip, BACK discards without sending. The '
          'step is the key’s own last decimal; both endpoints reachable.',
          draw_settings_edit))


def draw_settings_bool(s):
    head(s, 'STANDBY', 'CELLPROOF_EN · B', 'DEF ON')
    s.sel(LM, 84, 304, 36)
    s.text(LM + 10, 102, 'CELLPROOF_EN', 'f13s ink', maxx=200)
    s.text(LM + 10, 116, 'UP / DOWN TOGGLE', 'f11 dim', maxx=200)
    s.text(RM - 10, 112, 'ON', 'f26 ink', anchor='end', minx=210)
    action(s, 132, 'SEND · ENTER', sub='WILL SEND: SET CELLPROOF_EN=ON',
           sel=False)
    keymap(s, LM, 176, 'ENTER MOVES TO SEND · BACK DISCARDS')
    keymap(s, LM, 194, 'A WRITE IS ALWAYS THE LABELLED STRIP')
    reply(s, 'CTRL · CELLPROOF_EN=ON', hint='ON VALUE')


C.append(('settings-bool', 'SETTINGS — bool editor (CELLPROOF_EN)',
          'GET SCHEMA -> K,CELLPROOF_EN,B,ON | GET CELLPROOF_EN -> '
          'CELLPROOF_EN=ON',
          'SETTINGS', 'bool toggle', 'one-shot write',
          'ENTER › DOWN › ENTER › ENTER › ENTER (5)',
          'UP/DOWN flip ON/OFF as the only two steps of a binary key. The '
          'write is still the SEND strip — a browse through settings can '
          'never toggle a safety switch by accident.', draw_settings_bool))


def draw_settings_string(s):
    head(s, 'STANDBY', 'SETTINGS · NETWORK', 'READ-ONLY')
    row(s, BODY_TOP, 'AP_SSID=ESP-CCR', 'K,AP_SSID,S,1,16,1,ESP-CCR · '
        'LIMITS 1..16', sel=True)
    row(s, BODY_TOP + 26, 'AP_PASS', 'VALUE NEVER ECHOED ON ANY SCREEN',
        right='HIDDEN')
    s.text(LM, 124, 'A PASSPHRASE HAS NO BUSINESS ON A PANEL',
           'f11 dim', maxx=RM)
    s.text(LM, 140, 'ON AN OPEN DECK', 'f11 dim', maxx=RM)
    s.text(LM, 156, 'EDITING · NOT ON HANDSET · ON WEB', 'f13s ink', maxx=RM)
    keymap(s, LM, 184, 'UP/DOWN MOVE BETWEEN THE TWO KEYS')
    keymap(s, LM, 202, 'ENTER OPENS NO KEYBOARD · NONE EXISTS')
    reply(s, 'CTRL · AP_SSID=ESP-CCR', hint='BACK · SETTINGS')


C.append(('settings-string', 'SETTINGS — string keys, read-only',
          'GET SCHEMA -> K,AP_SSID,S,1,16,1,ESP-CCR | GET AP_SSID -> '
          'AP_SSID=ESP-CCR',
          'SETTINGS', 'string, read-only', 'on demand',
          'ENTER › DOWN › ENTER › ENTER › DOWN › ENTER (6)',
          'Four sealed buttons and gloves are the end of that argument: no '
          'on-screen keyboard exists on this panel. The cursor reaches the '
          'keys to READ them; the web owns writing them, and AP_PASS is '
          'never echoed at all.', draw_settings_string))


def draw_system(s):
    head(s, 'AUTO', 'MENU · SYSTEM', 'POLL ~10 s')
    rows = [
        ('DEPTH SOURCE', 'MS5837-30BA @0x76', 'live'),
        ('USING IT', 'YES · AGE 0 s', 'live'),
        ('RADIO', 'AP UP · STATIONS 2', 'live'),
        ('IDLE RULE', 'DOWN IN 512 s · MIN 10', 'dim'),
        ('CLOCK', '12:38 UTC · SET · AGE 0 s', 'live'),
        ('HEAP', '96412 free · 88104 floor', 'ink'),
    ]
    for i, (a, b, c) in enumerate(rows):
        y = 66 + i * 18
        s.text(LM, y, a, 'f11 dim', maxx=100)
        s.text(RM, y, b, f'f13 {c}', anchor='end', minx=110)
    keymap(s, LM, 180, 'DRIVER TEXT IS DISPLAYED, NEVER SWITCHED ON')
    keymap(s, LM, 198, 'ONE SCREEN · NO SUBMENU · ALL FROM THE HUB')
    reply(s, 'CTRL · DS,1,1,1,0,MS5837-30BA @0x76')


C.append(('system', 'SYSTEM — sources, radio, clock, heap',
          'GET DS -> DS,1,1,1,0,MS5837-30BA @0x76 | GET WIFI -> WIFI,1,0,512,2 '
          '| GET TIME -> TIME,1795523937,1,0 | GET HEAP -> HEAP,96412,88104,'
          '61200,0,0',
          'SYSTEM', 'system screen', 'DS/WIFI ~10 s',
          'ENTER › DOWN › DOWN › DOWN › ENTER (5)',
          'HEAP is a surface diagnostic, kept small and last: the diver’s '
          'question is why a download failed, not the free-byte plot. The '
          'system screen is its own row in the hub, not a submenu.',
          draw_system))


def draw_system_held_depth(s):
    head(s, 'AUTO', 'SYSTEM · DEPTH SOURCE', 'USED 0')
    s.text(LM, 70, 'METRES HELD · NOT MEASURED', 'f16s warn')
    s.text(LM, 100, 'LOCKED 1 · USED 0 · HEALTHY 1 · AGE 12 s', 'f13 ink',
           maxx=RM)
    s.text(LM, 122, 'CHIP: LPS28DFW @0x5D', 'f13 ink', maxx=RM)
    s.text(LM, 142, 'THE CHIP HOLDS THE SLOT, CLAIMS HEALTH WHILE',
           'f11 dim', maxx=RM)
    s.text(LM, 158, 'ITS READINGS STOP · ONLY USED SAYS WHETHER', 'f11 dim',
           maxx=RM)
    s.text(LM, 176, 'THE HUD METRES: LAST GOOD, WITH THEIR AGE',
           'f11 dim', maxx=RM)
    keymap(s, LM, 200, 'READ-ONLY · EVERY KEY LEADS OUT, NONE UP')
    reply(s, 'CTRL · DS,1,0,1,12,LPS28DFW @0x5D')


C.append(('system-held-depth', 'SYSTEM — depth source owns the slot, unused',
          'GET DS -> DS,1,0,1,12,LPS28DFW @0x5D',
          'SYSTEM', 'DS locked=1 used=0', '~10 s',
          'ENTER › DOWN › DOWN › DOWN › ENTER (5)',
          'locked=1 healthy=1 used=0 is the trap this whole command exists '
          'for: plausible metres on T, with nothing measuring behind them. '
          'This is the same SYSTEM screen in a different polled state — no '
          'extra keystrokes to be in trouble.', draw_system_held_depth))


def draw_system_radio(s):
    head(s, 'AUTO', 'SYSTEM · RADIO POLICY', 'GET WIFI')
    s.text(LM, 68, 'AP DOWN · HELD BY DEPTH', 'f16s warn')
    s.text(LM, 94, 'INTENT (TYPED) ON · WRITE ANSWERED OK', 'f13 ink',
           maxx=RM)
    s.text(LM, 114, 'ON 0 · HELD_BY 3 · IDLE 0 · STATIONS 0', 'f13 ink',
           maxx=RM)
    s.text(LM, 134, 'ON IS NOT WHAT YOU TYPED · 3 IS THE RECEIPT',
           'f11 dim', maxx=RM)
    s.text(LM, 150, 'BACK BELOW 1.0 m AFTER 60 s SHALLOW', 'f11 dim',
           maxx=RM)
    action(s, 166, 'WIFI ON · ENTER', sub='ANSWER: OK · POLICY STILL DECIDES')
    reply(s, 'CTRL · WIFI,0,3,0,0', hint='CURSOR ON ACTION')


C.append(('system-radio-held', 'SYSTEM — intent on, radio actually down',
          'WIFI ON -> OK | GET WIFI -> WIFI,0,3,0,0',
          'SYSTEM', 'WIFI on=0 held_by=3', '~10 s',
          'ENTER › DOWN › DOWN › DOWN › ENTER (5)',
          'The reply band carries the polled line, not the older OK from '
          'the write: intent is not the radio. Re-sending WIFI ON is a '
          'labelled strip, and it will honestly answer OK again.',
          draw_system_radio))


def draw_clock_unset(s):
    head(s, 'STANDBY', 'SYSTEM · CLOCK', 'NO RTC ON BOARD')
    s.text(LM, 90, 'NO CLOCK', 'f44 held')
    s.text(LM, 112, 'EPOCH 0 · NOT 1970 · NEVER SET', 'f13 held', maxx=RM)
    s.text(LM, 134, 'UNDATED DIVES STILL GET LOGGED', 'f13 ink', maxx=RM)
    s.text(LM, 158, 'AN EPOCH NEEDS A KEYBOARD: USE THE WEB',
           'f11 dim', maxx=RM)
    s.text(LM, 174, 'AFTER EVERY POWER-UP', 'f11 dim', maxx=RM)
    keymap(s, LM, 200, 'READ-ONLY · NOTHING HERE CAN WRITE A TIME')
    reply(s, 'CTRL · TIME,0,0,0', hint='UNDATED IS HONEST')


C.append(('clock-unset', 'CLOCK — epoch 0',
          'GET TIME -> TIME,0,0,0',
          'SYSTEM', 'TIME source 0', 'on demand',
          'ENTER › DOWN › DOWN › DOWN › ENTER (5)',
          'Epoch 0 is no clock, not 1 January 1970. The screen says the '
          'consequence (undated dives) and where the fix lives (web). Same '
          'SYSTEM screen, third polled state.', draw_clock_unset))


def draw_log_list(s):
    head(s, 'STANDBY', 'MENU · DIVE LOG', '3 OF 10 SLOTS')
    track(s, 3, 10, 0)
    row(s, BODY_TOP, 'SLOT 3 · DIVE 7', '2026-11-24 12:38 UTC', right='NEWEST', right_cls='live', w=ROW_W_R, sel=True)
    row(s, BODY_TOP + 26, 'SLOT 2 · SEQ 0', '2026-11-23 UTC · SEQ 0', right='OLD', right_cls='held',
        w=ROW_W_R)
    row(s, BODY_TOP + 52, 'SLOT 1 · DIVE 4', 'NO DATE · EPOCH 0 ON THE WIRE',
        right='UNDATED', right_cls='held', w=ROW_W_R)
    keymap(s, LM, 144, 'ENTER ON A ROW OPENS ITS SUMMARY')
    keymap(s, LM, 162, 'UP PAST THE TOP ROW MOVES TO THE LAST ONE')
    reply(s, 'CTRL · L,1,0,4', hint='SEQ DESC · NO-SEQ LAST')


C.append(('log-list', 'DIVE LOG — directory',
          'LOG LIST -> OK · L,3,1795523937,7 | L,2,1795437100,0 | L,1,0,4 · '
          'rows sort by seq descending, no-seq rows last',
          'SYSTEM', 'directory', 'on demand', 'ENTER › DOWN › DOWN › ENTER (4)',
          'The footer states the sort in words. The edge track shows 3 of '
          '10 slots: eight empty slots are stated, not drawn as rows.',
          draw_log_list))


def draw_dive_summary(s):
    head(s, 'STANDBY', 'LOG · SLOT 3 · DIVE 7', 'M, TOTALS')
    rows = [
        ('MAX DEPTH', '34.10 m · CM FIELD 3410', 'ink'),
        ('DURATION', '30 min 42 s (1842 s)', 'ink'),
        ('ppO2 RANGE', '0.196 .. 1.320', 'ink'),
        ('CNS PEAK', '64 %', 'ink'),
        ('PULSES', '412 · SNAP 1290 · EV 38', 'ink'),
        ('PLAN IT RAN', 'GF 30/85 · SP .400 .. 1.300', 'ink'),
    ]
    for i, (a, b, c) in enumerate(rows):
        y = 66 + i * 18
        s.text(LM, y, a, 'f11 dim', maxx=110)
        s.text(RM, y, b, f'f13 {c}', anchor='end', minx=120)
    keymap(s, LM, 180, 'NO DEPTH GRAPH · 320 px IS DECORATION')
    keymap(s, LM, 198, 'ONE DIVE PER SCREEN · BACK TO THE LOG')
    reply(s, 'CTRL · M,1842,3410,0.196,1.320,…')


C.append(('dive-summary', 'DIVE LOG — one dive',
          'LOG EXPORT 3 -> DIVE,3,1795523937,3,3,2026-11-24T12:38:57Z | '
          'M,1842,3410,0.196,1.320,412,64,1290,38,30,85,0.400,0.700,1.000,1.300',
          'SYSTEM', 'one dive', 'on demand', 'ENTER › DOWN › DOWN › ENTER › ENTER (5)',
          '0.196 and 64 % sit in ink, not amber: above LOW_BAR, under '
          'CNS_ALARM — the machine raised no alarm, so neither does colour. '
          'The cm-to-m conversion is named beside the number.',
          draw_dive_summary))


def draw_reply_err_predive(s):
    cond(s, 'crit', 'AUTO REFUSED', 'BACK WORKS NORMALLY')
    status(s, 'STANDBY', '3.92 V')
    s.text(LM, 72, 'NOT A BROKEN PANEL · NOT A BROKEN KEY', 'f13 ink',
           maxx=RM)
    s.text(LM, 94, 'PRE-DIVE HAS NOT PASSED THIS POWER-UP', 'f11 dim',
           maxx=RM)
    s.text(LM, 110, 'NO CLIENT BYPASSES THAT GATE', 'f11 dim', maxx=RM)
    action(s, 132, 'RUN PRE-DIVE · ENTER',
           sub='SENDS CHECK · OK OR THE REAL ERR')
    keymap(s, LM, 190, 'HERE ENTER STILL MEANS THE CURSOR, NOT ACK')
    keymap(s, LM, 208, 'THE DIFFERENCE IS THE BIT: NO CRITICAL BIT SET')
    reply(s, 'CTRL · ERR predive required', kind='crit')


C.append(('reply-err-predive', 'REFUSAL — ERR predive required',
          'AUTO -> ERR predive required',
          'REFUSALS', 'ERR refusal', 'one-shot', 'UP › ENTER › ENTER (3)',
          'Red strip for a refusal (something the diver could otherwise do '
          'was refused) — but no critical bit is set, so ENTER is NOT '
          'rebound to ACK: the refusal screen is the clearest proof that '
          'red-strip and key-rebinding are separate decisions.',
          draw_reply_err_predive))


def draw_reply_err_locked(s):
    cond(s, 'crit', 'WRITE REFUSED', 'SP2 UNCHANGED')
    status(s, 'AUTO', '3.92 V')
    s.text(LM, 72, 'READ IT BACK: GET SP2 -> SP2=0.700', 'f13 ink', maxx=RM)
    s.text(LM, 94, 'THE ERR QUOTES THE ROUTER, NOT A LEAK', 'f11 dim',
           maxx=RM)
    s.text(LM, 122, 'STILL WRITABLE MID-DIVE:', 'f13 ink', maxx=RM)
    s.text(LM, 140, 'GF_LOW 10..95 · GF_HIGH · ASC_RATE', 'f13 live', maxx=RM)
    keymap(s, LM, 176, 'BACK RETURNS TO THE GROUP, CURSOR KEPT')
    keymap(s, LM, 194, 'THE REFUSAL CHANGES NO KEYS · ONLY THE BAND')
    reply(s, 'CTRL · ERR dive locked', kind='crit', hint='BACK · GROUP')


C.append(('reply-err-dive-locked', 'REFUSAL — ERR dive locked',
          'SET SP2=0.750 -> ERR dive locked | GET SCHEMA -> K,SP2,F,0.200,'
          '1.600,3,0.400 | GET SP2 -> SP2=0.700',
          'REFUSALS', 'ERR dive locked', 'one-shot',
          'ENTER › DOWN › ENTER › ENTER › ENTER (5)',
          'Says the value did not move, proves it with the read-back, and '
          'names a key that can be written while the dive runs.',
          draw_reply_err_locked))


def draw_unknown_states(s):
    head(s, 'AUTO', 'UNKNOWN STATE', 'NEWER CONTROLLER')
    rows = [
        'CALAIR,7  —  UNKNOWN CODE',
        'WIFI,0,9  —  UNKNOWN HELD_BY CAUSE',
        'E,127,99,1  —  UNKNOWN EVENT ID',
        'K,NEWKEY,Z  —  UNKNOWN KEY TYPE',
    ]
    for i, r in enumerate(rows):
        s.text(LM, 66 + i * 20, r, 'f13 held', maxx=RM)
    s.text(LM, 148, 'GET DS -> ERR unknown key = CANNOT SAY', 'f11 held',
           maxx=RM)
    s.text(LM, 164, 'NO none IS INVENTED', 'f11 held', maxx=RM)
    s.text(LM, 184, 'NEVER 0 · NEVER OK · NO GREEN TICK', 'f13s ink',
           maxx=RM)
    keymap(s, LM, 200, 'NOTHING UNKNOWN IS EVER SELECTABLE')
    reply(s, 'CTRL · ERR unknown key', kind='held', hint='APPEND-ONLY IDS')


C.append(('unknown-states', 'UNKNOWN STATES — a newer controller',
          'GET CALAIR -> CALAIR,7,3,0,0,0,0,0,0 | GET WIFI -> WIFI,0,9,0,0 | '
          'E,127,99,1 | GET SCHEMA -> K,NEWKEY,Z,0,1,0,0 | GET DS -> '
          'ERR unknown key',
          'REFUSALS', 'unknown ids/codes', 'any', '— (states, not a screen)',
          'One rendering for every unrecognised code: held grey beside the '
          'literal words UNKNOWN. Codes and ids append; a client that does '
          'not know one says so, and invents nothing.', draw_unknown_states))
