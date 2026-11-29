// handset_hud.h — the design/handset-screen/ HUD drawn on the Waveshare
// ESP32-C6-LCD-1.47 panel. It lives in a header rather than inline in the
// .ino for one mechanical reason: the Arduino prototype injector scans the
// .ino for function signatures WITHOUT honouring #if guards, so guarded
// display functions get prototypes in the classic/S3 builds where they are
// never defined, and -Wall calls that out (-Wunused-function, seen
// 2026-11-29). Included from the .ino after `view` and the LCD_* pin
// constants it reads, and only when HS_HAS_DISPLAY=1 (see platformio.ini,
// env handset_c6).
#pragma once

// ---- display (handset_c6 only, built with -DHS_HAS_DISPLAY=1) ----------------
// This is design/handset-screen/ rendered on the metal, not a sketch of it.
// The panel is exactly the design's budget — rotation 1 gives 320x172 — so it
// carries the design's own band grid (DESIGN.md §4): status 0..20, condition
// 20..44, hero 44..118, deco 118..142, stops 142..156, reply 156..172, and
// the token colours of §2, used only as meaning: live cyan = the controller
// measured this cycle, held grey-blue = not this cycle's number, amber =
// warning-class bit, red = critical-class bit or a refusal of something the
// diver could do. The honesty rules that survive drawing one screen: NDL -1
// is `--` never 0, 480 is `>480`, bit 3 makes the ppO2 hero HELD, DS used=0
// makes the DEPTH hero HELD with its age, epoch 0 is `NO CLOCK` never 1970,
// SAFE replaces the deco band with words instead of plausible zeros, link
// loss marks the hero values HELD, and the reply band separates `CTRL ·`
// answers from `HANDSET ·` sentences — including that link loss reads
// `HANDSET · NO LINE n s`, because on that screen the silence IS the fact.
//
// Honest deviations from the sheet, both forced by the hardware, neither
// hiding a fact: the face granularity here is an 8x16 bitmap font at integer
// scale, so the 44 px heroes draw at scale 3 (a 48 px cell) and the
// 11/13/16 px levels all land at the one 8x16 size — strings are capped to
// the §9 widths before drawing. And the sheet's UP/DOWN/ENTER navigation has
// no physical buttons yet — the C6's holes 0/1/2/3 and 16 are pinned for
// them but nothing is attached — so this build draws the HUD home panel
// only. The alarm still never covers the numbers: the condition strip sits
// above the heroes, which never move, exactly as §8 argues.
#if defined(HS_HAS_DISPLAY) && HS_HAS_DISPLAY
#include <time.h>

// §2 tokens, verbatim hex — no screen may borrow a colour outside this list,
// so the list IS the code.
#define T_BG     RGB565(5, 8, 12)
#define T_PANEL  RGB565(16, 26, 36)
#define T_TRACK  RGB565(22, 35, 47)
#define T_LINE   RGB565(38, 54, 69)
#define T_INK    RGB565(234, 241, 248)
#define T_DIM    RGB565(141, 162, 180)
#define T_LIVE   RGB565(62, 208, 230)
#define T_OK     RGB565(53, 214, 160)
#define T_WARN   RGB565(255, 176, 32)
#define T_CRIT   RGB565(255, 75, 75)
#define T_HELD   RGB565(109, 131, 151)
#define T_ONFILL RGB565(5, 8, 12)

static Arduino_ESP32SPI lcdBus(LCD_DC, LCD_CS, LCD_SCLK, LCD_MOSI, GFX_NOT_DEFINED);
static Arduino_ST7789 lcd(&lcdBus, LCD_RST, 0 /*rotation*/, true /*IPS*/,
                          172 /*width*/, 320 /*height*/,
                          34 /*col offset 1*/, 0, 34 /*col offset 2*/, 0);
static bool displayUp = false;

static void lcdInit() {
    if (!lcd.begin(40000000)) return;   // no init ack: dead panel or wrong pins
    lcd.setRotation(1);
    lcd.fillScreen(T_BG);
    displayUp = true;
    pinMode(LCD_BL, OUTPUT);
    analogWrite(LCD_BL, 220);           // the panel does not need full backlight
}

// Text at top-left (x,y): the 8x16 face puts its baseline at y+12, and the
// band placements below are computed from that. `sz` scales the bitmap;
// nothing scales below 8x16 because 8x16 is the design's floor already.
static void put(int x, int y, const char* s, uint16_t col, uint8_t sz = 1) {
    lcd.setTextColor(col);
    lcd.setTextSize(sz);
    lcd.setCursor(x, y);
    lcd.print(s);
    lcd.setTextSize(1);
}
// 1 px outline: the warning treatment and the chips — never colour alone,
// always an outline plus a word (the no-colour legibility toggle in §9).
static void box(int x, int y, int w, int h, uint16_t col) {
    lcd.fillRect(x, y, w, 1, col);
    lcd.fillRect(x, y + h - 1, w, 1, col);
    lcd.fillRect(x, y, 1, h, col);
    lcd.fillRect(x + w - 1, y, 1, h, col);
}

static void drawLcd() {
    if (!displayUp) return;
    const uint32_t now = millis();
    const hs::Telemetry& t = view.t;
    const hs::Deco& d = view.d;
    const uint32_t silenceS = view.lastByteMs ? (now - view.lastByteMs) / 1000u : now / 1000u;
    char s[80];

    // §10 repaint rules: fixed band layout, bands repainted wholesale at the
    // 2 Hz frame; there is no animation here to preserve.
    const bool crit  = t.flags & ((1u << 0) | (1u << 1) | (1u << 3));
    const bool warnB = t.flags & ((1u << 2) | (1u << 4) | (1u << 5) | (1u << 6));
    const bool heldDepth = view.haveDs && !view.ds.used;
    const bool heldPo2   = t.flags & (1u << 3);
    const bool lost      = !view.linkUp;

    // ---- status band, y 0..20 ------------------------------------------------
    lcd.fillRect(0, 0, 320, 19, T_BG);
    box(4, 2, 62, 16, T_LINE);
    put(6, 3, t.mode == 1 ? "AUTO" : t.mode == 2 ? "MANUAL"
            : t.mode == 3 ? "SAFE" : "STANDBY",
        t.mode == 3 ? T_WARN : T_INK);
    snprintf(s, sizeof(s), "%5.2fV", t.battV);
    put(74, 3, s, (t.flags & (1u << 4)) ? T_WARN : T_DIM);
    if (!view.haveClock) {
        put(134, 3, "clock ?", T_DIM);
    } else if (view.clk.epoch == 0) {
        // rule 11: epoch 0 is NO CLOCK, never a 1970 date.
        put(134, 3, "NO CLOCK", T_HELD);
    } else {
        // rule 15: the header clock is the TIME, epoch converted — nothing invented.
        time_t e = static_cast<time_t>(view.clk.epoch + view.clk.ageS);
        struct tm g;
        gmtime_r(&e, &g);
        strftime(s, sizeof(s), "%H:%M", &g);
        put(134, 3, s, T_DIM);
    }
    box(240, 2, 76, 16, T_LINE);
    put(242, 3, lost ? "LINK LOST" : "LINK UP", lost ? T_CRIT : T_LIVE);

    // ---- condition band, y 20..44: the alarm, the warning, or NO ALARMS -----
    // Link loss outranks everything (the buzzer rule makes the same call):
    // with the wire silent, every other claim on the band would be stale.
    lcd.fillRect(0, 20, 320, 23, T_BG);
    if (lost) {
        // rule 7: silence is a safety event — a solid FILLED band with a word
        // and the seconds of it, not a blink (§1: nothing blinks).
        lcd.fillRect(0, 20, 320, 23, T_CRIT);
        snprintf(s, sizeof(s), "LINK LOST · NO LINE %lus", static_cast<unsigned long>(silenceS));
        put(8, 24, s, T_ONFILL);        // 25 ch * 8 = 200 px max, band alone
    } else if (crit) {
        lcd.fillRect(0, 20, 320, 23, T_CRIT);
        snprintf(s, sizeof(s), "%s%s%s",
                 (t.flags & (1u << 0)) ? "ppO2 LOW · ACT NOW" : "",
                 (t.flags & (1u << 1)) ? " ppO2 HIGH" : "",
                 (t.flags & (1u << 3)) ? " SENSOR/VALVE/HYPOXIA" : "");
        char cap[40];                   // §9: 38 ch is the widest this band's
        snprintf(cap, sizeof(cap), "%.38s", s);   // text can be, so cap, don't shrink
        put(8, 24, cap, T_ONFILL);
    } else if (t.mode == 3) {
        // rule 6: SAFE comes from the T, mode field — visible before the
        // diver tries anything.
        box(1, 21, 318, 21, T_WARN);
        put(8, 24, "SAFE MODE · CONTROL OFF", T_WARN);
    } else if (warnB) {
        char w[64] = "WARNING";
        size_t n = 7;
        static const struct { uint8_t bit; const char* name; } wnames[] = {
            { 2, "CELL DRIFT" }, { 4, "BATT LOW" }, { 5, "SETPOINT CLAMP" },
            { 6, "CELL PROOF FAIL" },
        };
        for (const auto& wn : wnames)
            if ((t.flags & (1u << wn.bit)) && n < sizeof(w) - 18) {
                const int add = snprintf(w + n, sizeof(w) - n, " · %s", wn.name);
                if (add < 0) break;
                n += static_cast<size_t>(add);
                if (n >= sizeof(w)) n = sizeof(w) - 1;
            }
        box(1, 21, 318, 21, T_WARN);
        char cap[40];
        snprintf(cap, sizeof(cap), "%.38s", w);
        put(8, 24, cap, T_WARN);
    } else if (heldDepth) {
        // rule 3: T, cannot tell measured from held — DS, used=0 can, and the
        // strip says so with the age beside it.
        box(1, 21, 318, 21, T_HELD);
        snprintf(s, sizeof(s), "DEPTH HELD · AGE %lus", static_cast<unsigned long>(view.ds.ageS));
        put(8, 24, s, T_HELD);
    } else {
        put(8, 24, "NO ALARMS", T_DIM);
    }
    lcd.fillRect(0, 19, 320, 1, T_LINE);
    lcd.fillRect(0, 43, 320, 1, T_LINE);

    // ---- hero band, y 44..118: the two numbers, never moved, never covered --
    lcd.fillRect(0, 44, 320, 73, T_BG);
    put(8, 46, "DEPTH M", T_DIM);              // label line, §3 baseline ~58
    put(176, 46, "ppO2 BAR", T_DIM);
    if (!view.haveT) {
        // Never a 0 for a number nobody measured.
        put(8, 64, "--.--", T_HELD, 3);
        put(176, 64, "--.--", T_HELD, 3);
        put(8, 102, "NO T, YET", T_DIM);
        put(176, 102, "NO T, YET", T_DIM);
    } else {
        snprintf(s, sizeof(s), "%5.2f", t.depthM);
        put(8, 64, s, (heldDepth || lost) ? T_HELD : T_LIVE, 3);   // baseline ~100
        snprintf(s, sizeof(s), "%5.3f", t.votedBar);
        put(176, 64, s, (heldPo2 || lost) ? T_HELD : T_LIVE, 3);
        // provenance captions, baseline ~114: is this cycle's belief or not.
        if (lost) {
            put(8, 102, "HELD · LAST VALUES", T_HELD);
            put(176, 102, "HELD · LAST VALUES", T_HELD);
        } else if (heldDepth) {
            snprintf(s, sizeof(s), "HELD %lus · %.8s",
                     static_cast<unsigned long>(view.ds.ageS), view.ds.identity);
            put(8, 102, s, T_HELD);
        } else if (view.haveDs) {
            snprintf(s, sizeof(s), "MEASURED · %.8s", view.ds.identity);
            put(8, 102, s, T_LIVE);
        } else {
            put(8, 102, "SRC UNKNOWN · GET DS", T_DIM);
        }
        if (heldPo2) put(176, 102, "HELD · FLAGS BIT 3", T_HELD);
        else         put(176, 102, "LIVE · THIS CYCLE", T_LIVE);
    }
    lcd.fillRect(0, 117, 320, 1, T_LINE);

    // ---- deco band, y 118..142 -----------------------------------------------
    lcd.fillRect(0, 118, 320, 23, T_BG);
    if (t.mode == 3) {
        // rule 6 again: D, is silent in SAFE — words, never plausible zeros.
        put(8, 121, "NO DECO PICTURE · CONTROL OFF", T_WARN);
    } else if (!view.haveD) {
        put(8, 121, "no D, yet", T_DIM);
    } else {
        put(8, 121, "CEIL", T_DIM);
        snprintf(s, sizeof(s), "%4.1fm", d.ceilingM);
        put(40, 121, s, T_INK);
        put(100, 121, "NDL", T_DIM);
        if (d.ndlMin < 0) put(126, 121, "--", T_HELD);           // rule 1: never 0
        else if (d.ndlMin >= 480) put(126, 121, ">480", T_INK);  // never "480min"
        else { snprintf(s, sizeof(s), "%dmin", d.ndlMin); put(126, 121, s, T_INK); }
        put(200, 121, "CNS", T_DIM);
        snprintf(s, sizeof(s), "%3.0f%%", d.cnsPct);
        put(230, 121, s, T_INK);   // rule 16: an un-alarming CNS is ink, not amber
        int w = static_cast<int>(d.cnsPct);
        if (w < 0) w = 0;
        if (w > 56) w = 56;
        lcd.fillRect(120, 134, 56, 4, T_TRACK);
        lcd.fillRect(120, 134, w, 4, T_INK);
    }
    lcd.fillRect(0, 141, 320, 1, T_LINE);

    // ---- stops band, y 142..156 ----------------------------------------------
    lcd.fillRect(0, 142, 320, 14, T_BG);
    if (view.haveD && d.stopCount) {
        char st[64] = "";
        size_t used = 0;
        for (int i = 0; i < d.stopCount && used < sizeof(st) - 11; ++i)
            used += static_cast<size_t>(
                snprintf(st + used, sizeof(st) - used, "%s%.1fm %dmin",
                         used ? "  " : "", d.stops[i].depthM,
                         static_cast<int>(d.stops[i].minutes)));
        char cap[40];                   // §9 cap again: 38 ch on this band
        snprintf(cap, sizeof(cap), "%.38s", st);
        put(8, 142, cap, T_INK);
    } else if (view.haveDs) {
        char dsTxt[80];
        if (hs::depthSourceText(view.ds, dsTxt, sizeof(dsTxt))) {
            char cap[40];
            snprintf(cap, sizeof(cap), "%.38s", dsTxt);
            put(8, 142, cap, T_DIM);
        } else {
            put(8, 142, "no stops", T_DIM);
        }
    } else {
        put(8, 142, "no stops", T_DIM);
    }
    lcd.fillRect(0, 156, 320, 1, T_LINE);

    // ---- reply band, y 156..172 ----------------------------------------------
    // CTRL · means the controller said it; HANDSET · means we did. The line is
    // the answer verbatim (truncated at the band edge, never paraphrased).
    lcd.fillRect(0, 157, 320, 15, T_PANEL);
    if (view.replyKind && now - view.replyMs < 8000) {
        snprintf(s, sizeof(s), "CTRL · %.30s", view.reply);
        put(4, 157, s, view.replyKind == 1 ? T_LIVE : view.replyKind == 2 ? T_CRIT : T_HELD);
    } else if (lost) {
        // The left string is capped at 2 digits of seconds so it can never
        // touch the red notice in the hint corner — §9's collision rule, at
        // the face size this hardware actually has.
        char sil[8];
        if (silenceS > 99) snprintf(sil, sizeof(sil), "99+");
        else snprintf(sil, sizeof(sil), "%lus", static_cast<unsigned long>(silenceS));
        snprintf(s, sizeof(s), "HANDSET · NO LINE %s", sil);
        put(4, 157, s, T_DIM);
        put(166, 157, "NO KEY DISMISSES IT", T_CRIT);
    } else {
        put(4, 157, "HANDSET · idle", T_DIM);
        put(236, 157, "t/u/a keys", T_DIM);
    }
}
#endif
