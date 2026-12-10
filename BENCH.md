# Bench acceptance & hardware checklists (C2 / C3, PLAN.md 15)

Rules that never expire: **never open `/dev/ttyUSB0` while
`tools/soak_logger.py` runs** (two readers, both blind), and nothing here
counts as done until it is *watched happening on the bench*.

**Heavy web shapes from this PC are unmeasurable until its Wi-Fi is repaired (2026-11-29,
docs/REVIEW.md §1 P16; closed there as this PC's hardware fault — not the bench tooling,
not the controller: §1 P14 is closed on it).** `iwlwifi` (Intel 9260) logged 209
`Microcode SW error` +
`Queue … stuck for 10000 ms` restarts on 2026-11-29 — each one a ~10 s TCP blackout to
everywhere, association and ICMP intact. In a flood log from this machine, a flap, a
timeout or a refused connect is that card's signature until proven otherwise; console and
firmware counters stay valid (the console is a wire), client-side tallies are floors. A
phone is the free control: it does not flap.

**The open-item list is `docs/REVIEW.md` §1, not this file.** The C3 checklist below is
the bench's own view of the same work: ticking a C3 leg and closing the matching §1 item
are one change, and a leg that ends with a number that contradicts a §1 claim means §1
gets corrected there, not quietly here.

**Opening the console port resets the board.** pyserial asserts DTR/RTS on
`open()`; on this board's classic auto-reset circuit DTR=IO0, RTS=EN, so
the open is a reset pulse (every "mystery POWERON" during the web debugging
was the *laptop* opening the port, not the board). Keep one reader, expect
a boot banner at the start of every capture, and never conclude "the board
reboots" from a log that begins with one.

## C2 — flash + acceptance (run first, every flash)

```
fuser /dev/ttyUSB0 /dev/ttyACM1 # must be empty; a reader here corrupts the run
pio test -e native            # host gate, currently 500 cases (re-measured 2026-11-29
                                 # after §1 P15: 482 before the streaming change, which
                                 # added the chunk-walker cases to test_logfmt, the
                                 # per-chunk lock cases to test_exportlock, and the
                                 # ruler/cut-stream cases to test_heapwatch; §1 P10's
                                 # test/test_i2cfault adds 6 more — the attributable
                                 # fault sentence, its cap rules, and source-pinned
                                 # reads of the two Arduino-only call sites. The number
                                 # here had drifted to 448 once — a count copied forward
                                 # instead of re-run, the same failure §1 warns about)
pio test -e native -e native_o2   # both levels: 1148 cases as re-measured 2026-12-07 morning
                                 # (native 568 + native_o2 568). The -O2 env is the
                                 # optimizer gate (platformio.ini's comment carries
                                 # what it has and has not been shown to catch)
tools/port_id.py --listen 4   # name the ports before trusting any of the below:
                                 # the two identical CP2102s used to swap under the USB
                                 # stack, and a swapped pair makes every check below lie
                                 # (see C2-g); the S3 bridge now adds two more ports,
                                 # one of which (ACM0, native USB-JTAG) is NOT a console
tools/float_audit.py          # no float printf in src/ except marked boot-only sites.
                                 # `-t upload` runs it by itself since 2026-11-28
                                 # (tools/upload_gate.py, wired as extra_scripts on
                                 # env:esp32) — the paragraph below the gate list
tools/fence_probe_report.py   # occasional, not every flash: counts MEMW barriers in the
                                 # deco view seqlock on the TARGET toolchain. Answers
                                 # "does the optimizer keep view.h's fences" for ESP32
                                 # (it does: 3/2 and 4/3 with and without each fence);
                                 # the x86 answer is the other way round, which is why
                                 # env:native_o2 cannot grade that claim. Review
                                 # docs/REVIEW.md Round E item 5; artifact logs/m4_fence_probe_*.txt
pio run -e esp32 -t upload --upload-port /dev/ttyUSB0   # explicit or never: two
                                 # identical CP2102s exist, auto-select CAN flash the
                                 # controller image into the bridge (it did, 2026-11-26:
                                 # acceptance then "died on I2C" while it was reading a
                                 # controller-flashed spare's console as the handset
                                 # port). tools/port_id.py settles which is which.
tools/.../python tools/hw_accept.py --expect-web --expect-depth \
                                 --handset /dev/ttyACM1 \
                                 --cal-air --predive --dive-persist    # 181 checks, 0 failures
                                 # 2026-11-28 (first full battery over the S3
                                 # bridge, logs/accept_20261128_185837_*: NVS
                                 # migration leg and --predive driven for real,
                                 # the pack plugged in so the BATTERY step runs.
                                 # Two defects fell out of driving it: the
                                 # ReplyWindow family drain livelocked on the
                                 # 2 Hz stream (fixed + flood fixture), and
                                 # M,'s pulses total charged the dive with the
                                 # pre-dive test's pulses (base at the dive
                                 # edge). Both reddened on hardware first.)
                                 # One bench-prep fact the 11/27 green had been
                                 # hiding: the HTTP legs (GET /surface.csv) need
                                 # this PC joined to the AP — `nmcli device wifi
                                 # connect ESP-CCR-<MAC tail>`, passphrase from
                                 # `GET AP_PASS`. Unjoined, they time out and
                                 # the battery reddens for the network, not the
                                 # firmware.
tools/.../python tools/hw_accept.py --expect-web --expect-depth \
                                  --handset /dev/ttyACM1       # 118 checks, 0 failures
                                  # 2026-11-28 (the short pass: matrix + web + depth
                                  # + framing, without the ~5 min of cal-air/predive
                                  # waiting. Run this after a flash or a bench seed to
                                  # prove the board is sane. It is also the NVS-
                                  # migration leg's clean baseline: the same call with
                                  # a refusal on the boot answers 123, and that
                                  # 5-check difference IS the join — seed recipe in the
                                  # battery item of the checklist below.)
tools/.../python tools/hw_accept.py --expect-web --handset /dev/ttyACM1 \
                                 --cal-air --dive-persist    # 158 PASS, 0 failures
                                 # 2026-11-27 (batch E, no --predive: the pack is
                                 # unplugged so its BATTERY step refuses, and no
                                 # --expect-depth: no squeeze operator at the bench)
tools/.../python tools/hw_accept.py --expect-web --handset /dev/ttyACM1 \
                                  --cal-air --predive --dive-persist  # 190 checks, 0 failures
                                  # 2026-11-29 (the same battery after §1 P12, no
                                  # --expect-depth: no squeeze operator here either.
                                  # Ten of the 190 are the new memory legs: all 57
                                  # beats carry the heap tail, `heapbig` never fell
                                  # under the 65 536 B the export routes malloc
                                  # (110 580 >= 65 536), `expref=0` with no client
                                  # 503, and the handset's `GET HEAP` floor sits
                                  # inside the bracket the beats make (191 184 >=
                                  # 191 184 >= 171 340), so two heap owners cannot
                                  # disagree. logs/p12_accept_full_b_stdout_20261129.log
                                  # and logs/accept_20261129_025344_console.log /
                                  # _watch.log / _handset.log / _calair.log /
                                  # _predive.log / _framing.log. The attempt 20 min
                                  # earlier failed FIVE checks in --cal-air on good
                                  # firmware: the leg took a stale warm-up refusal for
                                  # the verdict — see "Calibration honesty" below.)
tools/.../python tools/hw_accept.py --expect-web --handset /dev/ttyACM1 \
                                  --cal-air --warmup-gate --predive --dive-persist   # exit 1: 205 PASS, 1 FAIL —
                                  # 2026-12-05 evening run, today's image, no
                                  # --expect-depth (no squeeze operator at this bench). The one red
                                  # row is board-side, not a grader: `surfskip= == 0` fails at max
                                  # 1 because the surface log's single pending slot is displaced at
                                  # the dive edge and the record lost is the aborted air-calibration
                                  # verdict — §1 P25, 7 of 7 dive-creating runs. The morning run of
                                  # this line ended "1 NOT WITNESSED" (the warm-up refusal half);
                                  # `--warmup-gate` now carries that half as its own leg and it
                                  # PASSed on metal at +10.0 s of a leg-owned cold boot (console
                                  # sentence + CALAIR,3 + E,<t>,7,3 joined in one window).
                                  # The rest of this line's history: three of the six red rows in the 2026-12-04 run
                                  # were grader arithmetic — a 256-record ring asked for 260 records,
                                  # a verdict joined on "some row of this name anywhere", and a CAL
                                  # AIR check demanding code 2 while the board correctly answered
                                  # code 4 (the battery's own DIVE START pre-empts its own CAL AIR).
                                  # All three fixed and mutation-checked on both sides; the ledger is
                                  # in the dated 2026-12-05 section. Reboot first if a §1 P24
                                  # `railstate=4` is latched: predive refuses on any non-zero
                                  # railState, whatever the rig does.
tools/.../python tools/hw_accept.py --selftest   # the log/depth/depth-source/ruler/value-cap/dive-file/radio/control-margin/soak-join/stall-budget/NVS-migration/reply-window/memory/air-calibration/warmup-gate graders, no board: 361 cases, exit 0 (re-counted 2026-12-05 — the count had drifted from the 227
                                  # taken on 2026-11-29 after §1 P15, exactly the drift this line
                                  # exists to warn about; the additions are the ring-aware surface
                                  # graders and the CAL AIR console↔wire pairing, both landed today,
                                  # plus the evening's eight warmup-gate matcher fixtures — honest
                                  # refusal transcript plus seven planted lies, mutation-checked
                                  # both directions (constant-only mutant -> 1 failure; byte-
                                  # identical restore -> 0)).
                                  # Batch E's `vrail=`/`railstate=` legs and the soak_logger regex join, the stall-budget join that reads `TASK_STALL_CONTROL_MS` out of `defaults.h`, the NVS refusal-vs-live-value leg, and the reply-window rule — a multi-line answer is drained by `family:` and the next command's line is pushed back, not re-read, now bounded twice (deadline + 10-line skip budget) because the first live S3-bridge run proved a bench never offers the silence gap that was the drain's only exit — plus the replay guard, which exits instead of opening a port when `--replay` names a file it cannot read. The 2026-11-29 additions are the four
                                 # memory fields — a beat with no tail, `heapbig > heap`, a floor
                                 # that RISES, a refusal reported clean, a block one byte under the
                                 # ruler and one exactly on it, the handset's `GET HEAP` floor
                                 # outside the bracket the beats make — the ruler itself, read out
                                 # of `kExportBlock` in `src/comms/heapwatch.h` the same way the
                                 # stall ceiling is read out of `defaults.h`, scans that the live
                                 # run really calls `grade_heap` and that `soak_logger`'s copy of
                                 # the heap regex captures all five numbers — and, since §1 P15,
                                 # that the optional `expab=` group is NONE on a pre-P15 beat,
                                 # never an invented zero, that `expab=` > 0 reddens a leg whose
                                 # shape has no dive edge, and that a five-field `HEAP,` answer
                                 # is refused where the six-field published shape is asked,
                                 # air-calibration fixtures that plant the stale-refusal
                                 # window, and since the 2026-11-30 `CAL O2` wiring the
                                 # id-8 stream fixtures (an arm-refusal row passes; a
                                 # DONE row for a run that was never confirmed, and two
                                 # verdict rows for one arm, are refused). Re-counted
                                 # 2026-11-30: 291 cases, the extra ones being the
                                 # battery-metering legs (--vbat-meter / --vbat-fit):
                                 # a declared optimism is graded against the meter, a
                                 # two-term floor is resolved not restated, points from
                                 # two firmware images are never averaged, and the fit
                                 # refuses both to trim an offset and to let a floor
                                 # absorb more than was measured, and the sense path
                                 # bracketed by two meters at both ends (a series
                                 # junction becomes a measurement instead of a guess).
                                 # 26 of 26 mutations
                                 # caught (logs/p1_mutation_20261130.log).
tools/.../python tools/web_probe.py --handset /dev/ttyACM1 --dive-cycle --export-lock
                                 # 83 checks (2026-11-28). 4 failures, all of them the
                                 # transport-comparison desync recorded as docs/REVIEW.md
                                 # §1 P11: one lost WebSocket answer window shifts every
                                 # later pair by one, and the board's answers are all
                                 # present and correct. The page, dive-lifecycle and
                                 # dive-lock legs are green.  THAT DESYNC IS FIXED
                                 # (2026-11-29, §1 P11): each command now asks on its own
                                 # web window and a window that never shows its answer
                                 # boundary is NOT EVALUATED, not a red.
tools/.../python tools/web_probe.py --handset /dev/ttyACM1 --no-dns
                                 # 68 checks, 0 failures (2026-11-29, board idle): 15 of 15
                                 # transport pairs over 15 separate web windows. Under a
                                 # concurrent web_storm flood the pairs still came out
                                 # 15 of 15 and the only reds were §1 P12's two
                                 # `503 "no memory for export"` on /surface.csv —
                                 # logs/webprobe_p11_{calm,flood,heavy}_20261129.log
tools/.../python tools/web_probe.py --handset /dev/ttyACM1
                                  # 2026-11-29, the §1 P12 memory legs. 16 of 16
                                  # transport pairs, and `GET HEAP` is now one of them,
                                  # compared identical-except-memory: same shape on
                                  # both transports, the four live numbers excepted
                                  # because they are live. The new refusal↔memory leg
                                  # printed `GET HEAP -> HEAP,162228,107604,36852,14`
                                  # beside a refused /surface.csv and a refused
                                  # /dive/2.csv and graded it as arithmetic: the
                                  # biggest block (36 852) is under the 65 536 the
                                  # routes ask for, and the firmware's own counter
                                  # (14) covers the refusals the client saw (2). The
                                  # run STILL EXITS NON-ZERO, correctly: the refused
                                  # exports are a real failure, now with a number
                                  # beside them — which is §1 P13.
                                  # logs/p12_webprobe_compare_20261129.log,
                                  # logs/p12_webprobe_pairing_20261129.log,
                                  # logs/p12_webprobe_pairing_b_20261129.log
 tools/.../python tools/web_probe.py --selftest  # dive-identity + scrub + page +
                                  # surface-log + export-lock + transport-comparison +
                                  # memory graders, no board: 136 cases (126 before the
                                  # 2026-11-30 `CAL O2` wiring: three page lies — arm
                                  # button gone, `GET CALO2` gone, verdict rendered as a
                                  # bare number — the deleted `CAL DEPTH` verb coming
                                  # back as a button, and the scrubber's CALO2 age
                                  # exception proved narrow: age apart agrees, a
                                  # different verdict code is red). The
                                  # transport cases drive the whole phase against a
                                  # scripted board that answers per client and can be
                                  # told to answer late or to hand a window the
                                  # previous command's reply; its 16 named mutations
                                  # are in logs/comparegrade_mutation_20261129.log.
                                  # The memory cases pin the HEAP, shape gate — SIX
                                  # fields since §1 P15, and a five-field answer is
                                  # refused, not padded — the refusal↔block pairing,
                                  # the two 503 vocabularies kept apart (`no memory
                                  # for export` counts, `export already streaming`
                                  # does not), and a bodyless 503 reported as
                                  # unworded rather than guessed into either bucket;
                                  # and scans that the live run still asks `GET HEAP`
                                  # and still calls the pairing grader
tools/.../python tools/web_storm.py --selftest  # the storm's own verdicts, no board and
                                 # no radio: the stall-grade join (the ceiling is
                                 # hw_accept's, read against `TASK_STALL_CONTROL_MS` from
                                 # `defaults.h`, an operator override above that budget
                                 # reddens the run), the request classifier (an answer on
                                 # a keep-alive socket counts as ANSWERED, which it did
                                 # not), the shape-derived answer floor, and the handset
                                 # export leg, and the memory pairing: 62 cases (was
                                 # 56 before §1 P15). Its 34 + 10
                                 # named mutations (logs/stormgrade_mutation_20261128.log, and the
                                 # ten §1 P12 ones in logs/p12_mutation_20261129.log)
                                 # and four §1 P15 ones (logs/p15_mutation_20261129.log):
                                 # the tool stops reading which 503 said why, and pairs
                                 # the slot cap against expref= anyway — the cap refuses
                                 # a third concurrent stream on purpose and the firmware
                                 # does not count it, so a pairing that reddens it would
                                 # punish the honest answer
tools/.../python tools/soak_logger.py --selftest  # the soak's HB counting — per-railstate counters and the straddled-reflash behaviour — no port opened, safe beside a live bench: 54 fixtures, re-counted 2026-12-07 morning (four are the §1 P12 heap tail: a tail folded into the stats, a lower sample carrying `expref=2`, a line where `heapmin` is momentarily ABOVE `heap` reported as it arrived, and a pre-P12 line that clears the heap keys without resetting the soak's own minimum; three are §1 P15's: a beat carrying `expab=`, a pre-P15 beat that must NOT get an invented zero, and the summary sentence for streams cut after their 200; six are §1 P10's: the two attributable `I2C FAULT bus=… addr=… op=…` lines from the 2026-11-29 metal witness counted to 4 under `bus/op/addr` keys, the core's own `requestFrom(): … Error -1` line matching ONLY its separate counter (a core complaint with no attributable sentence names a Wire user outside the two transports), and three near-misses — lowercase address, stripped field, an HB line — refused; the last eight are §1 P17's: a line with 0xFF/0x80 bytes is reported lossy, already-decoded mojibake is NOT lossy and keeps nothing (which is why re-reading an old soak log for a register dump is hopeless), `sidecar_bytes` hands over the raw bytes verbatim and hands over NOTHING for a clean line, the panic's first line raises `panic_lines` and joins the exit gate, and an intentional `abort()` from the twdt probe builds does NOT count as a panic; five are the D3/D4(iii) combo: a ring-state tail folds `surfpend/surfill/surfcomp` to their maxima, a tail-less beat is era — never an invented zero —, the `surfill=-1` sentinel must parse, a `railumax=` tail folds to `max_railumax`, and its own era branch counts pre-field beats; the last three are P25(c)'s surflo: the full current tail folds the seq floor into `min/max_surflo`, an era line (ring tail, no surflo) must invent no floor, and the `surflo=-1` sentinel counts as a line with the tail but as NO range)
 tools/.../python tools/soak_replay.py <log> --want k=v …  # grade soak_logger's counters against a REAL capture instead of hand-built fixtures — reads the file as bytes through the tool's own `capture_line`/`classify_line`, prints every counter, exits 1 if a `--want` disagrees. Witnessed both ways: the 2026-11-30 crashed soak replays to boots=1, panic_lines=1, safe_boots=2, 4 attributable I²C faults + 1 core line, `lossy_lines=0` (exit 0 — that zero is §1 P17's finding, the bytes were gone before the file was written), and a wrong `--want safe_boots=1` reddens it (exit 1). No port opened.
tools/.../python tools/heap_fragment.py --selftest  # the §1 P13 fragmentation leg, no port:
                                   # the phase table (beats per phase, the block RANGE not
                                   # one sample, the state a window ENDED IN and not only
                                   # its extremes, a phase's refusal DELTA not its counter),
                                   # the four phase answers in three states, the refusal↔503
                                   # pairing, the radio windows on both transports, and
                                   # scans of its own source — five phases driven, their
                                   # window flags real, the answers printed, the capture
                                   # flushed on the exception path, the shared heap regex
                                   # imported AND applied, the beats and the console
                                   # lines stamped by one clock. 71 checks (was 64
                                   # before §1 P15); 37 named
                                   # mutations, all caught
                                   # (logs/p13_mutation_20261129.log), plus the §1 P15
                                   # ones (logs/p15_mutation_20261129.log): the beat
                                   # reader that would invent a zero for a pre-P15
                                   # capture's missing `expab=`, a cut-stream counter
                                   # allowed to fall, and the pre-P15 fallback dropped
                                   # from the refusal pairing
```

Two radio-policy legs are opt-in on top of the run above: `--wifi-idle
--wifi-idle-wlan wlan0` (one-minute idle hold, no hands — the wlan flag
disconnects the bench PC's own autojoined station first, see "The radio is
policy now") and `--wifi-depth` (needs the operator's thumb on the pressure
sensor). (And see below: those policy legs are also the only bench legs that talk
about the radio stack, which is the owner §1 P13's 2026-12-02 idle witness names.)

**Reading the board's own crash dump — tool staged, version pinned, and the first real
read executed 2026-12-02.**
The flashed Arduino core has `CONFIG_ESP_COREDUMP_ENABLE_TO_FLASH=y` and
`_DATA_FORMAT_ELF=y` (checked in the header the flashed build compiled,
`framework-arduinoespressif32-esp32-libs/qio_qspi/include/sdkconfig.h`), and the flashed
partition table ends with `coredump,data,coredump,0x3f0000,64K`. So every panic this
board takes can also leave an ELF core in flash, on a path that never touches the serial
line. The decoder is vendored, not assumed: `tools/vendor/esp-coredump/` (clone of
`espressif/esp-coredump`, commit `36baa53`) with its own venv
`tools/vendor/venv-coredump/` — **espcoredump v1.18.1, esptool 5.7.0** — and the bench
`penv` has **neither `esptool` nor gdb**, so both binaries come from the staged venv and
the explicit interpreter path is part of the command. No button is needed for download
mode on this board — esptool's DTR/RTS auto-reset handles it (which ends any soak
holding `/dev/ttyUSB0` anyway):

```
tools/vendor/venv-coredump/bin/python -m esptool --chip esp32 -p /dev/ttyUSB0 \
    -b 921600 read_flash 0x3f0000 0x10000 logs/coredump_<date>.bin
tools/vendor/venv-coredump/bin/python -m esp_coredump --chip esp32 info_corefile \
    -t auto -g ~/.platformio/packages/tool-xtensa-esp-elf-gdb/bin/xtensa-esp32-elf-gdb \
    -c logs/coredump_<date>.bin .pio/build/esp32/firmware.elf
```

The gdb binary is chip-suffixed, `xtensa-esp32-elf-gdb` — not `xtensa-esp-elf-gdb`, and
none of it is on `PATH`, hence `-g`. **The matching-ELF problem finally closed
2026-12-08, and the rule is: rebuild the flashed commit IN THE SAME CHECKOUT
DIRECTORY.** `pio run -e esp32` at commit `2e92077` in `/home/wernervg/espRebController`
hashes to `fc661f8536954f94` — byte-for-byte the flashed app's `ELF file SHA256`
the panic banner prints — while the same commit built in a git **worktree**
hashes `be11c9f957cda2bd` (embedded build paths differ). With the matched ELF,
`info_corefile` exits **0** and prints full symbolized per-task stacks — the
first clean decode this board has produced (`logs/coredump_preupload_
20261208_info_full.txt`; the read that made it necessary is BENCH's 12-08
section and §1 P27's correction). **Staging was graded on exit code, in the failure
direction only**: the upstream `tests/esp32/coredump.b64` fixture decoded through this
venv exits 1 with `Failed to load core dump: Invalid core dump CRC …` (base64 decode,
core parse and CRC verification all live), and a random 4 KiB blob exits 1 at
`elf_header -> e_ident -> EI_MAG` (ELF parse live).

**The first real read, 2026-12-02 17:46** (`logs/coredump_20261130.bin`, kept; tool
output `logs/coredump_20261130_info.txt`): `read_flash` exit 0; the partition holds an
intact ELF core — segment length 15 652 B, checksum valid, 10 `NT_PRSTATUS` task notes,
`ESP_CORE_DUMP_INFO`, `EXTRA_INFO`. espcoredump exited 1 refusing to symbolize:
`coredump SHA256(8ac1bbe42a35f2ee) != app SHA256(07c296f1b8a2f13a)` — and that refusal
is the **bench rule this read established**: a dump's `ESP_CORE_DUMP_INFO` note carries
the first 8 bytes (as 16 ASCII hex chars) of the *writing app's* `app_elf_sha256`, and
the flashed app's own descriptor — `read_flash 0x10020 0xB0`, magic `abcd5432`, the
field at offset `0x80` — carries the same quantity. **Match them before believing any
backtrace**: the coredump partition outlives reflashes, so it can hold a crash from a
build whose ELF no longer exists, and symbolizing its registers through the wrong ELF
produces a confidently wrong answer. On this dump the two shas **disagree** (older
build wrote it; the Nov-30 crash wrote nothing) — the full story is `docs/REVIEW.md`
§1 P17. A *successful* espcoredump symbolization is still unwitnessed on this machine,
and for this particular dump it can no longer legitimately succeed.

`--expect-depth` is how the operator says *this bench has a depth sensor fitted*:
it turns C3-a's boot line into three graded checks. Without it, a boot with no
`depth:` line at all is accepted — the absence is the honest signal for "nothing
fitted", and it must stay that way.

The run also grades **the depth ruler itself**, and that is not the same check as
the scale being right. `WATER_DENSITY` is dive-locked (it is the one density behind
every depth the board publishes, so a mid-dive change moves the diver's scale
~2.5%), and the matrix refuses a mid-range write, reads the value back *during* the
dive, restores it at the surface and reads it again. Four checks, and the mid-dive
read is the only one of them that can see a leak — the surface restore hides it from
every later read. See the C3-a section "The ruler is dive-locked".

There is no `uploadfs` step. The web page is compiled into the app image and
served from there; the LittleFS partition belongs to the dive logs, and writing
it (`pio run -e esp32 -t uploadfs`) erases dive history. `data/index.html` is the
bench's reference copy — `web_probe.py` fails unless the bytes on the wire equal
it — not an install target. If the partition ever has to be written by hand it
needs `--upload-port` (two identical CP2102s) and it is a destructive step.

`hw_accept.py --dive-persist` closes one dive, resets the controller through the
console's EN line and asks `LOG LIST` again: the slots must be the same ones, and
the fresh boot banner must report the same count with no format warning. Ask for
it by name — it adds ~35 s and a deliberate reboot, so it is not part of the
short run. Reading the dive log before the first `DIVE START` of a boot used to be
blind (the filesystem was only mounted by `DIVE START`), and the FIFO reused slot 1
for every dive, so the board kept exactly one dive; both are in 16 and both were
found by asking this question on the bench. Once the FIFO holds its full ten, the
new dive *replaces* one, so the check expects ten slots and not eleven — and it
deliberately does not claim the replaced dive was the right one, because it was
not (PLAN 16: with every dive stamped epoch 0 the eviction order is undecided).

`web_probe.py` also compares `LOG EXPORT <n>` on the handset with
`GET /dive/<n>.csv` over HTTP, row for row — the C2 claim that "the download
matches the handset export" had been asserted by hand since it was written and
was false the whole time (two writers, two shapes). Both now come out of one
formatter, and the comparison is the tripwire.

`--dive-persist` also **watches the link while its dive runs** and then grades
the dive it just closed against what the handset saw live: every `E,` row that
streamed past must be in the file, in the order it happened, and the `M,` summary
must agree with the rows beside it (its snapshot and event counts equal the
`S,`/`E,` rows actually exported, and its `gf_low`/`gf_high`/`sp1..4` equal what
`GET GF_LOW`…`GET SP4` answer on the same link). The watch starts the moment
`DIVE START` goes out — a capture that begins after a pause misses the dive's own
opening rows and leaves the comparison against nothing, which is a check that can
never fail. It is deliberately one-way: rows streamed *outside* the dive window
have no file row, correctly. `hw_accept.py --selftest` grades those graders with
real captures — an honest dive exported off the fixed build, and the clamp dive
of 2026-11-24 recorded before the fix, whose file held 13 samples, no verdict
rows and an `M,` line claiming 0 of each.

**Fresh-filesystem leg** (run it after anything that wipes the log partition, and
now and then just to prove the recovery path): erase the partition the dive files
live on, then boot.

```
~/.platformio/packages/tool-esptoolpy/esptool.py --chip esp32 --port /dev/ttyUSB0 \
    --baud 921600 erase_region 0x290000 0x160000          # LittleFS, 1 441 792 B
```

Expect, in the boot banner: `esp_littlefs: mount failed, (-84)` and
`Corrupted dir pair at {0x0, 0x1}`, then the store's own verdict —

```
log: LittleFS mounted, 0 dives, used 8192 of 1441792 bytes  ** mounted after FORMAT: dive history erased
```

and **nothing else has to be done**: no install, no reflash. The store tries
`LittleFS.begin(false)` first and only formats if that fails, and the
`** mounted after FORMAT` suffix is what stops a wiped history from being
silent. `hw_accept.py --dive-persist` asserts the suffix is *absent* after an
ordinary reset, so a format at the wrong time fails the gate.

While the log is being probed, the console also shows ten lines like
`E (658) vfs_api: open(): /littlefs/dive10.bin does not exist, no permits for
creation`. That is core noise, not a fault: `list()` probes the FIFO slots and the
Arduino VFS logs a missing one at error level; asking with `LittleFS.exists()`
first does not silence it (measured 2026-11-24 — the lines arrived anyway). The
verdict is the `log:` line, not those.

`tools/float_audit.py` is in the gate because the same bug came back once: a
`%f`/`%g` conversion pulls in newlib's float conversion, which wants kilobytes
of stack, and the tasks that answer clients have a few. It scans `src/` and
fails on any float format specifier that is not marked `/*float-ok: why*/`; the
one marked exception is the settings-schema renderer, which runs once from
`Session::begin` before the small-stack tasks exist.

**And the flash does it for you.** Listing that audit in the gate list was not
enough: on 2026-11-28 the battery build was flashed with a `%.2f` in a
SensorTask `printf` — a violation of a rule written in this file, by someone who
had that file open, because running the audit was a step I had to remember.
`tools/upload_gate.py` is now wired into `env:esp32` as
`extra_scripts = post:tools/upload_gate.py` and registers a pre-action on the
upload target; it calls `tools/float_audit.py` rather than repeating its rules,
so hook and check cannot drift. Witnessed in both directions on that date: a
`Serial.printf("gate probe %.2f\n", 1.0)` planted in `main.cpp` made
`pio run -e esp32 -t upload --upload-port /dev/ttyUSB0` print
`*** upload refused: tools/float_audit.py failed` and stop with **no `Wrote` and
no `Hash of data verified` line** — the board was not touched — while the same
tree with the same violation still **built** (`pio run -e esp32` SUCCESS), so
the hook gates the flash and not the compile. Two implementation notes for
whoever edits it: PlatformIO execs the script text, so `Import("env")` is
required and there is no `__file__`; and the pre-action is called with
`source`/`target`/`env` keyword arguments, from which raising is what reliably
stops the target (`env.Exit` died in the action wrapper).

`hw_accept.py` checks the boot console (fresh boot banner, ≥2 HB lines
matching the soak_logger contract, no SAFE/FATAL, `settings: N keys from
NVS`, `control: SP=…`, `web: AP "…"`, `log: LittleFS mounted, N dives,
seq a..b, used X of Y bytes`, a `surface: N records, seq a..b` line and a
`clock:` line) and then runs the
**refusal matrix**
over the wired handset: `AUTO` cold → `ERR predive required`; `SET SP2`
mid-dive → `ERR dive locked`; `SET WATER_DENSITY` mid-dive → `ERR dive locked`,
then `GET WATER_DENSITY` **still mid-dive** to ask which ruler that dive is
actually running on, and the same write accepted after `DIVE END`; `WIFI ON`
mid-dive → `ERR wifi locked in dive`; `CAL AIR` mid-dive → `ERR cal locked in
dive`; overlong line → `ERR line too long`; junk → `ERR unknown command`;
`GET AP_PASS` / an over-long value → `ERR value too long` / the same passphrase read
back unchanged. Every
one of those is a host-tested invariant — the bench exists to prove the wire, not
the logic. Two rules this matrix now follows, both learned the hard way (see C3-a
"The ruler is dive-locked"): a refusal probe never uses a **range endpoint** (a
boundary value can be refused by a second rule, and the entry passes for the wrong
reason — that is exactly what hid a dive-lock regression for one run), and a
locked write is graded by **reading the value back while the refusing state still
holds**, never by trusting the `ERR`.

**A boot line that is easy to read as noise, and is not.** Since 2026-11-28 the
loader prints the values it refuses out of NVS:

```
settings: NVS VBAT_MIN="10.500" refused (out of range) - the registry default for that key is used instead
settings: 35 keys from NVS
```

That is the tightened `VBAT_MIN` band (2.80–4.50 V, derived from `VBAT_CELLS`)
doing its job on metal: 10.5 was still sitting in this board's flash, the board
said so by key name and value, and the number the rest of the firmware used was
the chemistry default. Same boot, three readings that line up: HB
`vbat=3.62…3.65 batlow=0 al=0x0000` where the same bench had printed
`vbat=4.92 batlow=1`, and the handset readout showing `batt 3.64 V` with no
battery marker on screen. Two things to keep straight about that line: the
refused value is **not rewritten**, so it is refused at every boot until
something writes a new one — the stale number is still in NVS on this board; and
`hw_accept.py` does not grade this line yet, so the sentence above is a hand
check, not a gate.

The `log:` boot line is a check, not decoration. A LittleFS mount that fails is
answered with a format, which erases every dive on the partition, and the core
does that in silence; the line says how many dives the mount found and warns if
it had to format. A dive computer that quietly eats its own history is worse
than one that says the log is offline.

The `surface:` line is a check for the same reason and a newer one. The surface
log (calibration verdicts and pre-dive results, `/surface.bin`, §"The surface log"
below) has no dive file and **no handset command**, so that boot line plus
`GET /surface.csv` are the only two ways anyone can see it after the moment the
verdict happened. It prints in all three states — records with a seq range,
`no records yet`, or `** /surface.bin will not read` — because an unreadable log
and an empty one otherwise look identical, which is the exact confusion the line
exists to prevent. Absence of the line is a FAIL, and a replay of a pre-feature
build's console log proves the check can fail.

Two things the harness did NOT do until 2026-11-23, and both let a real fault
through:

* **It scored `GET T` as PASS while that command was rebooting the board.**
  `GET T` answers with a `T,` line, and the controller also streams `T,` at 2 Hz
  unprompted, so a prefix match proved nothing. `hw_accept.py` now *anchors on
  the cadence*: it waits for a streamed line, sends immediately after it, and
  requires a matching line within 450 ms — the next unsolicited one cannot
  arrive for another 500 ms, so what it finds is the reply. `GET D` (0.5 Hz) is
  checked the same way.
* **A crash in the middle of the matrix looked like ten unrelated timeouts.**
  The console is now kept open with a reader through the whole handset phase, plus
  `--watch-tail 12` seconds after the last command (the matrix itself runs in ~2 s,
  and HB beats every 5 s, so without the tail the headroom checks have nothing to
  read). Any `Guru Meditation`, stack-canary, `** SAFE MODE`, `!! FATAL`,
  `PRIOR FAULT` or `reset reason: PANIC` in that window is a named FAIL, and the
  `stk=` / `u2stk=` headroom HB reports must stay at or above 512 bytes.

### The watchdog margin is a measured number, not an assumption

`esp_task_wdt_init(3, true)` means a subscribed task that stops feeding for 3 s
aborts the rig. The supervisor's heartbeat-stall restart is the shipping answer
to the same stall, with budgets of `TASK_STALL_CONTROL_MS` 1500 ms for the control
task and 3000 ms for sensor/hud (`include/config/defaults.h`) — for a stalled
*sensor* task the two detectors are within a whisker of each other, and nobody had
measured which one wins or when. `TEST_SENSOR_STALL` cannot measure the watchdog:
it deliberately keeps calling `esp_task_wdt_reset()` while stalled, because it
grades the supervisor. A watchdog cannot be measured by a fixture that keeps it fed.

Two bench-only envs do measure it, and the difference between them is the point:

| env | subscription state during the stall | question |
|---|---|---|
| `env:esp32_twdtmeasure` | SensorTask **only** | how long the expiry takes with nothing else in the way |
| `env:esp32_twdtmask` | all four, like the shipping build | whether a healthy neighbour's feed re-arms the one hardware timer and hides the stalled task |

Both compile the supervisor's stall restarts out (so it cannot win the race) and
print the interval themselves:

```
pio run -e esp32_twdtmeasure -t upload --upload-port /dev/ttyUSB0
pio device monitor --port /dev/ttyUSB0 -b 115200      # interactive terminal only
```

`pio device monitor` refuses piped or redirected stdin — it is a TUI. For a
scripted capture, talk to the port with pyserial instead (the same lesson
`hw_accept.py` learned; opening the port resets the board, which is what starts
the clock here).

Do **not** read the interval off the `E (<ms>)` prefix on the panic line: that
stamp is not on the same epoch as `millis()` or `esp_timer_get_time()` in this
build, and subtracting them reports 14 s for a 3 s gap. The probe builds write the
expiry instant from `esp_task_wdt_isr_user_handler()` into a `.noinit` record and
print the difference on the next boot:

```
TWDTPROBE: sensor stalled at espMs=8006 (last fed millis=7995, that loop started 11 ms ago), sensor is the ONLY TWDT subscription: expect a task_wdt expiry
E (22347) task_wdt: Task watchdog got triggered. … - sensor (CPU 0)
E (22347) task_wdt: Tasks currently running: CPU 0: IDLE0 / CPU 1: IDLE1
E (22347) task_wdt: Aborting.
abort() was called at PC 0x400fc830 on core 0
reset reason: TASK_WDT
TWDTPROBE: task_wdt expired 3061 ms after the last fed loop (stall->expiry interval, one clock, measured on the board)
** SAFE MODE: acknowledge over the handset link (ACK) or power-cycle after fix
```

Measured on the controller, two boots per build (`logs/twdt_measure_1.log`,
`logs/twdt_mask_1.log`): **3061** and **3011 ms** with SensorTask the only
subscription, **3059** and **3019 ms** with all four alive. So:

* the timeout is 3 s plus the console dump — the number `esp_task_wdt_init` asks
  for is the number the board delivers;
* **a neighbour's feed does not mask a stalled task.** Keeping hud, control and
  uart2 subscribed changed the interval by tens of milliseconds, not by seconds.
  `esp_task_wdt_reset()` sets the calling task's bit; the ISR fires on the timer's
  own period, names the subscriptions whose bits were not set, and re-arms the
  counter itself. The dump says exactly that: only `sensor` missed, while both idle
  tasks were running;
* the chain the review predicted is real: `abort()` → `rst:0xc (SW_CPU_RESET)` →
  `reset reason: TASK_WDT` → the next boot forced into **SAFE MODE**.

Two claims this settled:

* **No idle task is subscribed in this build.** `sdkconfig.h` sets
  `CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU0 1`, but disassembling the linked
  image shows `esp_task_wdt_init` (0x400fc840) calling `esp_intr_alloc` and
  `periph_module_enable` only — no `xTaskGetIdleTaskHandleForCPU` (0x4008deec), no
  `esp_task_wdt_add`. `esp_task_wdt_add` registers the idle hook only when the
  handle passed *in* is an idle handle, and every registration in `src/` passes
  `NULL` for a real task. The `IDLE0`/`IDLE1` in the panic dump are what was
  *running*, not what was subscribed. A review premised "the CPU0 idle task trips
  the watchdog when a pinned task hogs the core" described a mechanism this
  firmware does not have.
* The SDK's 5 s decides nothing: the linked image has exactly one call to
  `esp_task_wdt_init`, inside `setup()`. (`libfreertos.a` does carry the symbol as
  an *undefined* reference in `port_common.c.obj` — the older comment here claimed
  no archive mentioned it at all, which was too strong.)

Do **not** leave either probe build as the flashed image: they stall on purpose.
Re-flash `env:esp32` and confirm from the boot banner (`reset reason:` + mode),
not by assuming what is on the chip.

### The web surface under load — the control chain is insulated, the listener is not

`worst=` on HB is the slowest ControlTask cycle-to-cycle span since the last beat.
Every `worst=` sample this repo keeps (639 of them, across every acceptance and
soak log) peaks at **505 ms** (`logs/accept_20261127_122109_watch.log`, a `CAL AIR`
leg; the maximum before that run was 457 ms), and quiet benches beat at 4–300 ms. Against the measured ~3 s expiry that is ~2.5 s of
margin — not the negative margin a review implied when quoting a 3254 ms figure
that appears nowhere in this tree.

What had never been measured is the load, so `tools/web_storm.py` exists: it
floods the HTTP surface the dashboard really uses (`/`, `/style.css`, `/app.js`,
`/surface.csv`, `/dive/N.csv` — the `.csv` routes are LittleFS reads on the same
SPI flash the dive log writes to) while reading the console, so the firmware's own
`worst=` is collected during the flood. **Every storm row below is a surface
storm.** A dive that is open is reachable from the web for only a few hundred
milliseconds after the dive edge (`DIVE START` posts the dive, then takes the AP
down; measured in the dive-lock leg below), and since 2026-11-28 the `/dive/N.csv`
route refuses mid-dive as well (`409 export locked in dive`), so the "flash
contention during a dive" number the review asked for cannot be produced on
purpose — which is why that item (docs/REVIEW.md §1 P2) closed as a policy:

```
~/.platformio/penv/bin/python tools/web_storm.py --seconds 40 \
    --console /dev/ttyUSB0 --nmcli-profile ESP-CCR-3828 --log logs/storm.log

# and, since 2026-11-28, handset LOG EXPORTs in the SAME window: the same SPI
# flash read from both transports at once, which is the heaviest deliberate flash
# load this bench can build now that a live dive cannot be exported at all
~/.platformio/penv/bin/python tools/web_storm.py --seconds 40 --clients 8 \
    --console /dev/ttyUSB0 --handset-port /dev/ttyACM1 \
    --nmcli-profile ESP-CCR-3828 --log logs/storm.log
```

The `worst=` ceiling is not a number in this tool: it is `HB_WORST_CYCLE_MS` imported
from `hw_accept.py`, and each run opens by printing the reboot budget it read out of
`include/config/defaults.h` (`stall budget read from include/config/defaults.h:
1500 ms`) and closes by printing the margin as a percentage of it. Same field, same
grade, both tools — the review's §2 row "the stall warning and the stall reboot were
the same number written three times" was closed in `hw_accept.py` on 2026-11-27 and
`web_storm.py` was found still carrying its own copies a day later (`--max-worst
default=800` and a hand-typed "measured watchdog expiry 3011..3061 ms" in its own
failure text). `tools/web_storm.py --selftest` (62 cases today, no board) pins that join and
the request counting; `logs/stormgrade_mutation_20261128.log` names the 34 mutations
and the case each reddened.

Measured on the 2026-11-27 build, 25 s windows, console watched, two passes of each
configuration (`logs/storm_final_c4.log`, `..._c8.log`, `..._c16.log`,
`..._c24.log`). The board-side numbers, read out of the controller's own heartbeat,
are stable:

| clients | held half-open | max `worst=` | max HB gap | `cfggen=` | fatal markers |
|---|---|---|---|---|---|
| 4 | 0 | 4–6 ms | ~5.0 s | 3/3 unchanged | none |
| 8 | 0 | 4–9 ms | ~5.0 s | 3/3 unchanged | none |
| 16 | 0 | 4 ms | ~5.0 s | 3/3 unchanged | none |
| 24 | 120 | 4–8 ms | ~5.0 s | 3/3 unchanged | none |

Those rows are the board's, and they are stable; **the client-side counts that came out
of that version of the tool are not trustworthy** — see the counting corrections under
the 2026-11-28 runs below, and docs/REVIEW.md §5.

That is the answer to the review's question. In every configuration the control
cycle's own margin moved by **single-digit milliseconds**, the HB beat kept
arriving about every 5 s, and no reset, panic or SAFE entry appeared. AsyncTCP and
the WiFi driver are pinned to core 0; the chain owns core 1. The premise "a web
backlog could push a control cycle past the 3 s watchdog" is measured now rather
than argued: the quantity the watchdog measures never moved by even a factor of ten.

The **client-side** counts are a different story and are not credited to the
controller: at the same 8-client setting, one pass answered 101 requests (60×200,
23×404, 10×503, 8×302, 636 KB) and the next pass answered none with 38 connects
timing out. The logs kept in `logs/` are the SECOND pass — the sweep overwrites its
own filenames — so the 101-request pass is quoted here as an observation, and the
files show the silent one. That spread is larger than any effect the board could have, so on this
bench the HTTP failure rate measures the 2.4 GHz link and the PC's own association
as much as the server — an earlier run caught NetworkManager keeping
`ESP-CCR-3828` "activated" while ARP for 192.168.4.1 was `INCOMPLETE`. The tool
prints every outcome (including the errno of each failed connect) and grades them
against `--min-ok`; that floor used to be an absolute 50, and it is now derived from
the shape of the run, because 50 was more than the 8-client × 25 s shape could
attempt, and part of that pass-to-pass spread was the counting defects in the
next section rather than the radio.

One client-side count that IS controller-side: the exports answered
`503 "no memory for export"` (`src/comms/web_server.cpp:307`; the surface-CSV route's
identical refusal is `:339`) when the file would not fit in
RAM — 10 of the 101 answers in that pass. The web layer refuses honestly instead of
truncating a dive export, which is the designed behavior and now has a bench
observation behind it.

Three honest limits on those numbers: the board was at the **surface** — and that is
now the only option, not an omission: a dive that is open cannot be exported from
either transport (docs/REVIEW.md §1 P2), so "exports racing a dive's row writes" is
unreachable by policy rather than merely unmeasured; the flood is HTTP-only, while the
live telemetry the page shows arrives over a WebSocket this tool does not speak; and
everything is counted at the client over 2.4 GHz, so the unanswered connects include
whatever the radio and the PC's own association contributed.

### The two-transport storm (2026-11-28) — the load P3 could still ask for

`--handset-port` runs handset `LOG EXPORT n` in the same window as the web flood: one
board, one SPI flash, the same whole-dive read arriving from two transports at once.
That is the heaviest flash load this bench can build deliberately now that the dive
window is locked, and the run reports `worst=` against the budget it read rather than
against a remembered number:

| configuration | answered / attempted | handset exports | max `worst=` | vs 1500 ms | verdict |
|---|---|---|---|---|---|
| 8 clients, 0 half-open, + handset | 62 / 119 | 13 acked, 104 rows | 9 ms | 0.60% | 1 failure (the recovery leg, corrected below) |
| 8 clients, 0 half-open, + handset, after the recovery fix | 17 / 94 | 13 acked, 104 rows | 9 ms | 0.60% | 0 failures, 1 not evaluated (thin load) |
| 24 clients, 120 half-open, + handset | 0 / 240 | 13 acked, 104 rows | 5 ms | 0.33% | 1 failure: the flood answered nothing |

`logs/storm_twotransport_20261128_c8c.log`, `..._c8d.log`, `..._c24.log` (console
captures: the `_console.log` pairs). One row per file on purpose: an earlier 8-client run
was re-run under the same `--log` name and overwrote its own artifact, so its numbers are
quoted in docs/REVIEW.md as unbacked rather than cited.

The last row is not a bench hiccup being excused: holding 120 half-open connections shut
the listener for the whole 40 s window and it came back **29.3 s** after the flood
stopped, while the control chain sat at 5 ms and the HB beat went on arriving every ~5 s.
The tool fails that run on the client side and that is the correct verdict — the load
never landed, so its `worst=` is not a margin under load. The other two rows agree on the
thing P3 asked about: the heaviest deliberate flash load available here moves the control
cycle by single-digit milliseconds, six tenths of a percent of the reboot budget.

**The recovery leg is the part to read before trusting any of those verdicts.** The first
c8c run failed with "still not answering 90 s after the flood stopped: the dashboard did
not come back on its own", and that sentence was about the bench, not the board: half an
hour later the same board answered `GET /` in 0.04 s. The leg had no way to know, because
it stopped reading the console before it probed (that run's log ends at 48.7 s of a 130 s
run) and its probe reported every failure as "no answer", so EHOSTUNREACH and
ECONNREFUSED looked identical in a window that had already printed 51 connect timeouts.
Now `probe_outcome()` returns the status **and the errno name**, the console stays open
through the leg, the leg re-arms the PC's association once and says so — the re-run
prints `answered again after 13.4 s (after re-arming the bench's association)` — and a leg
whose probes all failed with EHOSTUNREACH/ENETUNREACH is **NOT EVALUATED**, not a firmware
failure.

**And a warning about the address, because it burned an hour:** the board is
`192.168.4.1`; `192.168.4.2` is the lease wlan0 gets **from the board's AP**, i.e. this
PC. Probing `.2` answers with the PC's own refusals and a 0.02 ms ping, which reads
exactly like a live board with a dead listener. Two such artifacts are kept to make the
mistake visible — `logs/cap_probe_20261128.log`, `logs/recover_probe_20261128.log` — and
both are wrong. While at it: "opening the console pulses a reset" does **not** reliably
happen on this bench. Check the heartbeat's monotone `smp=` counter, not `c0=`/`c1=`/`c2=`
(those are per-window loop counts and cannot witness a boot).

Getting there found several defects in the tool's own measuring, all in
docs/REVIEW.md §5 and all now pinned by `--selftest`: the client held its socket for
the **whole window** instead of the 4 s its description promised, so "N clients" was N
requests; an answer that arrived and then met silence (keep-alive, i.e. every page
fetch) was counted as a read timeout and **not as an answer**, so a run printed
`answered-200 2` beside `read-timeout 21` for a server that had answered everything;
and `--min-ok` was an absolute 50, which at 8 clients × 40 s the shape cannot reach.
The floor is now derived from the shape (`clients × seconds / (hold + connect)`, one
sixth of it — a floor whose only job is to catch the run that reached nobody), the
attempted count and the answered ratio are printed, and a flood that answered under a
quarter of its attempts gets its load claim marked **NOT EVALUATED** rather than
passed or blamed on the board. The export half also lied once, in the other direction:
`13/13 acked, 0 rows streamed` for exports that had streamed 160 lines, because the ack
and the rows it announces arrive in the same window — caught by the very check written
for it, which is why that run reached a table only as a FAIL.

The tool also refuses the easiest false pass: it polls until the server accepts a
connection before the window starts, can re-join the access point with
`--nmcli-profile`, and fails the run with "the flood never reached the controller"
if it never did. It needs that, because on the first run the console open reset the
board, NetworkManager kept `ESP-CCR-3828` "activated" while ARP for 192.168.4.1
went `INCOMPLETE`, and 240 connects answered nothing. A load test that quietly
loads nothing is the easiest false PASS there is.

### The heap is on the wire: `heap=` / `heapmin=` / `heapbig=` / `expref=` / `expab=` (added 2026-11-29; `expab=` appended by §1 P15 the same day)

The heartbeat grew four fields at its tail — append-only, after `railstate=` — and
§1 P15 appended a fifth, `expab=`:

```
HB st=0 c0=1578 … cfggen=1/1 vrail=0.00 railstate=3 heap=191204 heapmin=191192 heapbig=110580 expref=0 expab=0
```

and `GET HEAP` answers `HEAP,<free>,<min>,<big>,<refusals>,<aborts>` on both
transports, from
the same counters (`src/comms/heapwatch.{h,cpp}` is the one owner; the console and the
handset are two readers of it, never two copies). Why `heapbig` and not `free` is the
field that matters: until §1 P15 an export route asked for its block **in one
allocation**, so a board with 162 228 free and 36 852 in its biggest piece refused, and
`free` alone would have read as healthy. The ruler is the firmware's own number —
`kExportBlock` in `src/comms/heapwatch.h` — read out of that header
by `hw_accept.py` at import (`firmware_export_block()`), exactly like the stall ceiling
comes out of `defaults.h`. `web_storm.py` and `web_probe.py` import that reader; a
second hand-typed 64 KB in a tool reddens `--selftest`. Since §1 P15 **no route
allocates that block** — the routes stream — so a low `heapbig` is headroom, not a
refusal cause, and the tools say so: `heap_fragment` and `web_storm` grade a
block-under-ruler flood with client 503s as NOT EVALUATED instead of the old
"as arithmetic" PASS, and the cross-language scan pins that no export route mentions
`kExportBlock` any more. The counter pair is now two facts: `expref=` refused before
starting, `expab=` cut after the 200.

What each tool now says, with the witness from the day it landed:

```
# storm: the memory line sits beside the answer tally, and the refusal pairing is
# graded against the beats, not guessed
~/.platformio/penv/bin/python tools/web_storm.py --seconds 40 --clients 8 \
    --console /dev/ttyUSB0 --nmcli-profile ESP-CCR-3828 --log logs/p12_storm_8c_d_20261129.log
#   memory (HB beats)  9 beats: min free 117928, board floor 117928, biggest block
#   down to 38900, firmware export refusals 19 (the export routes ask for 65536 in
#   one block);  answered-503  19   ->  PASS, as arithmetic: 19 counted, 19 seen,
#   and the block was under the ruler in the beats that carried them. 0 failures.
#   logs/p12_storm_8c_d_stdout_20261129.log is the report,
#   logs/p12_storm_8c_d_20261129.log the console beats it reads

# soak: the summary line says what the beats could not have served
~/.platformio/penv/bin/python tools/soak_logger.py --port /dev/ttyUSB0 --hours 0.01 --logdir logs
#   heap: min free 191204, board floor 191192, biggest block ever seen down to
#   110580, exports refused 0 (max in one boot, 0 beats carrying one) — every beat
#   could have served a 65536 B export      logs/p12_soak_20261129.log
```

Three states, and the middle one is the point. Block ≥ the ruler and no refusal is a
**PASS**; block under the ruler with **no client refused** is **NOT EVALUATED** — the
beat is 5 s apart from the export request, and on 2026-11-29 a second 8-client flood
took the block to 31 732 while its own export requests happened in a better moment
(`logs/p12_storm_8c_b_stdout_20261129.log`), which is not evidence that the flood could
have served an export; and a client 503 the firmware did **not** count is a **RED**,
because then the counter and the wire have come apart. `hw_accept.py`'s memory legs add
two more joins: `heapmin=` must never rise across beats (a rising floor is the shape of
two independent counters, which is exactly the dead private `g_minHeap` this change
removed), and the handset's `GET HEAP` floor must sit inside the bracket the console's
beats make.

`heapmin` is a floor **of samples**, not a record: the lowest value between two beats is
not reported, and one line can briefly carry `heapmin > heap` while a sample and its
floor land in different orders. Both limits are in `docs/HANDSET_PROTOCOL.md` §4 next to
the line, and `soak_logger --selftest` pins the second one (it must report the pair as
it arrived, not "fix" it).

What pins all of it: `test/test_heapwatch` (host cases including the two
cross-language scans — every bench tool must parse `heapbig=`, and the protocol document
must publish `HEAP,<free>,<min>,<big>,<refusals>,<aborts>` verbatim), the `GET HEAP` router case,
and the four tools' `--selftest`. The graders were also broken on purpose in both
directions: 14 mutations, all caught, in `logs/p12_mutation_20261129.log` — the ruler's
`>=` → `>`, a rising floor let through, a refusal reported clean, the handset↔console
join dropped, `soak_logger` matching the tail while capturing nothing from it, a
fragmented flood promoted from NOT EVALUATED to PASS, and the pairing never called.

### Streaming exports: what the bench must now look for (§1 P15, 2026-11-29)

The two web CSV routes no longer malloc a 64 KiB block: they stream chunked rows
through the same walker the handset's `LOG EXPORT n` uses. That changes what a
refusal and a truncated file mean, and the bench tools follow:

* **Two 503s, two facts.** `503 "no memory for export"` (the response object did not
  fit) raises `expref=`; `503 "export already streaming"` is the static slot pool —
  two dive streams + two surface streams — full, and deliberately raises nothing.
  `web_probe` and `web_storm` classify every 503 by its body and only pair
  memory-worded (and unworded) ones against `expref=`; a 503 with no readable body is
  reported in its own bucket, never guessed. A third concurrent download answering
  `export already streaming` is the cap working, so it is reported but never reddens
  a leg.
* **A file can now arrive short after its 200**, and both sides carry the witness.
  The board: `expab=`, sixth `HEAP,` field, bumped only when the firmware itself cut
  the stream (the dive edge reaching a dive-file read, re-asked per chunk, or a
  surface compaction moving records under a running download) — never when a client
  hung up. The client: the page compares the surface identity row's count, or the
  dive `M,` trailer's promised snapshot/event counts, against the rows that arrived,
  and a dive with **no trailer row at all** is flagged truncated in its own right.
  `hw_accept` and `heap_fragment` grade `expab=` == 0 and monotone on legs whose
  shape has no dive edge and no compaction; a capture without the field (any pre-
  2026-11-29 leg) grades NOT EVALUATED, never a quiet zero.
* **The block crossing is a measured number, not folklore.** On this firmware's own
  fixture, the CSV text passes 65 536 B between 914 rows (65 535 B) and **915 rows
  (65 607 B)** — ≈6 h 57 min at the bench's 30 s dive grid — and `test_logfmt`
  bisects that every run (`test_the_block_crossing_is_measured_not_remembered`) so a
  row-format change moves the number instead of letting a stale one stand. The old
  buffered path died earlier still: its whole-file slurp capped at 48 KB, crossed by
  a dive file at 1327 rows, and a dive past the cap answered `no such dive` while
  sitting readable on the flash. Both caps are gone; the soak-sized fixture (1400
  rows, 100 527 B of CSV) streams 486 rows past the ruler.
* **Metal witness, run 2026-11-29.** `logs/p15_witness_20261129.log` (dive-cycle +
  export-lock leg, 86 checks 0 failures, and the deliberate cut race: a stream
  caught by `DIVE START` arrives `200` + one row + no trailer, and `HEAP,`'s sixth
  field moves; after `DIVE END` the same URL answers whole and byte-identical on a
  re-fetch) and `logs/p15_storm_8c_a{,_stdout}_20261129.log` (the P13 heavy shape
  rerun: `heapbig` down to 59 380 — under the ruler — with **0** memory refusals,
  flat `expref=`, and the leg's single 503 classified and reported as the slot cap,
  not paired) against P13 legs d/f/i (17/29/33 client 503s). The graders for this
  section were planted wrong and caught like the others: **18/18** in
  `logs/p15_mutation_20261129.log`.
Two of those taught something: the `soak_logger` one first surfaced as an `IndexError`
that killed the selftest instead of naming the broken contract, so the contract check
now reads through a bounds-checked getter; and the `GET HEAP` byte-identity mutation
reddened six checks at once, which is how the shape gate proved it was load-bearing.

---

### Where the fragments live: `tools/heap_fragment.py` (added 2026-11-29, §1 P13)

§1 P12 put four memory fields on the beat; this tool spends them. It walks **one boot**
through five labelled phases and reports `heapbig` per phase — its minimum **and** the
state the window ended in — because §1 P13's questions are separable only in time:

| phase | how the leg produces it | what it asks |
|---|---|---|
| `idle` | nothing asked | was the block already under the ruler before anyone asked? |
| `flood` | `web_storm.py`'s clients, paths and shape-derived floor, in this window | does the load take it under? |
| `after` | load stopped, access point still up | does it unwind on its own? |
| `ap-down` | `WIFI OFF` on the handset link (UART2) | do the radio's structures hold what is left? |
| `ap-up` | `WIFI ON`, then the bench's own rejoin | does the answer survive the radio coming back? |

```
# one boot, ~9 min (leg h's capture ends at 522 s): 12 clients + 160 half-open for 150 s,
# 150 s of nothing, radio down, radio up
~/.platformio/penv/bin/python tools/heap_fragment.py \
    --console /dev/ttyUSB0 --handset /dev/ttyACM1 --nmcli-profile ESP-CCR-3828 \
    --clients 12 --half-open 160 --seconds 150 --after 150 \
    --log logs/p13_fragment_20261129_h.log
#   phase     beats  min free    floor  block min  block max  block tail  ref delta
#     idle       10    190832    63580     110580     110580     110580          0
#     flood      33    136864    63580      65524     110580      94196         17
#     after      31    189304    63580     110580     110580     110580          0
#     ap-down    15    190840    63580     110580     110580     110580          0
#     ap-up      15    181028    63580     110580     110580     110580          0
#   does the load fragment the block .... YES: idle min 110580 -> flood min 65 524
#   does it unwind when the load stops .. YES: the last 4 beats with no client connected are back over the ruler
#   does taking the AP down free it ..... NOT EVALUATED: the block was already over the ruler when the radio went down
#   does the radio coming back change it  SAME: ap-down min 110580, ap-up min 110580
#   10 PASS, 0 failure(s), 0 not evaluated
#   logs/p13_fragment_20261129_h_stdout.log is the report, ..._h.log the beats it reads
```

**The four phase answers are readings, not verdicts.** `does the load fragment the block`,
`does it unwind when the load stops`, `does taking the AP down free it` and `does the radio
coming back change it` each print `YES` / `NO` / `SAME` / `CHANGED` / `NOT EVALUATED` with
the two numbers they are keyed on. A leg that printed PASS for "the sockets hold the
fragments" would be a claim about AsyncTCP's internals; this one says which number moved.
The first two are gated on the load claim, because "the load did it" is exactly what that
claim establishes. The last two are **not** gated on it: a low block is a state of the
machine whether or not this leg proved who made it — and when the load did not grade, the
answer says so ("the state is unattributed") and the "what this instrument cannot say"
block says it again.

**A phase's minimum and its ending state are different numbers, and the last two answers
use the second.** `block tail` is the highest block in a phase's last four beats: the state
the next phase starts from. Keying the AP question on the minimum printed "the access point
went down and the block came back" for a leg whose own report showed the block already back
over the ruler before anyone touched the radio — its minimum was 61 428, its last four
beats 110 580, and the wired read at that same boundary said 86 004
(`logs/p13_fragment_20261129_d_stdout.log`, and docs/REVIEW.md §5).

**The radio state is witnessed twice, from two transports.** The leg sends `WIFI OFF` over
**UART2** — never the USB console, which is a monitor — and then grades the console's words
rather than its own intent: `wifi: radio down (diver's WIFI OFF)` and `wifi: radio up
(clear)` must both appear, the `ap-down` beats must lie between them, and the firmware's own
`GET WIFI` on the wired link must answer `on=0` at those edges. On leg H the console check
reads "14/15 ap-down beats inside that window (1 before the console's own radio-down line,
which is the command taking effect, and 0 after the radio-up line)" and the wired one
"on=[0, 0] through ap-down, [1, 1] at ap-up, with [0, 0] stations associated". Those two
checks caught, on their first run on metal, that the beats were stamped by raw
`time.monotonic()` while the console lines were stamped relative to the reader: 14 beats at
118 548 s against a radio line at 286 s, and both AP answers correctly declined
(`logs/p13_fragment_20261129_f_stdout.log`, `..._g_stdout.log`).

**The bench loses its own association under these shapes, and the leg says so.** At 12
clients + 160 half-open the board's AP stopped answering this PC mid-window: 368
`EHOSTUNREACH` after a clean start (`logs/p13_fragment_20261129_b.log`) and 24 at 8 + 100
(`..._c.log`). The flood watcher re-arms the association once inside the window, counts it,
and hands the number to the grader. The load claim itself is keyed on `web_storm.py`'s
shape-derived floor — *the floor's only job is to catch the run that reached nobody* — so
the bar H's 96 answered of 482 attempts clears is the same bar a window carrying 24
unreachable connects has to clear (`..._c.log`: 96 of 280, and it grades), while a window
that answered 32 of 545 does not (`..._b.log` is that RED). An
earlier cut keyed on the errno names instead and called a 96-answered window unloaded; that
is in docs/REVIEW.md §5.

The capture is flushed at every phase boundary and from the handset session's exit, so a leg
that dies in `ap-up` still leaves `idle`/`flood`/`after` readable, and that same exit path
restores `WIFI ON`: a leg that raises between the two words must not leave the board's
access point down for the next operator.

**Nine legs ran on 2026-11-29** (`logs/p13_fragment_20261129_a…_i`, shapes from 8 clients +
100 half-open up to 16 + 200, the heaviest taking 580 s of wall clock); what they measured is
written up in docs/REVIEW.md §1 P13.
The heaviest shape, `i` at 16 + 200 for 180 s, is the one that went deepest — a flood-phase
`heapbig` of 12 276 against the 65 536 the routes want — and it is also the leg whose
refusal pair disagreed by one (36 counted, 33 seen), which the tool prints as arithmetic
rather than hiding.

What pins it: 64 checks in `--selftest` (planted beat streams for every answer — the
fragmented boot, the relaxing boot, the boot already low before anyone asked, the
dip-and-recover boot with leg D's numbers, a leg with one beat per phase, a boot that
started mid-leg, a radio that never moved, a radio window that closed early, a window that
was mostly beats taken before the radio went down, and a window that reached nobody), scans
of the tool's own source for the wiring a passing run would otherwise hide, and 37 named
mutations in `logs/p13_mutation_20261129.log` — all caught. Three of those mutations are
probed by the **firmware's** test, not the tool's: `test/test_heapwatch` greps this tool and
reddens if it stops importing `HB_HEAP_RE`, stops applying it, grows a `heapmin=(` regex of
its own, or grades memory without `FIRMWARE_EXPORT_BLOCK`. That cross-language guard exists
because a scan written inside the file it scans can be edited away by the edit that breaks
the rule — measured, not assumed: a whole-file `sed` over this tool rewrote its own ruler
check and the check passed on the broken file, while the C++ scan reddened.

### `cfggen=` — the applied rules as a generation pair

HB ends with `cfggen=<published>/<chain>`: how many control-configuration
generations the settings path has published since boot, and which one ControlTask
last read (`control/configbox.h`). Equal means the chain is running exactly what
the last `SET` produced. One apart is normal and bounded; more than that means a
control cycle stopped reading, which is the failure the supervisor reboots for,
one beat earlier. The chain half comes from the same read that carried the values,
never from a later `configGeneration()` query. `hw_accept.py` grades all three
rules — field present, chain never ahead, chain at most one behind — and
`--selftest` carries a lying capture for each.

### The radio drops at DIVE START — stress it, do not trust one clean run

`DIVE START` turns the WiFi off physically (PLAN 9: milliamps and an antenna in
water), and that teardown is a race against the driver's own worker. On
2026-11-23 it asserted inside ESP-IDF (`spinlock_acquire` in
`semphr_give_wrapper <- ieee80211_ioctl_process <- ppTask`) and rebooted the
controller, in 2 of 4 acceptance runs. `comms::web::setRadio()` now only records
the intent; loopTask performs it after a driver drain. Check the ordering with:

```
tools/.../python tools/radio_stress.py --cycles 12 --log logs/radio.log
```

One `WIFI OFF` is a full `esp_wifi_stop()`; one `WIFI ON` is a full `softAP`.
The tool does **not** stop at "no crash" — a deferred action needs its
completion proven, so every cycle is graded on what the firmware itself reports:

| Per cycle | Why |
|---|---|
| `web: radio off` + `wifi: radio down (…)` within `--max-down` (default 3 s) of `WIFI OFF` | the intent was recorded *and* carried out (the `wifi:` line is the policy's, and names the cause; since 2026-11-26 the `web:` line no longer claims "dive") |
| `web: AP "…" on <ip> (heap N)` within `--max-up` (default 6 s) of `WIFI ON` | the diver gets a surface UI back; `OK` on the command means only that the intent was recorded |
| exactly N down and N up over N cycles | a pending change that gets reversed before loopTask acts is silently cancelled (coalescing), which is correct for a 0.5 s dive and a fault for a real one |
| identical AP **name** every cycle, and a MAC tail present | a renamed AP, or one without the `-XXXX` tail, is a network the phone that joined before the dive cannot rejoin |
| heap from each AP line | drift over cycles = a leak on the dive path. Measured: −192 B over 12 cycles, i.e. the 2.5 KB drop on the *first* cycle is one-time driver allocation, not per-dive |

Measured timings: radio down in 0.36–0.56 s, AP back in 0.31–0.51 s. `loopTask`
polls for a pending radio change every 250 ms (it used to be 1 s) and `stop()`
drains the driver for 250 ms, so ~0.5 s is the expected worst case.

**Known console noise, not a fault:** `E (nnnnn) wifi_init_default:
esp_wifi_get_mac failed with 12289` appears on some teardowns. It is ESP-IDF's
own read inside `esp_wifi_stop()` — the Arduino WiFi library never calls
`esp_wifi_get_mac` anywhere (`WiFiProv` does, and that is not used here). It was
proved not-ours by re-injecting the firmware's earlier call order and watching
the marker land in the same place either way. `hw_accept.py` and
`radio_stress.py` report it as a note and do not fail on it; a check that fires
on healthy hardware is worse than no check.

**What that tool still cannot prove:** the page and the WebSocket actually
serving after a radio cycle. `radio_stress.py` never opens the network — it reads
the console. For that there is `tools/web_probe.py`, next section.

### The radio is policy now: auto-off/auto-on, and how the bench watches a machine that acts by itself (added 2026-11-26)

`WIFI ON|OFF` is the diver's **intent**; the physical AP additionally refuses itself
to depth and to idleness, and returns on its own. The state is one query on either
transport — `GET WIFI` → `WIFI,<on>,<held_by>,<idle_left_s>,<stations>` — and one
console line per transition, `wifi: radio down (depth)` / `wifi: radio up (clear)`.
`web: radio off` still prints on every teardown, but it lost its `(dive)` suffix:
since the policy, the reason is not always the dive, and the reason-bearing line
is the policy's. (The matrix's console watcher counts both.)

Four keys tune it, plain `SET`, live without a reboot (spec §6): `WIFI_IDLE_MIN`
(**0 = never off**, default 10), `WIFI_OFF_DEPTH` (2.0), `WIFI_ON_DEPTH` (1.0),
`WIFI_ON_HOLD_S` (60). `WIFI_ON_DEPTH` above `WIFI_OFF_DEPTH` **oscillates by
design** — the firmware will not silently fix settings it cannot express a bound
for; watch it flap on `GET WIFI` and fix the settings.

Two opt-in legs, both graded on the wire AND the console (and provable — every
grader has lying captures in `hw_accept.py --selftest`):

- **`--wifi-idle [--wifi-idle-wlan wlan0]` (~100 s, no hands needed).** Sends
  `WIFI ON` (an intent event — it rewinds the idle window to *now*, so the fire is
  a deterministic minute away rather than whenever boot's window aged out), sets
  `WIFI_IDLE_MIN=1`, then samples `GET WIFI` every 5 s and requires: the countdown
  seen strictly shrinking, the radio still up after 50 s of a 60 s window, a fire
  at 60–125 s blamed on **4 (idle)** with the console agreeing, `WIFI ON` restoring
  it (words outrank idle; they cannot outrank depth — that half is the other leg),
  and the setting restored to 10 on the way out.
  **`--wifi-idle-wlan wlan0` exists because of a specific bench trap:** the bench
  PC's own `wlan0` autojoins ESP-CCR from any earlier `web_probe`, and a connected
  station makes the idle rule **correctly refuse to fire**. The first idle run
  failed with the countdown pinned at exactly 60 s forever — which is not a dead
  timer, it is the rewind rule working, and it is undiagnosable unless the station
  count is on the wire. So `WIFI,` carries `stations` (field 5, the policy's input
  published like `DS,`'s `used`), the leg names the ghost station if it sees one
  instead of cascading four timer-shaped failures, and `--wifi-idle-wlan` uses
  `nmcli` to disconnect the interface before arming and rejoin it (name and
  passphrase read from the machine, not assumed) afterwards. If you skip the flag,
  `stations > 0` in the failure text tells you what to unplug.
- **`--wifi-depth` (~2–3 min, needs the operator's thumb).** The script reads the
  thresholds off the machine, prints `>>> SQUEEZE <<<`, polls `GET T` until the
  real sensor reads past `WIFI_OFF_DEPTH` (the thumb reaches ~5.5 m), and requires
  the radio down with reason **3 (depth)** within 5 s plus the console line. Then
  `>>> RELEASE <<<`, polls back under `WIFI_ON_DEPTH`, and requires the radio
  **still down at shallow+20 s** — the straight-shallow hold, the check a flap-prone
  build cannot pass — then up within `WIFI_ON_HOLD_S`+15 s and no sooner than the
  hold allows, console line included. If the cue goes unmet the leg FAILS with
  "operator cue not met": opt-in means un-run is a report, not a silent skip.
  Two bench truths from its first witness runs (2026-11-26): opening the console
  port does NOT reset the controller here (the boot banner never appeared, run
  after run — the port-pulse reset is the handset *bridge*, not the CP2102
  console), and the leg pre-checks `GET WIFI` and aborts if the radio is already
  down: a down→up latch cannot be witnessed from a state that is already down,
  and an abort costs no squeeze.

The mid-dive reason column is graded in the ordinary matrix too: `GET WIFI`
mid-dive must be exactly `WIFI,0,2,0,0` — the refusal `ERR wifi locked in dive`
says a request was denied; this line says the state is the one the denial promises.
And `grade_wifi` cross-grades the three changing fields against each other and
against the settings the same session read (`GET *`): an up radio has no holder,
a down radio has no countdown, the countdown never exceeds `WIFI_IDLE_MIN×60`, and
mid-dive is blamed on the dive — 10 lying captures in `--selftest` prove each rule
can fire.

Two harness lessons from getting this green, both old families. The matrix window
stopped at the **first** matching line, which `GET *` — now 36 keys, and the four
`WIFI_*` keys sit at the END of the table — provably truncated: the ruler grader
was reading an amputated line list. `GET *` has a `collect` window now; single-line
entries keep first-match. And `grade_wifi` read `pair[0]`, which on the leaked
tails these windows trade can be the *previous* answer's line — the grader scans
the pair instead.

The policy's console/protocol witnesses also made the old `WIFI OFF → "web: radio
off (dive)"` row in the radio-stress table read false, so it was changed with it;
`radio_stress.py` matches the prefix and needed no change.

### The surface web stack, with a station joined (`tools/web_probe.py`)

The handset is the in-water transport; the AP is how a diver reads the dive plan,
changes settings and pulls the CSVs at the surface. Both are supposed to be the
**same command path with the same refusals**, and until 2026-11-23 nothing on the
bench had ever proved it — this section used to say "join it from a phone and
look", which is not a check anyone can run twice and compare.

```
tools/.../python tools/web_probe.py --host 192.168.4.1 \
    --handset /dev/ttyACM1 --dive-cycle
```

It needs a station already joined to the controller's AP (SSID `ESP-CCR-XXXX`,
WPA2, password = the `AP_PASS` setting). **Joining is the operator's setup**: the
tool never connects, disconnects or reconfigures anything on the machine it runs
on, and only ever *scans* the air to confirm the AP is broadcasting. Checks that
need a link it does not have report `SKIP` ("not evaluated") rather than failing
the firmware for the operator's network.

| Phase | What it asserts, and why it matters |
|---|---|
| HTTP | `/` serves and is **byte-identical to `data/index.html`**. This is the check that found the page had never actually been installed (C2-f below). `/favicon.ico` is 204, unknown paths 302 → `/` (that redirect *is* the captive portal), `/app.js` 404 because the page is one self-contained file, `/surface.csv` 200 whose **first line is the `SURFACE,` identity row** (a file that starts with a data row has no count and no seq range, so a shed history reads as a complete one) |
| Surface log | the export graded against itself: identity count equals the rows delivered, the seq range spans them, every row carries all 13 columns, each known id carries its own name, an unknown id arrives as `id<n>` rather than being dropped, and a record with epoch 0 renders `clock-unset` instead of a 1970 date. Captured 2026-11-24: `SURFACE,1,11,1,11` over 11 rows, two of them `pre_dive_fail` at step 2, three `cal_air` rows with `value 0` — those are the history the mutated build (see below) wrote, and the export shows them rather than hiding them |
| Page (surface) | it can read the surface log (`/surface.csv` is referenced) and renders a record as words — `shed by capacity` and `pre_dive_fail` both present — because a page that shows a bare `16,4` has recorded the fact and lost the meaning |
| Page (self-contained) | references nothing external but itself. The AP has no uplink, ever, so any CDN or cross-site reference is a dead page on the day it matters |
| DNS | any name at all resolves to the AP IP — the other half of the captive portal (C2-e above: without it a phone resolves nothing and "the page does not load") |
| WebSocket | handshake verified against RFC 6455 (`Sec-WebSocket-Accept` recomputed locally, no library: the point is to verify the server, so a dependency would be verifying itself); the `#boot <uptimeMs> <freeHeap>` hello on connect; then every command's answer must end with a `#<n>` marker whose **n equals the answer's line count** — if it does not, the browser renders half a table |
| Equality | each command sent twice **back to back** — once over the WebSocket, once on UART2 — with identical non-stream reply lines. That is the project's central claim (PLAN: one command session, not one per transport). Each command asks on **its own web window** (handshake, ask, read, close): the board addresses replies per client, so a reply that arrives after its window has closed must be thrown away, not left on a shared connection for the next command to read as its own. A pair whose window never showed its **answer boundary** — the web's `#<n>` marker, or on UART2 the 2 Hz stream resuming — is `SKIP`/not evaluated after one retry on a fresh window, and the phase ends with its own check naming the pairs nobody compared. `--compare-retries` and `--compare-window` are there to exercise that path on metal |
| `--dive-cycle` | `DIVE START` from the browser takes the radio out from under the associated client (HTTP stops answering, the socket dies), the dive is then closed over UART2 — the web cannot close the dive that switched itself off, which is itself the argument for the handset being the in-water transport — and the AP is broadcasting again with a fresh WebSocket working |

Measured 2026-11-24 with the surface log, 62 checks, 0 failures; on 2026-11-23,
34 checks, 0 failures: radio unreachable under the client
0.5–1.0 s after `DIVE START`, AP back and serving 200 after `DIVE END`, page
25 445 bytes identical to the repo, all eight commands identical on both
transports, markers matched every answer (`GET *` → 32 lines, `#32`).

Four traps this tool walked into, all of them harness bugs that looked like
firmware faults — worth re-reading before adding a check:

* **`#` is not one vocabulary.** The server also sends `#boot <uptimeMs> <freeHeap>`
  when a socket connects. Treating any `#` line as the answer marker stopped
  reading at the hello, so every reply was attributed to the *next* command and
  all eight equality checks failed on good firmware. Match the marker shape
  exactly (`#\d+( dropped)?`) — and note its one group is the ` dropped` suffix, not
  the line count: a check that reads `group(1)` as the count is reading `None`.
* **A late reply is a late reply, not the next command's reply.** With one connection
  for the whole phase, a reply produced after its window closed was delivered to that
  same client and read by the following command — self-consistently, marker and all,
  since the marker counts the lines of the reply it belongs to. 13 of 15 pairs went red
  on good firmware (docs/REVIEW.md §1 P11, closed 2026-11-29). The fix is not to detect
  the slip: it is one connection per command, so a late reply has nowhere to land, plus
  a pair grade that calls a window with no answer boundary NOT EVALUATED.
* **A read window shorter than the answer truncates it.** The UART2 reader used to stop
  at the first 0.5 s `readline()` timeout, so a multi-line answer split by a link gap was
  compared half against the other transport's whole answer. On a transport with no
  end-of-answer marker, silence is not the end of an answer — only the stream resuming is.
* **Two separate passes compare different states.** Running the web matrix and
  then the UART matrix "disagreed" on `GET *` (`SP2=0.550` vs `0.700`) purely
  because the web pass had already executed `SET SP2=0.70`. Interleaving is the
  only correct shape.
* **Un-terminated bytes sit in the controller's line buffer** and get parsed with
  the next line, so the first command of a run can be answered `ERR unknown
  command` for a reason that has nothing to do with the firmware. See the
  handset-link section below; `hw_accept.py` and `web_probe.py` both flush the
  controller's buffer, and report what the flush drew.

Measured 2026-11-24 with the surface log, 62 checks, 0 failures; on 2026-11-23,
34 checks, 0 failures: radio unreachable under the client
0.5–1.0 s after `DIVE START`, AP back and serving 200 after `DIVE END`, page
25 445 bytes identical to the repo, all eight commands identical on both
transports, markers matched every answer (`GET *` → 32 lines, `#32`). Re-measured
2026-11-29 after the §1 P11 fix: 68 checks, 0 failures with the board idle, and the
equality phase still 15/15 under two concurrent `web_storm` floods (12 clients; 24
clients plus 120 half-open) — `logs/webprobe_p11_calm_20261129.log` and its `_flood`
and `_heavy` twins, which also caught §1 P12's `503 "no memory for export"` on
`/surface.csv`. With `--compare-window 0.05` the same phase loses the boundary on 7 of
its 15 first windows, recovers 3 of them on the retry, reports the other 4 NOT EVALUATED,
and fails nothing: `logs/webprobe_p11_lostwindows_20261129.log`.

### The handset link on the bench (no USB-UART adapter in the drawer)

A second ESP32 **is a USB-UART adapter**: on a classic dev module the USB
socket is a CP210x/CH340 whose data lines are the module's GPIO3/GPIO1; the
ESP32-S3 devkit carries its own 1a86 UART bridge on GPIO43/44. Two ways to use
one; name the port with `tools/port_id.py` after any re-plug — the classic
bridge answered `/dev/ttyUSB1` until 2026-11-28, the S3 bridge answers
`/dev/ttyACM1` (never `/dev/ttyACM0`: that is the native USB-Serial-JTAG,
flash and ROM logs only). Both at 115200 8N1 for `--handset`.

**A. Dead-module bridge (no firmware, no code).** Jumper the spare module's
**EN to GND** so the ESP32 never runs and only its bridge chip lives:

```
spare GPIO3 (chip TX) → controller GPIO16   (controller RX)
spare GPIO1 (chip RX) ← controller GPIO17   (controller TX)
spare GND ─────────────── controller GND
spare EN  ── GND          (module dead; its pins float, idle-high on the wire)
```

Hold EN low or the live ESP32 drives GPIO1 itself (ROM boot log on UART0 at
115200): that fights the controller's TX driver on the same wire and feeds the
controller junk it dutifully answers `ERR unknown command` about. Remove the
jumper to flash that board again.

**Bridge firmware (option B) has a side effect every harness must handle.**
Opening the bridge port (`/dev/ttyACM1` on the S3; `/dev/ttyUSB1` when the
bridge was the spare classic ESP32) resets the bridge, and the boot banner it
prints goes
out its TX straight into the controller's RX. Those bytes have no line terminator
of their own, and the controller **keeps un-terminated bytes in its line buffer
and parses them together with the next line**: verified on the bench 2026-11-23
by sending `XY`, then `AUTO\r\n` — answered `ERR unknown command`, because it saw
`XYAUTO` — and the following `AUTO\r\n` answered correctly. So one bad line costs
one error reply and the parser resynchronises by itself (also written up in
`docs/HANDSET_PROTOCOL.md`). `reset_input_buffer()` does **not** help: it clears
our side, never the controller's. `hw_accept.py` and `web_probe.py` therefore
send a newline first and discard what it draws; a bare newline answered
`ERR unknown command` is the proof that bytes were pending, and both tools print
it instead of letting the first check of the run fail mysteriously.

**Same path, second trap, now closed (fixed 2026-11-24): `ERR line too long` is
rate limited to one per 2 s — and until the fix, in the suppressed case the line
was not discarded**, so the controller dispatched the truncated first 64 bytes as
a command. An over-long `SET` landing inside that window **took effect** —
observed 2026-11-23 (`SET SP2=0.33` plus 120 junk bytes answered `OK SAFETY` and
`GET SP2` read back `0.330`; restored afterwards, and refused with the value
unchanged once the window had expired). `proto::LineReader` now drops an
over-long line whole, terminator included, and the rate limit gates only the
error text (`docs/HANDSET_PROTOCOL.md`, PLAN 16). `hw_accept.py` has a framing
phase for it, and the phase is worth reading as a bench procedure: it reads the
baseline `SP2`, sends an over-long `SET SP2=0.33 <junk>` in a fresh error window,
sends a second one **inside** that window, then reads `SP2` again — the correct
answers are one `ERR line too long`, then silence, then the unchanged value.
Two lessons from proving it. The junk must start with a **space**: glued straight
onto the digits (`0.31ZZZ…`) the settings parser rejects the value as "not a
number" and the "did it write?" check passes for the wrong reason. And the phase
only means something if it can fail — flashing the pre-fix semantics made the
bench reproduce the 2026 observation exactly (`ERR unknown command` from the
line's own tail, then `OK SAFETY` and `SP2=0.310` written in the muted window).

**B. Bridge firmware (`handset/bridge_esp32`, recommended).** The board runs a
byte-for-byte pipe PC↔controller and *observes* the stream with the handset
client library. Per-board env — the pin map is in the sketch, chosen by the
board define; never edit it by hand:

```
pio run -d handset/bridge_esp32 -t upload                              # classic
pio run -d handset/bridge_esp32 -e bridge_s3 -t upload --upload-port /dev/ttyACM0   # S3
```

```
classic: bridge GPIO16 (U2RXD) ← controller GPIO17    bridge GPIO17 (U2TXD) → controller GPIO16
S3:      bridge GPIO13 (U2RX)  ← controller GPIO17    bridge GPIO14 (U2TX) → controller GPIO16
GND ─────────────────────────── controller GND        (power the bridge from its own USB)
classic only: bridge GPIO25 → LED link up             bridge GPIO26 → LED traffic
```

The S3 pair is not a new wiring job: those are the holes the handset image
already uses, and that pairing is witnessed metal (link self-test, 1154 B in
1.5 s). No pin contention on either board: the PC side is the board's own
UART0 and the controller sits on UART2 — the bridge's ROM boot log goes to
the PC, never into the controller. On the classic board the traffic LED
blinks at the `T,` rate and the link LED is the **library's** verdict (3 s
silence = down), so link health is visible at a glance without touching the
data stream. The S3 has no such LEDs (25/26 do not exist, and the onboard RGB
on 48 has no driver in this platform's core 2.0.17), so its pipe build prints
the uart2 self-test verdict **at boot only** — the boot window every harness
already settles and flushes. Build it as a tap instead with

```
PLATFORMIO_BUILD_FLAGS="-DBRIDGE_TAP=1" pio run -d handset/bridge_esp32 -t upload
```

for a readable handset-side console (telemetry, `E,` events, replies, link-loss
messages) — the build for watching a dive from the handset side, and the base
for the real handset (`handset/example_esp32_handset`, same wiring). Both modes
live in one file, chosen by a `constexpr` flag rather than `#if/#else`, because
the Arduino preprocessor-generated prototypes do not understand conditional
blocks.

Two bench consequences: **opening this port resets the bridge, never the
controller** (its DTR/EN only touch the spare board — safer than the console
port), and the bridge needs ~250 ms to boot after that open, so
`hw_accept.py` settles 1.5 s and retries a command that got no line at all
(`--handset-settle 0` for a plain adapter).

### The parser must not shorten what the schema promises (fixed 2026-11-24)

The queued item was small and known: `SET` values were cut to 23 characters by the
command parser while `AP_PASS` publishes 8..31. It was live the whole time, not a
later consequence of the endpoint fix above — that was written into this section first
and then disproved. A string key's `min`/`max` are **lengths**, checked as integers
(`strlen` against 8 and 31), so the float-ULP bug never touched them: a 24..31
character passphrase was legal before that fix and after it. The mutation is the
witness: restoring the pre-fix `strtod` reddens **only**
`test_every_key_reaches_its_own_declared_bounds`, while
`test_a_published_max_length_value_lands_whole` and the parser cases stay green —
independent rules, and two checks that never interfere. So a diver could type the
length the device advertised, get `OK`, and then be unable to join his own access
point, because the stored value was the first 23 characters. The page is the proof it
was reachable: it builds its inputs from `GET SCHEMA` and sets `maxLength` from the
`K,` line, so the page let him type exactly 31. The only clue on the wire is a
`GET AP_PASS` that comes back shorter than what was typed.

Fixed as a rule rather than a bigger number:

* the parser's value field is 40 bytes and a **static_assert** ties it to
  `settings::MAX_VAL_STR`, so the transport can never again be narrower than what the
  registry accepts (the client library's own field has been 40 bytes all along — the
  controller was the limiting factor, not the handset);
* a value that does not fit is **refused**, `ERR value too long` — the registry's own
  phrase, so a client learns one vocabulary at either layer. Same decision already
  taken for over-long *lines* (dropped whole, never truncated-and-run) now applied to
  the fields inside a line. A truncated **key** is refused too (`ERR key too long`):
  an address that resolves to something else is worse than an unknown key.

Host gates, mutation-proved:

| injected bug | what reddens |
|---|---|
| copy the value into 23 bytes anyway | `Expected 'correct horse battery staple X' Was 'correct horse battery s'` (test_proto), the schema walk naming `AP_PASS`, and the router case `the ack was OK and the stored string is not what the client sent` |
| guards removed (accept-and-truncate) | `test_over_long_values_are_refused_not_truncated` |
| value field back to 24 bytes | **compile failure**: `static assertion failed: SET value buffer is shorter than the settings registry's own limit` |
| the `GET` reply buffer shrunk | the read-back assertion in `test_a_published_max_length_value_lands_whole` |
| `valueAsString` stops reporting overflow | `test_value_as_string_and_list_all` (a 5-byte buffer reported an 8-character passphrase as rendered) — that hole existed until it was probed: nothing else in the suite had ever asked |
| the SET-path key guard removed | `a 24-character key was accepted` |
| the **GET**-path key guard removed | nothing at all — until a case was written for it, this guard was a check that could never be the only witness. Removing it is invisible today because every published key is short, so a truncated GET key matches nothing and the answer is `unknown key` either way. What is observable, and now asserted, is **which rule answers**: `key too long`, not `unknown key`. "There is no such setting" and "that key is too long to be one" are different diagnoses, and a client told the first goes looking for a typo instead of its own length bug |

The wire leg is deliberately built out of refused writes only: `GET AP_PASS`,
`SET AP_PASS=` + 40 characters → `ERR value too long`, `GET AP_PASS` again, each
paired with its own reply, and `grade_value_caps` requires the two reads to answer the
**same** passphrase (2 checks, 8 lying-capture selftest cases). So the access point is
never re-armed and no later phase of the run waits on a station rejoining. Writing a
legal 24..31 character passphrase on the bench would reconfigure the access point out
from under the run: `AP_PASS` takes effect at the next radio restart, and the matrix
restarts the radio twice (DIVE START / DIVE END), so a mid-run write means the AP comes
back on a key the operator's phone does not hold unless the restore step runs — and a
crash in between skips it. A real cost, bought for no information the host does not
already have: the shortening lived in `proto::parseCommand`, which the handset and web
transports share and which is host-covered on both, so by this section's own rule ("the
bench exists to prove the wire, not the logic") that half stays on the host. What the
wire is separately trusted for — a 52-character command line reaching the parser at all
— is already covered by the framing leg and the 64-character line cap.
What the wire leg does prove is the distinction the grader insists on: `ERR line too
long` (the 64-character LINE cap) is **not** an acceptable answer here, because it
would mean a different rule refused the command and the field cap was never reached.

Captured on the bench 2026-11-24, on the flashed build with these changes in it:

```
--- value caps: an unwritable value is refused, not shortened ---
  [PASS] an over-long value is refused with the registry's own words
  [PASS] the refused write left the passphrase exactly as it was
```

Gate after it: native **262** (test_proto +3 cases, test_router +1, plus a new
assertion inside `test_settings`' existing `valueAsString` case), `hw_accept.py
--dive-persist` **141 checks 0 failures**, `web_probe.py` **62**, `--selftest` **62**
lying cases (9 depth, 10 scale, 10 ruler-lock, 8 value-cap, 13 dive-file, 12 surface),
esp32 SUCCESS, float audit clean. Stack headroom was the thing to watch, because
`Command` is a value on the uart2 task's stack: `u2stk=` bottomed at **3088** in this
run and **3088** in the run before it, and `stk=` at 1040 in both, so the 16 extra bytes
are invisible against a 512-byte floor — measured, not assumed.

### A stored value must print the digits the wire printed (fixed 2026-11-24)

The queued item said "`votedX1000` truncates". It was that, and it was a family, and
the mechanism was the opposite of what the queue implied. Every value in a dive row is
stored as an integer count — centimetres, thousandths of a bar, millivolts — and the
row formatter prints that integer with `fixedScaled`. So the digits in the file are
decided **at the store step**, and every store site did its own arithmetic:

```c
s.depthCm        = (int32_t)(depthM * 100.0f);        // session_wiring, main
s.votedX1000     = (int16_t)(votedBar * 1000.0f);
sn.ceilingCm     = (int16_t)(ceilingM() * 100.0);     // note: a DOUBLE literal
sn.battX1000     = (uint16_t)(vbat * 1000.0f);
totals.sp1X1000  = (int32_t)(sp * 1000.0f + 0.5f);    // rounded... in one file, not the other
```

A cast truncates toward zero, and a decimal times 100 or 1000 can land just under the
integer it represents. Swept on the host over the ranges the firmware stores, counting
values that reached the file one count low:

| quantity | the expression used | values one low |
|---|---|---|
| ppO2 / cells, 3 decimals | `x * 1000.0f` (float) | **10 of 1551** — e.g. 0.251 bar stored 250 |
| setpoints, 2 decimals | `x * 1000.0f` (float) | 0 of 13 |
| depth, centimetres | `x * 100.0f` (float) | **266 of 4001 (6.6%)** — 0.53 m stored 52 cm |
| ceiling, centimetres | `x * 100.0` (**double**) | **1922 of 4001 (48%)** — 0.01 m stored 0 |
| battery, millivolts | `x * 1000.0f` (float) | 9 of 701 — 16.05 V stored 16049 mV |

Two things the queue had backwards. First, **a float multiply re-rounds** the product
to the nearest float, which usually lands back on the integer — that is why spot checks
looked fine and why `0.15f * 1000.0f` is exactly 150. What actually broke badly was the
one site that used a **double literal**: the float is promoted, the product keeps the
float's shortfall, and 48% of ceilings were one centimetre low. Second, it was not the
same rule in both places: the dive *header*'s setpoint columns had `+ 0.5f` while the
*rows* setpoint column did not, so one dive file could carry 550 in its header and 549
in its rows for the same setpoint — the two-rulers shape again, one digit apart.

Fixed the way the depth scale was fixed: **one helper, no arithmetic at the sites**.
`numfmt::scaled(v, d)` stores `v` in units of 10⁻ᵈ, with the `d` the field is printed
with, and it uses **the same rounding `numfmt::fixed()` uses** — nearest, ties to even,
decided on the exact product via `fma`, through one shared `roundExact()`. That last
part is the load-bearing bit: the invariant is

```
fixedScaled(buf, cap, scaled(v, d), d)  ==  fixed(buf, cap, v, d)   byte for byte
```

which is exactly the claim a diver can check — the number in his dive file is the
number the handset was answered for the same sample. `lround()` would break it on a tie
(0.5 → 1 while the wire prints 0), so it is forbidden by name in the suite.

| injected bug | what reddens |
|---|---|
| a firmware site back to `(int16_t)(x * 100.0)` | the source scan, naming `src/main.cpp:593` |
| a **new** hand-rolled field in `session_wiring.cpp` | the same scan, naming `src/comms/session_wiring.cpp:165` — this is the check that exists for the field nobody has thought of yet |
| `EVT_SP_CHANGE` payload back to `* 100.0f` | the scan: "stores a scaled value without util/numfmt.h" |
| `scaled()` truncating | 7 cases: the literal table, the agreement walk, the bare-cast pin, the ties case, the refusal case, and the row formatter (`Expected '20.30' Was '20.29'`) |
| `scaled()` using `std::lround` | the agreement walk, the ties case, the refusal case (it returns `INT64_MIN` for a non-finite input), and the one-engine count |
| `fixed()` growing its own second rule | the differential sweep against `printf`, `test_awkward_step_values`, and the surface-log count rounding |

**No bench leg, and that is a measured decision, not a shortcut.** The transports of a
dive file share one formatter, so comparing the handset export against the web export
cannot see a scaling error — a wrong count is wrong identically on both, which is the
same lesson as "a round-trip cannot catch a scale error". Comparing the file's centimetres
against the `T,` line's centimetres would be the right shape, but it compares **two
different samples** (a 30 s grid row and a 2 Hz stream), and this bench has no surface
tare, so a cm-level match is inside its noise (±0.5 m). And of the values this bench can
actually produce, the old code kept nearly all of them (0 of 13 setpoints, 0.6% of
three-decimal cell readings), so a bench leg would have been green on the broken build —
decoration. The witness is host-side, and the numbers above are why.

Bench truth after all of it, on the flashed build: `hw_accept.py --dive-persist`
**141 checks 0 failures** — the same 141 as before, because no leg was added — and
`web_probe.py` **62**. Stack headroom was the thing to watch, since the helper adds an
`fma()` call to the tasks that store dive rows: `u2stk=` bottomed at **3088** and `stk=`
at **1040**, byte-identical to the run before the change (and `fixed()` has used that
same `fma` path in the uart2 task since it was written, so the depth was already proven).
Native gate is **269** now (+6 in `test_numfmt`, +1 in `test_logfmt`).

`test_divesoak` also stopped mirroring the firmware. Its rig used to re-implement the
same casts line for line (`(int32_t)(dv.depth * 100.0f)` and five more), so the suite
that runs the longest dive on the host could not have noticed. The rig now calls
`numfmt::scaled`, and the literal witness moved to the format suite:
`test_a_row_holds_the_digits_the_wire_gave_for_the_same_sample` pins hand-typed digits
("20.30", "0.290", "1115") straight out of a formatted `S,` row, and asserts `,20.29,`
**never** appears in it.

### Which chip produced the depth (`GET DS`, added 2026-11-25)

The console says it once, at boot: `depth: LPS28DFW @0x5D ready, 1016.7 hPa`. After
that line, nothing on either transport can answer two questions a diver or a handset
needs: **which chip** is producing the metres, and **whether the control path is still
taking them from it**. `T,` prints a depth either way — a held value and a measured one
are the same bytes on that line — and its FLAGS byte has no stale-sensor bit. So a
handset showing metres could not tell a diver which of the two he was looking at.

```
GET DS  ->  DS,<locked>,<used>,<healthy>,<age_s>,<identity>
            DS,1,1,1,0,LPS28DFW @0x5D      measuring, last read under a second ago
            DS,1,0,1,12,LPS28DFW @0x5D     HELD — no reading from that chip for 12 s
            DS,0,0,0,0,none                nothing owns depth
```

`identity` is the driver's own string, built the moment the chip passes its identity
gate (`Lps28` snprintfs `"LPS28DFW @0x%02X"` at `src/sensors/lps28.cpp:45` after
probing both XSA addresses), and `DepthArbiter::sourceName()` only carries it out —
the arbiter knows no addresses. The address on the wire and the address in the boot
line are the same string by construction, **which is exactly why the bench can compare
them**: two transports, one fact.

| injected bug | what reddens |
|---|---|
| the command's dispatch removed | `ERR unknown key` at the matrix, and the host case that pins "the command always answers" |
| `used` aliased to `locked` (a held depth becomes invisible) | the host case for `DS,1,0,` |
| age not converted to seconds | the exact-string cases (`want 15`, got `15000`) |
| age computed for a source that never answered | `DS,1,1,1,60,none` instead of `…0,none` |
| the reply printing a name `locked` does not vouch for | `an unlocked slot named a chip it does not own` |
| an unbounded copy of the name | `the identity field ran past its array: DS,1,1,1,4,AAAA…SHOULD-NOT-PRINT` |
| the publisher stops forcing an unlocked slot to nothing | `an unlocked slot is still 'used'` (in `test_uartlink`) |
| a hand-rolled copy in the publisher | `a too-long identity overran the struct` (the guard after the array is what makes it visible) |
| client dispatch not claiming `DS,` | `DS, line never reached onDepthSource` (the library's fall-through to `onLine` is the witness) |
| a truncated `DS,` line accepted by the client | `a truncated DS, line was accepted` |
| client reading `used` from the `locked` field | `a held depth read as a live one` |
| `depthSourceText` ignoring a too-small buffer | `depthSourceText wrote a partial sentence` |

Three of those rows are the `test_uartlink` publisher cases, added only because the
first mutation run showed they had to be: **injecting an unbounded copy in the publisher
survived**, because `bridge::publishDepthSource` had no test calling it at all — the
rules had been moved into a function *for* testability and never tested. That function
exists because `main.cpp`, where the call lives, is excluded from the native build: a
rule written at the call site is a rule no suite can see.

The reply-buffer detail is worth keeping in mind for the next bounded field: the first
version copied the name into `char id[ID_MAX + 1]` and asserted the answer never
contained a sentinel planted after the snapshot array. **That assertion was
decoration.** Injecting `strcpy` left it green — with a same-size destination, an
unbounded copy is stopped by whatever stale zero happens to sit at the end of the
local, so the reply looks correct and the corruption is invisible. The destination is
now deliberately roomier than the source array (twice the driver's 24 bytes), which is
what makes an overrun show up in the answer instead of in a later crash. The case that
"proved" it before the fix is kept, now that it can actually fail.

**Two witnesses on the bench, not one.** `hw_accept.py` puts `GET DS` in the refusal
matrix (shape only: `^DS,\d,\d,\d,\d+,`) and grades the meaning separately against the
boot announce: the wire must name the chip the console named, that name+address pair
must be one the identity gates accept (`DEPTH_IDENTS`), the slot must be owned,
`used` must be true on a bench whose sensor is reading, `healthy` must be true, and a
source claimed in use must have read within 5 s (two fields that contradict each other
are a bug even when both are plausible). 13 lying-capture cases in `--selftest`,
including the different-address lie, an `LPS22HB @0x5C` handed the slot, `locked` with
no name, `used=0` (depth held), `age_s=900` beside `used=1`, a truncated line, and the
leg never running (`ERR unknown key` from older firmware — which means *"cannot say"*,
not *"no sensor"*, a distinction the spec now states as a client rule).

`web_probe.py` compares the answer across the two transports with **one field
excepted**, and the exception is stated rather than waved at: `age_s` counts seconds
since the last good read and the two sends are ~0.4 s apart. The name, the address and
the three flags must be byte-identical — that is the project's one-command-path claim,
checked on a field set that has a reason to differ rather than one that doesn't.

`GET DS` is protocol-visible, so it landed as one commit: spec (§3 table, §4 line
format with the field table, §7 rule 6, §8 limits), `handset/handset_link.h` (struct,
parser, `onDepthSource`, `getDepthSource()`, `depthSourceText()`), the example
firmware's readout, `handset/README.md`, and both bench tools. Four new host cases (2 in `test_router`, 1 in
`test_uartlink` for the publisher, 1 in `test_handset` for the client), and seventeen
injected bugs, each reddening its own case.

Deliberately **not** done, and chosen: no `ds=` field appended to `HB`, `T,` or the dive
headers. The queue suggested it; a read-only query plus the existing announce answers
the same question without costing bytes at 2 Hz on the in-water link and without asking
every existing client to re-validate a row shape. What that gives up is stated plainly:
a **dive file** still cannot say which sensor its depths came from, so on a board with
both chips fitted, a logged dive does not carry its own provenance.

### The dive identity check was grading slot numbers, not dives (fixed 2026-11-25)

The `GET DS` run came back with `web_probe.py` **64 checks, 1 failure**:

```
[FAIL] dive CSV identity row is the v3 shape with a date field: DIVE,10,0,3,3,clock-unset
```

Nothing about the firmware was wrong. The row is exactly what a dive started with no
clock must say — and this bench has no clock to keep: EN is a CHIP_PU power-down, and
`hw_accept --dive-persist` ends with an EN reset, so every dive between that reset and
the next TIME SET is honestly epoch 0. The grader was the defect, twice over.

1. **It graded `max(slot)`, not the newest dive.** The FIFO reuses slots. The log
   spelled it out: the run's dated dive sat at `(2, 1795564361, 102)` while slot 10
   held `(10, 0, 100)` — an undated dive from three power cycles earlier. The check
   had been green for runs purely because slot 10 had *happened* to hold a dated
   dive before.
2. **It demanded that a date exist, and never checked that it was true.** The one
   lie that matters on this row — the ISO string is rendered by the firmware from
   the stored epoch, so the two must agree — was unchecked. A truncated epoch
   printing a plausible 1970 date passed.

The fix grades **agreement**: epoch 0 ⇔ `clock-unset`, and a non-zero epoch ⇔ the
exact UTC rendering of that epoch, plus the newest dive picked by `seq` from
`LOG LIST` (slot order only as an explicit fallback when every `seq` is 0 — an
older controller). The demand that a date must *exist* moved to where it is earned:
`--dive-cycle` now posts `TIME SET` first — a surface client IS the time source,
the page's own check already insists the browser page does exactly this — and then
holds the dive it created to that number. On the bench: `TIME SET 1795565718`,
dive 4 recorded `DIVE,4,1795565718,3,3,2026-11-25T00:15:18Z`, and the delta
(0..5 s) is what would catch a dive stamped at *close* rather than at start — same
shape, same agreement, minutes late (`divelog.h:62`: the header epoch is the start's).

`web_probe.py --selftest` is new: 13 lying cases for the two graders (9 identity
rows — honest dated, honest undated, invented date, hidden date, date a minute off,
plausible 1970, v2 five-field row, non-numeric epoch, absent row — and 4 FIFO
selections, including the exact ten-slot list above, so the `max(slot)` bug cannot
return unnoticed). Seven mutations, seven reds — the seventh being an *accusation
printed beside a PASS*: the first version rendered
`[PASS] ... — clock-unset hides a date the file already stores`, because the
failure-explaining clause fired on the passing path too. A detail that reads like
distrust of a line the check just accepted is a defect; the selftest now pins the
message, not only the verdict.

Gate after: `web_probe.py` **69 checks 0 failures** on the same flashed build.
The tool now writes the clock on the surface link — deliberate, and the same
convention the browser page already follows; it changes no control state.

### Calibration honesty: the reply is a receipt, so the verdict is its own row

`hw_accept.py` asks the calibration questions on the handset link and fails if the
machine implies work it did not do. The 2026-11-30 P6 decision changed the
vocabulary here — `CAL O2` is wired and `CAL DEPTH` no longer parses — so the
matrix now reads:

```
GET CALAIR        -> CALAIR,0,0,0,0,0,0,0,0     (nothing asked: code 0, not a result)
CAL DEPTH         -> ERR unknown CAL target     (deleted from the grammar: it does not parse)
CAL O2            -> OK CAL O2 ARMED            (a receipt: the arm's gate is on the control core)
GET CALO2         -> CALO2,1,<age>,000,000,0,0,0   (armed)  or
                     CALO2,4,<age>,000,000,0,0,0   (refused: no air point this power-up)
CAL AIR           -> OK CAL AIR                 (a receipt: nothing is claimed here)
GET CALAIR        -> CALAIR,3,<age>,0,0,0,0,0,<left>   (refused: still warming up)
```

plus two checks over the **whole** handset stream rather than one reply: an
unsolicited `E,<t>,7,3` row must have arrived, and no `E,<t>,7,2` (which would
claim a calibration that was refused). And since 2026-11-30 the id-8 rule: the
matrix arms `CAL O2` but never confirms it — no gas rig, no business opening
the valve — so the stream may carry no id-8 row at all (ARMED is not a verdict)
or exactly one `E,<t>,8,4` (arm refused: no air point). A `CALO2` `DONE` row
for a run that was never confirmed reddens the run; `--selftest` plants that
lie and three near-misses (`E,*,8,3`, and two verdict rows for one arm).
The console watch adds the counterpart —
`cal air: REFUSED` must appear there too, and `cal air: sampling` must not follow
the refused request. Two records of one event that cannot disagree is the whole
point of the change.

The full verdict leg costs about two minutes and is opt-in:

```
tools/.../python tools/hw_accept.py --expect-web --handset /dev/ttyACM1 --cal-air
```

It does not guess the warm-up clock (30 s since 2026-12-03; `PREDIVE_WARMUP_MS`): it asks inside the gate, reads
`warmup_left_s` back off the protocol and waits exactly that long — the honest
refusal schedules the check. Then it samples and asserts `CALAIR,2,0,12,<spread>,
<raw0>,<raw1>,<raw2>,0` arrives, that it ended unprompted as `E,<t>,7,<code>` —
carrying **the verdict's own code**, not always 2 — and that
the console's `cal air: OK raw cell0=… worst spread … (12 samples)` carries **the
same numbers** as the wire line. Captured on 2026-11-24:

```
E,129,7,2
CALAIR,2,2,12,21,1514,1519,1528,0
cal air: OK  raw cell0=1514 cell1=1519 cell2=1528  worst spread 21  (12 samples)
```

One thing this leg had to learn the hard way, the same day §1 P12's telemetry landed:
`OK CAL AIR` is a **receipt**, so the state `GET CALAIR` answers immediately after it
can legitimately be the state from *before* the request — on this bench, the warm-up
refusal the leg had just waited out. Taking the first answer whose code is not `1` as
the verdict therefore graded a 64-second-old `CALAIR,3,64,0,0,0,0,0,61` as *this*
calibration's result and reddened five checks against firmware whose console printed
`cal air: sampling (1 Hz x 12, trend-band-limited)` at +123.28 s
(`logs/p12_accept_full_stdout_20261129.log`). The leg now waits for a **terminal** code
(2/4/5/6), and "the refusal was replaced" is graded on a fresh `GET CALAIR` after the
verdict rather than inferred from the verdict's own code. `--selftest`'s calibration
fixtures plant that exact stale sequence; the fix is C1 in
`logs/p12_mutation_20261129.log`, which reddens again when the stale break comes back.

`web_probe.py` compares the calibration grammar across the two transports byte
for byte — `CAL DEPTH`'s syntax error, `CAL O2`'s and `CAL O2 CONFIRM`'s
receipts, `GET CALAIR`'s verdict, and `GET CALO2` with its one age field
excepted — and it fails the run if the served page offers the deleted
`CAL DEPTH` verb, or offers `CAL O2` arm/confirm without a `GET CALO2` read, or
reads the span verdict code without words for it. It leaves the cells
calibrated until the next reset, which changes what
the pre-dive list says — expect that, do not chase it.

### The span calibration's own leg (`CAL O2`, owed — needs the gas rig)

Wired on 2026-11-30 (§4.6): the arm, the enrichment through the injector's own
non-AUTO pulse path, the settling window, the ceiling abort and the per-cell
slope solver all run on the control core, and every one of them is host-tested.
What is NOT tested is the physics: no bench leg has yet put 99 % O2 past a live
cell and graded the solved slope. That leg needs the solenoid/gas rig, and it
is the reason §1's P6 closed into §4.6 rather than staying open: the code half
is done and graded, the gas half is a bench item with parts owed (P7 family).

The leg, when the rig is back:

1. Warm the cells out (≥30 s since 2026-12-03), run `CAL AIR` to a `CALAIR,2,0,12,…` verdict —
   the arm gate refuses without an air point (`CALO2,4`), and that refusal is
   itself graded, by `hw_accept.py`'s matrix.
2. `CAL O2` → `OK CAL O2 ARMED`, then `GET CALO2` → `CALO2,1,…`. The receipt
   is never the evidence; the verdict row is.
3. `CAL O2 CONFIRM` → `OK CAL O2`, open the gas. The console says
   `cal o2: enriching`; the watch must see the ppO2 climbing with the injector
   staying inside its own walls (duty, cutoff, `INJ_HIGH_WALL_BAR`) — this is
   the pulse path `test_loop`'s `test_enrich_pulses_run_outside_auto_and_cancel_drains`
   pins on the host, seen on metal.
4. The verdict must arrive unprompted as `E,<t>,8,3` and as
   `CALO2,3,0,<pass>,<fail>,<raw0>,<raw1>,<raw2>` with the raws at the O2
   point, and the same numbers on the console, and a `SURFACE` record (id 8)
   readable through `GET /surface.csv`.
5. Acceptance bands are the firmware's, not the bench's improvisation: each
   cell's new slope must sit within `CAL_SLOPE_BAND` (15 %) of the old one and
   the cell must have risen at least 30 % between the air and O2 points, or the
   solver refuses it — `<fail>` names it, its old calibration survives, and its
   `<rawN>` reads 0. A run whose loop ppO2 crossed `CAL_O2_MAX_PPO2` must
   return `CALO2,7`, not `CALO2,3` with numbers: an abort that reports numbers
   is the ack-with-no-work shape again.
6. Refuse it on purpose once: swap one cell out mid-run and expect `CALO2,3`
   with one bit in `<fail>` and that cell keeping its OLD calibration — the
   half-committed commit is the point of the per-cell masks, and nothing else
   on the bench proves it.

Until that leg has been run, the honest statement about `CAL O2` on this bench
is "wired and host-tested, gas-unproven" — the same sentence style the depth
legs used before C3-a, and for the same reason.

### The surface log: a verdict that outlives the moment (`--predive`, `--selftest`)

A failed pre-dive check is the cleanest case in the project for "the machine must
write it down": the dive it prevents never happens, so there is **no dive file**
that could hold the row, and until 2026-11-24 the only trace of "the cells were
refused for warm-up" or "the checks failed on battery" was a console line nobody
keeps. The records live in `/surface.bin`, export over `GET /surface.csv`, and are
**web/HTTP only** — there is deliberately no handset command for them (PLAN 16,
spec §5.1 and §8 state the cost rather than hiding it). So the bench has to check
the flash, not just the wire.

```
tools/.../python tools/hw_accept.py --expect-web --handset /dev/ttyACM1 --cal-air --predive
```

`--cal-air` ends by reading `/surface.csv` back and requiring that the newest
`cal_air` record carries **the same numbers as the `CALAIR,` line the handset was
answered with** — value, samples, spread and all three raw counts — plus a date
(the run stamps the clock first, so `clock-unset` here means the record was made
by a machine that had lost its clock). `--predive` then runs the pre-dive checks
for real, reads the verdict twice (polled `PRE,` on the handset, then the row out
of flash) and requires both to name **the same failing step**. It pulses the
solenoid on the bench, so the jar and the wiring must be as you want them; run it
after `--cal-air` and the 30 s warm-up is already paid for.

The sequence aborts at its first failure, so the step it names is whichever one
the bench actually defeats. As configured today (no pressure rig on the solenoid,
battery pack unplugged) the verdict is `pre_dive_fail` at **step 2, solenoid** —
the battery step never runs, so do not go looking for a battery row. That is the
honest state of the machine, not a harness fault: what is graded is that the
record and the protocol name the same step, not that the check passed.

Four records of one event, and the checks are that they are the same event:

```
~ [154.82s] surface: record 10 id 7 value 2       <- console; its seq is the join key
CALAIR,2,1,12,13,1514,1518,1521,0                 <- handset answer
E,129,7,2                                         <- unprompted protocol row
R,10,1795528182,2026-11-24T13:49:42Z,7,cal_air,2,1514,1518,1521,13,12,0  <- /surface.csv
```

The seq is read back off the file (max + 1) rather than kept in RAM, so the
console's number *is* the CSV row's number, and the join is on the number rather
than on "some record was written this run".

**`--selftest` grades lying logs, no board needed.** Twenty-one cases: twelve of
a surface export that is wrong in exactly one known way — header claims 3 records
and 2 arrive, no identity row at all, a seq range describing a different file,
this run wrote nothing, `raw0` disagreeing with the wire, a warm-up refusal
recorded as OK, a failure filed under the pass id, an appended id with no name,
a record with no clock rendered as a date, the console never reporting the write,
and the console reporting a *different* record number — and nine lying boots for
the depth announce: an honest boot with and without `--expect-depth`, the
placeholder `ready, 0.0 hPa` (the real defect), an unidentified chip holding the
depth slot, a `no sane pressure` line the alarm word contradicts, a `ready` line
the alarm word contradicts, a claimed sensor that never announced, a sensor-less
boot that is honest, and the identified-but-deaf boot that is honest *because* it
raised the alarm. Run it after touching the graders or the record format; a case
that stops failing means that check is decoration.

Two harness bugs it caught on the day, both of which read as firmware faults:

* **Anchoring `SURFACE_LINE` with `$`.** The empty-log line goes on to name the
  export — `surface: no records yet (GET /surface.csv will be empty)` — so an
  anchored pattern matched **none of the three forms** and the run reported the
  boot as silent. Unanchored, with the reason written down at the pattern.
* **A page-honesty regex that the page satisfied without the feature.** "renders
  records as words, not codes" passed on the *previous* page, where `pre-dive
  checks` came from the CHECK button's label and `no calibration since power-up`
  from the checklist view. Tightened to `shed by capacity` + `pre_dive_fail`,
  and verified against `git show HEAD:data/index.html` — the old page must make
  it red, which is the whole test.

The firmware side is mutation-proven on hardware, not just in host tests: with
`r.value = 0` in `surfaceCalAir`, exactly one bench check goes red —
`surface log: the cal_air record carries the same numbers as the wire: value=0
want 2` — and the record's own id/name row still passes, because the row is
internally consistent. That is the check that earns its place. The same is true of
the persistence leg: with `SurfaceStore::append` opening `"w"` instead of `"a"`
(so every write truncates the log to its newest record), exactly one check goes
red —

```
[FAIL] every surface record written before the reset survived it: boot after reset:
'surface: 1 record, seq 23..23'; the first boot said 19 records and this run wrote
4 (seq 20..23), want at least 23
```

— and every other surface check stays green, because the one surviving record is
internally consistent. A log that quietly keeps only its last row is invisible to
anything that reads the file; only the boot banner's own arithmetic sees it.

### Three legs review batch E added (2026-11-27)

**The settings clamp verdict is on the wire, so the bench reads it unprompted.**
At the surface (the GF keys are dive-locked, and a *refused* SET clamps nothing):

```
SET GF_LOW=90  -> OK SET GF_LOW              (the chain runs 85: GF_HIGH x 1.00)
GET GF_LOW     -> GF_LOW=90                  (the number typed, unchanged — §6)
console        -> ~ [26.55s] settings: CLAMPED GF_ORDER — ordering enforced over what was set
handset        -> E,<t>,19,32                (exactly one row, mask bit 16 = GF_ORDER)
```

`grade_stream` demands exactly one such row. Zero means the verdict went back to
being console-only while `GET` kept answering the typed number — the exact lie
this fixes. Two means something publishes for a SET that needed no clamp. A wrong
mask names an ordering the applier never enforced, and the diver fixes half the
pair. Five lying captures in `--selftest` cover those shapes.

**`LOG EXPORT` is dive-locked, and the harness proves it mid-dive:** the matrix
sends `LOG EXPORT 1` while a dive is open and wants
`ERR export locked in dive` — no export mid-dive, the flash belongs to the live
dive file. `LOG LIST` deliberately stays open (bounded scan, no file read).
Since 2026-11-28 the web's `/dive/N.csv` obeys the same rule — `409` with the body
`export locked in dive`, the same words as the handset's `ERR`, one owner for both
(`src/comms/export_lock.h`). The sentence that used to call that divergence a
decision is corrected in §5 of `docs/HANDSET_PROTOCOL.md` and §4.3 of
`docs/REVIEW.md`, and `cmd_router.cpp`'s comment no longer relies on it.

**What metal can and cannot witness about the web half.** A mid-dive 409 IS
witnessable, but only inside a window nobody had looked at: `DIVE START` flips the
dive gate and only then raises the radio action (`cmd_router.cpp::startDive`
posts the dive, then `ACT_WIFI`), so a station associated at the edge is answered
for a few hundred milliseconds before the AP goes down. Measured 2026-11-28:
refused `409 export locked in dive` at +146, +251 and +309 ms, the AP no longer
answering by +710 ms; and the same URL answered 200 with 8 rows immediately before
the dive and immediately after it (`logs/webprobe_exportlock_20261128_run4.log`,
the `--export-lock` leg; the first drive of it, before the leg existed as a tool,
is `logs/race_dive_exportlock_20261128.log`). So the leg is
`tools/web_probe.py --handset <port> --dive-cycle --export-lock`, and a run that
catches no window reports itself **not evaluated** rather than passing — the
window is real but it is a few hundred ms wide, and a PASS must not be cheap.
The host half is `test/test_exportlock`, six cases, and the eleven mutations that
had to redden them in `logs/exportlock_mutation_20261128.log`. Size cost, measured
against `9da7ac7`: **+2664 B flash** (1 040 433 at that commit → 1 043 097 on this
tree; the baseline capture is `logs/exportlock_baseline_flash_20261128.log`), most
of it the page's refusal rendering and its two new rules; RAM unchanged at 56 588 B.

**The dive file's `pulses` column is real now — and a vacuous pass is a trap.**
The dive-file grader parses every `S,` window, rejects a wall of zeros beside a
non-zero total, and rejects any window larger than `M,`'s total. But a dive that
never injected cannot tell a placeholder from a measurement, so the grader now
prints a note when `M,` total is 0 instead of letting the PASS imply a witness.
The run of 2026-11-27 15:18 was exactly that case (`M, total 0`). The reason is a
gate worth remembering when setting up a pulse witness: **the injector only ever
wants a pulse in AUTO** (`control/injector.cpp`), AUTO is locked out until PREDIVE
PASSes, and PREDIVE's BATTERY step refuses below `vbatMin` — which since 2026-11-27
is derived from the chemistry (`VBAT_CELLS * VBAT_CELL_MIN_V` = **3.40 V** for the
one 3.7 V cell on this rig; it used to be a hardcoded 10.5 V, a 12 V-style floor
that refused every pre-dive on a 3.7 V pack). It also refuses **above**
`VBAT_IMPLAUSIBLE_V` (4.60 V): a sense node on its rail is not a charged pack.
`control/predive.h`, `include/config/defaults.h`. A board on USB power alone — HB
`vbat=1.56 batlow=1` —
**cannot produce an injecting dive**. `tools/pulse_witness.py` reads `HB`'s
`vbat=`/`batlow=`, refuses with exit 2 and says so rather than printing a
vacuous pass; connect the pack and re-run it for the real witness. It refuses a
reading that is too **high** for the chemistry as well — `vbat=34.71` from a pinned
sense pad clears any floor, and grading a dive whose battery verdict came from a
number that is not a measurement is the failure mode this tool exists to prevent.
The gate itself is gradeable with no board: `tools/pulse_witness.py --selftest`
(7 captured console lines, both directions: 1.56 V and 34.71 V refused, 3.90 V,
4.60 V and a `T,` row accepted, plus a guard that the captures refuse some readings
and pass others so a one-sided table cannot pass).

### When the link is silent: bisect it, do not reflash at it

Pipe mode is **silent by design**, so silence cannot tell a healthy bridge from
a deaf one. Three tests, cheapest first, each answering a different question:

```
tools/port_id.py --listen 8                  # what is each port, really?
tools/port_id.py --loopback /dev/ttyACM1     # S3 bridge's own UART2, controller out of the picture
```

`--loopback` needs one jumper: **the bridge's own link pins — D16 ↔ D17 on a
classic board, D13 ↔ D14 on the S3** (the labelled pins, never TX0/RX0 —
those are the console path).
Pipe mode hands back byte-for-byte what the PC sends, so an echo proves the PC
path, the sketch and the board's UART2 are fine and the fault is in the two
signal wires or the controller end. Remove the jumper afterwards: left in, the
bridge feeds its own TX back into its RX.

The tap build adds a **boot-time UART2 self-test** for the same question when
the PC side is not available: 8 bytes out U2TX, counted back on U2RX, printed
with the banner (`uart2 self-test: 8 bytes back on RX from TX: OK`). In pipe
mode nothing is printed to the protocol stream, so the verdict is on the LEDs
instead: 3 double-blinks = echo seen, 1 blink = none.

Firmware says the downlink is unconditional, so a silent handset port is a
wiring question, not a firmware one: `uart2_task.cpp` calls `Serial2.begin()`
and `UartLink::pump()` emits `T,` on the **first** pump and every 500 ms
after, with no handshake and no client required. A missing `T,` therefore means
the bytes never reached the PC — check, in order: controller end on **GPIO17**
(not the silkscreen `TX`, which is GPIO1 and prints `HB`), common GND, and the
bridge end on **D16**.

`tools/port_id.py` also keeps the two identical CP2102 boards apart: it labels a
port by what it *hears* at its own boot, so a spare that is merely relaying the
controller's `HB` lines is not mistaken for the controller (that mislabel once
nearly sent the bridge image into the wrong board — and the reverse mistake
would destroy a dive controller). Always pass `--upload-port` explicitly.

### Flashing this bench board (why it refuses, and the layout trap)

The board's USB bridge chip drives **EN but not IO0**, so esptool's auto-reset
cannot reach download mode: expect `Wrong boot mode detected (0x13)` unless the
**BOOT (GPIO0) button is held** through the attempt, or GPIO0 is jumpered to GND
and the board is power-cycled. `handset/bridge_esp32/platformio.ini` sets
`--connect-attempts=200` so you can hold the button whenever convenient instead
of racing the tool — esptool pulses reset on every attempt and gets in on the
first one where IO0 is low.

Never hand-write `firmware.bin` at `0x1000`. For a PlatformIO esp32 build that
file is the **application at 0x10000**; the four images are 0x1000 bootloader,
0x8000 partitions, 0xe000 otadata, 0x10000 app. Writing the app at 0x1000
overwrites the bootloader and the board boot-loops in the ROM stage
(`rst:0x10 (RTCWDT_RTC_RESET)`, never a second `load:` line) — which looks
exactly like a broken sketch. Use `pio run -d handset/bridge_esp32 -t upload`.
Do not pipe an upload through `head`: SIGPIPE can kill esptool mid-write.

Expected boot order (post-A5e firmware):

```
=== ESP-CCR controller M1 boot ===
reset reason: power-on
settings: N keys from NVS
control: SP=0.40/0.70/1.00/1.30 cells=111 wall=1.45 cutoff=1.60 ...
log: LittleFS mounted, N dives, seq a..b, used X of Y bytes
clock: unset: nothing has set the clock since power-up, dives will carry no date
web: AP "ESP-CCR-xxxx" on 192.168.4.1 (heap ...)
HB st=... (every 5 s)
```

`seq a..b` is the eviction evidence: a full FIFO always lists ten dives, so
only the sequence range says the NEWEST dive survived. On 2026-11-24 it did
not — every dive carried epoch 0 (no RTC), the eviction comparison tied, and
dives eleven and twelve both landed in slot 1, keeping the nine OLDEST dives
plus the newest (PLAN 16). `seq n/a` means every dive on the partition
predates the sequence field.

`clock:` after every boot is the dive log's calendar stated out loud. There is
no RTC chip and no NTP through the AP, so a client at the surface sets it —
the web page posts its phone's clock automatically on load, or `TIME SET
<epoch>` on UART2 (docs/HANDSET_PROTOCOL.md, Wall clock). The carry in RTC
no-init memory survives the resets the firmware performs on itself (panic,
watchdog, SAFE `ACK`); **EN and the battery pack both lose it** — measured
2026-11-24, the bench EN pulse boots as `rst:0x1 (POWERON_RESET)` and the
magic guard turns the leftover silicon-garbage into an honest `unset` rather
than a confident wrong date. So the bench rule is: **set the clock at the
surface after every power-up.** A dive started before that is still recorded,
with `clock-unset` in its CSV and an `E,,15` row in the file.
`hw_accept.py --dive-persist` asserts the chain it can: `TIME SET` accepted →
the closed dive carries a non-zero sequence **and a real epoch** → after the
EN reset the boot still states the clock (as `unset`, correctly, after a
power-down) and the dive's sequence is still in the `seq a..b` range.

Then by hand, in this order (each mirrors a sim scenario):

1. Phone joins the AP → status page live at <1 s, `NO DATA` banner within
   3 s of pulling power.
2. `DIVE START` from the phone → AP **gone** (radio off), `GET T` over
   UART2 still streaming, HB keeps printing.
3. `SET SP2=0.60` over UART2 mid-dive → refused; `SET GF_LOW=35` → OK and
   `E,` line + `SAFETY` reply (event-logged).
4. `DIVE END` → AP returns (it was on before the dive), log slot appears
   in `LOG LIST`, `/dive/<n>.csv` downloads and matches `LOG EXPORT <n>`.
5. `WIFI OFF` from the phone, dive, end dive → radio stays **off** (diver
   outranks the machine's auto-restore).
6. `GET T` over the handset link, then watch `stk=` in HB. On 2026-11-23 this
   exact command panicked the controller: the `uart2` task's stack canary fired
   inside newlib's `_dtoa_r` (seven `%f` conversions in one `T,` line, reached
   through a deeper call chain than the 2 Hz downlink uses). Fixed by formatting
   every protocol/log/console number in `util/numfmt.cpp` — no float printf on
   any bounded-stack task. The permanent tripwire is `stk=`: **free bytes in the
   tightest task**, appended to HB every 5 s. Below 512 the console also shouts
   `** stack low: N bytes free in '<task>'`. A soak that shows `stk=` trending
   down is a bug finding even when nothing crashes.
7. SAFE-mode recovery, with `esp32_stalltest` flashed: the supervisor reboots the
   board into SAFE (`HB st=3`), the handset link still streams (`T,` says `SAFE`),
   every command answers `ERR safe mode` — and `ACK` answers `OK SAFE RESTART`
   and brings the board back in STANDBY (`HB st=0`) without touching the power.
   That is the diver's escape route; a SAFE state with no reachable way out is a
   device you cannot recover in the water.

### The headroom gate caught a config copy on the supervisor's stack (2026-11-27)

Batch C replaced the shared `ctrl::Config` global with a published generation
(`src/control/configbox.h`), and the first version gave each reader task a
`ctrl::Config cfg{};` local to read into. The acceptance run failed its own check
before any functional leg did:

```
[FAIL] stk= headroom >= 512 (worst 320)      # cfg on the stack
[PASS] stk= headroom >= 512 (worst 608)      # same image, task-private statics
```

`stk=` is the tightest task's free bytes, and that task is the supervisor on a
3072-byte stack: it had had exactly 512 to spare, so the gate was sitting on a
zero-margin number. `sizeof(ctrl::Config)` is 284 (measured on host) — nothing to
the 1500 ms tick budget, plenty to a stack with no margin. The fix is one
task-private static per reader. What to keep from it is that **the check that
caught it is the one people skip**: a struct added to any local in a bounded-stack
task moves `stk=`, and the build report says the opposite — the same change moved
RAM 16.9 % to 17.2 % (stack copy to static), which reads as harmless while the
stack gate goes red. `docs/REVIEW.md`, Round C item 4.

## C2-e — phone/web findings (2026-11-22 evening, all closed)

* "Password incorrect" **was not the password**: wpa_supplicant completed the
  4-way handshake with the correct PSK, then `key addition failed` from the
  kernel — a wedged iwlwifi/Intel 9260 after a kernel update removed the
  running kernel's modules. Reboot fixed it; the PC then joined `diveonly`
  first try, and the bare `softAP` probe proved the ESP side honest.
* **Captive DNS is load-bearing**: with the AP up but nothing answering :53,
  a phone resolves *nothing* and "the page does not load" — even though the
  302 redirect and the page itself were perfect. Fixed: DNSServer answers
  every A query with the AP IP (library wildcard is `"*"`, not `""` —
  verified empty-domain replies came back malformed on the wire), pumped by
  hudTask (NOT the handset task: UART2 may be unwired on the bench, task
  never created).
* **Reply bursts stall the link**: every ws reply line used to be its own
  frame — GET SCHEMA put 33 tiny TCP segments on the wire at once, and a
  >13 s telemetry hole followed. Replies are now batched into ≤1 KB frames
  (~2 frames for SCHEMA); protocol and `#<n>` marker unchanged; page splits
  frames on newlines as before. Telemetry pull cadence 600 ms -> 2 s.
* The SCHEMA fetch is socket-open-only (never re-fetched; saves reuse the
  cached copy), so reconnects no longer stampede.
* **`ERR settings not saved` was an 18-character key**: NVS rejects keys over
  15 chars, per-write, deep inside `save()` — and the native suite never
  touches NVS, so only the bench could catch it. Two offenders renamed
  (`CELLPROOF_TMO`, `CELLPROOF_MAXSP`), `test_settings` now pins the 15-char
  limit, schema marker bumped. Verified on the board: SET -> OK in ~40 ms,
  reboot, boot line `settings: 32 keys from NVS`, values survive.

## C2-f — the page the board served was not the page in the repo (2026-11-23)

Probing the web stack over a joined station (`tools/web_probe.py`, above) turned
up a defect that no amount of flashing or code reading would have shown:

* **`board_build.filesystem` was never set**, so PlatformIO built **SPIFFS**
  images for `uploadfs` while the firmware mounts **LittleFS**
  (`LittleFS.begin(true)`, `src/log/dive_store.cpp:39`). Every `uploadfs` until
  this session wrote a SPIFFS-formatted image into the partition LittleFS lives
  on, so `data/index.html` had *never actually been installed* — and BENCH.md
  had been calling that step "optional" the whole time. Fixed in `platformio.ini`
  (`board_build.filesystem = littlefs`); the build log now says
  `littlefs.bin`, not `spiffs.bin`.
* What was in the partition at the time — a 4 219-byte `index.html` plus a
  9 114-byte `/app.js` that speak JSON and `/api/status`, an API this firmware
  has never implemented — was **leftover from the mismatched installs, i.e. an
  artifact of testing, not a design defect**: owner decision 2026-11-23, drop the
  "LittleFS could shadow a firmware fix" worry unless it shows up again. The
  `web_probe.py` byte-exact check stays, because that is what noticed it. Real
  housekeeping that came out of the same look, closed 2026-11-25: the tracked `web/`
  directory (a superseded page generation whose assets match nothing in the router,
  and whose README claimed the pages were served from LittleFS — the partition that
  holds dive logs) is **deleted**. `/style.css` and `/app.js` stay registered in the
  live router and answer 404 unless a file is deliberately installed, and
  `web_probe.py` asserts those 404s; the byte-exact page check is what stops a second
  UI from creeping back.
* **Page and dive logs share one partition.** `uploadfs` writes that partition's
  whole image, so it deletes dive history. Observed, not just inferred: a
  338-byte dive sat in slot 1 before the first real install; after it,
  `/dive/1.csv` was one of that session's 3-record bench dives and slot 2 was
  empty — if the older dive had survived, `nextSlot()` would have used slot 2.
* The check that now catches this class is in `web_probe.py`: **the bytes on the
  wire must equal the bytes in `data/index.html`**. Cheap, and it is the only
  assertion that compares the three artifacts (`web_page.h` → `sync_webdata.py`
  → `data/` → what the router picks) end to end.

So: the page never needs installing — the built-in copy in app flash is the one
that answers (`serveIndex` in `src/comms/web_server.cpp`, decided 2026-11-24), and
`web_probe.py`'s byte-exact check against `data/index.html` is what proves the
page in the repo, the page in the image and the page on the phone are the same
bytes. The LittleFS copy of the page is now dead weight: it is never read. The
board being flashed still holds the older 25 445-byte copy from the mismatched
installs while serving the current 25 642-byte one — that difference is the
preference bug, and it is the reason the preference is gone.

One check that had to be repaired on the way: `/` was graded as "contains `<html`
within the first 200 bytes". A comment at the top of the page pushed the tag to
byte 213 and the check went red on a page that was fine — it was asserting the
page's first two hundred bytes, not that the response is a document. It now
requires a doctype and an `<html` tag inside 4 KiB, and was tried against an
empty body, a plain-text error, a stripped doctype, a missing `<html`, and HTTP
500, failing all five.

## C2-g — the bench was talking to the wrong board (2026-11-26)

A PULSE-retirement build flashed with `pio run -e esp32 -t upload` — no port
named — then `hw_accept` failed 81 checks and the console flooded with
`requestFrom(): i2cWriteReadNonStop returned Error -1`. It read as a hardware
fault, and the first two readings were both wrong:

* It was **not the PULSE diff**: the same command re-run against the committed
  build failed identically (80, one fewer because that image has one fewer
  check). Reproducible means real — but reproducible against *two* images
  points at the bench, not the firmware.
* It was **not the I2C bus**: `HB st=…` lines are console-only
  (`main.cpp:291`), and the handset-phase reads were full of them. A check
  that asks the handset port and gets console text is reading the wrong port,
  whatever the numbers in that text say.

What had actually happened: `platformio.ini` pins no `upload_port`, and the
bench has **two identical CP2102 modules whose `by-id` strings are
indistinguishable** — `/dev/serial/by-id` resolves to one entry for both, so
it cannot be used to name a port either. esptool auto-selected, and the
controller image went into the **spare**, overwriting the `bridge_esp32`
sketch that *is* the handset link. The `i2cWriteReadNonStop` flood was that
spare running controller firmware with no cell front-end and no depth sensor
wired to it — an honest error from an honest bus, on a board that was never
meant to be a controller.

Fix: re-flash the bridge to the spare (`pio run -d handset/bridge_esp32 -t
upload --upload-port /dev/ttyUSB1`), then the controller
(`pio run -e esp32 -t upload --upload-port /dev/ttyUSB0`). Acceptance returned
**171 checks, 0 failures** on the first run after that, with `stk=1040
u2stk=3088` — the same stack margin the pre-change board reported, which is
the confirmation that the flash landed where it was meant to.

The witness that costs almost nothing: **name the ports at the top of every
flash session** (`tools/port_id.py --listen 4`, passive — it opens DTR/RTS low
so it resets nothing), and **name `--upload-port` on every upload**. Both are
in the C2 block above now. The rule about the two identical CP2102s had been
recorded before (M5b, §16) and was still not in the command list an operator
copy-pastes, which is how it got stepped over again: a rule in prose is not a
guard in a runbook.

## C3-a — depth sensor: LPS28DFW on its own bus (decided 2026-11-23)


The BMP085 that stood in here **never acknowledged once** — every poll since
the first boot that tried it was `requestFrom(): Error -1`, and it is now
removed from the firmware entirely. Depth is now claimed at **boot by
identity**, not by build: the dive-rated **MS5837-30BA** is preferred, the
**Adafruit LPS28 breakout (LPS28DFW, #6067)** is the bench/wet-interim
fallback. Whichever passes its identity gate (LPS28: WHO_AM_I `0xB4`;
MS5837: reset + factory PROM CRC-4) owns depth **until the next power
cycle** — mid-dive the source never changes, and a forged or corrupt chip
is refused outright. Fit a sensor, power-cycle, read the boot line.

The depth bus is **Wire1, its own pin pair (SDA 19 / SCL 18)** — off the
cell bus on purpose: a wet-harness short or latched depth chip can never
wedge the bus feeding ppO2, and each bus bit-bang-recovers its own pins
(same rescue, both buses).

Wiring:

- [x] VIN → **3V3** (the breakout regulates; do not feed 5 V into a 3V3 bus),
      GND to the ADS1115 GND point, **SDA→19, SCL→18**. STEMMA QT cable fits.
      (Fitted and proven 2026-11-24. It was first wired wrong: the symptom was
      `requestFrom(): Error 263` — `ESP_ERR_TIMEOUT`, a transaction that starts
      and never finishes — rather than the clean `Error -1` of an absent chip,
      and the depth retries were long enough to make cell channels go stale
      between them. Wrong wiring, not a finding; corrected and re-measured.)
- [x] Pull-ups are per-bus now: the 4.7 k pair on 21/22 does **not** serve
      18/19. The breakout's on-board 10 k works at 100 kHz on the bench;
      add a 4.7 k pair on 18/19 for the wet harness.
- [x] Boot must show `depth: LPS28DFW @0x5C ready, <n> hPa` once (or the
      MS5837 line if it is fitted — it wins on ties), and then silence: no
      periodic `requestFrom()` error lines, HB `stale=` drops out of the
      alarm word, `al` should fall toward `0x0010` (battery only). The
      sensor that booted is the sensor that dove — the line is part of the
      build record.
      **This bench answers at `@0x5D`, not `0x5C`** — the XSA pad is high. The
      driver probes `0x5C` then `0x5D` and prints which one answered, so the
      line names the real address; check the pad if that was not deliberate.
      Measured 2026-11-24: `depth: LPS28DFW @0x5D ready, 1016.7 hPa`, one
      `requestFrom` error in 75 s (the MS5837 probe inside the preferred
      window, expected), 15/15 HB lines `fresh=111 i2cerr=0 rec=0` and
      `al=0x0010` — battery only, so `BIT_SENSOR_STALE` is clear, which is the
      proof the pressure is sane: `ai.sensorStale = !cellsFresh || !pressureValid`.
- [x] Squeeze test: press the port gently (or breathe through a tube into
      the metal port) — the dashboard depth/pressure must move and come
      back. The driver runs **FS_MODE=1 (260–4060 hPa ≈ 40 m sea water)**
      so the 10 m cell-proof pressurization is inside range; mode 0 would
      clip at ~2.4 m and silently flat-top.
      **Done 2026-11-24, on the handset wire (`T,` rows, 500 ms cadence, 286
      samples).** Baseline 0.04 m steady for 44 s; press 1 ramped to 1.55 m and
      then 3.08 m, held ~25 s, released to 0.04 m within 1.0 s; press 2 peaked at
      **5.57 m ≈ 560 hPa**, held 25 s, released to 0.04 m in 0.5 s. Release
      undershoots nothing. The slow decay while held (5.57 → 5.09 m over 25 s,
      ~1.9 hPa/s) is the finger seal, not the sensor.
      It also proved two things nobody asked for: `sp=` in the same `T,` row went
      **0.400 → 0.700 at 2.67 m and back to 0.400 at 0.47 m** — both hysteresis
      edges of `SP_IN_WATER_M=2.0` ± `SP_HYST_M=0.5`, sighted by accident and
      both correct — and `mode=STANDBY`/`al=0x0010` throughout, so depth alone
      starts neither dosing nor alarms.
      **Still the only check that proves the sensor measures.** Identification,
      a plausible hPa and a cleared alarm bit all prove it *talks*; at the
      surface, depth is 0.04 m whether the port is open to the room or taped
      shut. Do it over the handset, not by eye: `/tmp`-style observers aside,
      the check is that `T,` depth moves AND the setpoint tier follows it.
- [x] ~~Then `CAL DEPTH` (surface tare) and re-check the pre-dive list.~~
      **Deleted 2026-11-30 (§1 P6, §4.6 of REVIEW.md): no depth trim was ever
      built and none is planned.** The depth chain is proven healthy by the
      pre-dive DEPTH step and by the squeeze test above — neither needs an
      offset. If an offset ever earns a consumer, it arrives as a NEW verb with
      new action bits: `CAL DEPTH` is gone from the grammar (`ERR unknown
      CAL target`) and its old bits 5..8 stay retired, so the name cannot come
      back meaning something else. The observation under the old item stays
      true and worth knowing: `SURFACE_PRESSURE_BAR` is a fixed 1013.0 hPa
      while this bench sits at 1016.7 hPa, so a correct build reads **0.04 m
      at the surface** — every surface depth check needs a tolerance (±0.5 m),
      not "exactly zero".

**Depth was overstated 1000×, and the sensor fitting is what exposed it
(fixed 2026-11-24).** The day the LPS28DFW first went live, the handset read
`T,37.04,…,STANDBY` on a bench sitting in an open room, and HB's `sp=` moved
from `0.40` to `1.00`: `BAR_PER_M_SEAWATER` was `WATER_DENSITY_KGL * 9.80665 /
100000` with the density in **kg/L**, but `ρg` is Pa/m only for **kg/m³**, so the
constant came out 1000× too small (1.005e-4 bar/m instead of 0.1005) and every
depth 1000× too deep — 3.7 hPa of ambient weather became 37 m, which crossed
`SP_IN_WATER_M=2` and `SP_DEEP1_M=30` and selected the **SP3 1.00 bar** tier at
the surface: 2.5× the intended ppO₂, plus `CELLPROOF_DEPTH` "crossed" instantly
and the deco engine fed 37 m. The constant's own comment said the right thing
("1 bar of sea water (1.025 kg/l) = 9.947 m"); the expression contradicted it.
Nothing in the host suite could see it: **no test referenced `BAR_PER_M_SEAWATER`
at all** — the `p → depth` line lives in `main.cpp`, outside every tested unit —
and a test that computed expected depth *from the macro* would inherit the error
anyway. Recorded the same day as an open test gap; **closed later the same day,
and closing it found a second defect** (see "one conversion, one density" below).
`src/deco/zhl16c.cpp` has always had the conversion right (`waterDensity * 1000.0
* 9.80665`, written out three times), which is the second reason this was
invisible: the two paths disagreed and only one of them feeds the `T,` row.
Why it hid for so long: no depth sensor had EVER been valid on this bench, so
`pressureValid` was false and `depthM` was pinned to 0 in every log ever taken.
A constant that is only wrong once its input exists.
Verified on the wire, both directions: same squeeze, `T,0.04` and `sp=0.400` at
the surface (predicted 0.037 m from the announce's independent 1016.7 hPa, and
a thumb press worth ~100 hPa read 1.0 m, not 1000 m).

**One conversion, one density — the test gap closed, and what it found
(fixed 2026-11-24).** The gap was "no test touches the conversion". Writing that
test meant reading both call sites again, and they were not the same
measurement: `main.cpp` divided by the compile-time `BAR_PER_M_SEAWATER`
(`WATER_DENSITY_KGL`, 1.025), while the deco engine used `cfg_.waterDensity` —
which `SET WATER_DENSITY` overwrites (schema range 0.990…1.100, so a diver in a
fresh-water quarry sets 1.000). One ruler said 9.948 m/bar, the other 10.197:
**2.5% at every depth**, so the depth on the wire and the setpoint bands came
from one scale and the ceiling, NDL and tissue model from another. Neither side
was wrong in its own terms, which is why no comparison the machine makes with
itself could see it.

The fix is one formula in one file, `src/util/depthscale.h` (`barPerM`,
`depthFromBarDelta`, `ambientBarAtDepthM`, `depthFromAmbientBar`,
`depthFromSensorBar`), `constexpr`, and called by both paths: the `T,` depth line
in `main.cpp`, and all three `rhoG` sites in `zhl16c.cpp` (including the two
private lambdas the NDL binary search and the stop-grid walk build with).
`BAR_PER_M_SEAWATER` is **deleted** from `defaults.h` — a constant nobody is
allowed to call is worse than none, and the comment that lived there is now a
warning about the units. The density is now also single-source: the `WATER_DENSITY`
setting, via `cfg.deco.waterDensity`, at both sites. (The correct figure that used
to headline that comment, "1 bar = 9.947 m", is 9.948 m at 1.025 kg/L.)

Host gate, `test/test_depthscale`, 6 cases, and **every expected number is a
hand-worked literal** (`0.1005181625` bar/m at sea, `0.0980665` fresh, 9.94844 m
per bar, `0.0368` m for this bench's surface offset), never derived from the code
under test — round-trip tests cannot catch a scale error at all, because a wrong
constant round-trips perfectly. Proven by mutation, host side:

| injected bug | what reddens |
|---|---|
| `/1e5` again (the original unit error) | 3 cases: `Expected 0.1005182 Was 0.0001005182`, `Expected 0.0368 Was 36.80915`, and the deco cross-ruler case |
| density argument ignored, 1.025 hard-coded in the helper | the fresh-water anchor (`Expected 0.0980665 Was 0.1005182`) |
| `zhl16c.cpp` writes its own `rhoG` again | the source scan (`re-derives the scale (9.80665)`) |
| the NDL binary search's own depth grid handed a literal density | the scan's second rule (`calls depthscale::ambientBarAtDepthM( without the configured density`) — **and nothing else** |
| the 3 m stop-grid walk's depth grid handed a literal density | the same scan rule, alone |
| `main.cpp` uses `WATER_DENSITY_KGL` rather than the live config | the same scan rule, named for `main.cpp` |
| the never-negative floor dropped for the diver's depth | `Expected 0 Was -0.02984535` |

The middle three rows are the honest limit of the numeric coverage, stated
plainly: the two private depth grids inside the deco engine (the NDL binary
search and the stop-grid walk) are guarded by the **scan**, not by an assertion
about a plan. Their published numbers are quantised — stops on a 3 m grid, the
`D,` ceiling in whole metres — so a plan-level "fresh versus sea must move the
ceiling" probe was written, measured (the ceiling does move: 11.15 m at 1.025,
11.43 m at 1.000 for the same 30 m/25 min profile), and then **dropped**: no
mutation made it the only witness, since the ruler test or the scan already
caught every subset of call sites. A check that can never be the only witness is
decoration. What is therefore pinned: one formula, one density reaching every
call, and the two public conversions (`barToDepthM`/`depthToBar`) numerically at
three densities. What is **not** pinned: exact stop minutes and NDL at a density
other than the shipping 1.025 — `test/test_deco` pins schedules at 1.025 only.
If fresh-water deco shape ever matters commercially, that is the test to write.

The last row is worth repeating as a toolchain trap: `TEST_ASSERT_EQUAL(0.0, …)`
in this repo's Unity is the **integer** variant, silently truncates, and passed on
`-0.0298` while the bug was live. Float assertions here must be
`TEST_ASSERT_FLOAT_WITHIN` / `_EQUAL_FLOAT` / `_GREATER_THAN_FLOAT` — and this
Unity is built **without double support**, so `TEST_ASSERT_*_WITHIN_MESSAGE` on
doubles fails to compile ("Unity Double Precision Disabled").

Bench side, the property is now a C2 check rather than arithmetic in a script:
`hw_accept.py` reads the boot announce's hPa and the first `T,` row's metres and
requires them to be the same sample, on the density the diver set
(`GET WATER_DENSITY`, now also in the protocol matrix so a client can read the
ruler back — it answered `WATER_DENSITY=1.025`), tolerance 5 cm of water —
~0.5 hPa, generous for weather between the two rows and three orders of magnitude
tighter than the error being hunted. The tool states the physics itself
(`depth_from_bar_abs`), it does not import the firmware's formula, or it could not
catch the firmware's formula being wrong. Four grader mutations each reddened
exactly their own case: the tool's scale given the old `/100000` (the honest boot
goes red), the tolerance widened to 50 m (the 1000× capture stops failing), the
never-negative clamp removed (the altitude pair goes red), and a silent
`return []` instead of failing when no `T,` row arrives (the vacuous-pass case).
The gate at that point was **129 checks, 0 failures**; it has grown since (below).

**The ruler is dive-locked, and a refusal is only half a check (2026-11-24).**
Single-sourcing the density made `WATER_DENSITY` the one number behind the metres
in `T,`, the setpoint tiers those metres select, the cellproof arm depth and the
deco engine's ambient pressures. So a mid-dive `SET WATER_DENSITY=1.000` — legal,
inside 0.990…1.100 — moves the diver's whole depth scale ~2.5% at a pressure that
has not changed. That is a scale change under a diver's feet, and setpoints and
alarms are already locked for less than it, so the key is `FL_DIVE_LOCK` now
(spec §6 documents it as a refusal, and bit 0 of the `K,` line is what makes the
page grey the input out mid-dive without knowing the key's name).

The bench leg refuses to stop at the refusal's words, because `ERR dive locked`
only reports what the router *said*. A router that prints the refusal and writes
the registry anyway passes every reply-only check — that is the "ack with no
consumer" defect in refusal clothing — and at the surface a wrong density is worth
4 mm of depth, so no depth comparison can catch it either. So `hw_accept.py`
writes a **mid-range** value while the dive is open, reads the ruler back *during*
the dive, restores it at the surface and reads it again, with each command paired
to its own reply (`run_protocol(..., pairs=)`). Four graded checks: the refusal's
words; **the ruler did not move DURING the dive**; the box still says 1.025 after
the dive; the key is writable at the surface (a key that can never be written is
broken, not locked). `grade_density_lock` plus 10 lying-capture selftest cases.

Proven on hardware, not only on the host: flashing `FL_NONE` back reddened **three**
C2 checks — and the interesting one was
`the ruler did not move DURING the dive: the mid-dive read says 1.025, not 1.000`.
The post-dive read alone stayed green in that run, because the matrix's own surface
restore overwrites the leaked value: **the mid-dive read is the only witness** to a
dive that ran on a scale nobody agreed to. Host side, dropping the flag reddens the
router refusal and the `test_depthscale` flag pin; and grader mutations (mid-dive
read ignored, each of the four checks made unconditional, the two-read requirement
relaxed, one check deleted from the grader, the leg-ran guard removed) each reddened
exactly their own selftest case.

**A refusal probed with a schema endpoint hid that defect (found on hardware
2026-11-24, and the lesson is the useful part).** The first version of that leg
asked for `0.990`, the *declared minimum* of the range. A build without the flag
answered `ERR out of range` — the right shape of `ERR`, for a completely unrelated
reason — and the matrix entry called it a dive lock. The reason was a real defect
in its own right: `setValue` parsed with `std::strtod` (double) and compared
against a `float` bound, and that comparison promotes the bound, moving it by up to
one ULP. The schema's decimal bounds are not exact binary values, so
`SET WATER_DENSITY=0.990` was refused against a published minimum of `0.990`,
because `0.990f` is 0.99000000953674316. Measured across the whole table: **ten
keys had an unreachable MIN** (SP1…SP4 at 0.20, `SP_HYST` 0.1, `ALLO_LOW` 0.05,
`CAL_O2_FI` 0.85, `CAL_O2_TARGET` 0.80, `CELLPROOF_MAXSP` 0.60, `WATER_DENSITY`
0.990) **and three an unreachable MAX** (`ALLO_CUTOFF` 1.80, `CELLPROOF_SP` 1.40,
`CELLPROOF_MIN` 1.30) — **13 of the 30 numeric keys** advertising a range in `GET
SCHEMA`, and in the page's own `<input min= max=>`, that their parser refused on the
exact number it showed. Fixed by parsing and comparing in `float` (the type the schema and the
storage both use), plus the same class of bug in the `needs integer` check. The
regression test is a walk, not a spot check:
`test_every_key_reaches_its_own_declared_bounds` asserts, for every one of the 30
numeric keys, that both declared endpoints parse AND that ~1% beyond each end is
refused — with a floor on how many keys it walked, so a loop that matched nothing
cannot pass. Restoring `strtod` reddens it immediately (`SP1 refuses its own
minimum 0.2: out of range`).

Two rules came out of that, and they are the part worth keeping:
* **Never probe a refusal with a schema endpoint.** A boundary value can be
  refused by a second rule, and the check passes for the wrong reason. The
  dive-lock probe now uses `1.000`, comfortably mid-range.
* **A refusal is not proof that nothing changed.** Any client that needs to know
  whether a locked write took effect must read the value back, in the same
  session, while the state that caused the refusal still holds. That is now a
  client rule in spec §6, not just a bench trick.

One thing this batch got **wrong at first and had to take back**, which is worth
more space than the fix: while extending
`test_dive_locked_keys_refused_mid_dive` its trailing assertion
(`b.run("DIVE START", r); has(r, "ERR")  // no double-start`) started failing, and
the explanation written into the code was "stale bytes in a reused `Response` —
`exec()` resets `len` but not what follows". **That is false.** `exec()` also writes
`text[0] = '\0'` and every reply path terminates at `len`, so a reused buffer cannot
hand a needle test the previous reply — an invariant already pinned since `15e08a1`
by `test_reused_reply_buffer_never_leaks_the_previous_reply`, which exists because a
real regression once did put an old reply's tail on the wire. The real cause was
quieter and worse to notice: **the case's own new `DIVE END` invalidated its own
trailing assertion.** Before the edit the dive was still open at that line, so the
assertion was testing something real. After it, `DIVE START` correctly answers
`OK DIVE`, and the same line was asserting a refusal that the firmware was right not
to give. Nothing was broken in the board — but the failure is still the useful part:
the behaviour ("a re-dive is a fresh dive") had no case of its own, it was riding at
the end of someone else's case, and it vanished the moment that case's state changed.
"it passed before I edited it" is not evidence a check still checks anything. The
behaviour went into its own case, `test_re_dive_after_a_closed_dive_is_a_fresh_dive`, which also pins something no
test had ever asserted: the refusal says **why** (`dive active` — a diver told only
`ERR` cannot tell an open dive from a broken command), and a `DIVE START` after a
closed dive really does open a second dive, which is what a dive log's two headers
depend on.

Gate at that point, on the flashed build: native **258**, `hw_accept.py
--dive-persist` **136 checks 0 failures**, `web_probe.py` **62**, `--selftest` **54**
lying cases (9 depth, 10 scale, 10 ruler-lock, 13 dive-file, 12 surface), esp32
SUCCESS, float audit clean. The numbers as of now are in the C2 block at the top.

**What the surface check cannot see, and the leg that can.** At the surface the
depth is centimetres, so the whole legal density range moves it by 0.004 m:
a density that stops reaching the conversion is invisible in `T,` at two decimals.
That is pinned on the host (fresh-water anchor + the scan rule). The wire
demonstration has to respect the dive-lock, so it is a **two-configuration** squeeze
leg, with the ruler set *before* the dive and the port held deep enough for the
2.5% to clear two decimals (at 5 m the difference is ~0.13 m):

```
SET WATER_DENSITY=1.000        # fresh, at the SURFACE: dive-locked, so set it here
DIVE START                     # then hold the port at ~5 m
expect  T, depth ~2.5% larger than the console's hPa implies at 1.025,
        and hw_accept's depth check still green — it grades on 1.000, because
        it reads GET WATER_DENSITY off the link instead of assuming the default
DIVE END
SET WATER_DENSITY=1.025
```

Optional, not in the C2 gate (it needs a steady squeeze held long enough to read a
`D,` ceiling). It is also why `grade_depth_scale` takes the density off the link
rather than using 1.025: the check must stay honest on a bench configured for a
different ruler, instead of failing at 2.5% for the wrong reason. Recorded here so
the next bench day does not have to re-derive why the surface comparison is not
enough.

**The announce must describe a reading, not a lock (fixed 2026-11-24).** Every
healthy boot used to print `depth: LPS28DFW @0x5D ready, 0.0 hPa`. That was not
a bad sensor: `begin()` reports READY the instant the chip is *identified*
(WHO_AM_I `0xB4`), while the first conversion comes later, paced by the driver's
own sample window — so the one line the bench reads as evidence always carried a
placeholder. A number that is always zero is worse than no number: it reads like
a measurement. The announce now fires on the first sample the **control path**
would use — the same `p > 0.2f` gate in `main.cpp`, passed across as `saneSample`
so the two rules cannot drift — and a source that identifies but never produces
one says so out loud instead of leaving silence:

```
depth: LPS28DFW @0x5D ready, 1016.7 hPa
depth: ** LPS28DFW @0x5D identified, no sane pressure within 3 s (reads 0.0 hPa) - depth will not be used
```

The second form is a different fact from "no sensor fitted", which stays silent;
3 s is the grace, measured from the lock rather than from boot. `hw_accept.py
--expect-depth` grades all of it — identity+address pair the gates would actually
accept, an hPa inside 250..1200 (loose on purpose: weather and altitude — the
check is about *placeholder vs reading*, not calibration), and the line agreeing
with HB's `al` word in both directions: a `ready` line with `BIT_SENSOR_STALE`
set, or a `no sane pressure` line with the chain believing the sensor, is a
console disagreeing with the machine. Host side: `test_pressure`'s five announce
cases pin the ordering, the exact bytes, and the refusal to emit a truncated
line. Proven by replay — the pre-fix capture fails "the depth announce carries a
reading, not a placeholder", the post-fix capture is clean; five grader mutations
each redden `--selftest`. On the bench itself the whole gate is **118 checks, 0
failures** (`--expect-web --expect-depth --handset /dev/ttyUSB1 --cal-air
--predive --dive-persist`), and the *once per boot* property shows up for free:
`--dive-persist`'s deliberate reset produces a second, equally honest
`depth: LPS28DFW @0x5D ready, 1016.7 hPa` about 2.5 s into the new boot — the
announce is late now, by design, because it waits for a sample. Sensor-task
headroom moved 2702 → 2700 bytes with the announce's 160 B line buffer in place.


**Cell-proof clamp events (`E,` ids 10/11/12) — seen on the wire 2026-11-24,
and the dive-file gap they exposed (fixed the same day).** The proof arms on the
descent crossing `CELLPROOF_DEPTH`, so with no depth sensor it never runs and
these three rows can never appear: `test_uartlink`'s `test_cellproof_clamp_edges_publish_once`
drives the real engine instead. With the LPS28DFW fitted this is reachable on
the bench — force the failure cheaply and watch the wire (handset side, and the
dive file):

```
SET CELLPROOF_DEPTH=3        # arm depth, minimum the schema allows
SET CELLPROOF_TMO=20         # fail fast: 20 s instead of 60
SET SP2=1.00                 # the tier the fake depth selects, pushed ABOVE the
                             # clamp ceiling (CELLPROOF_MAXSP=0.90): a cap the
                             # loop would never reach is a cap nobody can see
TIME SET <epoch> ; DIVE START
# press the port / breathe through a tube until depth passes 3 m, then hold it:
#   the bench cells sit near 0.21 bar, so the vote never reaches CELLPROOF_MIN
expect  E,<t>,10,0           # verdict: the proof failed
        E,<t>,11,0           # consequence: setpoints capped — once, not per cycle
        T, ... CLAMP         # FLAGS bit 5, the same fact held live
CELLPROOF OVERRIDE           # the diver lifts it
expect  E,<t>,12,1           # value 1 = the diver lifted it (never the machine)
DIVE END ; LOG EXPORT <slot>
```

**Done on the bench 2026-11-24** (dive slot 8 / seq 58, 66 s, thumb to 7.42 m,
the whole leg over UART2 through the handset bridge):

```
E,0,1,4   E,0,6,0  E,0,6,1  E,0,6,2      dive opens: battery alarm, three rejoins
E,34,4,110                               proof demands SP 1.10 at the crossing
E,54,1,5                                 alarm raised: bit 5 = BIT_SP_CLAMP
E,54,10,0                                verdict: the proof failed
E,54,11,0                                consequence: setpoints capped, once
CELLPROOF OVERRIDE -> OK CLAMP LIFTED
E,66,12,1                                clamp OFF, value 1 = the diver lifted it
GET PROOF -> PROOF,4,000,000,1
```

HB `sp=0.90 al=0x0030` inside the clamp, `sp=1.00 al=0x0010` after the override;
one row per edge, all nine rows in one dive. The same arc is in the `S,` rows'
`sp`/alarm columns: `0.400 → 1.100 → 0.900 → 1.000` with `0x0010 → 0x0030 →
0x0010`, so the cap (0.90, then back above it by the diver's own order) is
readable from the file, not only from the live line. `SP2` was restored to 0.550
at the end of the leg (`OK SAFETY`).

**What it exposed: the dive file kept the clamp's effects and none of its
verdicts.** That dive exported **0 `E,` rows** — checked from both transports,
`LOG EXPORT 8` and `GET /dive/8.csv`, both `grep -c "^E,"` → 0. So a dive
downloaded afterwards answered "the setpoint got capped" and never "the cell
proof failed, the clamp engaged, the diver overrode it": the alarm word moves
between two samples and the reader has to infer the rest. Cause is precise:
`DiveStore::append(const logfmt::Event&)` existed and worked, but nothing called
it for protocol events — `UartLink::drainEvents` appended an event-driven
**snapshot** per event and threw the event row away. The only event row any dive
ever held was `EVT_CLOCK_UNSET` at open, and this dive had a clock set. The same
dive's `M,` line read `M,66,743,0.212,0.215,0,0,0,0,0,0,0.000,0.000,0.000,0.000`
beside 13 `S,` rows: `DiveTotals::toMeta()` filled 6 of the 14 fields, so
`snapshots 0`, `events 0`, `gf 0/0` (the plan is 30/85) and a `0.000` setpoint
ladder (the dive ran 0.40/1.00/1.00/1.30). The format has carried those columns
since v2 with nothing behind them; a summary line that contradicts its own dive
cannot be reviewed later.

**Fixed 2026-11-24, as one publication rather than two writers.** `drainEvents`
now emits the **event row first, then the snapshot that shows the state it was
decided in** (`Hardware::appendEventNow` → `session_wiring` → `DiveStore::append`),
so the wire and the file cannot drift: same pop, same `t_s`, same numbers. The
`M,` count columns come from `DiveStore` — the object that wrote the rows —
patched in at close, never from a chain-side counter. `gf_low`/`gf_high`/`sp1..4`
ride in `bridge::DiveTotals`, filled by ControlTask from the live config, so a
dive is reviewed against the plan it used rather than the one on the board now.
The host test that pinned this caught a third bug on the way: `toMeta()` guarded
the min-ppO₂ sentinel but not the max (`maxVotedX1000 < -32768` can never be
true, and the field *starts* at −32768), so a dive where no vote ever arrived
wrote `max_ppo2 = -32.768` bar into its own summary — an impossible ppO₂ printed
with the same three decimals as a real one. Our dive had votes, so nobody saw it.
Bench side the property is now a C2 leg, not a one-off script: `--dive-persist`
watches a dive's `E,` rows live and requires them, in order, in the file, and
requires the summary to agree with the rows beside it — **127 checks, 0
failures**. `--selftest` grows to 34 lying cases including the pre-fix dive above;
five grader mutations each reddened exactly its own case (join removed, order
ignored, counts trusted, an unverifiable setting counted as agreement, the
sentinel tolerated), and removing the "the capture was not empty" guard reddens
the case that exists to catch a vacuous join.

**One honesty note that stands, and is not a defect:** after `CELLPROOF
OVERRIDE`, `GET PROOF` answers state `4` = PASS, because `Engine::override()`
moves `FAIL → PASS` — the diver outranks the machine. A handset reading that line
cannot tell "cells proven" from "diver overrode a failure"; the distinction lives
in the `E,<t>,12,1` row and the id-10 row that preceded it, which the dive file
now keeps.

## C3-b — MS5837-30BA swap (before ANY wet test)

- [ ] Potting inspection: gel-filled port free of voids, epoxy not lifted
      at the rim; any wicking under the seal = scrap, not rework.
- [ ] Breather orientation per datasheet; if the case gets condensation in
      a cold-water sim bucket, the potting is already suspect.
- [ ] I2C: address 0x70 (verify with the boot line, not a datasheet),
      10 kΩ pull-ups, leads twisted, ≤30 cm — same bus-recovery drill as
      the M1 soak (yank SDA/SCL, expect `i2cerr/rec` move, **no reset**).
- [ ] Depth against the standpipe's measured height — not against a second chip:
      mark 0.0 / 2.0 / 5.0 m on the tube with a tape, and each `T,` depth must sit
      within 0.3 m of the mark. There is no second depth sensor on this bench to
      compare with (the one that held this slot was removed on 2026-11-23, never
      ACKing — PLAN.md), so on this rig the tape IS the reference and a comparison
      against another sensor is not a leg that can be run. MS5837 hysteresis:
      go up and back down through 3 m and read both passes.
- [ ] Firmware still refuses a bad bus: cover the sensor, expect
      `stale`/`SENSOR` alarm, injection stops, valve stays shut.

## C3-c — cells, grounding, battery

- [ ] All three cell grounds and the ADS1115 GND on one point; handset
      powered from the same rail (UART common ground) — a ground loop here
      fakes exactly the drift the voting layer hunts.
- [ ] Cell count is a BUILD decision: `CELLS_PRESENT_MASK` in
      `include/config/defaults.h` (0x07 = three fitted since 2026-11-22 —
      the dashboard, voting and histograms follow it exactly). Re-check it
      whenever the rig changes, and run CAL AIR after any change.
- [x] Battery, the divider and the conversion — **metered 2026-11-30**, and the
      answer is not the one this item assumed. Four points at the ADC pin, each a
      multimeter on the GPIO35 pad against a 30 s window of HB beats
      (`hw_accept.py --vbat-meter`, points in `logs/p1_points_ship-6db-floor365.jsonl`,
      windows in `logs/vbat_meter_20261130_*_console.log`):

      | clip across the divider | pin metered | pin implied by `vbat=` | error at the pin |
      |---|---|---|---|
      | 10 k across the bottom leg | 221.0 mV | 241.8 mV | +20.8 mV |
      | 47 k across the bottom leg | 353.0 mV | 374.5 mV | +21.5 mV |
      | bare divider | 422.0 mV | 440.9 mV | +18.9 mV |
      | 47 k across the top leg | 1114.0 mV | 1136.8 mV | +22.8 mV |

      893 mV apart, straight line, worst residual 1.8 mV, so the fault is a
      **constant at the pin**: the fit (`--vbat-fit`) gives offset **+19.6 mV** and
      gain +0.9 mV at the floor — **0.25 V at the pack, at every voltage the pack
      occupies**. The copper is innocent: 100.1 k / 10.0 k = **11.01** against the
      11.0 `defaults.h` assumes, and the metered pin pair (4.62 V in, 424 mV out)
      says 10.90. Two candidate fixes were measured and rejected, not argued:
      **a `VBAT_CAL` trim** — a ratio cannot cancel a constant, and the fit reddens
      anyone who tries (`the floor absorbs the metered error` is a graded check, not
      prose) — and **the ADC range**, which was never chosen at all and ran on the
      Arduino core's default 11 dB: four points at each range, **11 dB +27.0 mV,
      6 dB +19.6 mV**, so the range is part of the constant, not the whole of it.
      What ships: `analogSetPinAttenuation(PIN_VBAT_SENSE, ADC_6db)` — named in
      `setup()`, printed at boot (`sense: pack ADC on GPIO35, attenuation enum 2`),
      with `env:esp32_adatten` kept to restore 11 dB for A/B — and the residue
      carried by the **threshold**: `VBAT_CELL_MIN_V = VBAT_CELL_TRUE_MIN_V (3.40) +
      VBAT_SENSE_OPTIMISM_V (0.25) = 3.65`, rounded up so the remainder fails
      closed. `vbat=` therefore stays ~0.25 V optimistic **on purpose**, and
      `docs/HANDSET_PROTOCOL.md` §6 says so to anything that displays it. Before
      this, the 3.40 V floor passed a pack that was truly **3.15 V**.
      Witnessed on the same boot: `battery: sense IMPLAUSIBLE: 12.52 V cannot be a
      1-cell pack of this chemistry (floor 3.65 V, ceiling 4.60 V)` — the new floor
      in the sentence, and the fail-closed half firing at the same moment.
      The instrument is graded both ways: **291 host cases, exit 0**, and
      **26 of 26 mutations caught** (`logs/p1_mutation_20261130.log`), including
      "the floor declares the optimism but never adds it", "the fit stops checking
      that the floor absorbs what it measured", "the fit stops checking that
      the floor was not pushed up beyond the measurement" (over-absorbing costs dive
      availability and no meter would ever notice), "the sense-path bracket is
      dropped, so a series junction becomes invisible to the fit", and "the path
      check stops pairing by node, so any two meters become one measurement".
      **Witnessed on a real pack the same evening** — one 3.7 V Li-ion on the node,
      metered at three points while HB answered: cell terminals **3.80 V**, board pack
      input pads **3.85 V**, GPIO35 pad **353 mV**, HB median **4.07 V** with
      `batlow=0 al=0x0000` and the handset's `T,` row ending `FLAGS0x00,4.07`. That
      closes the question this item could not answer before: the path meters
      **10.91** (3.85 / 0.353) against the header's 11.00, so any element between the
      cell and the divider would be dropping **−0.03 V** — a bound, where a silicon
      junction would read ~0.7 V and a Schottky ~0.3 V. Nothing is in the path, so the
      +0.25 V belongs to the ADC and not the copper, and `--vbat-fit` now grades that
      as a check (`nothing measurable sits between the pack and the divider`, pairing
      an input point with a pin point only when their HB medians agree). The six-point
      fit, clips *and* pack, is still one line: residual 2.7 mV, offset +18.4 mV at the
      pin, 0.25 V needed at the pack, 0.25 V absorbed. And the bare pack landing at
      353 mV is exactly where the 47 k bottom-clip put it — two unrelated sources
      reaching the same node voltage.
      **Still open on this item**: the two loaded readings. HB's `vbat=` is a
      median-of-8 fed by a burst every ~3 s, so valve pulses do not move it — measured,
      not assumed: `MANUAL` (`sp=0.400` against air 0.217) and `TEST CELLS` both left
      HB at 4.07–4.10 V. A sustained load is what would move it, and this bench has no
      power resistor until the parts arrive. §1 P1 of `docs/REVIEW.md` has the
      resistance procedure, why `vbat=34.71` was a pinned pad rather than a
      measurement, and the load leg written as an open item rather than an assumed one.
- [x] Battery, the chemistry matches the machine — `VBAT_CELLS` in
      `include/config/defaults.h` says **1** and the pack on the bench is one
      3.7 V Li-ion. Everything else is derived from it — the alarm floor
      (3.65 V: the two-term floor landed on 2026-11-30, so the 3.40 this item
      used to quote is now `VBAT_CELL_TRUE_MIN_V` alone — see the divider item
      above for why the extra 0.25 V is in the threshold and not in the number),
      the pre-dive floor, the plausibility ceiling (4.60 V), and the
      writable `VBAT_MIN` band (2.80…4.50 V per cell, which is also what clears a
      stale 10.5 V out of NVS on the next boot without a schema bump). If the pack
      becomes two cells in series, `VBAT_CELLS` is the only line to change: witness
      it by rebuilding at 2 (`pio test -e native -e native_o2` was green at both
      settings — 2026-11-27, and again 2026-11-28 when the published band joined
      landed; at 2 the only legs that move are the two grading
      `docs/HANDSET_PROTOCOL.md` §6's `VBAT_MIN` row, which is the point) and by
      wiring the midpoint tap. **That witness was re-run 2026-11-30 — seeded
      `VBAT_CELLS=2`, reverted the same day, never committed, same rule as the
      4.30 f NVS seed — and it had rotted, which is what the leg is for.** At 2
      the run was 6 red, and only four of them were the expected pair:

      | 2026-11-30 run | result |
      |---|---|
      | at 2, tree as committed | 6 red (`logs/p1_battery_20261130_at2.log`): the two §6-doc legs ×2 envs — expected, those are the legs that move — **plus `test_the_floor_carries_the_metered_sense_optimism` ×2 envs, which was not expected and was a real bug** |
      | at 2, fixture fixed, doc row untouched | only the two §6-doc legs remain (`logs/p1_battery_20261130_at2_fixedfixture.log`) — exactly what the claim above says moves at 2 |
      | at 2, fixture fixed, §6 row re-published for the 2S build (`7.30 \| 5.60–9.00`) | **505/505 native + 505/505 native_o2** (`logs/p1_battery_20261130_at2_docmoved_native*.log`) — the doc↔registry join goes green in the moving direction too |
      | at 1, shipping config, fixture fixed | **1010/1010 across both envs** (`logs/p1_battery_20261130_at1_fixedfixture.log`) |

      The unexpected red was P1's own failure class wearing a test instead of a
      sense path: `test_the_floor_carries_the_metered_sense_optimism` landed
      2026-11-30 with the two-term floor and fed **cell** volts into `pinMv()`,
      which takes **pack** volts — the two scales are numerically identical at
      one cell, so the fixture was silently 1S-only. At 2S its "full cell plus
      the metered optimism" (4.33 V) is a nearly-dead pack sitting below a 7.30 V
      floor: the assertion went red for the boring reason, not the reason the
      test asserts. Fixed by scaling the fixtures `× VBAT_CELLS`, which is
      numerically identical at 1 — the two at-1 runs above bracket that (same
      1010 green before and after). The §6 table row is likewise a pack number
      for the build that ships it: a 2S build must re-publish it, and the
      test_settings join is what forces it in both directions rather than
      letting the published contract drift.
      Witnessed on metal 2026-11-28 at **1**: the board
      reports the migration itself — `settings: NVS VBAT_MIN="10.500" refused
      (out of range) - the registry default for that key is used instead` — and
      the battery verdict changed: before the change the same bench printed
      `vbat=4.92 batlow=1`; after it, `vbat=3.62…3.65 batlow=0 al=0x0000`, with
      the handset readout showing `batt 3.64 V` and no battery marker. The
      refused 10.5 is **not** written back by the refusal path — `nvs_store.cpp`
      `load()` only drops it from the registry — and that is not the same thing as
      "the line repeats every boot until a `SET VBAT_MIN` replaces it", which the
      bench disproved on 2026-11-28: `Store::save` rewrites **every** key from the
      in-force registry, so the first settings write of **any** key buries the
      stale string. The seed run below showed it end to end — boot read
      `settings: 35 keys from NVS` beside the refusal, the matrix's own
      `SET SP2`/`SET GF_LOW` saved the registry, and the next boot read
      `settings: 36 keys from NVS` with no refusal, with `GET VBAT_MIN` answering
      `3.400` before anyone had written that key by name. That repetition is now a
      graded leg and
      not an observation: the matrix reads the key back (`GET VBAT_MIN`) and joins
      three answers taken seconds apart — the boot's refusal, the key's band and
      default from the board's own `GET SCHEMA`, and the live value — so "the
      registry default is used instead" is compared, not quoted. It reddens if the
      refused number is the one still running, if something that is neither the
      stored value nor the published default is running, if the refusal sentence
      loses the tail that says what runs instead, and — the direction the boot
      line alone could never show — if an out-of-band value is live with **no**
      refusal printed at all. Eight host fixtures cover exactly those cases
      (`hw_accept.py --selftest`), each proven able to fail. **The metal half is
      driven, 2026-11-28**, over the S3 bridge at `/dev/ttyACM1`, seeded on purpose
      because this bench's NVS is clean: `SET VBAT_MIN=4.400` (legal inside the
      real 2.80…4.50 band), rebuild with `VBAT_CELL_RANGE_MAX_V` temporarily at
      `4.30f` — a bench seed, reverted the same day and never committed — flash,
      and the boot refuses the stored value. The join then runs on real numbers:
      the phase prints **seven** checks and **five of them exist only because a
      refusal did** — the same matrix on a clean NVS, run the same evening after the
      seed was gone, is **118 checks** (`logs/accept_20261128_after_seed_clean_118p_0f.log`),
      and 123 − 118 = 5. The five: the key present in `GET SCHEMA`,
      `the refused value 4.400 is NOT live`, `the live value sits inside the band
      the board publishes`, `the live value is the published default`, and the
      finding row itself — **123 checks, 0 failures**
      (`logs/accept_20261128_nvs_migration_seed_123p_0f.log`). What stays host-only
      is the red direction — refused *and still running* — because that is a
      firmware mutation, not a bench state; the eight fixtures are its witness.
      **A series pack is not free:** the pack voltage alone cannot see one dead
      cell (6.80 V is 4.00 + 2.80, and a voltage-only gate passes it), so 2S needs
      the midpoint divider to `PIN_VBAT_MID_SENSE` (GPIO36, ADC1, input-only) and
      the pre-dive agreement check that reads it. The check refuses when the pin is
      unwired, so a 2S build without the tap cannot dive — fail closed, on purpose.
- [x] Battery, the blind half — **witnessed on metal today**, except the pre-dive
      gate, which this rig cannot reach. The firmware
      refuses a reading this chemistry cannot produce, and the host tests cover
      it; today a run of this image produced the fault for real: driving the
      sense pad to 5 V (what produced §1 P1's `vbat=34.71`) should print
      `battery: sense IMPLAUSIBLE: <reading> V cannot be a 1-cell pack of this
      chemistry (floor 3.65 V, ceiling 4.60 V)`, take HB to `batlow=1` with
      `al=0x0010`, light the handset's battery marker, and make the pre-dive
      BATTERY step refuse — then removing the drive should print the clearing
      sentence, which is a different sentence on purpose (the old single printf
      said "cannot be a 1-cell pack" on the clearing edge too).
      **Witnessed on 2026-11-30**, on the shipping image with the floor carrying the
      metered optimism, in two stages. First the fault at rest: the node sat on a 5 V
      rail, the ADC pad read 1114 mV, and the boot printed
      `battery: sense IMPLAUSIBLE: 12.52 V cannot be a 1-cell pack of this chemistry
      (floor 3.65 V, ceiling 4.60 V)` while HB went to `vbat=12.52 batlow=1 al=0x0010`
      (`logs/p1_meter_20261130_console.log`) — so the note above quoting a
      `floor 3.40 V` sentence is stale, and the number the firmware prints is now the
      two-term floor. Then the edges, inside ONE boot, with the console and the
      handset's `GET T` line recorded together by
      `tools/bench_blindhalf_episode.py` (that tool is what this item's verdict means
      now: it requires the out-of-band HB state, `FLAGS0x10` on the published wire row,
      both sentences, and NO restart marker or `smp=` rewind between them, and it
      writes its own verdict into the log file; `--selftest` runs 9 fixtures that each
      remove one of those requirements, and a 6-mutation battery against the grader is
      caught 6/6 with the tool restored byte-identical
      (`logs/p1_blindhalf_20261130_mutation.log`, exit 0)):

      ```
      tools/bench_blindhalf_episode.py --seconds 300
        -> logs/p1_blindhalf_20261130_episode2.log  exit 0: witnessed end to end
      ```

      One boot, smp 16297 -> 18049, no restart. Two full episodes, because the clip
      moved twice:

      | HB smp | HB `vbat=` | state | the published row a handset reads |
      |---|---|---|---|
      | 17157 | 2.60 | `batlow=1 al=0x0010` | (cell off the node, pad floating — the LOW side trips too) |
      | 17190 | 4.20 | `batlow=0 al=0x0000` | `FLAGS0x00` batt 4.20 |
      | — | — | `battery: sense IMPLAUSIBLE: 4.62 V ... (floor 3.65 V, ceiling 4.60 V)` | |
      | 17223 | 4.73 | `batlow=1 al=0x0010` | `FLAGS0x10` batt 4.62 -> 4.96 |
      | — | — | `battery: sense is back inside the plausible band ...` | |
      | 17290 | 4.41 | `batlow=0 al=0x0000` | `FLAGS0x00` batt 4.41 |
      | — | — | `battery: sense IMPLAUSIBLE: 6.95 V ...` (47 k across the top leg, cell off) | |
      | 17356 | 12.28 | `batlow=1 al=0x0010` | `FLAGS0x10` batt up to 12.49, 116 rows carrying bit 4 |
      | — | — | `battery: sense is back inside the plausible band ...` (cell back on, no reset) | |
      | 17587 | 3.96 | `batlow=0 al=0x0000` | `FLAGS0x00` batt 4.07, settled |

      So: the handset's battery marker is no longer a paper claim — bit 4 appears on
      the row the handset actually parses, and disappears when the reading returns, in
      the same boot. The clearing sentence is a different sentence from the fault
      sentence, in the firmware's own words, and the pair is bracketed by the
      HB/alarm states on both sides, which is what stops the pair being a coincidence
      of two independent prints. The 12.45 V plateau is also the metered optimism
      visible from the other side: with nothing on the node at all, the 47 k bottom
      clip pushes the reading ABOVE the ceiling rather than below the floor, and the
      firmware calls that implausible instead of calling it a flat battery.

      What this item does NOT close, and cannot close on this rig: **the pre-dive
      BATTERY step refusing**. `src/control/predive.h` runs
      `IDLE -> WARMUP -> AIR -> SOLENOID -> DEPTH -> BATTERY -> PASS` and "any failure
      aborts the run", and this bench's pre-dive has always died at the SOLENOID step
      (no pressure rig to show a ppO₂ rise — recorded above). The BATTERY step is
      never reached, so no amount of clipping at the divider makes it refuse on camera;
      that clause needs the gas/pressure rig, the same blocker as the solenoid items.
      The claim on this path is therefore "host-tested, and bench-witnessed from the
      reading to the handset wire", with the pre-dive gate still host-tested only.
- [ ] Battery, the gate this rig cannot reach — the pre-dive **BATTERY step refusing**
      on an out-of-band reading. Witnessed nowhere on metal, and it is not a wiring gap:
      `src/control/predive.h` runs `IDLE -> WARMUP -> AIR -> SOLENOID -> DEPTH ->
      BATTERY -> PASS` and "any failure aborts the run", and this bench's pre-dive has
      always died at the SOLENOID step (no pressure rig to show a ppO₂ rise, recorded
      above), so the BATTERY step is never reached. Clipping the divider cannot put it
      on camera. Needs the gas/pressure rig — the same blocker as the solenoid items —
      and the run to watch is `TEST PRE-DIVE` with the 47 k clip on: expect the BATTERY
      step to refuse and `PRE,` to carry the failure at its field position
      (`handset/handset_link.h` `parsePre`).
- [x] Rail, first half — **today's truth, no build change**: boot the flashed image
      and the console must contain `rail: coil rail NOT SENSED (VRAIL_SENSE=0, no
      divider fitted): no check here has looked at the 12 V the valve runs on`, and
      every HB line must end `vrail=0.00 railstate=3`. Those sentences are the point
      of this leg: the gap is now a stated fact on the bench instead of an absence,
      and `tools/hw_accept.py`'s batch-E legs redden a missing `vrail=` or a
      `railstate=3` line that carries a voltage. (Wire shape superseded 2026-12-03
      by the fire-witness re-spec: HB now carries `railstate=` with no `vrail=`,
      plus the `rfires=/rmiss=/rmax=` tail — see the fire-witness half below; the
      2026-11-28 run stands as the dated record of the then-shape.) Graded with the
      board as-is, this
      half can be closed without touching the hardware. **Seen on the bench
      2026-11-28**, on the flashed `env:esp32` at HEAD: the boot sentence appears
      verbatim (`logs/accept_20261128_185837_console.log`,
      `logs/accept_20261128_after_seed_clean_118p_0f.log`) and every HB line of the
      later run ends `vrail=0.00 railstate=3` (13 lines counted). It had NOT been
      seen earlier the same day: the 18:1x matrix run reddened
      `HB reports the coil rail (vrail=)` because the board still held a pre-batch-E
      image — the field appeared when the current build was flashed for the pulse-base
      fix. A check about a wire and a check about an image: this one was the image.
- [ ] Rail, relay topology — **owner-reported 2026-12-03 and a witness this leg owes the
      bench**: the boost input is fed **through a relay**, not directly off the pack —
      not engaged ⇒ boost unpowered ⇒ no 12 V at the coil. Witness it plainly: with the
      board powered and nothing driving, meter across the coil wires: expect ~0 V (the
      fails-closed posture, strictly better than an always-live rail — keep the relay).
      Then confirm what closes it (GPIO27 through the MOSFET? relay type? pull-in time?)
      and record it. Three consequences written here so the later halves don't trip:
      **(1)** the rail LOW verdict (`below 10.20 V for 3 sweeps`) must be **qualified by
      the drive window** — between pulses the rail is legitimately 0 V, so flipping
      `VRAIL_SENSE=1` without that qualification reads `railstate=1` forever on a healthy
      idle board; the divider stays downstream of the relay because the 12 V the valve
      sees is the thing being sensed. **(2)** The fifth half's injection test is
      re-pointed: "pull the boost input" is what the relay itself does between pulses —
      the fault to witness is the rail absent or sagging **during** `driveHigh`.
      **(3)** Each pulse now carries relay pull-in + boost soft-start + output-cap
      inrush inside the 300 ms window; the inrush also lands on the pack, which is what
      the P1 pulse-leg meter has the best chance of seeing.
- [ ] Rail, second half — fit and meter the sense path (the metal part of §1 P9).
      **Status 2026-12-03: divider fitted, top leg moved to boost OUT, and the
      whole path verified by the raw 5 Hz pin trace** (drive-window half below):
      pin 142 mV idle (ADC floor at 0 V), 860–898 mV during fires = boost OUT
      9.5–9.9 V, agreeing with the operator DMM at the node. What this half still
      owes: the resistors metered directly (the 11.0 ratio is corroborated by the
      trace agreeing with the DMM, not yet meter-confirmed per-leg), and a
      `VRAIL_CAL`/offset decision — the 142 mV ADC floor is a constant the ratio
      cannot cancel, the same lesson the pack divider writes in `defaults.h`.
      The flip itself waits on the sampling/drive-window decision (drive-window
      half): the current 1-per-second median pipeline never sees a pulse.
- [ ] Rail, third half — the numbers the boost answer needs, none of which exist
      yet: the 2V025-08 coil's **DC resistance** (meter across the coil; the AirTAC
      catalogue's 7.0 VA is the AC110 option and says nothing about this DC12 coil),
      the boost module's actual chip, input range and switch-current limit (the
      module is marked "TEAYUEW mini boost module 0260508", an Amazon generic whose
      chip no search has identified), its **no-load output**, and how far the rail
      **sags during a 300 ms pulse** — meter across the coil while `tools/pulse_witness.py`
      drives pulses and watch HB's `vrail=` drop and recover. Those four numbers make
      the dive-length margin, boost input current and expected sag computable; until
      they exist, the ±15% band around `VRAIL_NOMINAL_V` is a **documented rating used
      as a placeholder verdict**, not a measured pull-in figure, and this bullet is
      what replaces it.
- [ ] Rail, fourth half — the valve question no firmware check can answer: does the
      2V025-08 open at **ambient differential pressure** at all? It is a 2V-family
      part with a 0–1.0 MPa working range; if it is pilot-operated and needs ~1 bar
      across the seat, it will not open on a loop at a metre of water, and that is a
      design fault the pre-dive SOLENOID step would catch only via a ppO₂ rise this
      bench has never produced. Energise the coil off the bench supply at 12.00 V,
      listen/feel for the click, and record the answer here either way before any
      document claims the valve works.
- [ ] Rail, fifth half — with `VRAIL_SENSE=1` fitted and metered, witness the fault
      path on metal like the battery halves demand. **Re-pointed 2026-12-03 by the
      fire-witness decision (PLAN.md "Rail verdict"):** the fault to witness is no
      longer "rail LOW for 3 sweeps" — it is **a fire witness miss on metal**: with
      the boost fed but its input pulled (or the boost clipped), run `TEST CELLS`
      and expect HB to move to `railstate=1` with `rmiss>0` while `vbat` stays
      healthy, and the console to print `rail: FIRE WITHOUT RAIL. The gate was high
      and the node never reached 800 mV...`; a held-dead rail across a `TEST PRE-DIVE`
      must fail the BATTERY step saying `coil rail stayed below its pull-in line
      while the valve was driven`. Lifting the sense wire should still land on the
      divider/over-volt half. **The chain is sim-witnessed** (`test_sim` S8, updated
      for the window model 2026-12-03): dead boost witnessed as a miss mid-dive
      while the pack stays fine, pre-dive BATTERY refusing and naming the reason,
      and the un-judged build seeing none of it — each mutation-checked. What this
      leg still demands is the **metal** witness: the healthy-side half is now metal
      (fire-witness half below); the FAULT side needs a way to starve the boost
      during a commanded window on the bench.
      Publishing the rail on `T,`/dive-file stays deferred until here is green:
      publishing an unmetered number on the wire is how `vbat` became §1 P1.

- [ ] Rail, **drive-window half — pulsed on metal 2026-12-03** (full record:
      `logs/p9_rail_leg_20261203.md`, raw streams `logs/p9_tcells_run3_20261203.log`,
      `logs/p9_tcells_run4_20261203.log`, `logs/p9_vrail_pair_20261203.log`,
      `logs/p9_railraw_fire_20261203.log`).
      The divider was first found on the **boost INPUT** (relay out) — witnessed by
      its readings (0 V idle; 278/283 mV at fires = ~3.1 V at the node) — and the
      owner then **moved the top leg to boost OUT**; the move was verified by a raw
      5 Hz pin trace (same-day seed, clean reflash after): idle 142 mV steady (the
      11 dB ADC floor = the `vrail=1.56` phantom, and proof the pin is not floating),
      and at `TEST CELLS` 3x900 ms: **three high windows at t0/+2.1/+11.1 s reading
      860-898 mV at the pin — boost OUT 9.5-9.9 V during a pulse**, matching the
      operator DMM (~983 mV at the node) and the injector's min-gap/duty-wall
      schedule pulse-for-pulse. Wiring ruled out: tap, ratio, pin all proven.
      **The rail sits BELOW the 10.20 V band floor even on a fresh 4.06 V pack**
      under a 900 ms pulse; the 300 ms figure (the shipping one) is still owed.
      Witnessed too: three fires heard at ambient dP (fourth-half click = YES);
      a 900 ms pulse collapses the pack-side node in 2 of 3 runs (decay to a
      pinned 1.18 V + BIT_BATTERY; >=0.4 ohm pack leg) while run 4 survived; and
      the 17:03 controller reset wrote **no coredump** (partition byte-identical
      to Nov-30, `cmp` clean) — brownout-shaped death, not a panic.
      And the sense pipeline's structural limit is now metal-witnessed: the
      shipping sampler (1 rail read per 1 s battery burst, median-of-8, EMA) never
      moved `vrail=`/`railstate` across six drive windows — a fitted rail verdict
      must sample during/just-after `driveHigh` and judge max-in-window (PLAN
      decision before any `VRAIL_SENSE=1` flip; the idle `rail:` LOW scream with
      the relay-fed rail was seen on metal exactly as predicted).
      Pulses were driven with `TEST CELLS` under seeds `INJ_PULSE_MS=900` +
      `INJ_MAX_DUTY=25`, all readback-witnessed and reverted the same day; note
      `settings_apply.cpp:96-103` raises effective duty to fit the pulse test
      (3x900 ms ran at effective 27%, console said `CLAMPED` out loud).

- [x] Rail, **fire-witness half — implemented, host-gated and metal-witnessed
      2026-12-03** (owner decision, PLAN.md "Rail verdict": the verdict is per
      commanded drive window against `VRAIL_FIRE_MIN_MV=800` at the pin, not a
      standing band; `VRAIL_SENSE=1` is a real build change now, the divider is
      fitted and the path metal-proven). Sampling moved to ControlTask at the
      fused solenoid write — window bracketed after `driveHigh`, sampled on
      later cycles; the 1 Hz SensorTask read survives only as the console
      diagnostic and the stuck-relay check. `vrail=` was taken OUT of HB the
      same day (owner): it judged nothing and the idle 142 mV floor × 11 reads
      as a phantom 1.56 "V"; `SensorData::vrail`/`predive::Inputs::vrail`
      deleted with it, and `test_heapwatch` pins the absence so re-adding it is
      a decision with a place to be argued.
      **Witnessed on metal at shipping config (no seeds: 300 ms / duty 11):**
      `TEST CELLS` → `rfires=3 == pulses=3` (no blind windows), `rmiss=0`,
      peaks **1001/927 mV** (20:23 run, stream `logs/p9_firewitness_tcells_20261203.log`)
      and **899/892 mV** (21:01 run on the no-`vrail=` image,
      `logs/p9_firewitness_novrail_20261203.log` + raw `.hb` sidecar); boot and
      idle sit at `railstate=0 al=0x0000` — the old band verdict screamed LOW
      exactly here, the fire witness does not. The 300 ms peaks meter ABOVE the
      900 ms figure (860–898): shorter pulses sag less, same fresh 4.06 V pack.
      **Graders, all exit-graded:** `pio test -e native -e native_o2` 1014/1014;
      `hw_accept.py --selftest` exit 0 with new fire-tail/coherence fixtures
      reddened both directions (tail edited out, `railstate=3` beside
      `rfires>0`, `railstate=1` beside `rmiss=0`, `rfires>0` beside `rmax=0`,
      out-of-range 9; `railstate=4` and witnessed-good lines pass);
      `soak_logger.py --selftest` 26 fixtures (as metered 2026-12-03) 0 failures across BOTH wire
      shapes (batch-E pair, no-`vrail=` line with fire tail);
      `soak_replay.py` on the old 24 h capture exit 0 including
      `rail_unseen_lines=17270` — counter keys renamed (`rail_low/high_lines` →
      `rail_fire/overvolt_lines`) with the rename documented so old captures
      still replay. Live bytes: 8/8 metal HB lines matched `soak_logger.HB_RE`
      and all five `hw_accept.grade_watch` rail checks passed on them.
      Still owed: the FAULT side on metal (fifth half — starve the boost during
      a commanded window), the low-pack run that tests the 800 mV line's 60 mV
      margin for nuisance trips, and the per-leg resistor meter (the 11.0 ratio
      is corroborated, not meter-confirmed).

## 2026-12-03 evening — the 30 s gate, hypoxia on wire bit 0, and the 9 mV air-cal floor

Three owner rulings landed together; each carries its own witness.

- [x] **Warm-up budget 120 s → 30 s** (owner: "nothing needs 120 to settle before we
      start checks"). One number: `PREDIVE_WARMUP_MS` in `defaults.h`, with
      `predive::Config::warmupMs` defaulting **from the define**, and
      `util/warmup.h` / the boot banner made number-free.
      **Metal:** boot banner says `warmup=30s`; a `CAL AIR` at t+12 s is refused with
      `CALAIR,3,…,17` — **17 s left**, the number the client is told to wait — and the
      same command after the gate completes:
      `cal air: OK raw cell0=1594 cell1=1597 cell2=1605 worst spread 22 (12 samples)`
      (`logs/warmup30_calair_20261203.log`). `hw_accept.py --cal-air` reads
      `warmup_left_s` off the wire, so it tracks the new budget without an edit.
      **Host gate, then the same gate re-witnessed on the shipping image:**
      `test_the_warmup_budget_is_one_number_and_a_pure_time_gate` pins
      `Config{}.warmupMs == PREDIVE_WARMUP_MS` and the release boundary
      (held at budget−1 ms, released at it). Re-witnessed on the shipping image that
      also carries the air-cal floor (`logs/warmup30_calair_floor_20261203.log`):
      `warmup=30s`, the gate refusal as `E,12,7,3` + `(17 s left)`, and the healthy path
      still completing — `cal air: OK raw cell0=1591 cell1=1598 cell2=1620 worst spread
      36 (12 samples)`. `hw_accept.py --cal-air` is budget-agnostic by construction
      (`hw_accept.py:5086,5132` read `warmup_left_s` back off the protocol instead of
      assuming a number), but the full leg was **not** run to completion tonight: a
      400 s window was not enough (it also wants `--web-host`), and that is recorded
      rather than glossed. Provenance of 30 s is the owner's
      judgement; the only settling curve on file is a warm-reset trace, so the
      cold-start curve is **owed** (below).
- [x] **Hypoxia now reaches the handset on FLAGS bit 0 as well as bit 3** (owner's
      choice, 2026-12-03; §4's bit-0 row and the projection paragraph updated the same
      day). One projection, `comms/flags.h`, graded from both ends:
      `test/test_flaglabels` joins it to §4's table as an **EXACT bit set per condition**
      (dropped, narrowed, or lighting a bit no row names all redden, named with numbers),
      and `test_uartlink` grades the same pair through the transport that builds the
      `T,` line — HYPOXIA's expected value is the mask `(1<<3)|(1<<0)` and the equality
      is exact, so an invented bit fails as loudly as a lost one.
      **Mutation battery** `logs/hypoxia_wire_mutation_20261203.log` (exit 0):
      M1 hypoxia stops lighting bit 0 → 4 cases redden, incl.
      `Expected 9 Was 8 … HYPOXIA projects to the wrong FLAGS bits`;
      M2 §4's bit-0 row stops naming hypoxia → the join reddens by name;
      M3 hypoxia lights a third bit (0,2,3) → reddens as "the contract says 0,3";
      M4 `predive.h` restates a 120 s budget of its own → reddens.
      Each planted fault was asserted applied (`applied=`), each removal returned
      `failing_cases_seen=[]`, and all three files came back byte-identical (md5).
- [x] **Air-cal floor: 9 mV, refuse with a name** (owner: "cells below 9 mV should fail
      air calc with the reason bad cells"). `CELL_AIR_MIN_MV 9.0f` →
      `CELL_AIR_MIN_COUNTS` derived through `ADS_LSB_UV` (1152 counts at PGA=16), judged
      on each **fitted** cell's window average at the commit point in
      `cal::AirCal::update`, refusing **before** the air point exists: new
      `AirCalWhy::BADCELLS` → wire `CALAIR,7` (also in the handset `CalAir` enum,
      `calAirText()` and the web `CALAIRW` table), with `badMask` naming the cells and
      the `rawAvg` payload carrying their numbers, and the console printing
      `cal air: FAILED (bad cells: …) floor 1152 counts = 9.0 mV cell1=700`.
      `test/test_cal` gains three cases — refuses and names cell 1 with its average;
      the boundary at floor−1 / floor / floor+1 counts (flat raws: a ±1 count boundary
      cannot be judged through jitter bigger than the step); an unfitted channel reading
      0 never condemns the calibration. `test_uartlink` grades the reason→code mapping as
      a **completeness loop** over `AirCalWhy::DIVING..kLast` demanding distinct wire
      codes, so a new reason that falls through to the bridge's `default:` collides with
      UNSETTLED and reddens rather than silently borrowing its sentence.
      **Mutation battery** `logs/airfloor_mutation_20261203.log` (exit 0):
      M5 the floor stops judging (3 cases redden); M6 the constant becomes a rubber
      stamp, 9 mV → 0.1 mV (2 redden); M7 `BADCELLS` loses its wire case (the completeness
      loop catches the collision); M8 the range marker `kLast` drifts. Same
      applied/restored-byte-identical discipline.
      **Both batteries were re-run once** because the first run graded its verdict with an
      inverted `if` and printed NOT CAUGHT where the suite had in fact reddened; the
      labels are corrected in the scripts and the runs above are the witness.
- [ ] **Air floor, fault side on metal — owed.** It needs a *fitted* cell under
      1152 counts in air, which this bench can only get by unplugging or killing a
      cell, so it waits for that setup. The leg to run then: `CAL AIR` and expect
      `CALAIR,7,…` with the offending cell's average in the payload plus the console
      `floor 1152 counts = 9.0 mV cellN=…`, and `al` unchanged — a calibration refusal
      is not a diver alarm.
- [x] **The scale step, measured** (for §1 P18, the deferred question): `CAL AIR`
      applied mid-power-up on a board whose cells read ~1590–1622 counts against the
      factory air point of 1490 moved the three cell values from
      **0.224 / 0.225 / 0.224 to 0.210 / 0.214 / 0.207** in the second after the apply —
      steps of −0.014 / −0.011 / −0.017 bar, largest per-cell step of the capture
      **−0.021 bar**, which at the 100 ms control period is **0.11–0.21 bar/s against
      `dropoutRateBarS` = 0.15 bar/s**. **HYPOXIA was not raised** (`al` never gained
      `0x200`); the `al=0x0004` CELL_DRIFT live around the apply was raised *before* it,
      by cell 2 wandering 1622 → 1589 → 1624 counts, and self-cleared
      (`logs/calair_step_measure_20261203.log`). **Re-based 2026-12-04 (§1 P23):** that
      100 ms denominator *was* the defect — the gate now divides each cell's fall by that
      cell's own sample interval (~200-450 ms round-robin) and requires two consecutive
      falling samples, so the numbers above stay as the capture while the "against 0.15"
      comparison no longer describes the shipped rule; and the CELL_DRIFT this paragraph
      blamed on cell 2 wandering 33 counts cannot have come from that wander (0.0046 bar
      over 100 ms is 0.046 bar/s, under the line even then).
      A second, untouched 110 s boot capture
      shows the boot-time `FLAGS0x08` (bit 3, sensor class, not hypoxia) self-clearing at
      t+1.8 s → t+3.3 s and a CELL_DRIFT episode self-clearing at t+69 → t+107 s
      (`logs/boot_hypoxia_watch_20261203.log`) — the transient states behave as the
      owner's ruling requires; HYPOXIA is the one bit that holds.
- [ ] **Legs owed for the same question:** a cold-start settling curve behind the 30 s
      budget (per-cell raws every beat from power-on, cells cold, until the spread stops
      moving); a `CAL AIR` mid-power-up watching `al` for `0x200` and the handset for
      `FLAGS0x09` on a rig whose air point sits further above the factory point (a
      same-day seed of `CELL_AIR_RAW_NOMINAL`, reverted and re-flashed clean, is the
      cheapest way to make the step big on purpose); and the host case that feeds the
      measured −0.021 bar step into the shipping `voting::Config` and reports what the
      engine returns — written after the owner decides, not before.

- [x] **Why `CHECK` fails after the solenoid fires 3 times — reproduced on the shipping
      image, and it is not the coil.** `logs/predive_two_modes_20261203.log` (the capture
      ran 2026-12-04 00:03–00:07, continuing the 2026-12-03 bench session; ports named
      first with `tools/port_id.py`): boot (uncalibrated, `warmup=30s`) → `CHECK`
      at t+6 s → `PRE,` walks `warmup=PASS` (t+41, the 30 s budget) → `air=PASS` (t+51) →
      `solenoid=running`, and the HB beats carry **`pulses=3 rfires=3 rmiss=0
      railstate=0 rmax=924 mV`** — every commanded window witnessed above the 800 mV
      pull-in line — then **`solenoid=FAIL`** at t+61 s, with DEPTH and BATTERY never
      reached. Re-calibrated (`cal air: OK raw cell0=1584 cell1=1591 cell2=1606 worst
      spread 32`) and re-run at t+146 s: identical shape, `pulses=6 rfires=6 rmiss=0
      rmax=931/934`, `solenoid=FAIL`. The step's verdict is `cal::PulseTest`'s **ppO₂
      rise** (each fitted cell ≥ `riseMinBar` 0.03 bar above its 6-sample baseline inside
      the pulse window), and an open loop/jar vents the bolus, so all cells land in
      `failMask` while the electrical half is provably good. `vote` stayed 0.209–0.227
      throughout, `al=0x0000`. **What this settles:** the pre-dive has one step conflating
      "the valve fired and got its volts" with "the loop responded to the gas"; the
      owner's 2026-12-03 sequence split (FIRE judged by pulses + fire witness, the rise
      test moved after BATTERY) is the fix, and the numbers above show the FIRE half
      passes on this bench today. **A guess that this capture refutes, recorded so it is
      not re-made:** the AIR step was expected to stick on a cold uncalibrated boot
      because cells at 1620 counts map to 0.228 bar, just past its +8 % ceiling of
      0.2268 — it did not stick (it passed at t+51 s as the cells drifted to
      1579–1615 counts). A first capture with a filtered console reader appeared to show
      `GET PRE` going silent after one answer; that was the reader's own de-dup, not the
      link — the next capture logged every `PRE,` poll.
- [ ] **Rise leg needs a sealed chamber** (same physics as `CAL O2`): 3 × 300 ms pulses
      must lift ppO₂ by ≥0.03 bar per cell, which an open loop cannot hold. Until then
      `TEST CELLS` (masks per cell) and the FIRE witness are the bench-visible probes.

- [x] **Live settings diff, and two keys reset to default** (owner: "reset it to
      defaults"). Read through the handset transport as `GET SCHEMA` (the compiled
      defaults) diffed against `GET *` (what the board runs), 36 keys both sides.
      Reset with write-then-read-back on the wire:
      `SET SP2=0.7` → `OK SAFETY`, `GET SP2` → `SP2=0.700`;
      `SET VBAT_MIN=3.65` → `OK SAFETY`, `GET VBAT_MIN` → `VBAT_MIN=3.650`.
      Witness that it persisted: after a console RTS reset the boot banner prints
      `SP=0.40/0.70/1.00/1.30` (it read `0.40/0.55/1.00/1.30` before), and the diff
      drops those two keys. (`VBAT_MIN`'s compiled default is
      `VBAT_CELLS * (3.40 + 0.25) = 3.65`, so the live 3.400 had been loosened below
      the shipped floor.)
      **Four keys are still off default and were NOT reset — they are the owner's
      bench tuning, and one of them carries bench evidence:**
      `CELLPROOF_DEPTH=3.000` (default 10), `CELLPROOF_TMO=20` (default 60),
      `CELL_DRIFT_BAR=0.100` (default 0.05 — and tonight's CELL_DRIFT markers fired
      even at the loosened 0.10), and
      **`INJ_MAX_DUTY=11` (default 10)** — the flag here matters: the rail fire
      witness numbers on this bench (300 ms pulses, `rmax` 924–1001 mV) were metered at
      duty 11, so a clean run at the shipped duty 10 is owed before the 800 mV line's
      margin is quoted as shipping-config. A first pass of the diff also cried
      "differs" about `CELLPROOF_EN=ON` because the schema carries a BOOL default as
      `1`; ON **is** 1, and the comparison was fixed rather than the report padded.
- [x] **…then everything reset, and the rail re-metered at the shipped duty.** Owner:
      "reset everything to defaults". The remaining four went the same way —
      `SET CELLPROOF_DEPTH=10` → `OK`, read back `10.000`; `SET CELLPROOF_TMO=60` →
      `OK`, read back `60`; `SET CELL_DRIFT_BAR=0.05` → `OK`, read back `0.050`;
      `SET INJ_MAX_DUTY=10` → `OK SAFETY`, read back `10`. After a console RTS reset the
      diff is **`differing_keys=0`** across all 36 keys (no credential key was ever in
      the diff, so nothing was touched there), and the boot banner reads
      `SP=0.40/0.70/1.00/1.30 … duty=10% pulse=300ms warmup=30s`.
      The owed rail re-run went in the same breath (`logs/rail_fire_duty10_20261204.log`):
      `TEST CELLS` → **`pulses=3 rfires=3 rmiss=0 railstate=0 rmax=918 → 931 mV`**,
      `al=0x0000` throughout — every commanded window witnessed above the 800 mV line,
      **118–131 mV of margin at the shipping duty and 300 ms**, better than the 60 mV
      that came out of the 900 ms probe. The same capture shows the pack sagging under
      the fires (`vbat=4.06 → 3.96`), which is why the low-pack margin leg stays open.
      A first pass of this driver mis-labelled `vbat=`/`al=` (regex group offset); the
      re-run named above is the labelled capture.

## 2026-12-04 late — the air point across power-up, the FIRE/INJECT split on metal, and two numbers that leg found on the way

Driver: **`tools/bench_airpoint_predive.py`** (new with this leg). It walks
boot → `CAL AIR` inside the warm-up gate → `CAL AIR` after the gate → an EN cycle
through the console's RTS pin → `CHECK` → `TEST CELLS`, and grades 25 claims from
the console and wire lines it collected; the exit code is the verdict
(`0` = all 25 pass). Ports named first with `tools/port_id.py --listen 4`
(`/dev/ttyUSB0` console, `/dev/ttyACM1` handset bridge — no `soak_logger` running).

- [x] **The air point survives power-up, and the raws that come back are the raws
      that went in** — `logs/airpoint_predive_20261204_run2.log`, **exit 1** (the
      three failures are the two findings below, not the calibration claim):
      `cal air: OK raw cell0=1565 cell1=1569 cell2=1583 worst spread 25 (12 samples)`
      → `cal air: saved to flash — the next boot starts calibrated` → EN cycle →
      `cal air: loaded from flash raw cell0=1565 cell1=1569 cell2=1583 air=0.210 bar
      cells 007 (span still nominal: CAL O2 is per power-up)`. The leg grades that
      **join by number** (`saved (…) vs loaded (…)` equal), not by the word "loaded",
      and it grades the boot's calibration state and the `[CELLS UNCALIBRATED]` nag
      as a pair: after the loaded boot the nag is gone **from a boot that was
      actually captured** — an empty boot window is itself a graded failure, because
      "the nag is gone" is otherwise a vacuous pass. That guard is not decoration:
      the first two runs of this leg lost the banner they claimed to grade.
      Wire side: inside the gate `GET CALAIR` answers **`CALAIR,3,…,24`** (24 s
      owed), after the commit **`CALAIR,2,8,12,25,1565,1569,1583,0`**.
- [x] **The reordered sequence on metal, in the owner's order**: `CHECK` on a boot
      that loaded its calibration from flash and never re-sampled a cell this
      power-up — `PRE warmup=PASS air=PASS fire=PASS depth=PASS battery=PASS
      passed=0 inject=FAIL`, i.e. `PRE,2,2,2,2,2,0,3`: the five addressed fields
      PASS, field 6 stays the **passed bit** (0), field 7 — the appended INJECT
      step — is the FAIL. Console tail: **`pre-dive fire: 3 pulse(s) delivered,
      3 rail drive window(s) witnessed, 0 short of the pull-in line, 0 never
      sampled`**, then `pre-dive: FAIL step 5: injected oxygen did not raise every
      fitted cell: check the cell, the loop seal and the injection line`, and the
      surface record `record … id 16`. HB agrees with the console's arithmetic:
      `pulses=6 rfires=6 rmiss=0 rmax=948 railstate=0`. The AIR step passing on a
      boot that never ran CAL AIR is the point of the persistence change.
      **The bench verdict being a FAIL at step 5 is correct** — an open loop cannot
      raise ppO2 — and the leg refuses to grade it any other way (`--selftest`
      plants an INJECT that *passes* on an open loop and requires that to go red).
- [x] **Harness bug found and fixed while writing the leg.** HB's rail witness
      counters (`railstate= rfires= rmiss= rmax=`) are the **last** fields of the
      beat, after the heap tail; the leg's 220-char echo cut them off, so a capture
      could witness FIRE's arithmetic in one sentence and hold nothing for the other.
      Echo cap raised to 340, every beat stored whole, and one line per beat written
      into the log with its elapsed second. `--selftest` now plants a beat truncated
      before the tail and requires the row to be refused rather than passed.
- [x] **`tools/bench_airpoint_predive.py --selftest`: 27 fixtures, 0 failures**, and
      the grader is mutation-checked in seven directions — ungrading the field-7
      read (2 cases reddened), the `saved to flash` sentence (1), the saved-vs-loaded
      raw join (1), the captured-boot guard (1), the boot-states-its-state row (1),
      the nag/state pairing (2), and HB's rail counters (2) — each `applied=True`,
      `exit=1`, `restored_identical=True`.
- [ ] **Finding 1 — the control task's stack floor is reached before any command,
      and lands under the firmware's own shout line.** In
      `logs/airpoint_predive_20261204_run2.log` the first `** stack low: 384 bytes
      free in 'control'` is at **t+15.5 s**, before the leg had sent anything (its
      first command goes out at t+46); 11 shouts that run, floor **384 B**. The
      previous run of the same driver, `logs/airpoint_predive_20261204_floor592.log`,
      floors at **592 B** with no shout; two single-traffic attributions
      (`logs/stk_rfires_attrib_20261204.log` — fresh boot then `TEST CELLS` alone;
      `logs/check_stk_attrib_20261204.log` — fresh boot then `CHECK` alone) both
      floor at **1908 B**. So: not the cell test, not the pre-dive walk, and not the
      verdict edge — the deep path is in the **first seconds of boot**, and its depth
      moves by ~1.5 KB between boots. 384 B is under `stackwatch::kWarnFreeBytes`
      (512) — the same line `hw_accept.py` grades as `stk= headroom >= 512`, which
      these boots would fail. Unattributed to a call; see docs/REVIEW.md §1 P21.
- [ ] **Finding 2 — control cycles longer than the pulse the fire witness brackets.**
      Same two logs: `worst=` beats of **452 / 480 / 538 ms** and **662 / 445 / 492 ms**
      — the largest in each run at t+10.5 s, at boot — against `INJ_PULSE_MS 300`.
      The witness brackets the pin level **once per control cycle**
      (`src/main.cpp`, the `fireBegin()/fireEnd()` pair), so a cycle longer than the
      pulse can close no window for a drive that really happened. One earlier capture
      today showed exactly that shape — `pulses=9` beside `rfires=6` with `rmiss=0`,
      the extra three drives unaccounted — while the two runs kept above show
      `pulses == rfires` on every beat. The counter that would name such drives,
      `Rail::blind()`, is not published on HB, so the beat cannot explain its own
      gap. Direction of harm is bounded: the FIRE step compares pulses against
      windows+blind over its own run, so a lost window **refuses** the step rather
      than passing it. See docs/REVIEW.md §1 P22.
- [ ] Still owed from this leg: the surface record's **`value` column** (= 5) read
      from `/surface.csv` — the console prints `record N id 16` without it, and this
      bench has no Wi-Fi path to the board (P13/P16), so the join between the wire's
      field 7 and the record's value is unproven; the refusal side of the boot load
      (a record whose raws sit under `CELL_AIR_MIN_COUNTS` must print the FLOOR
      sentence, not re-seed) needs a fitted cell under 1152 counts; and the
      below-512 B boot needs a name on the call that costs the 1.5 KB.

## 2026-12-04 evening — `rblind=` on the beat, and the P21 probe naming its branches

Two closures, one wire field and one bench probe, both witnessed on metal the
same day. Ports named first with `tools/port_id.py --listen 4` (console
`/dev/ttyUSB0`, bridge `/dev/ttyACM1`, no `soak_logger` running).

- [x] **`rblind=` published on HB after `rmax=` (§1 P22's field)** — the
      counter `Rail::blind()` (drive windows that closed with no sample inside
      them) now rides every fire tail, making the fire counters a gradeable
      identity instead of a gap with no name. (As written here then: `pulses >=
      rfires + rmiss + rblind` — the additive form double-counted `rmiss`;
      corrected 2026-12-06 to `pulses >= rfires + rblind` + `rmiss <= rfires`,
      §1 P26.) Append-only: the
      field goes after `rmax=` so pre-change captures still parse. Three
      graders took it: `soak_logger.py` (optional group 24, era-aware — a
      pre-`rblind=` line clears rather than carries, `fire_pre_blind_lines`
      counts that era, summary prints `blindmax`), `hw_accept.py` (presence on
      every fire tail, the identity per beat, and `railstate=3 ⇒ rblind=0`;
      honest-run fixture count 13 → 14) and `bench_airpoint_predive.py`
      (per-beat identity row + per-beat `# hb:` dump). Witnesses:
      `pio test -e native -e native_o2` **1060/1060** — including a new
      `test_heapwatch` case that walks HB's printf format and its argument
      list and refuses a varargs mismatch, and an append-order guard —
      plus `--selftest` green on all three tools (the honest P22 shape
      `rfires=6 rblind=3 pulses=9` must PASS, and it does). All ten new
      grader rows mutation-checked **both directions**
      (`/tmp/opencode/mutate_rblind_p21.py`: weaken the grader → selftest
      exit 1; restore byte-identical (`restored_identical=True`) → exit 0;
      12 mutations, 0 problems). **Metal**, shipping image reflashed:
      `logs/airpoint_predive_20261204_rblind.log` — every fire tail carries
      `rblind=`, the identity holds on every beat (`pulses=6 rfires=6
      rmiss=0 rblind=0`), the fire line closes `3 delivered, 3 windows
      witnessed, 0 never sampled`. The leg exits 1 for its known unrelated
      halves (step-2 rail-rating refusal at `rmax=3155` mV — a **void** reading:
      the owner reports the divider was not installed correctly during those
      runs, so that refusal was an instrument fault, not a rail fault, §1 P9;
      `worst=` 508 ms > 300 ms — §1 P22's other half; steps
      4-5 unreachable behind step 2). No capture has shown `rblind>0` yet:
      the field's zero-side honesty is witnessed, its nonzero side is host
      fixtures only so far.

- [x] **§1 P21 attributed: `env:esp32_bootstack` + `tools/bench_bootstack.py`**
      — the probe exploits the fact that `uxTaskGetStackHighWaterMark()` only
      ever falls within a boot, so the FIRST cycle it falls names (by activity
      tag) the branch that ran; the tag vocabulary is pinned by
      `test/test_bootstack` (6 cases, both native envs), which also calls the
      probe's own header-only decision table `bootstack::step()` — the graded
      code and the running code are the same code — and pins the site ORDER
      (sample before the tag resets, or every drop reads `cycle:top`) and the
      fact that `-DBOOTSTACK` exists in exactly one env, the probe env, never
      the shipping one. Metal, probe image flashed to the console port:
      `logs/bootstack_idle_20261204.log` (90 s idle boot: 11 checks 0 failures,
      floor **1520 B**, all drops inside the first 0.4 s, 0 shouts — boot is
      NOT the deep path) and `logs/bootstack_cmds2_20261204.log` (CAL AIR in
      gate, CAL AIR after gate, CHECK: 11 checks 0 failures, floor **384 B**,
      8 shouts, crossings **592 B tagged `aircal:gate`** at t+8.1 s and
      **384 B tagged `predive:record+console`** at t+106.5 s). A first run of
      the same shape (`logs/bootstack_cmds_20261204.log`, before the site-order
      fix) put the 384 B crossing 6 ms after `cal air: saved to flash` — so
      the deep set is the CAL AIR print/save paths and the pre-dive
      record+console path, and the 1908-vs-384 boot-to-boot spread is simply
      which command branches a boot ran. In both probe runs the probe's floor
      equals HB's minimum `stk=` **to the byte** (1520/1520, 384/384) and the
      firmware's shout fires exactly across the 512 B crossing.
      `bench_bootstack.py --selftest` is 14 fixtures; five of its graded rows
      mutation-checked both directions (see the same mutation log). The probe
      build was reflashed back to `env:esp32` afterwards (float_audit clean
      on the upload gate) — probe runs are attribution traces, NOT control-
      period measurements: the probe prints on the control task it measures.
      Still owed: the remedy decision (raise the control task's stack in
      `platformio.ini` vs move those three branches' console/flash work off
      it — a PLAN.md call), and which *callee* inside the tagged branches is
      the deepest frame.

- [x] **§1 P21's remedy, decided and witnessed the same evening** — owner chose
      **raise the stack, do not restructure the console model**: `TASK_STACK
      _CONTROL_BYTES 6144` in `include/config/defaults.h` (out of `main.cpp`'s
      bare literal; the metered depth is in the define's comment), allocated by
      `xTaskCreatePinnedToCore` through that define. `test_stackwatch` gained
      `test_the_control_stack_is_one_define_sized_from_the_measurement`, which
      reddens a bare literal at the create site AND a define under
      depth+2×512 B; both directions probed by sed-mutation (6144→4096 reddens,
      define→literal at the site reddens, `restored_identical=True` each time).
      Host gate **1062/1062**. Metal, shipping image, the *same* driver and the
      *same* command shape that produced the 384 B floor:
      `logs/airpoint_predive_20261204_stack6144.log` — **0 shouts** (the pre-fix
      boot under this leg: 11), `stk=` floor 2164 B; probe build under the same
      shape: `logs/bootstack_cmds3_20261204_stack6144.log`, control's own floor
      **2440 B**, 11 checks 0 failures.

- [x] **A semantics fact that leg forced, and it applies to every `stk=` line
      ever captured here**: HB's `stk=` is `stackwatch::worstFree()` — the
      **minimum over all six task slots** (`src/main.cpp:576`) — not the control
      task's number. It read as control's because control was the tightest task
      (the probe proves it: control-only watermark equalled HB's floor to the
      byte, 1520/1520 and 384/384). With control at 6144 B the two legitimately
      part: HB's floor is now 2164 B, belonging to an unnamed other task.
      `bench_bootstack.py`'s join was rewritten accordingly — the impossible
      direction is the probe floor BELOW HB's worst-of-all; HB below the probe
      is the fix working, and prints as a note — and `bench_airpoint_predive`'s
      stack row is labelled "the tightest task". Both new join directions are
      selftest fixtures and mutation-checked. Replay of this tool's own log was
      fixed the same pass: it writes every console line twice (a timestamped
      `[con]` echo and a raw staircase block), and anchored regexes turned that
      into a phantom silent boot on one side and an invented watermark RISE on
      the other; strip-then-dedupe, with a fixture that replays the tool's own
      double-written log (`selftest` now 15 fixtures, 15 mutations in the log).
      Still owed on P21 at that point: a `stkslot=`-style append so the floor
      has a name on
      the beat, and the deepest callee inside the three tagged branches.
      The same leg set the control-cycle record to **751 ms** (`worst=`) with
      `rblind=0` still holding — `hw_accept.MEASURED_WORST_RECORD_MS`
      re-anchored 505 → 751 from this capture (§1 P22).

- [x] **§1 P21's last measurement residual, closed the same evening: the beat
      now names WHOSE floor `stk=` is.** The owner approved a `stkslot=` HB
      append (after `rblind=`, append-only rule respected — pinned by
      `test_heapwatch`'s order assertion and by its format/argument counter,
      which gained a comment-and-literal blanking pass so prose inside the
      call cannot be miscounted as arguments). The value comes from
      `stackwatch::name()` (the one slot vocabulary), prints `none` before
      the first sample, and `test_stackwatch` reddens the field's absence,
      a foreign vocabulary, and a missing `none`-case. Metal, probe image,
      the same command shape: `logs/bootstack_cmds4_20261204_stkslot.log` —
      **the floor belongs to `hud` at 2084 B** (early beats name `supervisor`
      at 2628 B; no beat names `control` after the fix, exactly the shape the
      join note predicts), control's own probe floor 2440 B, 12 checks 0
      failures with the new name-join row graded live. Shipping image
      re-flashed and re-run (`logs/airpoint_predive_20261204_stkslot.log`):
      **48 of 48 HB beats carry `stkslot=`** (46 `hud`, 2 `supervisor`),
      tightest-task floor 1956 B, 0 shouts; the pre-dive leg still FAILs on
      the same known unrelated halves (step-2 rail-rating refusal, `worst=`
      507 ms > 300 ms pulse). Grader-side: `hw_accept` grades field presence
      per beat, joins the names against `kNames` READ OUT OF
      `src/util/stackwatch.cpp` at import (refuses to invent a vocabulary),
      and grades arithmetic coherence with `u2stk=` (a beat naming uart2
      must have `stk == u2stk`); `soak_logger` folds a per-task floor
      (`stk_floor_by_slot`) plus a pre-field era counter; `bench_bootstack`
      demands equality exactly where a beat claims it (a control-named beat
      reading below the probe's control floor is impossible and reddens) and
      passes pre-field captures with a loud ungradeable-note. The two graders'
      HB_RE copies are pinned against the new shape and against the old one,
      era-aware, by `hw_accept --selftest`. Witnesses: host gate **1064 /
      1064**; `bench_bootstack --selftest` 21 fixtures exit 0 and its four
      replays stay green; `soak_logger --selftest` 30 fixtures; `hw_accept`
      and `bench_airpoint_predive --selftest` exit 0; battery **21 mutations
      0 problems** (`logs/p21_stkslot_mutation_20261204.log`) — the five new
      rows each reddened when weakened, restores byte-identical; the two new
      FIRMWARE tests probed at the source too: `stkslot=` deleted from the
      beat format → 3 tests red, argument dropped beside a kept field → 2
      red, restore `sha256` byte-identical (`6456512…3871ea95`), re-green.
      Still owed on P21: the deepest callee inside the three tagged branches.

- [x] **Two `TEST CELLS` legs the same afternoon — one scar read, one shape
      cleared.** A pack-side sag (the bench supply leg: `vbat 4.04 → 1.18` with
      `batlow` latched) booted a session the operator pulsed manually from the
      console, scrollback gone. Its beats, captured before any scripted send,
      read `pulses=3 rfires=3 rmiss=3 rmax=142 railstate=1` — recorded at the
      time as an **impossible beat** under the §1 P22 identity. It was never
      impossible: that identity double-counted `rmiss`, which counts **inside**
      `rfires` (§1 P26, 2026-12-06). Read honestly, it is a starved rail
      witnessed faithfully — every commanded window judged, every one missed at
      the ADC idle floor (142 mV). The scripted retest of the same command
      shape — cold boot via the console RTS line, then `TEST CELLS` twice, the
      second mid-first-run (`logs/tcells_x2_freshboot_20261204.log`) — is
      **11/11 green**: 6 pulses, 6 witnessed fires (`d(rfires)=6 ==
      d(pulses)`, `rmiss=0 rblind=0`), identity holding on every one of 16
      beats, peaks 913-1000 mV, `railstate=0` throughout, every beat named
      `stkslot=hud`. So the double-send itself is innocent, and the sagged
      boot's beat — corrected 2026-12-06 (§1 P26) — was arithmetically honest
      all along: no counter skew to explain, nothing to file; the lost
      scrollback cost only the console story. The rule stays, in corrected
      arithmetic: the next soak that catches `rfires + rblind > pulses` or
      `rmiss > rfires` on a healthy boot opens §1 for it. The healthy-side re-witness also passed over the bridge
      (`logs/tcells_stkslot_20261204.log`: `d(pulses)=3 == d(rfires)=3`,
      peaks 924→948 mV, 0 shouts). What the sag did leave is the §1 P9
      fault-side shape seen from the counters only — a commanded window over a
      starved pack witnessed as a miss — and that leg still formally demands
      its clean metal witness with the console print in the capture.

       its clean metal witness with the console print in the capture.

## 2026-12-04 night — `CAL AIR CLEAR` reaches the wire, and the control iteration is attributed to two flash writes (§1 P19 closed, §1 P22 half closed)

- [x] **Ports named before anything was trusted**, per the standing rule:
      `tools/port_id.py --listen 4` → `/dev/ttyUSB0` = the controller's own console
      (RTS→EN gives a real cold boot), `/dev/ttyACM1` = the handset bridge (live
      controller UART2 downlink). No `uploadfs` anywhere; the NVS air point is the
      thing under test, and the leg below is written to **restore** it.

- [x] **§1 P19's missing discard path shipped as a protocol append and run on metal.**
      `CAL AIR CLEAR` → parser `CalAction::AIR_CLEAR` → router
      `ACT_CAL_AIR_CLEAR = 1 << 15` (a **new** bit; 5..8 are retired, not recycled) →
      `hw.onCalAirClear` → `g_calAirClearRequest` → ControlTask, which erases the flash
      record and the RAM overlay together (`calstore::clearAirPoint()` →
      `Clear::{NONE,REMOVED,FAILED}`, erase verified by reading the record back through
      the reader a boot uses) and then re-runs the boot's own `seedCellCal()` — so a
      discard takes the **O2 span** with it. New codes: `CALAIR,8` cleared, `CALAIR,9`
      clear-failed. `tools/bench_cairclear.py` (9 phases A–I, exit-0 graded):
      `~/.platformio/penv/bin/python tools/bench_cairclear.py --con /dev/ttyUSB0
      --hs /dev/ttyACM1 logs/cairclear_20261204.log` → **run 1 FAILED on its own
      guard** (it watched the near-miss window for 3 s, found 1 console line and refused
      to grade a "no sampling started" claim over a window it had barely seen — the easy
      false pass, caught by the tool); after widening the watch to 12 s with a 2-line
      floor, **run 2 exit 0**, `logs/cairclear_20261204_run2.log`: boot 1 loads
      `1616/1608/1494` and answers `CALAIR,10,8,0,0,1616,1608,1494,0`; `CAL AIR CLEA`
      refused at the grammar with the point intact; `CAL AIR CLEAR` → `OK CAL AIR CLEAR`,
      console names the discarded raws **equal to the ones the boot loaded**, wire code 8
      with the payload zeroed, `E,26,7,8` durable; second CLEAR takes the idempotent
      "no point was on flash to discard" path and still answers 8; cold boot 2 prints
      `cal air: no point on flash` **and** the `[CELLS UNCALIBRATED]` nag (state and nag
      agree); `CAL AIR` restores `1608/1588/1489` and cold boot 3 reloads exactly those;
      `beats=23 min_stk=1956 max_worst=674` across the four boots — the discard path digs
      no new stack floor. `--selftest` **21 fixtures, exit 0**.
      Firmware-side honesty fix found by reading the capture, not by a test: the NONE
      branch used to print the counts it held **after** the reseed beside a "discarded"
      verb — numbers a diver would read as thrown away when nothing was. It now names no
      raws when it erased nothing, and the selftest fixture moved with it.

- [x] **§1 P19 item 3 closed on the same append: code 10 makes a boot-loaded point
      readable.** `CALAIR,10` (`CALAIR_STORED`) answers `GET CALAIR` on a boot that
      loaded its point off flash, carrying the record's raw counts — the same numbers the
      boot line printed. It is a **state, not a verdict**, so it pushes no `E,` row
      (`bridge::publishCalAirStored`, sent by ControlTask off `g_calAirStoredPending`);
      a boot that loaded nothing still answers code 0. Metal, `logs/sanity_cair_20261204.log`
      (clean shipping image, no probe define): boot loads `1620/1623/1476`, no nag,
      `CALAIR,10,11,0,0,1620,1623,1476,0`, 9 beats, `worst=` max 6 ms — **7 checks,
      exit 0**. Graders follow the contract both ways: `hw_accept.py`'s matrix accepts
      `CALAIR,0,…` **or** `CALAIR,10,age,0,0,raw,raw,raw,0` on an early `GET CALAIR`
      (which one is right is decided by that boot's console line) and adds
      `CAL AIR CLEA` → `ERR CAL AIR takes CLEAR`, while the destructive verb itself never
      runs inside the acceptance matrix; `bench_airpoint_predive.py`'s phase-D row was
      **inverted** from "the wire cannot see it (graded gap)" to "code 10 with the boot's
      own counts", with two planted faults (back to code 0; counts zeroed behind a code 10)
      both reddening it — `--selftest` **30 fixtures, exit 0**.

- [x] **§1 P22's period stretch now has a name, and the name is not "scheduling".**
      New probe `src/util/cycleprobe.{h,cpp}` + `env:esp32_cycleprobe` (`-DCYCLEPROBE`,
      bench-only, never a dive image): it reuses §1 P21's region tags and **times** them.
      Per closed control iteration: `span` (start-to-start — the same quantity HB calls
      `worst=`), `attr` (inside named brackets), `unattr` (not running). Grader:
      `~/.platformio/penv/bin/python tools/bench_cycleprobe.py logs/<capture>.log
      --report 200` — exit code graded, `--selftest` **15 fixtures, exit 0** (re-counted
      2026-12-05: 14 before the P25 leg added the acceptance-`[  42.29s]`-stamp fixture),
      checks including `attr + unattr == span` on every line and *probe max span == HB max
      `worst=`* in the same capture (one quantity, two code paths).
      **The probe went blind, then lied, before it answered.** Capture 1: `kNameLen` was
      24 and the tag `cycle:fuse-check+sensorcopy` is 27 — the stored name was truncated,
      `slotFor`'s `strncmp` lookup missed, every ACT registered a **new** slot, the
      24-slot table filled, and `logs/cycleprobe_20261204_run2.log` holds 1983
      `CYCLEPROBE-VIOLATION` lines with **zero** attribution lines (it reported being blind
      rather than inventing numbers — right direction, useless answer). Capture 3 printed
      `attr=508ms` over four regions listed as `=0ms`: the printer read the live table
      **after** `step()` had zeroed it. Fixes: width 32, over-long tags **refused and
      reported** (never truncated), lookup is `strcmp`, the report carries its own
      per-region microseconds (`rep.topUs`), and `test/test_cycleprobe` refuses any
      vocabulary outgrowing either table — the blindness is caught on the host now.
      Capture 4/5 split `predive:record+console` in two to ask *which half* costs, and
      **`logs/cycleprobe_20261204_run5.log` grades exit 0, 9 checks 0 failures**:
      `it=28529 span=524ms` = `predive:record+console=508ms` + `predive:announce=11ms`;
      `it=92386 span=522ms` = `aircal:sample+flash=521ms`; `unattr=0ms` on both, and the
      probe's max span **equals** HB's max `worst=` (524 ms) in that capture. So the
      500 ms class is ControlTask committing LittleFS rows inline — the record row the
      pre-dive writes, and the calibration point `CAL AIR` saves — **not** the scheduler,
      and the blocking console `printf` every earlier leg suspected is the **11 ms** term.
      Mutation battery for the probe's own fixes (`/tmp/opencode/mutate_cycleprobe_fixes.py`):
      **6 mutants, exit 0** — refusal removed, width back to 24, `strcmp`→`strncmp`,
      `topUs` zeroed, table shrunk to 14, grader's capture-stamp stripping removed — each
      reddening its named test, every restore byte-identical
      (`logs/cycleprobe_fixes_mutation_20261204.log`).

- [x] **Gates and mutation batteries for the whole change set** (same day): host
      `pio test -e native -e native_o2` **1092/1092**; `hw_accept --selftest` **320 rows
      exit 0**; `web_probe --selftest` 143 rows; `soak_logger --selftest` 30 fixtures;
      firmware-path battery **8 mutants exit 0** (`logs/p19_clear_mutation_20261204.log`:
      parser case deleted, a retired action bit recycled, the hook unwired, the store
      verdict forced to `NONE`, payload left standing, code 10 collapsed to 0, raws dropped
      from the record line, state pushed as an `E,` row); new-grader battery **10
      weakenings exit 0** (`logs/graders_mutation_20261204.log`). Every restore verified
      byte-identical. Probe build un-seeded afterwards: the board was reflashed with clean
      `env:esp32` and re-witnessed by the code-10 sanity leg above — that clean run **is**
      part of the witness.

- [x] **The soak logger's blind spot for radio-stack errors, closed (§1 P10's
      instrument gap) — no board needed, the evidence was already on disk.**
      `classify_line()` knew boot/SAFE/fatal/panic/I²C/gap shapes and counted **none** of
      the radio cluster inside §1 P13's crater, so a 24 h soak could exit 0 with the Wi-Fi
      stack printing errors for 40 s. Both error shapes are now matched **as the capture
      prints them** — cores `[26939509][E][AsyncTCP.cpp:2262] …` and IDF
      `E (27175049) wifi_init_default: …` — and the count is split three ways under one
      total: `radio_lines`, `fs_missing_lines`, `other_err_lines`.
      **Replaying the nine P13 captures through the new pass is the witness**
      (`logs/soak_radio_replay_20261204.log`): 296 E-level core lines =
      **38 radio-stack + 258 `does not exist, no permits for creation` + 0 other**.
      The 258 are the core complaining the web layer asked for
      `/littlefs/app.js`/`style.css`, which this build does not carry (the page ships in
      the app image) — noise with a name, named so it neither reads as a fault nor hides
      one. Capture f recounted from its bytes: 156 lines, 70 non-`HB`, 29 E-level (2
      radio, 27 missing-file) — note this **corrects the "63 non-`HB` lines" figure** in
      §1 P10, which had never been recounted.
      `soak_logger.py --selftest` **46 fixtures, exit 0**: real shapes count; benign radio
      chatter (`wifi: radio down`, `web: radio off`, `WIFI,1,0,600,1`) and a warning-level
      `W (…) wifi:` do not; the missing-file line stays in its own counter; a non-radio
      error counts as `other`, never radio; and the Wire `requestFrom` line keeps one owner
      (the pass runs after i2c — moving it before reddens). Battery **7 mutants, exit 0**
      (`logs/soak_radio_mutation_20261204.log`): pass deleted, either shape dropped
      (11/9 fixtures red), radio split widened to any radio word, noise split deleted,
      components narrowed to `AsyncTCP`, pass reordered — every one caught, restores
      byte-identical. Limits kept loud: these counters are **not** in the exit gate (a
      flooded board prints them by design — same reasoning as the heap refusals), and the
      selftest grades the counting, not the summary print, which is why the number above
      comes from replaying captures.

- [ ] **Owed from this session.** (a) P19's refusal side: a stored record under
      `CELL_AIR_MIN_COUNTS` must print the boot FLOOR sentence, which needs a fitted cell
      reading below 1152 counts — unreachable from the wire by construction. (b) The
      dive-locked refusal of `CAL AIR CLEAR` is host-tested at the router but no metal leg
      has attempted the verb mid-dive. (c) `clearAirPoint()`'s read-back is not
      host-compiled (`cal_store.cpp` needs `Preferences`), so it is witnessed only by the
      post-discard cold boot. (d) P22: no capture has ever shown `rblind>0` — the
      lost-window shape stays unobserved — and nobody has yet metered `worst=` after moving
      those two flash writes off ControlTask. (e) **The served page's byte agreement is NOT
      witnessed for this page change.** `src/comms/web_page.h` gained the code 8/9/10 labels
      and a code-10 detail line (`raw …/…/… loaded at boot (Ns of uptime)`), `data/index.html`
      was regenerated by `sync_webdata.py` (47338 bytes) and the image was reflashed so the
      flash matches the repo — but this PC still has no route to the board (`curl
      192.168.4.1` fails, §1 P16), so `web_probe.py`'s repo/flash/served three-way byte check
      has not run since the edit. It runs in the first web leg the Wi-Fi allows. No
      `CAL AIR CLEAR` button was added to the page: the verb is destructive and the handset
      carries it; that is an owner call, not an omission to paper over.

## 2026-12-04 late night — the `CELL DRIFT` on the wire was a units error: the voting layer's rate gates needed sample boundaries

The bench has been showing handset bit 2 (`CELL DRIFT`) while its own calibration line said the
three cells agreed to 0.003 bar. §1 P23 (docs/REVIEW.md) carries the finding, the owner's ruling
and what stays owed; this section is the leg: how to run it and what it printed.

- [x] **Host gate: `pio test -e native -e native_o2` → 1110/1110, exit 0** (+9 cases over the
      1092 of the CAL AIR CLEAR leg: 8 in `test/test_voting`, 1 in `test/test_loop`;
      `/tmp/opencode/hostgate_votingfix3.out`). The new shape is a third argument to
      `voting::Engine::update()`: `freshMask`, which channels converted since the last cycle.
      `0xFF` is the default, so a caller with no sample clock keeps the old synchronous reading.
- [x] **Mutation battery for the voting change: 8 mutants, exit 0**, restores byte-identical
      (`logs/voting_sampling_mutation_20261204.log`, script `/tmp/opencode/mutate_voting.py`,
      `applied=` asserted per mutant). Each mutant and the named case it reddens:
      slope divided by the control cycle again — **the original defect** — 2 cases; persistence
      removed (one sample condemns) 6; loop stops reporting sample edges 1; hypoxia claim never
      refuted 1; hypoxia claim never ages out 1; collapse gate removed 13; hypoxia path removed
      9; hypoxia judged only inside one cycle 3.
- [x] **Two grader defects found while building that battery, both closed.** (1) It graded
      "expected case named" by searching the *whole* runner output for the case name — a name
      also appears in a passing run — so the first mutant, the mis-scale itself, was reported
      caught while the suite was green. Grading now reads only `[FAILED]` lines, and the mutant
      reddens 2 named cases. (2) `test_cells_sinking_with_the_loop_are_not_called_collapsing`
      first asserted on the **last** cycle's `Result`; a false collapse at tick 6 that healed by
      tick 12 passed it. It now accumulates across every cycle. A test that samples the end of a
      sequence is not a witness of the sequence — same lesson as the near-miss watch windows.
- [x] **New bench tool `tools/celldrift_probe.py`** (handset port, three legs, one exit code):
      `--handset PORT --window 90 --settle-window 30`
      1. **quiet** — no `E,<t>,5,<cell>` row and no `T,` row with FLAGS bit 2, and the window
         must actually carry `T,` rows (an empty capture is not a quiet board);
      2. **tighten** — `SET CELL_DRIFT_BAR=0.010`, read it back (a value that a `SET` refused
         must never be the one running), and the alarm path must be seen **alive**: with the band
         under the real spread a cell is excluded or bit 2 goes up. A flag that cannot light is
         a dead instrument, not a quiet board, so this leg failing is a finding by itself;
      3. **restore** — `SET CELL_DRIFT_BAR=0.050`, read back, every exclusion answered by an
         `E,<t>,6,<cell>` (folded over the whole session, because the bridge queues `E,` rows and
         a cell that rejoins early leaves nothing for the last window), and bit 2 clear.
      `--replay FILE` grades a capture instead of a port; `--selftest` is **15 fixtures, exit 0**;
      its own mutation battery is **11 mutants, exit 0**, byte-identical
      (`logs/celldrift_probe_mutation_20261204.log`, `/tmp/opencode/mutate_celldrift.py`), and
      its baseline includes the negative half: replaying `logs/accept_20261204_230348_handset.log`
      (the 23:03 pre-fix bytes: 41 `T,` rows, **16 with bit 2**, 10 exclusions, 11 rejoins,
      spread 0.002..0.017) must exit non-zero.
- [x] **Metal, on the flashed image** (`pio run -e esp32 -t upload`, upload gate clean):
      `logs/celldrift_postfix_20261204_run2.log` and `_run3.log` **exit 0**. Quiet windows
      120 s and 90 s: **0 exclusions, 0 bit-2 rows**, worst calibrated spread **0.013 / 0.014
      bar** (the same bench that stepped cell 1 by 0.021 bar before the fix). One exclusion per
      run, and it lands inside the tightened leg: `>> SET CELL_DRIFT_BAR=0.010` → `E,1125,5,0`
      in that leg's own read window; the restore brings the cell back (`E,1160,6,0`) and the band
      reads back **0.050** at the end of every run, so nothing is left seeded (§ bench-seed rule).
      `run1` exited 1 on the probe's own pairing bug, not on the board — the pairing fix and the
      `>> cmd` marker ordering above are that leg's output.
- [ ] **Owed from this leg.** (a) The positive half on metal: a *real* vertical collapse —
      starved, shorted or unplugged cell — still costing the seat ~0.4 s later. Host-only today
      (`test_confirmed_collapse_over_real_sample_intervals_excludes`); needs the gas /
      starved-cell rig. (b) A genuine all-cell loop drop on metal, which is what
      `hypoxiaWindowMs` exists for: host-shaped so far (staggered-edge case + window-0 mutant).
      (c) The ~0.4 s detection cost of `dropoutSamples = 2` is arithmetic from the measured
      ~300 ms channel cadence, not metered. (d) The probe's live-path exit aggregation and its
      `--drain` are not fixture-witnessed. (e) `CELL_DRIFT_BAR` is a settings knob the probe
      moves and restores; if a future leg wants the alarm leg witnessed on a *wide* spread, it
      needs cells that disagree, i.e. a fitted suspect cell — the same part the P19 under-floor
      refusal leg needs.
- [ ] **Owed again (lost, not skipped): `hw_accept.py`'s pre-dive leg still grades only
      `PRE,` vs the protocol, so it can PASS a run whose AIR step agreed while the board
      quietly excluded a cell in the same window. The quiet-vote facts — verdict plus the
      `T,` cell spread and no `E,<t>,5,<cell>` row — were written this session and were
      reverted by a background mutation battery's restore (hazard line below), together with
      their planted answer fixtures. `tools/celldrift_probe.py`'s quiet leg covers the same
      claim today, standalone; folding it into the battery leg needs the fixtures redone.
- [ ] **Process hazard this session hit, worth keeping:** a mutation battery restores its
      backup copy of the file it mutates (`shutil.copy(BAK, TOOL)`). If anything edits that file
      *while the battery runs in the background*, the battery's restore silently reverts those
      edits. It cost the `hw_accept.py` pre-dive grader work of this same session (found when
      `--selftest`'s fixture count dropped); the battery's own `--selftest`/battery run stays
      valid, it just cannot be interleaved with edits to the file it holds.

## 2026-12-05 — both divider pairs metered with a DMM, one old rail number voided, and the rail is on the supply not the pack

The owner metered **both** divider resistor pairs on the bench with a multimeter — the
coil-rail divider on GPIO39 and the pack-sense divider — and reports them OK. That
retires the standing caveat at `include/config/defaults.h` (`VRAIL_DIVIDER_RATIO
… legs not metered yet`), and it retires it in a specific direction: a divider that
is not lying means an impossible reading is a **node** event or a **supply** event,
not a scale error — **for readings taken with the divider fitted as it is now.** What
the check covers is two resistors. It does not cover the ADC's own gain, the 142 mV
idle floor on the rail pin, or the node itself, and no ohm values were recorded — the
pair was called good against its markings, which is well inside the ±15 % band these
judgements use.

**Void, by the owner, same day: `rmax=3155` is not a reading.** The 2026-12-04
pre-dive captures (`logs/airpoint_predive_20261204_rblind.log`,
`..._stack6144.log`, `..._stkslot.log`: **38 beats each** with `railstate=2` and `rmax=3155`, against 28,
28 and 56 beats with `railstate=0`) were taken while the divider was **not installed
correctly**, so
the number is an instrument fault, not a node voltage. It is explicitly **not**
evidence of ~34.7 V at the coil, and it must not become a constant, a margin, or a
design constraint. The arithmetic that made it look like a supply was unsound for a
second, independent reason: **3155 mV is at the top of this pin's usable range** — the
11 dB attenuation tops out near 3.1 V (`defaults.h`, the same block that chose 11:1 so
a 12 V rail sits mid-range) — so the pad was **pinned**, the same signature as §1 P1's
`vbat=34.71`. A clamped input cannot be multiplied by 11. Re-checking where the repo
had already leaned on it: §1 P22's metal
paragraph and BENCH's `rblind=` leg both named `rmax=3155` as the reason that leg's
pre-dive stopped at step 2's rail-rating refusal — both now say what it actually was, a
mis-installed divider. Consequence for §1 P9: the rail **HIGH-side judgement is not
metal-witnessed**. Its only witness is the host test
`test_overvolt_window_is_a_divider_fault` (`test/test_battery/test_battery.cpp:298`:
the ceiling must stay derived from the coil's rated 12 V, a window at ceiling +1 mV must
give `Rail::kOverVolt`, and that window must **not** be counted as a fire miss) —
`test_sim` S8 is the dead-boost/`kFireMiss` chain, a different half — and the metal side
still has to come from a real over-volt or a
starved-node condition on a correctly fitted divider.

The code fact behind that refusal is sound and unchanged: `VRAIL_OVERVOLT_MAX_MV`
derives to **1255 mV at the pin** (13.8 V ÷ 11:1, from the same rated 12 V as the
band), so any window peak above 1255 publishes `railstate=2` (`Rail::kOverVolt`). What
was wrong is the input, not the judgement.

**The supply arrangement on this bench, written down because the docs assumed otherwise**
(and restated the same day, because the first version of it was wrong): the owner states the
coil rail comes **through the boost and the injection relay** — there is no separate bench feed
to the rail. What is *not* recorded is what feeds the boost's input: the earlier note here said
"the rail is fed from the bench supply, not the pack — the pack is unplugged", and that
conflates two different physical states the captures show. The captures, by the pack divider's
own reading:

| capture | HB `vbat` | `batlow` | what that signature means |
|---|---|---|---|
| `logs/railwire_20261205_console.log` | 21.14 flat | **1** | pack absent (§1 P1's shape, refused by the ceiling) |
| `logs/railmeter_20261205_console.log` (fire run 1) | 1.41–4.05 | 0 and 1, moving | a source near 4 V present, sagging under 800 ms pulses |
| `logs/railmeter_20261205_run2_console.log` (fire run 2) | 3.70–4.06 | **0** throughout | a source near 4 V present, holding |
| `logs/railidle_20261205_console.log` (idle leg) | 4.05–4.06 | **0** throughout | the same, quiescent |

So the pack-absent witness and the two fire legs are **different wiring states**, and during the
fire legs something near 4 V was feeding the pack divider and never read the absent signature.
**Named the same day by the owner: the board and the boost are fed by a real 1S pack** (only the
pack-absent capture above had it out of circuit). That changes what today's fire legs are worth:
run 2's 15 witnessed fires — every commanded window reaching 909–943 mV at the pin, `rblind=0`,
`batlow=0`, `vbat` 3.70–4.06 — are the **first witness this repo has that the boost produces the
rail off a pack**, at the widest pulse the firmware accepts. The honest wording for the pin-vs-
node number is still "≈10 V at the node at the assumed ratio", because the ratio itself is
unmetered.

**Fail-closed on an absent pack, seen live.** With the pack unplugged, a read-only
capture (`logs/railwire_20261205_console.log`, plus a 30 s console read) shows
`vbat=21.14` steady, `batlow=1`, `al=0x0010` — bit 4 `BIT_BATTERY`. The upper gate is
`VBAT_IMPLAUSIBLE_V` = `VBAT_CELLS × VBAT_CELL_IMPLAUSIBLE_V` = **4.60 V** at the
shipped `VBAT_CELLS=1` (defaults.h:120), so 21.14 V is refused as a reading rather than
believed as a well-charged pack: the exact `vbat=34.7` shape from §1 P1, caught. Earlier
captures
the same bench produced (`logs/accept_20261204_230348_console.log`, pack fitted) read
`vbat=4.04–4.06` with `batlow=0`, so nothing in the sense path drifted — the pack left.
Why the pack-sense pin sits at ~1.9 V with the pack off is not established here; it is
the sense node's condition, not a divider value, and it is what the ceiling exists to
refuse.

**Bench consequence, recorded so a red run is not misread:** with the pack unplugged
the pre-dive BATTERY step cannot PASS, so no dive-creating C2 leg (surface record,
dive file, `--predive` PASS side) can be green on this physical state. Re-run those
with the pack back on. The rail side is not the thing failing: one `TEST CELLS` on
today's image ends with `railstate=0 … rfires=3 rmiss=0 rmax=895 rblind=0` on the beat
(a companion beat shows `rfires=1 rmax=908`), so every commanded window reached the
800 mV line while the pack judgement was refusing. Read that peak for what this state
is: with the pack out of circuit the boost was being fed from the bench supply, so it says
**the supply reached the node through the boost and the injection relay**, not that the boost
does it off a pack — the boost-under-load question stays open with the pack out of circuit.

### The fire leg: driving pulses to pair the meter with `rmax=` (same day)

A DC-only multimeter cannot resolve the shipped 300 ms pulse, so the leg seeded the
pulse wider over the handset bridge. Two runs, both captured:
`logs/railmeter_20261205_console.log` (run 1) and
`logs/railmeter_20261205_run2_console.log` (run 2). The driver was a throwaway in `/tmp` and
is deliberately not kept — the sequence is short enough to repeat by hand: open console +
bridge, wait out the warm-up, idle 60 s, `SET INJ_PULSE_MS=800`, `GET INJ_PULSE_MS` (read
back), four `TEST CELLS` rounds 20 s apart, `SET INJ_PULSE_MS=300`, `GET` again, one final
fire. The seed and its reversal are inside both captures.

**The seed cannot be asked for 1000 ms, and the refusal is the feature.** Run 1 asked
`SET INJ_PULSE_MS=1000` and the console answered `settings: CLAMPED PULSE_MS, DUTY —
ordering enforced over what was set`: `src/comms/settings_apply.cpp:89` refuses a pulse
as wide as the software fuse (`INJ_MAX_ON_MS 900`) and lands it at `maxOnMs − 100`.
**800 ms is the widest pulse this machine will accept**, and run 2 asked for 800
directly: `GET INJ_PULSE_MS → INJ_PULSE_MS=800`, restored to `300` afterwards, both
read back from the board, with `INJ_MAX_DUTY` back at 10. No seed was left in the box.

**Run 1 ended in a real fire-without-rail — and the supply was the cause.** Five of the
windows never left the pin's idle floor: beats went `railstate=1` with `rmiss` climbing
to 5/12 while `rmax` alternated between healthy 909–924 mV and **142 mV = `VRAIL_ADC_FLOOR_MV`**,
and the console said it in words: `rail: FIRE WITHOUT RAIL. The gate was high and the
node never reached 800 mV (worst window peaked at 142 mV; 1 of 1 windows failed)`.
`rblind=0` the whole way, so those windows were **sampled and found empty** — the
witness is not dodging them. `vbat` fell to 1.32 V in the same seconds and the BATTERY
bit latched. The owner reports the bench was disturbed at the supply end, and the shape did
not recur at the same width in run 2, so it is recorded as a rig event, **not** as P9's
fault-side witness: that leg asks for `railstate=1 rmiss>0` while `vbat` stays healthy, and
here both moved together. Worth naming before it is forgotten: with a real 1S pack in circuit
(owner, same day), a pack terminal reading 1.4 V under a commanded window is also simply what
that pack does under an 800 ms pulse, and P9's owed margin question is exactly how much lower
that goes on a weak or cold cell. At the shipped 300 ms width nothing sagged today — run 2 and
the idle leg hold `batlow=0` throughout.

**Run 2, supply back: 15 pulses, every one witnessed, zero new misses.** With the board
*not* re-flashed and *not* reset (run 2's capture contains no boot banner and the counters
carry over from run 1), the beat series runs `pulses 15→30`, `rfires 15→30`, **`rmiss`
stays at 8** (run 2's first beat already reads 8: five inside run 1's capture plus three in
its unlogged tail), **`rblind` stays 0**, and the 14 distinct window peaks are
**909–943 mV at the pin, median 928**. `INJ_MAX_ON_MS` at 800 ms did not brown anything
out once the supply was sane.

**First metal sighting of `Rail::kStuckHigh`, and it does not retire.** At
t+142.35 s in run 2 the console printed `rail: the node has sat above 800 mV with
NOTHING commanded for 2 samples: the output stage is not failing closed.` and the beat
went `railstate=4` — the first `railstate=4` in any capture in this repo (`logs/`
searched; the only other hit is the 2026-12-03 leg's *fixture* list). It arrived via
the retire rule: `Rail::state()` reports `kFireMiss` before `kStuckHigh`
(`src/sensors/rail.h:157`), so reaching 4 means `miss_` had been retired by 5 clean
windows (`rail.h:112`) — that retirement had only ever been host-graded before today.
And 4 then **stayed** for the rest of the run: ten more witnessed windows (`rfires` 20→30
after the transition), peaks 922–937 mV, and nothing cleared it, because nothing in `rail.h`
clears `stuck_` —
`stuckRun_` resets, `stuck_` is write-once (`rail.h:124`). Since
`src/control/predive.cpp:148` fails the solenoid step on **any** non-zero `railState`,
one latched stuck run condemns every pre-dive for the rest of that boot. Filed as §1 P24.

**The meter pairing did not close, because the two instruments disagree by 10×.**
The operator read the meter at 0 V idle and 9.6 V under load, red lead reported on the **pin
side** (the divider's bottom leg / GPIO39), and says the loaded reading **flickered — an average
caught between pulses**, not a settled plateau. Two things come out of that pair, one settled and
one not:

- **Settled: the 142 mV floor is in the conversion, not on the pin.** A meter reading 0.00 V at
  GPIO39 while the ADC reports `VRAIL_ADC_FLOOR_MV = 142` for that same pin is exactly what
  `defaults.h` claims for the floor ("the ADC's own floor at a TRUE 0 V node"), and it kills the
  other branch of the question written at `defaults.h:213-218`: the pin is not sitting at a real
  142 mV, so the floor is an ADC-side offset, not a node voltage or divider loading.
- **Not settled: the ratio, and where that 9.6 V was taken.** 9.6 V cannot be a voltage at
  GPIO39: that pin's 11 dB input tops out near 3.1 V, and a 9.6 V drive puts the ADC at its
  **clamp** — the exact signature voided above (`rmax≈3155`). Today's `rmax=909–943` is an
  in-range, un-clamped reading, so the pin was near 0.93 V, not 9.6 V. The reading that fits all
  three numbers is a **node** reading: 9.6 V at the node against 928 mV at the pin is a ratio of
  **10.3**, next to the coded 11.0 — but it was an average of an 800 ms pulse inside a
  multi-second cycle, so it is a **lower bound** on the plateau, not a scale measurement. The
  pairing stays open; the leg that closes it is one reading at each divider leg, point named,
  idle and inside a window, read on the plateau.

**Still not proven here:** the actual divider ratio at the fitted node (see above); what
the rail node sits at in volts, idle and under a pulse, metered at the node itself (the pin
side is metered and in range); the starved-boost fault side of §1 P9
(`railstate=1 rmiss>0` while `vbat` stays healthy) — today's fire-without-rail had
`vbat` collapsing with it; the pack terminal's behaviour at the **shipped 300 ms width**
(today's sag leg happened at the 800 ms ceiling and the bench was disturbed, so it proves
nothing about the shipping width); the boost's output with the coil unpowered; and the ADC
gain/floor question a resistor meter cannot answer. What the day **did** close is the chain:
with the 1S pack named as the input, run 2's 15 witnessed windows are the first metal
evidence that `pack → boost → coil` delivers.

### The separating leg for §1 P24: a fresh boot, nothing commanded, 355 s (same day)

`logs/railidle_20261205_console.log`, console only — **no command was sent during this leg**,
so nothing in it can be mistaken for a drive. Ports named first
(`tools/port_id.py --listen 4` → `/dev/ttyUSB0` is the controller console), no soak logger
running. The boot itself was started by the console open a few tens of seconds earlier (the
`port_id` listen window caught `rst:0x1 (POWERON_RESET)`), so the capture begins just after
the banner; the counters prove the fresh boot rather than a boot line doing it:
`pulses=0 rfires=0 rmiss=0 rmax=0 rblind=0` with `smp=326` at the first beat.

72 beats, t=3.28 s to t=358.61 s, `smp 326→2669` (2343 sensor samples). Every field the rail
block publishes stayed flat the whole way:

| field | distinct values in 72 beats |
|---|---|
| `pulses` `rfires` `rmiss` `rmax` `rblind` | `0` only |
| `railstate` | **`0` only** |
| `al` | `0x0000` only (nothing latched) |
| `vbat` / `batlow` | 4.05–4.06 / `0` |
| `stk` (control stack free) | 2076–2124 B, `worst=5/6` |

That is the negative control §1 P24 needed, and it cuts three ways:

- **The node does not sit at drive level while nothing is commanded.** The undriven sweep runs
  at ≥1 Hz on the control cycle, so roughly 355 `noteUndriven()` samples were taken in this
  window, and `stuck_` never reached its 2-in-a-row latch. So the rig's rail — fed through the
  boost and the injection relay, as the owner states — behaves the way `rail.h:117` expects:
  an idle node at 0 V. The standing-rail / wiring explanation for today's `railstate=4` is now
  **witnessed against**, and the post-drive sample is the live suspect.
- **The idle check is not noise-prone at idle.** ~355 sweeps through a floor of 142 mV produced
  no latch, so a 2-sample debounce is not tripping on ADC wander. Whatever produced the latch
  today was not bad luck at quiet idle.
- **`railstate=0` is itself a witness on the fitted divider:** `Rail::state()` returns 0 only
  when `witnessed()` is true, i.e. GPIO39 produced reads with no drive ever commanded. The
  pin is wired and producing samples; `kNotSensed` is not falsely quiet on this build.

What this does **not** settle: the node's decay time after a fire (the 200 ms figure quoted
next to `VRAIL_STUCK_SAMPLES` in `defaults.h` predates the current rig), and therefore whether
a 1 Hz idle sweep can land on a not-yet-decayed node between the pulses of a wide fire. That
needs the one-fire decay leg: fire once at 300 ms and once at the 800 ms seed, watch whether
`4` latches in the following seconds, with a meter at the node to put a number on the slope.

**Still not proven here:** whether the latch of 2026-12-05 can be reproduced deliberately at
the widest legal pulse, and whether a *correct* verdict (a drive stage that really holds the
node up after the gate drops) can be told apart from a sampling artifact without a meter.

### The coil-node decay legs, 300 ms and 800 ms: the node is back at the floor by the first idle look (same day, evening)

The meter this leg needed went into the probe build the same day (`env:esp32_cycleprobe`
now prints `cp fire_sample:` for every read inside a drive window and `cp rail_sweep:` at
5 Hz outside it, plus `Rail::stuckRuns()` so the latch counter can be seen approaching its
threshold). The state machine itself keeps the shipping 1 s `noteUndriven()` clock in the
probe too — a first cut swept the *check* at 200 ms, which changed the measured behaviour
rather than only printing it, and was reverted before any number was cited. Probe build,
never a dive image, same rule as every other CYCLEPROBE print.

Two runs, both cold boots, both fires the pre-dive sequence's own commanded pulses:

* `logs/p24_decay_probe_20261205_193107.log` — shipped width: 18 in-window reads over six
  drive windows (three samples per window, 200 ms spans — the 100 ms control cycle's own
  witness of the 300 ms width), peaks 896–931 mV; 727 undriven 5 Hz samples, the first after
  each window at the 142 mV floor; **zero** undriven reads at or above `VRAIL_FIRE_MIN_MV`
  (800 mV), `stuck=` never above 0, `railstate=0` in all 33 beats.
* `logs/p24_decay_probe_20261205_202956.log` — **800 ms** width: 3 drive windows with eight
  in-window reads each, sample spans 700/701/701 ms — the width is witnessed inside the log,
  not assumed. The width got there over the wire (`SET INJ_PULSE_MS=800`,
  `SET INJ_MAX_DUTY=25`): a compile-time seed in `defaults.h` had been built and uploaded
  first and the bursts came out at 200–300 ms spans anyway, because `settings_apply.cpp:76`
  overlays the NVS register value over `main.cpp:2200` — the register is what drives the
  pulses. Both registers were reverted the same day and the revert is witnessed by
  `GET INJ_PULSE_MS=300` and `GET INJ_MAX_DUTY=10`. In-window peak 922 mV; the last
  in-window read sits 893 mV at t=82819 ms and the first undriven sample **100 ms later** is
  142 mV; 740 undriven samples, again zero at or above 800 mV, `stuck=` never above 0.

What that settles: a node at floor **within 100 ms of the window closing, at twice the
shipped width**, on this rig and supply — so the 1 Hz idle sweep cannot sample a decaying
fire at either width, and neither a post-drive grace in `noteUndriven()` nor a wider
`VRAIL_STUCK_SAMPLES` debounce is needed for this decay. The 200 ms figure in `defaults.h`
(2026-12-03, different supply state) is now re-metered and consistent. What it does not
settle, and what keeps §1 P24 open: the latch that did happen at t=142.35 s remains a
sighting whose two tripping readings nobody published, and no leg today reproduced it.

### The C2 battery, evening: the warm-up refusal witnessed by its own leg, and the bench flake that masqueraded as a web fault

`tools/hw_accept.py --expect-web --handset /dev/ttyACM1 --cal-air --warmup-gate --predive
--dive-persist` — `logs/accept_20261205_200738_*`, exit 1: **205 PASS, 1 FAIL**, and the one
red row is the §1 P25 `surfskip= == 0` witness kept red on purpose. The warm-up half the
morning run left as NOT WITNESSED is now the `--warmup-gate` leg and it PASSed on metal:
the leg resets the controller itself (bridge-held console, EN pulse, boot banner from the
watcher's stamped copy as the clock witness), asks `CAL AIR` at **+10.0 s** after the banner
— inside the 30 s gate — and joins three halves in one window: the console sentence
`cal air: REFUSED - cells still warming up`, `CALAIR,3` (asked with `GET CALAIR`, which is
where that row lives: the refusal pushes the `E,` event, not a `CALAIR,` row), and the first
terminal `E,<t>,7,<code>` = **3 at +10.6 s**. The matcher battery (8 fixtures) is mutation-
checked both directions: a constant-only mutant reddens `--selftest` (1 failure), the
byte-identical restore returns it to 0 — and a first mutant that also rewrote the fixtures
was caught passing vacuously and replaced.

Three harness faults and one bench fault died on the way, each witnessed by a failed run:
the leg read the console while the watcher thread owned the fd (two readers on one port:
`device reports readiness to read but returned no data`); it assumed the console-open reset
while dispatch already held the port open (DTR/RTS alone do nothing on this board — ask
landed 90 s into a live boot, gate legitimately open, `CALAIR,1,0,2,...`); its own reset
cleared the wall clock the protocol phase had set, which cost the next run's dive its epoch
stamp, so the leg now restores `TIME SET` before releasing the port. And the 19:48 run's two
`GET /surface.csv` timeouts were **the §1 P14/P16 PC-side association flake, not the board**:
the bench had quietly left the AP, and a manual GET after a rejoin answered in 0.24 s.
`fetch_surface_csv` now runs exactly one association re-arm before grading such a failure —
web_storm's rule, exit condition a server that ANSWERS, not an nmcli exit code — prints what
it did into the transcript, and keeps the FAIL if the board still will not answer.

The evening's three dive-creating runs (19:36, 19:48, 20:07) all re-printed the §1 P25 shape:
two `DEFERRED` within 30 ms, one `(delayed write)` surviving as `id 17`, `surfskip=1` at the
next beat — and on all three, the beat that first carries the loss also carries a three-digit
control `worst=` (431, 463, 562 ms). Seven dive-creating runs, seven sightings.

### §1 P25 Leg 1: the surface append path bracketed on the probe image — the holder is the
### control task's own full-ring compaction, 305–530 ms per append (same night, after the battery)

The pairing of each new `surfskip=1` with a three-digit `worst=` named a symptom, not an owner,
so the probe build got brackets on the path that actually runs on ControlTask: the seams of
`surfaceLogAppendBounded` and the every-cycle retry (`surf:append+lock`, `surf:append-tail`,
`surf:retry+lock`) and, inside the store, `surf:store-count` / `surf:store-compaction` /
`surf:store-write` / `surf:store-return`. The shipping env compiles every one to nothing
(the header's `#else` branch — `test_cycleprobe` fails if that branch ever names a real symbol).
The vocabulary grew to 27 tags, so `kMaxRegions` went 24 → 32 and the host vocabulary test now
counts tags across **all** tagged files (`main.cpp`, `session_wiring.cpp`, `surface_store.cpp`),
not `main.cpp` alone. Mutation-checked both directions: `kMaxRegions=20` reddens the suite
naming "the control task names 27 regions and the probe's table holds 20" (exit 1); restore
byte-identical → native exit 0.

Metal: `env:esp32_cycleprobe` flashed (app-only; the coredump partition at `0x3f0000` untouched),
dive-creating battery re-run — `logs/accept_20261205_205246_*`, battery exit 1 with the same sole
red row (`surfskip=` — the P25 witness stays red on purpose, now WITH its mechanism metered).
`bench_cycleprobe.py` over console+watch: **9 checks, 0 failures, exit 0** — and the attribution
summary answers P25's open question:

* four three-digit iterations (540/593/630/792 ms), each owned end to end: `surf:store-compaction`
  305/325/530/347 ms (1160 ms total), `surf:store-write` 165–180 ms, `surf:store-count` 63–96 ms;
* probe max span 792 ms == the capture's max HB `worst=` (tolerance 8 ms), `attr + unattr == span`
  on every line, **unattributed total 0 ms** — no three-digit control span in that run belongs to
  anything else;
* the `surf:append-tail=26ms surf:append+lock=6ms` line at 41.29 s is the displacement moment
  itself: the append attempt that found the lock busy cost 6 ms (one 10 ms tick) and parked the
  record — the loss happens while a *previous* control-task append is mid-compaction.

What that settles: the holder of the log lock at the dive edge is the control task's own
full-ring append, and its cost is a few hundred ms of compaction plus ~170 ms of record write —
so `logLockTry(2u)`'s single tick structurally cannot cover it, and P22's un-ratified "LittleFS
commits off ControlTask" half now has a number attached to its P25 half. What stays unwitnessed:
a direct lock-hold duration (the brackets measure the holder's own call, not what a blocked
waiter would have waited), and the gas-rig questions in §1 P25's "Still not proven".

`bench_cycleprobe.py` also learned one new capture shape the hard way: its first grading of
today's `*_watch.log` parsed **0 probe lines** — the battery stamps `[  42.29s]`, the grader only
knew `[con t+..]` — and went red six ways *behind a pipe* where the shell reported `tail`'s exit
code, not the grader's. A fixture now plants the battery's exact shape; mutation-checked:
`PREFIX` reverted → selftest exit 1 naming the watch-shape case, restore byte-identical → exit 0.

Reflash note: the board runs the **release** image again before any battery re-run or soak;
the probe build prints on the task it measures and is never a dive image.

### The C2 acceptance battery, run on today's image: 204 rows pass, 1 fails, and that 1 is the board's

Ports named first (`tools/port_id.py --listen 4` → `/dev/ttyUSB0` console, `/dev/ttyACM1` handset
link live), no soak logger running, board rebooted so §1 P24's latched `railstate=4` was gone
(`al=0x0000 railstate=0` at the first beat). Prep the C2 block warns about: the HTTP legs need this
PC on the board's AP, and **the SSID carries the MAC tail** — read it from the run's own boot line
(`web: AP "ESP-CCR-3828" on 192.168.4.1`), then
`nmcli device wifi connect "ESP-CCR-3828" password "diveonly"`; joined, `GET /` answered 200 in
0.48 s and `/surface.csv` 200. `--expect-depth` was **not** passed: there is no squeeze operator on
this bench, so the dive ran at 0.0 m.

```
…/python tools/hw_accept.py --expect-web --handset /dev/ttyACM1        # exit 1: 2 fail, 1 skip
…/python tools/hw_accept.py --expect-web --handset /dev/ttyACM1 \
        --cal-air --predive --dive-persist                             # exit 1: 204 PASS, 1 FAIL,
                                                                       # 1 not witnessed
```

Captures: `logs/accept_20261205_141004_*` (the short pass) and `logs/accept_20261205_144901_*`
(the full dive-creating battery). The battery drives the console's EN line itself, so it resets the
board without an operator power-cycle; `grade_boot` requires the banner, so a run that never reset
fails loudly rather than grading a stale boot.

**The one row that stays red is a board-side finding, not a grader artifact** — `surfskip= lost
surface records == 0 (max 1)`, written up as **§1 P25**. Reproduced 4 of 4 dive-creating runs (this
one, the two earlier runs today, and 2026-12-04's): two `surface: record DEFERRED` lines 30 ms apart
at the dive edge, then `surfskip=1` at the next beat. In every one of those runs the record that
never arrives is the aborted air-calibration verdict (`id 7 value 4`), and `/surface.csv` on this
board — `SURFACE,1,256,119,374`, a full ring — contains **no value-4 row at all**.

**Three of the six red rows of 2026-12-04 were graders grading a ring as if it were an append-only
log, or a verdict as if it could only be "OK".** Fixed in `tools/hw_accept.py`, and each fix is
graded in both directions — the full ledger is in §5's corrections table:

| the red row | what the grader was doing | now |
|---|---|---|
| `want at least 260` surface records after the reset | `boot count + wrote` on a ring capped at **256** (`SURFACE_MAX_RECORDS`, `src/log/divelog.h:416`) — arithmetically unreachable once the log is full, while the newest `seq` was demonstrably present | capacity read from the header (`surface_capacity()`), graded as "newest `seq` still in the log" + "count not below what a log of that age must hold, capped at the firmware's own capacity" |
| `surface log: the verdict is filed under the right id` | scanned **the whole export** for a `pre_dive_pass` row with value 0; the ring spans boots, so an older boot's PASS row answered for a run that had written a FAIL | `grade_verdict_row` joins on the `seq` the console printed; a missing row is a failure, not a skip |
| `that sampling run ended with a streamed verdict (E,<t>,7,2)` | demanded code 2 whatever the console said; the matrix's own `DIVE START` pre-empts its own `CAL AIR`, so the board's correct `E,<t>,7,4` was called a missing verdict | `calair_console_ending()` reads the console's own ending sentence, `CALAIR_ENDING_CODE` maps it to the published code domain (`src/comms/telemetry_bridge.h:85-91`, `src/control/calibration.cpp:109-221`), and **the first wire verdict must match it** — an OK beside an aborted run now reddens |

Witness for the three fixes, same rule as every other grader here: **five planted grader faults**
(each one the old behaviour re-installed) run through `--selftest` — `applied=1 landed=1` for each,
`--selftest` exit **1** every time with the named case red, restore **byte-identical** each time,
and the clean `--selftest` back at exit **0** with **352 cases** (`/tmp/opencode/mut_graders_20261205.py`,
output in this session's transcript; the mutation script is deliberately not kept in `tools/`).

**The 2026-12-04 dive-file failures did not reproduce — and today's dive is thinner evidence, not a
clearing.** `every verdict the wire streamed is in the file` and `the verdict rows are in the order
they happened` both PASS today: file `['E,0,6,0','E,0,6,1','E,0,6,2']` vs wire the same three rows,
in order, `logskip=0`. But today's dive streamed **only** those three rows — the per-cell vote-rejoin
trio at t=0 — because the dive ran at 0.0 m with `rec=0` and no alarms. The 2026-12-04 shape was an
event-rich dive (`E,116,1,2`, `E,116,5,2`, `E,116,6,1`). So the join is proven on a quiet dive and
still unproven on one that raises alarms, excludes a cell and injects: that leg belongs to the gas
rig, same as the INJECT PASS side of the pre-dive.

**One instrument note the battery surfaced.** The `/littlefs/surface.tmp` VFS complaint
(`open(): /littlefs/surface.tmp does not exist, no permits for creation`) appears 1–3 times per
battery run and twice per boot in the 2026-12-04 cycleprobe legs. It is `SurfaceStore::compact()`'s
staging file (`surface_store.h:89`), and it only appears on a **full-ring** board, where every append
rewrites the log. `soak_logger`'s `fs_missing_lines` bucket matches that shape on purpose
(`FS_MISSING_RE`, `tools/soak_logger.py:142`), but its 2026-12-04 write-up names only `app.js` and
`style.css` — re-counted today, that count is exactly right for those nine captures (136 + 122 =
258), while across `logs/` the same bucket also holds ~20 lines each for `/littlefs/diveN.bin` (the
web listing dive files that do not exist) and 23 for `surface.tmp`. So `nofile=` in a soak is "the
VFS could not open a file", not one kind of event. §1 P25 is where that fingerprint pays.

**Still not witnessed by C2 on this rig:** the pre-dive PASS side (this boot ends at `pre_dive_fail value 5`,
the injection/rise step, because the bench has no gas — the ring holds exactly one `pre_dive_pass`
row out of 256, from an older boot); `CAL O2` enrichment beyond the arm refusal; mid-dive cell-proof
and `CELLPROOF_DEPTH=10`; and §1 P18's re-anchor. (The warm-up refusal side WAS the morning's
open item and is witnessed since, by the evening's `--warmup-gate` leg — see the evening's
subsection below.)

## 2026-12-06 — the surface log's storage split lands host-side: post on ControlTask, commit on HudTask (§1 P25 ruled, §1 P22's design question ruled)

Owner ruled on §1 P25's measurement: **(A)** the pending queue goes from one slot to "2-3"
(3 implemented), **(B)** the LittleFS commits leave ControlTask. Batching the compaction and
publishing the ring's state were **not** ruled, so nothing was implemented for them. The shape
chosen is the one already shipped for the other two logs (`log/contgate.h`, `log/rowgate.h`) rather
than a new task: ControlTask posts, **HudTask** commits.

What is in the tree:

* `src/log/surfgate.h` — `logfmt::SurfaceGate`: `post()` (a 24 B copy, no store call, no log mutex,
  no flash), `drain(budgetMs, &landed)` (bounded store wait + the commit, called with **no gate
  mutex held**), answers `WRITTEN/BUSY/FAILED/EMPTY`, counters
  `lost / posted / writtenThroughGate / drainAttempts / pending`.
  Depth `SURFACE_PENDING_SLOTS = 3` (`src/log/divelog.h`, 3 × 24 B = 72 B); drain budget
  `SURFACE_DRAIN_BUDGET_MS = 100` (`include/config/defaults.h`, bounded by this finding's own
  305–530 ms compaction + 63–96 ms `count()` numbers and kept under a fifth of
  `TASK_STALL_HUD_MS`).
* Drain sites: HudTask each beat (`src/main.cpp`, beside the existing `continuityDrain`), and one
  bounded pass at dive close on the command task (`hookCloseDive`) with the unbounded seam, so a
  verdict row cannot miss the dive it belongs to. The ControlTask retry site and its
  `surf:retry+lock` bracket are deleted; the four verdict writers
  (`surfaceCalAir`, `surfaceCalO2`, `surfacePredive`, the continuity-loss record) share one
  `surfaceQueueRecord()` that only posts.
* Losses are **named**: `surface: record LOST id <id> value <v> - queue full, the oldest waiting
  record is gone (surfskip= on HB)`, and the announce `surface: record <seq> id <id> value <value>`
  rides the drain because `seq` is stamped by the store (the 2026-11-26 `record 0` bug is pinned by
  `test_surface_announce_carries_the_written_seq`, rewritten for the queue).
* The drain answers with four named values, not two: `SurfDrain { SURF_DRAINED, SURF_BUSY,
  SURF_EMPTY, SURF_DROPPED }`. A two-answer drain pushes the caller into diffing
  `surfaceSkippedRecords()` around the call, and that is a race — `hookCloseDive` drains the same
  queue on the command task, so HudTask would report someone else's loss against a `landed` record
  it did not lose. Both drain sites therefore name what they dropped, which is what makes the
  invariant `hw_accept` grades (every counted loss has exactly one line naming it) true by
  construction rather than by hope.
* `src/util/cycleprobe.{h,cpp}` learned a task filter: `begin()` records the measured task's handle,
  `act()` ignores-and-counts tags from any other task, and an iteration with such tags prints
  `CYCLEPROBE-FOREIGN it=N: K tag(s) ran on a task other than the measured one…`. Without it the
  probe would charge a HudTask compaction to whichever control iteration was open.

Host witnesses, all re-run on this change (exit codes, not prose):

| check | result |
|---|---|
| `pio test -e native -e native_o2` | **exit 0, 1146 cases PASSED** — re-measured 2026-12-06 evening, combo aboard: **native 573, native_o2 573** (the day's 568 each + 10 from D2/D3/D4: D2 +2, D4(iii) +2, D4(i) +6), 4 of them the new `test_seqlockmodel`. The row's previous figure is a finding of its own, so it stays here dated: as written on 2026-12-05 it claimed **1284 cases PASSED** (1266 at `994025d`; +7 gate cases, +1 probe, +2 rewritten), and neither total reproduces — `pio test -e native` alone measures **564** at `7869755` and **555** at `994025d` in throwaway worktrees, so that chain of quoted totals was arithmetic, never metered |
| `pio test -e native -f test_controlplane` | exit 0, **28** cases |
| `pio test -e native -f test_cycleprobe` | exit 0, **16** cases |
| `pio test -e native -f test_seqlockmodel` | exit 0, **4** cases — new suite, §1 P4's fence counterfactual (see the P4 section below) |
| `pio run -e esp32` / `pio run -e esp32_cycleprobe` | both **exit 0** — build only, **no upload**: the 24 h soak (`logs/soak_20261205_210353.log`, started 21:03) owns `/dev/ttyUSB0` |
| `~/.platformio/penv/bin/python tools/hw_accept.py --selftest` | **exit 0, 372 cases** — re-measured 2026-12-07 evening (count unchanged since 2026-12-06 late night: 366 + 3 batch-floor persistence fixtures + 3 multi-batch fixtures pinning the `k` schedule where one batch cannot reach) |
| `~/.platformio/penv/bin/python tools/bench_cycleprobe.py --selftest` | **exit 0, 24 fixtures** (15 at `994025d`, 18 after the cross-task rule) |
| `tools/bench_cycleprobe.py logs/cycleprobe_20261204_run5.log` | **exit 0, 10 checks, 0 failures** — the pre-split witness still grades green after the grader grew the cross-task rule (9 checks before it) |
| `cat logs/accept_20261205_205246_console.log logs/accept_20261205_205246_watch.log \| tools/bench_cycleprobe.py` | **exit 0, 10 checks, 0 failures**, and the summary now publishes `foreign tags refused = 0 over 0 iteration(s)` for a pre-split capture |

Mutation checks, both directions, each planted with `applied=` printed and restored
byte-identical (`cmp` clean, then the clean run back at exit 0):

| planted fault | what reddened |
|---|---|
| `surfgate.h` evicts the **newest** waiting record instead of the oldest | `test_a_full_queue_loses_the_oldest_and_names_it` (exit 1, native) |
| `drain()` drops the record instead of requeueing after `BUSY` | `test_a_busy_store_keeps_the_record_queued_and_uncounted` **and** `test_a_record_that_cannot_get_back_in_is_counted_once` |
| `drain()` overrides the caller's store budget (passes a constant) | `test_the_stamp_reaches_the_announce_and_the_budget_reaches_the_store` (`Expected 4294967295 Was 7`) |
| HudTask's drain stubbed out: `if (false && comms::surfaceLogDrain(…))` | **survived every string check** — the call, the budget constant and the announce were all still present in the text. That is why the source-shape test now bans dead-code markers (`if (false`, `&& false`, `#if 0`) in the three bodies it reads; with the ban in place the same mutant exits 1 naming "a dead-code marker (if (false) appeared in the surface path" |
| `bench_cycleprobe.py`: the new cross-task rule can never fire | selftest exit 1 naming "planted a post-split build charging a surface-store bracket to a control iteration reddens its own claim" |
| `hw_accept.py`: the `surfskip=`↔named-loss pairing forced true | selftest exit 1 naming "control margin: a counted loss with NOTHING named beside it: the counter alone is P25's gap" |
| `surfaceLogDrain` folded back to two answers (`WRITTEN` → `SURF_DRAINED`, everything else → `SURF_DROPPED`) — the shape that lets a caller diff counters instead of reading the answer | `test_surface_announce_carries_the_written_seq`: "the drain folded away SURF_BUSY - the caller cannot tell a loss from a busy store" |
| the HudTask drain site counts but never names (`(void)d;` in place of the `LOST` sentence) | same case: "the drain site does not name the record the gate dropped - a counted surfskip= with no id beside it is §1 P25's gap". The dive closer's naming is pinned by its own assertion in the same case |

**An instrument defect the change surfaced, and its limit.** `test_controlplane`'s `functionBody()`
helper did not brace-match: it spanned from a header to the next `}` at column zero, so for a
one-line function like `void diveLogRetryGrid() { g_gridGate.retry(); }` its "body" ran hundreds of
lines past the closing brace and reported whatever lived below. That is how this change turned
`test_control_task_store_entry_points_are_bounded` red for a reason unconnected to what that test
claims (`portMAX_DELAY` far below `diveLogRetryGrid`). The helper is brace-matched now, and the
episode is why the dead-code ban above exists: a text scan can read a call, a constant and a print
line and still miss a call that was multiplied by zero. What the scan cannot reach at all stays
owned by metal: `CYCLEPROBE-FOREIGN` lines plus a control `worst=` out of three digits.

**The grader now states the split as bounds, not as an expectation (`--expect-split`, same day).**
Without it, `bench_cycleprobe.py` only caught the *contradiction* — a foreign bracket charged to a
control iteration — so a build where the commit quietly crept back (no foreign sightings, three-digit
control spans) would have passed every row and left tonight's leg to be judged by eye. With the flag,
four rows are added, each bounded by a measured number rather than a feeling: the capture's banner
must claim the task filter; **≥1 `CYCLEPROBE-FOREIGN` sighting** must appear (on a dive-creating
battery the store work always crosses tasks, so zero sightings is a drain that never ran, not a quiet
board); no control iteration may exceed `--split-max-span` (default **200 ms**, against the measured
431/463/562/792 ms dive-edge class); and any `surf:post*` bracket must stay under `--split-max-post`
(default **20 ms**) — which is what turns `session_wiring.cpp:569`'s comment *"if that bracket ever
reaches three digits, the bench sees it"* into a graded claim.

Witnesses, both directions: selftest **24 fixtures, 0 failures, exit 0** (18 before the mode; the new
fixtures plant the commit back on the control task at 792 ms, a `surf:post=150ms` post that grew into
the store call, a split build with no foreign sighting at all, and a pre-split capture graded as
post-split). Mutating the grader itself: neutering the S rows → selftest **exit 1** naming all four
plants plus the pass side; making the "a probe leg must contain a long span" waiver unconditional
instead of flag-scoped → **exit 1**, because the ordinary grade then excuses a capture that explains
nothing; both restores `cmp` byte-identical → **exit 0**. Pass side on real captures: the two
pre-split witnesses (`cycleprobe_20261204_run5.log`, the 205246 console+watch) still grade **10 checks
/ 0 failures / exit 0** without the flag, and the same 205246 capture **with** the flag exits **1**
naming `[(19725, 540), (37053, 593), (63213, 792)]` — yesterday's shape reddens tonight's grade, which
is the only way tonight's green means anything.

**Still owed, in order, all metal:**

> Ran 2026-12-06 night — items 1 and 2 complete, witnesses in the section
> "2026-12-06 night — the 24 h soak closes…" below; item 3 metered **thin** on
> the battery's 24 beats, the release reflash ran, but the release-image
> battery re-run is still owed.

1. after the soak ends (~21:04) — `soak_replay.py` + `panic_lines` + the path-agnostic `nofile=`
   reading of `logs/soak_20261205_210353.log`; then **read the coredump partition state at
   `0x3f0000` before any flash** (§1 P17), then app-only flash `env:esp32_cycleprobe` and run the
   dive-creating battery:
   `~/.platformio/penv/bin/python tools/hw_accept.py --expect-web --handset /dev/ttyACM1 --cal-air --warmup-gate --predive --dive-persist`
2. grade that capture with the split grade —
   `~/.platformio/penv/bin/python tools/bench_cycleprobe.py --expect-split <console+watch>` —
   which is the one command that carries the split's expected witnesses: foreign sightings present, no
   `surf:store-*` in any control attribution, control spans out of the three-digit class, and the
   post bracket in ms. Then `surfskip= == 0` green for the first time on the battery's own row;
3. the **new risk rows**, never metered: `logskip= == 0` while HudTask holds `g_logMtx` for the same
   300–530 ms that ControlTask's zero-wait dive-row retry (`diveLogRetryGrid`, `main.cpp:2041`)
   tries to win — the split moves the wait, it does not remove the contention; and **`stk=` beside
   `stkslot=hud`**, because the store's commit path now runs on a 4096 B task (§1 P21 metered this
   path's shape at ~3.7 KB when it ran on the 4096 B ControlTask, which is what forced that task to
   6144 B). Then reflash the release image and re-run the battery clean.

**Instrument defect found by the live soak, and fixed.** `tools/soak_replay.py` kept a **hand-copied**
list of the counters (`BASE`) separate from `soak_logger`'s own two copies, and the three had drifted:
the 2026-12-04 beat fields (`rblind=`, `stkslot=`, the §1 P10 error buckets) were in the live dict and
absent from the replay copy, so replaying today's capture died with `KeyError: 'max_rblind'` — non-zero
exit, so it reddens, but it answers nothing, which is the blindness failure mode this repo names. The
fix is one vocabulary: `soak_logger.new_stats()` is now the only constructor, and the live run,
`--selftest`'s `base_stats` and `soak_replay` all call it. Witnessed in both directions on the **real
captures**, not fixtures: key removed from `new_stats()` → replay exit 1 with `KeyError: max_rblind`;
restored → replay **exit 0**. Pass side across eras: the live 2026-12-06 log and the pre-`rblind`
`logs/soak_20261130_204214.log` both replay exit 0, and the old one still reports the exact shape its
docstring names (`boots=1 safe_boots=2 panic_lines=1 i2c_fault_lines=4 core_i2c_lines=1 lossy_lines=0`).
`soak_logger.py --selftest`: **51 fixtures, 0 failures, exit 0** — 46 through that day's five, the
CYCLE-tail and cross-slot stack-floor fixtures below (and the gate they pin now includes record
loss); re-counted that same evening at 51 with the D3/D4(iii) combo's surf/railumax folds and era
branches.

**The soak can now grade record loss (2026-12-06).** Building tonight's grading command exposed a
hole in the 24 h witness: `HB_CYCLE_RE` (`worst= logskip= surfskip= contskip=`) lived in `hw_accept`
and in the docstrings, but `soak_logger` never folded the tail, so the soak summary said nothing about
dropped records and `soak_replay --want max_surfskip=0` was not even a key — the one class §1 P25
proved does **not** need a client to trigger it (`surfskip=1` in **7 of 7** dive-creating acceptance
runs) was invisible to the long-run grader. Now folded per beat like the `stk=`/`stkslot=` pair —
read off the line, not as an `HB_RE` group, so the straddled-reflash anchor is untouched — with
`max_worst_ms` / `max_logskip` / `max_surfskip` / `max_contskip` as maxima (the counters are cumulative
since boot, so the worst line's value is the honest fold, like `expref=`) and a
`hb_cycle_lines`/`hb_cycle_pre_lines` split so a beat from an image that had not appended the tail is
**absence, never a zero-loss claim**. `soak_is_clean()` was extracted from `main()` so the *decision*
is fixture-testable — the `flag_failures` lesson, twice learned — and the loss counters joined the
gate: an export refusal needs someone to press Download, so it is reported and not gated, but a lost
dive row / surface verdict / continuity snapshot is the machine dropping its own record. Mutations,
all restores `cmp` byte-identical: loss counters not folded → exit 1 (`(1, 431, 0, 0, 0) != (1, 431, 2,
1, 3)`); era branch removed so a tail-less beat counts as zero-loss → exit 1; gate narrowed to
`logskip` only → exit 1 naming the lost surface verdict. Pass side on **real captures**: today's log
replays exit 0 with `max_logskip=0 max_surfskip=0 max_contskip=0` over **11 571** cycle-bearing beats,
and the era capture `logs/soak_20261130_204214.log` still replays exit 0 with the shape its docstring
names (`boots=1 safe_boots=2 panic_lines=1 i2c_fault_lines=4 core_i2c_lines=1 lossy_lines=0`) and
`hb_cycle_lines=14713`.

**`soak_replay` gained bounds, and a stack picture, on 2026-12-06.** An exact `--want` is the wrong
question for what tonight's grading asks: `max_surfskip` must be 0, but `stk=` must merely stay
healthy and `worst=` must stay under a bound. `--want-max K=N` fails if the counter exceeded N,
`--want-min K=N` fails if it fell below N, and the replay now prints `stk floor 588 B (holding task:
hud)` and `floors by slot {…}` — §1 P21's point that a bare `stk=` cannot say which task is tight.
Grading moved into `grade()`, out of `main()`, for the same reason as `soak_is_clean()`. Absence never
passes: a counter that is `None` in this capture (no beat named a holder, no image carried the tail)
fails as `never observed in this capture … absence is not health`. Witnessed in both directions on
real captures — no fixtures, consistent with this tool's rule that its witness is a real capture, the
row AGENTS.md cites:

| run | exit | what it proves |
|---|---|---|
| `tools/soak_replay.py logs/soak_20261205_210353.log --want-max max_surfskip=0 --want-max max_logskip=0 --want-max max_contskip=0 --want-min stk_floor_min=512` | **0** | the 24 h capture is gradable on loss and on stack, and it passes: floor 588 B, held by `hud` |
| `tools/soak_replay.py`, same log, `--want-min stk_floor_min=589` | **1** | the bound's boundary is real — 588 is not ≥ 589 |
| `tools/soak_replay.py`, same log, `--want-max max_worst_ms=600` | **1** | the 740 ms dive-edge beat is inside the grader's reach |
| `tools/soak_replay.py logs/soak_20261130_204214.log --want-min stk_floor_min=512` | **1** | a capture whose images never named a holder cannot be scored healthy on stack |
| typo, graded as a plant: `tools/soak_replay.py --want-max max_surfkip=0` <!-- audit-quoted: misspelled key on purpose, the typo witness this table records --> | **1** | `not a counter this tool has`, not a silent no-op |
| `tools/soak_replay.py` on the era log with its exact `--want` shape | **0** | the new pass side did not break the old witness |

Mutations on `grade()`, restores `cmp` byte-identical: `--want-min` comparison inverted → the passing
run reddens with an absurd sentence (`stk_floor_min = 588, wanted at least 512`); absence skipped
instead of failed → the **era capture falsely passes** (exit 0), which is the vacuous-pass class the
guard exists for; `--want-max` made report-only → the 740 ms run falsely passes. Two more on
`apply_hb`: floor folded as a max instead of a min → fixture reddens (`1408 (supervisor) wanted 588
(hud)`); floor kept without its holder → fixture reddens (`588 ()`).

One honest reading out of that table: **`floors by slot` is `{hud: 588}` — across the whole 24 h
capture, including the dive window, `control` never once held the `stk=` floor.** The tightest task on
this image is the one about to take on both log commits, which is the D1 row of the owner brief.

One honest caveat about ordering: the soak process that started at 21:03 on 2026-12-05 has the **old**
`soak_logger` in memory, so tonight's 24 h summary prints no loss figures and grades with the old
gate. The new fold witnesses that capture from the outside — `soak_replay` reads the same file with
the new counters, which is why the pass side above is stated as a replay of the live log, not as its
own exit code. From the next soak on, the strictness lives in the logger itself: a dive leg that drops
a record inside a soak window now reddens the soak, so a red soak exit from 2026-12-06 on is P25
evidence, not tool noise.

**Mid-soak reading (2026-12-06 09:40, 12 h 40 m of 24 h) — a reading, not the graded witness.**
9106 HB beats, and every counter at rest: **`boots=0`, `safe_boots=0`, `fatal=0`, `panic_lines=0`,
`gap_events=0`, `lossy_lines=0`**, `i2cerr=0` on every beat, `stale=0`, `batlow=0`, alarm word
`0x0000` on all 9106 beats, and — the rows this change is about — **`logskip=`, `surfskip=`,
`contskip=` zero on every beat**. `worst=` max **6 ms** (min 4): an idle board at `rec=0 pulses=0`,
so this is the floor, not a ceiling — the 431–792 ms dive-edge spans this change targets cannot
occur without a dive. `stk=` floor **2076 B** with **`stkslot=hud`** on every beat; `u2stk=` min
4072 B; `vbat` 4.02–4.06 V. Heap: soak minima **181104 B** free and **110580 B** biggest contiguous
block, i.e. **45 KB of headroom over `heapwatch.h`'s `kExportBlock = 64 KiB`** at every beat — no
beat in 12 h 40 m was one where an export could not have been served (`expref=0`, `expab=0`).
Zero `/littlefs/…does not exist` lines in the whole capture: the `surface.tmp` fingerprint of §1 P25
is a **full-ring append** event, and an idle board with a non-full ring never compacts — which
corroborates the mechanism from the quiet side.

**Second mid-soak reading (2026-12-06 12:34–12:39) — the capture stopped being idle, and two
numbers moved.** Dive-creating activity reached the board over the air (the console stayed with the
soak: `fuser /dev/ttyUSB0` shows only `soak_logger`): two 3-pulse pre-dive fires at 12:34:35 and
12:39:10, **6 coil fires witnessed** (`rfires=6`, `rmax` 879–920 mV, `rmiss=0`, `rblind=0`), four
surface records written (420–423, ring ids 17/16 — the full-ring wrap, which is why compaction ran),
and two `surface: record DEFERRED - store busy` lines whose retries both landed. The cycle tail held
**`logskip=0 surfskip=0 contskip=0` on every one of the 434 beats in and after that window** — so
this is the §1 P25 mechanism (`/littlefs/surface.tmp does not exist`, 4 lines here) firing on the
**pre-split** image **without** losing a record, which is what the pre-split rate predicts (1 lost in
1422) and therefore says nothing about the split. What it does change is the stack picture: the
**`stk=` floor fell from 2076 B to 588 B at 12:35:46, `stkslot=hud`, and stayed there** for the rest
of the capture, and the capture's three worst control spans — **623 ms** at 12:34:46, **605 ms** at
12:34:51, **740 ms** at 12:39:21 — are the first dive-edge samples this witness has ever held (the
09:40 reading's max was 6 ms). `u2stk=` also fell, 4072 → 3000 B. Both legs ended in `pre-dive: FAIL
step 5: injected oxygen did not raise every fitted cell`, the cell/enrichment question the owner is
working, so no dive was entered and the gas-side legs are still owed. Still not proven: whether the
588 B hud floor is the commit path or the HUD draw — this image predates the split, so hud was not
yet holding `commitSync`.

**The risk this reading puts a number on, for the metal leg to watch (owner-shaped, not patched
here):** `hudTask` is created with **4096 B** (`src/main.cpp:2622`, a literal, not a define), and it
now runs the commit whose path §1 P21 metered at **~3.7 KB** of stack — the same measurement that
forced `TASK_STACK_CONTROL_BYTES` from 4096 to 6144 because at 4096 it "left a 384 B floor under
stackwatch's 512 B shout line" (`PLAN.md`, control-task-stack row). Read the two numbers honestly,
because they are not additive: P21's 3.7 KB was measured down **ControlTask's** call chain. The 09:40
reading's 2076 B hud floor was an **idle** floor — no surface record and no continuity snapshot
committed in those 9106 beats (`rec=0`). The 12:34–12:39 window then measured what the store-active
floor actually is **on the pre-split image**: **588 B**, `stkslot=hud`, i.e. **76 B above the shout
line with the commit chain still on ControlTask**. HudTask already carries the continuity store call
for dives, so the margin that the split now spends was already thin before it arrived. That is why
this moved from "watch it on the metal" to a decision the owner can make **before** tonight's flash
(the brief's D1: one define, cost 2048 B against a 181 104 B idle floor) — deciding after the flash
means reading a `stk=` that is allowed to fail `hw_accept`'s 512 B gate, and if it does, a second
flash round. If it comes back under 512 B anyway, the fix is the same shape as the control-task row
(raise the stack, one define — and `hud` deserves one, since it now owns store work), not a
restructuring of the drain.

**The docs' own claims are now graded, not hand-audited: `tools/docs_audit.py`.** The rule "a doc line
citing `logs/<file>` means that file exists and holds what the line says" had been enforced only by
the 2026-12-05 hand audit (`logs/docs_audit_20261205.log`); the same day's work then began rotting the
other half of the rule — a fixture count moved 15 → 18 → 24 across three commits and doc lines kept
their afternoon's number. The tool grades both halves with an exit code: every `logs/…` citation
resolves (exact, glued sentence-period, `*` globs, `{2,3}` brace families — every named member must
exist — `a…i` ranges, bare run stems), and every `--selftest` count **anchored to its tool and not
dated** equals the number measured today, with each tool's `--selftest` re-run host-side (no port
opened). A figure earns the grandfather only from a strictly OLDER date (next to the number, or on
its section heading) or a commit pin — a figure dated *today* is a live claim; REVIEW §3 rounds and
§5 corrections are snapshot zones by their own preambles. Counts with no unit word ("364 exit 0") are
reported as unparsed for a human, never silently passed.

First live run (`logs/docs_audit_20261206.log`, **exit 0**): **345 citations resolve, 0 missing, 0
empty**; 6 command-context (`--log <path>` output examples, reported not graded); selftest counts 5
match / 0 stale / 25 dated-pinned / 3 unparsed; all thirteen graded tools exit 0
(364/46/143/62/71/7/9/21/30/21/24/15/17/60 — the last is `docs_audit`'s own fixture count, which grew
with every mode added below). It found three real rot lines on the way and they were fixed,
not waived: C2's command list cited `soak_logger --selftest` at 25 fixtures — a 2026-11-30-era
figure, today 41 — the storm section cited `web_storm` at 56 (62 today), and the C3-c 2026-12-03
fire-witness block's "26 fixtures" is dated as metered that day rather than rewritten. (The same
list's `hw_accept` 361 survived untouched because its own "(re-counted 2026-12-05)" is a dated figure
by the rule.) It also surfaced six EMPTY artifacts under `logs/` as a hygiene note (the
`soak_*_capture.bin` sidecars are empty by design until a panic writes bytes;
`soak_20261129_200808.log` / `twdt_measure_2.log` / `soak_start_20261205.out` were
failed-or-superseded starts — deleted 2026-12-06 under the owner's D5 ruling, after
their doc citations were amended; the P3 numbers live on in `twdt_measure_1.log`).

**Added the same day: `--native`.** The count class this first version could not see was the host
gate's own case count — so the tool now measures `pio test -e native` and `-e native_o2`
(host-only, exit-graded, ~55 s) and grades every undated host-gate claim beside them, with the same
provenance rules. Its first `--native` run reddened two more rot lines this section had not touched:
the BENCH command list claimed 988 cases (a figure written at `2b218f7`) and README's claimed ~1010
(at `c15a099`), both stale, both carried forward without a re-run
(measured today: **native 568, native_o2 568**). The log's own rows read **3 match / 0 stale / 5
dated-pinned**, and the two `pio test` measurements print with exit codes alongside the tools'.
That pass is what surfaced the P4-section finding that the quoted 1284/1266 totals never reproduced.

Mutation-checked both directions, for both modes. Plants into the REAL tree: a citation to a
nonexistent artifact — named under `logs/` as `docs_audit_planted_ghost_20261206.log` for the plant →
**exit 1** naming the line it was planted on; the day's own gate-table row re-cited 24 → 23 fixtures →
**exit 1** "cited 23 fixtures — measured 24 today"; README's gate claim re-cited 1136 → 1010 →
**exit 1** "cited 1010 host gate — today: native=568 + native_o2=568, combined 1136 — no match".
Grader weakenings, each reddening the fixture suite: exact-named empty accepted → exit 1; brace
family requiring ANY member instead of ALL → exit 1; the same-day rule made unconditional → exit 1
naming both today-dated fixtures; the gate-count match dropped → exit 1; the gate pass made to
absorb per-suite `-f` lines → exit 1 (a fixture had to be rewritten for this one to bite: the
original named `**16** cases`, and the bold markers put the number out of reach of the count pattern,
so the mutant escaped on a vacuous fixture — the same class of hole the anti-vacuity assertions close
in the P4 model). All restores `cmp` byte-identical, selftest 0 failures after each.
The 23-vs-24 plant caught a blindness the first version had: it let a section dated *today*
grandfather its own counts — "date the old figure" protects OLD figures, so a date equal to today is
now a live claim, and that fixture is in the suite. `tools/docs_audit.py --selftest`: **60 fixtures, 0 failures, exit 0** (17 of them the wire-contract battery of C3-f, added the same day).

**A third graded class: the docs are a runbook, so their command lines have to run.** Every `--flag`
written next to a `tools/<name>.py` is looked up in that tool's own `--help` (attribution is per line:
a flag passes if any tool named on that line documents it — deliberately the lenient direction, since
prose names several tools per line), and every `tools/<name>.py` the docs name has to be on disk.
Today: **20 tools cited, all present; 111 flags resolve, 0 unknown, 0 ungradeable, 1 foreign, 2
quoted plants** — the foreign one is pio's own `--upload-port` in an upload line, named as foreign
rather than skipped silently. This is the pass that says tonight's owed-metal battery is executable as written: every flag
in it resolves against the tools as they stand now.

It changed one tool on the way. `pulse_witness.py` parses argv by hand and answered `--help` with exit
2, which left three doc lines that name its flag ungradeable — a hole in the grader, not in the docs —
so it gained a `--help` block (**exit 0**, usage text, ported before any port is opened), and its
witness is unchanged: **7 power-gate captures, 4 refused, 3 accepted, 0 failures, exit 0**.
`upload_gate.py` also answers no `--help` (exit 1); no doc line pairs it with a flag today, so nothing
went ungradeable, and if one ever does the audit prints that row rather than passing it quietly.

Mutation-checked like the rest. Plants into the REAL tree: the runbook re-typed to
`tools/hw_accept.py --dive-persist --expext-web` <!-- audit-quoted: planted typo, the mutation witness this section describes --> → **exit 1** naming the line and the flag; the runbook
naming `tools/bench_divepreview.py --trace` <!-- audit-quoted: planted ghost tool, same witness -->, a tool that is not on disk → **exit 1**, twice over (the
tool row and the flag it can never document). Grader weakenings, each reddening: unknown flags made
report-only → exit 1; help text presumed present → the fixture suite dies on the sentinel; the
missing-tool check ignored → exit 1. All restores `cmp` byte-identical. Two of those were lessons: the
first battery's unknown-flag weakening **escaped** — the fixtures graded the rows while only the run's
scoring loop turned a status into a failure, so `flag_failures()` was split out and given its own
fixture. And building the pass hit a real bug the fixtures now pin: the MISSING sentinel is an
`object()`, and `object()` is truthy, so the naive "does this tool have help?" filter fed the sentinel
to `in` and died with a `TypeError`.

The pass then reddened **on its own evidence**: the section describing the planted typo flag names the
planted typo flag, so the runbook checker scored a quote as a prescription. The fix is an explicit,
greppable marker — a line carrying `<!-- audit-quoted: <why> -->` is reported as a quoted plant and
skipped **by this pass only** (citations and counts on that line are still graded), the marker has to
say what it excuses, and the summary counts the marked lines so the exemption cannot multiply.
Witnessed in both directions: marker loosened to match any HTML comment → the fixture suite reddens
(an empty comment must not become a get-out); marker deleted from the evidence line → the live audit
reddens naming the flag again. Restores byte-identical.

### C3-e — the heartbeat's field ORDER goes on an exit code: `tools/hb_contract.py`

**The hazard is a silent mis-fold, not a crash.** `HB st=…` is one `Serial.printf` in
`src/main.cpp` and fourteen hand-built regexes across `soak_logger` (4) and `hw_accept` (10).
"HB is append-only" is the rule that keeps them in agreement, and it has already broken once: the
2026-12-04 beat fields drifted the three copies of the counter vocabulary and replay died with
`KeyError: max_rblind` (§5). The dangerous edit is not the append — appends are what the readers are
built to swallow. It is inserting a field **inside a run the regex spells out literally**, e.g.
between `worst=` and `logskip=` in today's `HB_CYCLE_RE`
(`\bworst=(\d+) logskip=(\d+) surfskip=(\d+) contskip=(\d+)\b`, added this same morning): the
regex stops matching, the fold silently stops counting, and `hb_cycle_pre_lines` then reports those
beats as *"lines from an older image"* — the capture reads as explained. `HB_RE`'s head, anchored
through `batlow=`, has the same property with worse consequences.

The tool grades three things and puts them on an exit code:

1. every contiguous run a reader's regex spells out is still contiguous, in order, in the
   firmware's own printf — a mid-line **insert** reddens, naming both fields and the regex;
2. every field a regex names is still printed — a rename/removal reddens;
3. every printed field is folded by some reader or sits in an explicit `UNREAD` row **with a
   reason** (**11 rows** today: `st c0 c1 c2 fresh vote sp al mode sol ctrl`), and every optional
   `(?:…)?` group names a field in `ERAS` **with a reason** (**1 row**: `vrail=`, batch E's pair
   removed by the 2026-12-03 fire-witness re-spec).

Live run today: **exit 0**, 36 firmware fields, 14 regexes graded; `tools/hb_contract.py --selftest` **17 fixtures, 0 failures, exit 0** (the count sits on the same line as the tool because the grader of these claims is line-scoped).

Plants on the **real sources**, each `applied=` printed, each restore `cmp` byte-identical, nothing
built or flashed (the soak still owns the console):

| plant | exit | what it says |
|---|---|---|
| `surfbacklog=%u` inserted between `worst=%u` and `logskip=%u` in the printf | **1** | `soak_logger.HB_CYCLE_RE` **and** `hw_accept.HB_CYCLE_RE` each name the broken run — two graders, one hazard |
| `ringfill=%u` appended at the tail, no reader | **1** | `HB fields no reader folds and no UNREAD row explains: ['ringfill']` |
| the same append **plus** `HB_RING_RE` in the reader | **0** | the honest change stays green — a guard that reddens every firmware change gets worked around |
| `heapbig=` renamed to `biggest=` | **1** | `names ['heapbig'] but the firmware no longer prints it` |
| reader gains `(?: ringfill=(\d+))?` for a field nobody prints | **1** | `no ERAS row explains the era — an optional group is how a stale field hides silently` |

That last one **escaped the first version of the tool**: an optional group is exactly where a dead
field hides, and `vrail=` is legitimately absent, so the checker could not tell an era field from an
invented one. `ERAS` (declared, reasoned, and reddening when its field comes back) is what closes it;
the fixture that pins it is `an OPTIONAL group naming a field the firmware never prints reddens`.

Four more mutants on the checker itself, all reddening, restores byte-identical: contiguity check
neutered → the insert fixture reddens; optional groups treated as required → the `vrail=` era
tolerance reddens; the unread-field rule removed → the append-without-a-reader fixture reddens; the
split-name guard removed → its fixture reddens. **One mutant escaped and it is worth recording,
because the honest answer is not "the suite missed a bug":** deleting the token scanner's
word-boundary rule left the suite green — so its equivalence was measured rather than assumed, by
loading the clean module and the mutant side by side and comparing the token lists each extracts
from all 14 real reader patterns: **0 disagreements**. For the pattern shapes this repo writes today
the rule changes nothing; what it protects against is a regex that spells a field name through
syntax, and that property is now enforced instead of lucky — `(?:log|surf)skip=` used to invent a
field called `skip`, and the tool now refuses with `spells a field name across regex syntax`. The
mirror hazard, `(?:vrail|railstate)=`, hides the other way (a branch never read at all) and no
checker can see a field its own regex never names: that half stays the reader's own `--selftest`
witness, said here rather than claimed as covered.

**The checker then caught a bug in itself, on the day the D3 patch came to exist.** The D3 candidate
appends `surfpend= surfill= surfcomp=` to the HB printf **behind a comment block** — exactly how the
`stkslot=` tail is already written — and the tool's printf walker stopped at the first `/`, so the
three new fields were invisible to it and the patch looked clean. Fixed: the walker now skips
whitespace, `//` and `/* */` between format literals, and a fixture builds that exact shape
(comment between literals) and requires all four fields back. A first attempt at the fix **hung**:
the separator handling re-sliced a window where `rest[nl:]` with `nl == 0` is the same string, and an
auditor that hangs is worse than one that reports wrong, so the loop is written over offsets and the
fixture that caught the hang stays in the suite. Suite is now 17 fixtures exit 0; the live run is
unchanged (exit 0, 36 fields).

Not proven by this, and said plainly: it pins **text shapes**, not runtime behaviour — a rename
carried through the firmware *and* every reader stays green even if the wire's meaning changed; and
it reads the one `HB ` printer in `src/main.cpp`, so a second heartbeat-style printer would be
invisible until this tool is taught about it.

### C3-f — the handset wire contract goes on an exit code: `docs_audit.py`'s wire pass

**The hazard is a contract that drifted from the code answering it.** `HANDSET_PROTOCOL.md` §3
is the published handset contract; the vocabulary that answers it lives in four code places —
the parser grammar (`uart_proto.cpp`), the router's replies and GET keys (`cmd_router.cpp`), the
settings registry (`settings.cpp`), and the refusals the link layer puts on the wire
(`uart_link.cpp`, `export_lock.h`). Nothing graded the two against each other: the O2-calibration
work found §3 quoting replies and the grammar answering refusals with no overlap check either way.

The pass grades **five two-way claims**, host-only (reads six files, opens no port):

1. every §3 command row resolves in the grammar — every ALL-CAPS token is a verb, a subcommand,
   or (for `GET`) a router/registry key: a doc **ghost command** reddens;
2. every verb and subcommand the parser strcmps is named somewhere in the doc — an
   **unpublished grammar token** reddens;
3. every `ERR` string the firmware can emit is quoted in the doc, and every `ERR …` quoted in
   §3 exists in code — **unpublished refusal** / **ghost reply**;
4. same both ways for `OK <NOTE>` receipts;
5. every fixed GET key the router answers is quoted (`GET *` included; `GET SP2`-style
   settings reads resolve through the registry).

First live run's harvest, before any doc change: **33 refusals the firmware answers and §3 never
published** — every grammar `needs`/`wants` phrase, the registry reasons, and three link-layer
follow-ups (`settings not saved`, `clock not set`, `no log store`). §3 now carries **the complete
refusal vocabulary** — 57 rows with who answers and when — a docs-only completion: no string was
added, renamed or re-meaning'd on the wire. The table's preamble states the rule that keeps it
true: a new refusal string is a protocol decision and must land in the table in the same change.
Live run after the table: **exit 0 — 38 §3 command rows, 14 grammar verbs, 15 GET keys,
57 refusal strings, 13 receipts, 0 breaks**.

Extraction subtleties found the hard way, each pinned by a fixture: the parser nests its token
call inside the comparison (`strcmp(tok(const_cast<char*>(rest), &rest), "CLEAR") == 0`) and a
shallower regex loses `CLEAR`; `O2` carries a digit; **the replyOk *definition* was being matched
as a call** and inventing a receipt called `OK %s\n`; ternary fallbacks are real vocabulary
(`replyErr(r, serr ? serr : "bad value")` puts "bad value" on the wire — missing it made the doc's
honest `ERR bad value` read as a ghost); the `Decision{true, "export locked in dive", 409}`
literal needed a non-greedy match (the greedy one captured `, 409};` as a refusal phrase); and
widening the GET-key scan to `cmd.key` harvests WIFI's ON/OFF as bogus keys, so `*` is matched
by name instead. The grader also caught **the doc author planting a ghost in its own preamble**:
the sentence about retired phrasings backtick-quoted `ERR not implemented`, a string no code
emits — graded, then reworded.

Plants on the **real sources**, each `applied=` printed, each restore `cmp` byte-identical:

| plant | exit | what it says |
|---|---|---|
| §3 gains `SELFTEST NOW` | **1** | ghost command **and** ghost reply named together |
| firmware verb `CHECK` renamed to `CHECX` | **1** | ghost-command `CHECK` (row no verb answers) + unpublished-grammar `CHECX` |
| firmware gains `replyErr(r, "a reason nobody published")` | **1** | unpublished-refusal names the string |
| one vocabulary row deleted (`ERR bad cal`, quoted exactly once) | **1** | unpublished-refusal — deleting the only mention is a doc lie |
| `OK CLAMP LIFTED` renamed in code | **1** | ghost-reply (old name in §3) + unpublished-receipt (new name nowhere) |
| firmware gains GET key `BOOM` | **1** | unpublished-get names the key |
| grader: ternary capture removed | **1** | the doc's honest `ERR bad cal`/`bad command` rows turn into ghosts — a weakened extraction attacks the doc |
| grader: ghost-command / unpublished-refusal check removed | **1** each | the fixture suite reddens |

**One plant escaped and it is a design fact, not a bug:** deleting the `ERR no histogram`
vocabulary row left the run **green** — the phrase is also quoted on the `GET HIST` row, and the
"documented" direction accepts a mention anywhere in the doc. Deleting one of two mentions is not
un-publishing; the second plant deleted a single-mention phrase and reddened. Not proven, said
plainly: it grades **strings**, not semantics — a rename carried through firmware *and* §3 stays
green even if the meaning changed; it reads the six files listed above, so a refusal emitted from
somewhere else is invisible until this pass is taught that file; and §3 prose outside tables is
graded in the ghost-reply direction only via backtick spans.

## 2026-12-06 — the seqlock fence counterfactual gets a model harness, and the host
## gate's quoted case count turns out never to have been metered (§1 P4 half closed)

P4's open half was "a harness that fails without the fences". A thread-based x86 harness
cannot be that witness — the 2026-11-27 measurement already says x86 does not perform the
reordering at `-O0` or `-O2`. What was missing was the failure stated precisely and then
decided arithmetically, so `test/test_seqlockmodel` models the machine the fences address:
`publishView`'s op sequence (odd bump, plain payload copy, release fence, even bump) against
one `viewSnapshot` attempt (seq, copy, seq), with the ordering primitive as a **switch**.
Switch off = the buffered payload may drain at any later point (the operational meaning of an
unordered plain store); switch on = the drain is pinned before the even bump. Then brute force
over every interleaving:

| claim | witness |
|---|---|
| the **unfenced** machine admits an accepted read (seq stable, even, non-zero) carrying the **mixed pair** — a valid-looking `View` from two generations | enumerated, `test_the_unfenced_buffered_machine_admits_a_torn_pairing` **exit 0** |
| the **fenced** machine admits none — and still delivers a whole fresh pair | `test_the_fenced_machine_refuses_every_such_schedule` **exit 0**; the second half is an anti-vacuity assertion, not decoration (see below) |
| the real code keeps the shape the model speaks about | two source-shape pins: the release fence between the payload copy and the even bump, the acquire fence between the copy and the seq recheck (`test_stackwatch`'s pattern) |

**Suite: `pio test -e native -f test_seqlockmodel` exit 0, 4 cases**; green under
`native_o2` too. Mutation-checked in all three directions, each restore `cmp`
byte-identical: the release fence commented out of the real `src/deco/view.h` (the exact edit
§1 P4 measured the case count is blind to) → the publish-side pin **FAILED**; the model's fence
op made to flush nothing → **"the fenced model never published a whole fresh pair"**; the
unfenced machine's drain disabled → **"a machine that never publishes proves nothing about
tearing"**. That middle mutant is the build's real lesson: the first version's fenced-side claim
passed **vacuously** — a payload that never becomes visible also has no torn reads — and only the
anti-vacuity assertion closed the hole. `walk()` also had to take the model **by value**: the
first version threaded it by reference, so a branch explored from the state a sibling branch had
left behind, and the free-drain mutant escaped through that.

Not settled, and the entry says so: whether xtensa on this board ever performs the reordering.
No metal witness for that exists; the fences stay as a cheap correct default.

**The case-count finding, found while measuring the new suite.** `pio test -e native`
re-measured today in throwaway worktrees: **564 cases at `7869755`**, **555 cases at
`994025d`**, **568 cases on this tree** — while the docs quoted **1284 cases PASSED (1266 at
`994025d`)** for the same command. Neither historical total reproduces at any commit; the chain was
`1266 + 7 + 1 + 2 = 1276`, written as 1284, and nobody re-ran it. `tools/docs_audit.py --native` now
measures the gate (native **568**, native_o2 **568**, 1136 combined) and grades every undated
host-gate claim in the docs against it — and on its first `--native` run it reddened two more real
rot lines this section had not touched: `BENCH.md:43` claimed **988 cases** and `README.md:27`
claimed **~1010 cases**, both undated, both stale. Both now carry today's measured figures.

## 2026-12-06 night — the 24 h soak closes, the split meets metal, D1 closes, and the grader itself goes on trial (§1 P26 closed)

- [x] **Ports named before anything was trusted**: `tools/port_id.py --listen 4`
      → console `/dev/ttyUSB0`, handset link LIVE on `/dev/ttyACM1`, no
      `soak_logger` holding the port (its process had exited with the schedule).

- [x] **The 24 h soak closed as scheduled** — 21:03:54, final stat
      `6 077 317 B` — and the closed capture graded:
      `soak_replay.py logs/soak_20261205_210353.log --want-max max_surfskip=0
      --want-max max_logskip=0 --want-max max_contskip=0 --want-min
      stk_floor_min=512` → **exit 0**: `boots=0 safe=0 fatal=0 panic=0 gaps=0`,
      `max_logskip/surfskip/contskip` all 0, `max_worst_ms=740`,
      `hb_cycle_lines=17 264`, heap floor 181 104 B, `stk floor 588 B (holding
      task: hud)` — that floor is the **pre-D1** image's reading, the last one
      it will ever give. `coreerr=12` = radio 8 + `no such static file` 4 +
      other 0, all named noise (§1 P10 buckets). Rail tallies over all
      **17 264** railstate-carrying beats: `railstate=0` on every one;
      `al=0x0010`/`batlow=1` first appear at beat 4 526 (the pack-side sag
      mid-capture) and never move `railstate` off 0 — §1 P24's invisibility
      claim now measured across the whole watch.

- [x] **P17's owed pre-flash coredump read — executed before any flash**:
      `read_flash 0x3f0000 0x10000` → `logs/coredump_20261206_2106.bin`, exit 0,
      **md5-identical to `logs/coredump_20261130.bin`**
      (`d8884f4ebf9d126b5d89cc1176545587`). Nothing wrote a dump during the
      soak; the partition still holds the older probe-build crash, and
      espcoredump's SHA guard refuses it again, correctly (attempt kept:
      `logs/coredump_20261206_2106.readable`, exit 1). Full statement in
      §1 P17.

- [x] **`env:esp32_cycleprobe` flashed at HEAD `2e0c6af` (app-only, upload gate
      ran `float_audit`) and the dive-creating battery run** —
      `hw_accept.py --expect-web --handset /dev/ttyACM1 --cal-air --warmup-gate
      --predive --dive-persist` at 21:14 and again 21:19. **Both runs exited 1
      on one named row** — `pulses= covers rfires+rmiss+rblind (4 impossible
      lines)` — 4 beats each beside `railstate=1`, starved rail (vbat 1.18,
      `rmax=142 mV`). Named before anything else, then investigated: the
      identity was wrong, not the board (§1 P26, closed below the same night).
      With the corrected grader, the **same captures replay at 0 failures**.

- [x] **The split's first metal witness**: `bench_cycleprobe.py --expect-split`
      on the joined capture (`console + watch` — the banner lives in the
      console half, the battery in the watch half) → **exit 0, 14 checks,
      0 failures**: `CYCLEPROBE-FOREIGN` sightings present (**16 tags refused
      over 15 iterations**), no `surf:store-*` in any control attribution, no
      control iteration above 200 ms (biggest span **26 ms**, against the
      431–792 ms class the split retired), `surf:post` ≤ 20 ms. The battery's
      own 24 cycle-tailed beats read `logskip=0 surfskip=0 contskip=0` on every
      row — first dive-creating capture with its own loss counters green (the
      pre-split class was `surfskip=1` in **7 of 7** runs). Thin, and named
      thin: 24 beats, starved-rail boot.

- [x] **D1 closed** (owner's gate: post-flash floor ≥ 2048 B):
      `soak_replay.py logs/accept_20261206_211957_watch.log --want-min
      stk_floor_min=2048` → **exit 0**, `stk floor 2220 B (holding task:
      sensor)`, `floors by slot {'sensor': 2220}` — `hud` never took the global
      floor once after the change, and since `stk=` is the minimum across the
      watched tasks, every beat bounds hud's own floor at ≥ 2220 B. The
      bootstack image names the size directly:
      `BOOTSTACK-creator name=hud stack=6144 ok=1 heap=219636`.

- [x] **§1 P26 — the grader on trial**: the additive identity
      `pulses >= rfires+rmiss+rblind` double-counted `rmiss` (a miss is a KIND
      of judged window — `rail.h fireEnd()`); the honest pair is
      `pulses >= rfires + rblind` and `rmiss <= rfires`. Fixed in
      `hw_accept.py` and `bench_airpoint_predive.py` (both directions
      mutation-checked: `applied=containment-removed` → exit 1,
      `applied=additive-restored` → exit 1, restores `cmp` byte-identical) and
      in the firmware's HB field comment; +2 fixtures per tool (the honest
      relay-open shape passes; `rmiss > rfires` reddens); `hw_accept
      --selftest` **366 fixtures exit 0**. The 2026-12-04 "impossible beat"
      verdict corrected in place — that beat was always arithmetically honest.
      **Still owed:** the corrected rows have met metal only in the PASS
      direction; no capture in `logs/` shows either real disagreement shape.

- [x] **Release image reflashed clean** (`pio run -e esp32 -t upload`, carrying
      §1 P26's comment fix) and witnessed by a 3-minute soak:
      `logs/soak_20261206_213637*` — `boots=1 safe=0 fatal=0 panic=0 gaps=0
      coreerr=0`, `cycle(lines/no-tail)=35/0`, `stkfloor=2320 B (sensor)`,
      board heap floor 183 316 B, every beat over the 65 536 B ruler.
      **Still owed from the owed-list:** the dive-creating battery re-run on
      the release image itself (tonight's battery legs ran on the cycleprobe
      build — that is the split's instrumented half, not the dive image).

## 2026-12-06 late night — the second-flash combo meets metal, and D2's batching reddens the bench's own contract (then the contract is fixed, witnessed)

- [x] **The combo lands whole** (`2e92077`): D3 ring-state publish, D2 drop-8
      compaction batching, D4(iii) `railumax=`, D4(i) stuck-high pre-dive policy —
      all four owner-ruled (PLAN.md). Host witnesses at the landing: native+native_o2
      **1146 exit 0**, `hb_contract` 16 reader regexes over all 40 fields,
      `soak_logger --selftest` 51, docs_audit exit 0. Doc counts bumped in the same
      commit (46→51 ×2, 1136→1146, regexes 14→16).

- [x] **D3 + D4(iii) fields are live and honest on metal** — every beat of both
      batteries and of the new soak carries `surfpend=0 surfill=N surfcomp=C
      railumax=142` after `stkslot=`; `hb_contract` keeps the order pinned.

- [x] **D2's batching seen doing exactly what the ruling says — and that reddened
      `hw_accept`'s persistence check, correctly in one direction and wrongly in
      the other.** Battery at 22:33 (cycleprobe image): boot `surface: 256 records,
      seq 180..435`, six appends (seq 436..441), boot after reset
      **`254 records, seq 188..441`**. One compaction batch, not six: `surfcomp`
      0→1, `surfill` 256→250..252, and the missing seqs are exactly the eight the
      batch evicts minus the six slots the appends refilled. The check demanded
      `>= 256` — a **pre-D2 hard-cap floor**. The firmware matched the ruling; the
      grader encoded the old contract.

- [x] **The persistence witness updated to the batch contract, exactly and
      witnessed.** `hw_accept` now reads `SURFACE_COMPACT_SLACK` from
      `divelog.h` — the same anti-staleness rule the capacity already followed —
      and computes the batch schedule: with `w` appends and `below` free slots at
      boot, `k = 1 + (w−below−1)//slack` rewrites evict `k·slack` records; the
      count floor is `boot + w − k·slack` — **one more lost record reddens**, and
      the top-seq claim stays strict (batching never renumbers, never eats the
      newest). Retention cost now explicit: a full ring can sit at
      capacity−slack+1 = **249** readable records between batches — the oldest
      surface verdicts, bounded; the dive logs on `spiffs` are untouched by this
      path. Selftest fixtures added both ways: tonight's exact shape (254 after,
      top seq carried) PASSES; 252 after reddens; one-past-floor with no seq-range
      story reddens; a boot with free slots must lose nothing. Mutations:
      batch arithmetic removed → exit 1 (`applied=batch-arith-removed`); a whole
      extra batch of slack → exit 1 (`applied=extra-batch-loosening`); top-seq
      strictness removed → exit 1 (`applied=top-seq-strictness-removed`); every
      restore `cmp` byte-identical. `hw_accept --selftest`: **372 fixtures,
      exit 0** (369 at the moment this bullet was written; the three multi-batch
      fixtures below landed within the hour). The 2026-12-04-era fixture `cap−3 after four appends` was a
      pre-D2 refusal shape and is now legal under the batch (`cap−4` is the
      floor); it moved to `cap−5` to keep its teeth.

- [x] **Release image reflashed with the combo and given the full dive-creating
      battery clean** (22:49) — **exit 0, 0 failures**: the persistence check
      green under the batch contract, pre-dive green with D4(i) aboard (healthy
      boot behaves as before; the stuck-history-alone path was not exercised —
      no latch occurred, P24's lone sighting stays un-reproduced), stack floor
      **2320 B (sensor)** ≥ 2048 — D1 holds under the combo. This also clears the
      owed "battery re-run on the release image" from the earlier list.

- [x] **Sighting, named not chased:** `surf:post-tail = 23 ms` on one of 9 control
      spans at 22:33 — 3 ms over the 20 ms split bound, first sighting since the
      split shipped. Not chased on a 23 ms tail with one sample; if the soak or
      the next battery shows a class, it opens §1.

- [x] **While the soak runs — three host-side debts paid, none touching a port:**
      *P26's not-proven half got a witnessed scan*: both corrected predicates over
      the whole `logs/` history — **806 files, 67 with fire tails, 19 154
      fire-tailed beats — zero** `rfires+rblind>pulses`, **zero** `rmiss>rfires`
      (`logs/p26_history_scan_20261206.txt`, exit 0). The disagreement shape remains
      host-fixture-only, and that claim now has an exit code behind it.
      *Drift insurance on the batch floor*: `hw_accept --selftest` grew three
      multi-batch fixtures (16 appends over a full ring = exactly two batches, floor
      `cap`, `cap` passes; `cap−1` reddens; two free slots + ten appends = one
      batch) — mutants in both directions reddened (`applied=batch-count-loosened`,
      `applied=hard-cap-restored`), restores `cmp` byte-identical, now **372
      fixtures exit 0**. *The soak close reads legible*: `soak_replay` now prints
      `max_railumax / hb_railu_(pre_)lines / max_surfpend / max_surfill /
      max_surfcomp / hb_surf_(pre_)lines` — live combo capture prints `max_railumax
      142`, `hb_surf_lines 283`, pre-lines 0 (exit 0); the era capture
      `logs/soak_20261130_204214.log` still replays its named shape, exit 0.
      Tomorrow's close command, dry-run exit 0 against the live capture already:
      `~/.platformio/penv/bin/python tools/soak_replay.py
      logs/soak_20261206_225332.log --want-max max_surfskip=0 --want-max
      max_logskip=0 --want-max max_contskip=0 --want-min stk_floor_min=2048
      --want-max max_railumax=799` (the railumax bound: the idle node staying under
      the pull-in line, cross-checked against `railstate` by two independent fields).

- [x] **The new firmware's soak is RUNNING**: started 22:53:32
      (`logs/soak_20261206_225332.log`, 24 h, closes ~Dec-07 22:53), first beats
      already carry the four new fields; `soak_logger`'s 51-fixture fold will
      grade `max_railumax` / surf fills / `railstate` tallies at the close.

## 2026-12-07 morning — P25(c)'s seq-range half gets ruled and lands host-side (`surflo=`), no flash touched

Owner ruled the open menu the night before (full record: `docs/REVIEW.md` §1 P25 row,
PLAN.md "Decisions locked"): the seq-range half of P25's closure item (c) is approved
and **queued** — one HB field does not earn its own flash cycle. Landed host-side on
`a4c6e52` + this commit, console untouched (the 24 h soak holds it):

- **Firmware (source only, NOT flashed)**: `surflo=` — lowest live seq on the surface
  file — appended after `railumax=`, per the append-only rule. Fed by
  `SurfaceStore::seqLoCached()`: a cache seeded by `records()` (the SAME pass that
  seeds `fill_`) and advanced by the compaction success branch (`seqLo_ += drop`,
  beside the existing `fill_ -= drop`), so the beat never scans the file — P25's whole
  cost story (63–96 ms full-ring scans) stays respected. `-1` = "no pass yet", the
  same honesty sentinel as `surfill=`.
- **Native pin**: `test_the_ring_state_tail_is_appended_in_order` (test_configbox) —
  pins the published tail order `stkslot= surfpend= surfill= surfcomp= railumax=
  surflo=` and that `surflo=` is fed by `surfaceSeqLoCached()`, not a fresh scan.
  Gate re-measured: **`pio test -e native -e native_o2` exit 0, 1148 cases**
  (574+574, each env +1). `pio run -e esp32` exit 0 (build only — no upload, no flash).
- **Readers**: `soak_logger.HB_SURFLO_RE` + fold (`hb_surflo_lines` era split,
  `min_surflo`/`max_surflo`, sentinel `-1` counts as a line but NEVER a range);
  `soak_replay` prints the new keys. `hb_contract` auto-discovers the regex:
  **17 reader regexes over 41 firmware fields, exit 0**; `--selftest` 17 fixtures exit 0.
- **soak_logger `--selftest`: 54 fixtures, exit 0** — the three new ones: full current
  tail folds `min/max_surflo=(1042,1042)` without breaking the railumax fold on the
  same line; a ring-tail line WITHOUT `surflo=` is era, and must invent no floor; the
  `surflo=-1` sentinel parses, counts as a tail line, and yields no range.
- **Mutation witness, both directions** (snapshot restore, not git — an uncommitted
  baseline must never be restored with `git checkout`, which reddened this session's
  own first attempt by reverting the un-landed fold): (A) regex token broken
  (`surf1o=`) → `applied=A`, selftest **exit 1, 2 failure(s)** — the fold going
  silently blind reddens; (B) false-pass direction — `min_surflo` default `None`→`0` →
  `applied=B`, selftest **exit 1** with the named sentences "a beat that never had
  the tail invented a seq floor" and "the unknown-seq sentinel read as a measurement:
  0/None"; both restores **byte-identical** (md5 `b0bf9e56…4c95`) and the clean run
  back at exit 0.
- **Era regression, live and old**: replaying the RUNNING soak
  (`logs/soak_20261206_225332.log`, ~9.5 h in) with tonight's close bounds still
  **exit 0** — every one of its 6507 beats reads `hb_surflo_pre_lines` (absence, not
  a zero-claim: the flashed image predates the field), `min/max_surflo=None`, and the
  era capture `logs/soak_20261130_204214.log` still grades exit 0.
- `docs_audit --native` exit 0 after the count updates (wire: 0 breaks).

**Still not proven**: no metal has ever printed `surflo=` — the flashed image predates
it, and the flash is the owner's next-batch decision. When it ships, the field's first
live witness is the same replay path that graded tonight's era shape (the era counters
are exactly what distinguishes "image without the field" from "field saying unknown").
Host-side maintenance claims ride that flash too: the `seqLo_ += drop` step assumes the
file's append order (true by construction in `append()`), and only a post-flash capture
can show cache and boot banner agreeing on a ring that compacted mid-boot.

## 2026-12-07 afternoon — the soak is cut for bench work, a plug transient reddens the rail bound, P17 closes at 66.2 clean h and P27 is filed

The owner fitted and then handled the battery pack mid-soak (supply → pack), and
ruled to stop the 24 h watch, settle the docs, and restart. Order of operations,
all graded:

- **Stopped clean.** `kill -INT 376074` hit the wrapper; `lsof` showed the real
  python at **376076** still holding the log and the port — SIGTERM there, logger
  gone, `lsof /dev/ttyUSB*` empty. Final beat `17:03:24`; run length **18 h 09 min
  52 s** (started 22:53:32). A kill that "exits" a PID while a child still holds the
  port is why the lsof check is part of the stop, not optional.
- **Grades on the cut capture** (`logs/soak_20261206_225332.log`, final file):
  the full close bounds **exit 1** — the only FAIL named `max_railumax = 834,
  wanted at most 799` — while the P17-class claims (0 boots / 0 fatal / 0 panic /
  0 gaps over 13 068 beats) grade **exit 0**. The red is the grader refusing the
  easy false pass, exactly as designed, and it stays red in any replay of that
  boot: `railumax=` is a **per-boot peak**, so 834 persists in the counter until
  the next boot. Only the board rebooting (the legs below start with one) resets it.
- **The 834 mV sighting, named where it belongs — §1 P24's entry, not P17's.**
  One undriven sample over the 800 mV pull-in line at beat 16:56:43; the beat
  neighborhood brackets the cause: pack fitted 16:40:28 (`batlow=0`, vbat 4.05),
  out again across 16:56:03–48 (vbat 1.18), back at 16:56:53–58 (3.57→3.98 V) —
  owner handling the connector, confirmed. `VRAIL_STUCK_SAMPLES=2` requires
  *consecutive* over-line samples, `railstate=0` held across all 13 068 beats:
  first metal witness that the latch design shrugs off a connector transient.
- **P17 CLOSED, named non-reproduction (owner's ruling the same afternoon):**
  clean idle watch re-measured from the captures before citing —
  `soak_20261201_171147` 24.00 h / 17 270 beats, `soak_20261205_210353` 24.00 h /
  17 264 beats, `soak_20261206_225332` 18 h 10 (cut by bench work, P17 claims
  exit 0 the day it stopped) = **66.2 h**, ~7 calendar days, several build
  lineages, zero repeats; address permanently unknown (three reasons in the
  entry); the retention defect filed as **P27** (open, per owner ruling — the
  UART-dump probe env offered and declined). The close text states plainly that
  it claims no cause and that `panic_lines` re-opens the class on any repeat.
- **Still to run tonight, on a fresh boot:** release battery re-run on the healthy
  pack, P24 repro-attempt leg (release image — the shipping build already samples
  undriven at 1 Hz and publishes `railumax=`), the rblind-nonzero witness, then a
  fresh 24 h soak **on the battery**, closing tomorrow evening.

**Still not proven after this round:** the repro leg's outcome (the 2026-12-05
latch stays the only one until the hunt says otherwise), and whether a soak on
battery power behaves identically to the supply-fed runs — tomorrow's fresh 24 h
is the first combo soak whose whole window is pack-fed at the moment it starts.

## 2026-12-07 evening — battery re-check ×2 green, the P24 repro hunt runs bounded, the rblind seed leg lands at zero, and a battery-fed soak takes over

- **Release battery re-check, twice:** the canonical C2 battery
  (`--expect-web --handset /dev/ttyACM1 --cal-air --warmup-gate --predive
  --dive-persist`) exit **0, 0 failures**, 1 not witnessed (the named
  warm-up-refusal half) — at 17:21 and again at ~17:36, both on the fitted pack
  (vbat 4.04–4.06, `batlow=0`). The D2 batch contract is visible on the wire in
  the persistence check: ring at its documented floor **249 records**, "1
  compaction batch(es) of slack=8 evict 8".
- **P24 repro-attempt, release image (no probe flash): no reproduction, bounded.**
  Three short predive rounds (`hw_accept --handset … --predive`, each a fresh
  boot + 6 commanded fires + ~100 s watch; verdicts captured to files):
  `railstate=0` on every one of 61 beats across the three watches, per round
  `rfires=6 rmiss=0 rblind=0`, drive peaks 901–916 mV, undriven `railumax`
  plateau **142 mV** — with the pack healthy, the post-drive ≥800 mV undriven
  dwell the 2026-12-05 latch requires is not reachable on this bench. The hunt
  is honest-but-bounded: the rig cannot re-create that sighting's conditions,
  and the Dec-05 latch remains the only one. The 17:32 round's **10 unnamed
  failures** did not reproduce in three same-invocation rounds; its verdict
  names were destroyed by a `tail -2` in my own loop (artifacts kept:
  `logs/accept_20261207_173238_*`; its handset log shows the matrix's own
  dive-window ERR burst — the §5 pre-emption shape — as the plausible but
  unnamed neighborhood).
- **rblind seed leg, restored after:** `SET INJ_PULSE_MS=50` (read-back
  confirmed, `OK SAFETY`) → three predive rounds → **`rblind=0` in all three
  watches, 9/9 windows witnessed** → `SET INJ_PULSE_MS=300` (read-back) → verify
  round exit 0. The mechanism explains the zero: `rail.h` opens the window at
  the fused drive level and closes it at the next task pass, sampling on every
  later pass — a shorter pulse does NOT shorten the window, so blind windows
  are structurally unreachable through pulse width on the release image. The
  rblind-nonzero witness stays host-fixture-only; making it non-zero on metal
  is an owner decision (probe-bracket work), not a gap to grind on.
- **Battery-fed soak RUNNING:** started 17:57:36 from the verify round's fresh
  boot, soak python **PID 504108** (the recorded 504132 was a wrapper — the
  lesson bit the same evening it was re-noted; `lsof /dev/ttyUSB0` names the
  holder), log
  `logs/soak_20261207_175736.log`, first beats clean on pack power (vbat 4.04,
  `batlow=0`), closes ~Dec-08 17:57. Era shape expected: all beats
  `hb_surflo_pre_lines` until `surflo=` is flashed.

## 2026-12-08 evening — the first fully battery-fed 24 h soak closes clean: exit 0, counters never moved all day

Graded at the close automation's hour (18:00), after the logger self-terminated and
`lsof /dev/ttyUSB0` proved the port free (exit 1) and PID 504108 gone — the holder
check, not `ps` alone, per the wrapper-PID lesson.

- **Window:** `logs/soak_20261207_175736.log`, started 2026-12-07 17:57:36, final
  beat **2026-12-08 17:57:33** — the full 24 h. 17 270 lines = **17 266 HB beats**
  + 4 named lines (below). The soak inherits the verify-round boot (~17:54:59 —
  first beat `smp=1181`, no boot banner: that port open did NOT reset the board).
- **Close grade (exit 0):** `tools/soak_replay.py logs/soak_20261207_175736.log
  --want-max max_surfskip=0 --want-max max_logskip=0 --want-max max_contskip=0
  --want-min stk_floor_min=2048 --want-max max_railumax=799 --want boots=0
  --want fatal=0 --want panic_lines=0 --want gap_events=0` → **exit 0**.
  Counters: boots/safe_boots/fatal/panic_lines/gap_events **0**; max
  surfskip/logskip/contskip **0**; **stk floor 2176 B (sensor slot, same holder
  every beat)**; **max_railumax 142 mV**; `railstate=0` on all 17 266 beats;
  `max_worst_ms 6` (bound 20); `i2cerr=0` (i2c keys `{}`); rail counters
  fire/overvolt/unseen/stuck/pre-fire 0/0/0/0/0; drive-window peak 900 mV,
  0 missed, 0 blind; ring fill max 254 / 0 compactions / 0 pending.
- **Pack-fed, first time for every hour of a window:** vbat band **4.02–4.06 V**
  across 24 h, **zero** `batlow=1` beats — pack behaviour indistinguishable from
  the supply-fed runs. Bench state, not a finding; nothing chased.
- **Heap:** minima 134 208 free / 51 188 biggest block, already plateaued by hour
  5 and unmoved for 19 h; 0 exports refused, 0 streams cut — headroom, not a
  refusal, under the P13/P15 route policy.
- **Named noise, not chased:** the 4 non-HB lines are one `WIFI_IDLE_MIN` radio-down
  transition (21:47:54–55: `wifi: radio down`, `web: radio off`) and the 2 radio-stack
  console lines that ride it (`WiFiUdp parsePacket … 128`, `esp_wifi_get_mac …
  12289`) — exactly the logger's named-noise class (summary: `coreerr=2(radio=2)`);
  IDF panic lines 0, non-UTF-8 lines 0, no sidecar needed.
- **Era shape:** `hb_surflo_lines 0`, `hb_surflo_pre_lines 17 266`, summary
  `surflo(min/max)=None/None` — correct, `surflo=` is in git but not flashed.
- **Five in-run health replays, all exit 0, counters never moved:** Dec-07 18:09
  (148 beats), Dec-08 06:42 (9 173), 12:00 midday automation (12 987), 15:08
  (15 248), 17:24 (16 872). Stack floor read 2176 B at every one.
- **Era captures re-witnessed the same day:** `soak_20261201_171147` **exit 0**;
  `soak_20261205_210353` **exit 0** on its documented era bound `stk_floor_min=512`
  (floor 588 B held by `hud` — pre-D1 image); `soak_20261206_225332` P17-class
  claims **exit 0** (its full-bounds exit 1 with the named 834 stands as written).
  One bounds error made and corrected the same evening: grading the Dec-05 capture
  with the D1-era `stk_floor_min=2048` reddened on hud's 588 B — a wrong bound for
  that era, not a regression; the capture's own documented boundary tooth (589 →
  exit 1, this file's era-bounds table) still holds.
- **P17 follow-up, no re-ruling:** the closed tally stands at 66.2 h as ruled; this
  run adds a 4th consecutive clean soak (24.00 h, all zeros) — the class stays quiet,
  `panic_lines` stays in the gate.
- **P24:** the 24 h passive watch produced **no** `railstate=4` and no over-bound
  `railumax` — plateau 142 mV all day; the Dec-05 latch remains the only sighting.

## 2026-12-08 night — P25 stress legs on the release image, a crash the harness caused (now §1 P28), and a fault-side P9 witness found unnamed since yesterday

Owner ruled (evening): **next soaks run 12 h, not 24 h** — "we learn very
little from a longer soak". Historic 24 h captures and their bounds stay as
written; the going-forward soak command is `--hours 12`.

**§1 P28 incident, filed with the full entry — this bench crashed the board
tonight, deliberately-by-accident.** A scratch stress driver (not a repo tool)
flooded the handset line at **6.7 cmd/s** (`LOG LIST` + an invalid key, its
ERRs themselves rate-limited) 3 s into a dive; `task_wdt` caught **`uart2`**
un-fed (hud running) and aborted: `Backtrace … |<-CORRUPTED`, `rst:0xc
(SW_CPU_RESET)`, ELF `fc661f8536954f94` = the release image. The fail-closed
chain is witnessed working end-to-end: solenoid high-Z, `SAFE MODE: handset
link up, ACK only; web AP offline`, continuity carried, a web storm seconds
later correctly answered 0/184 (the AP is truly off in SAFE), and `ACK` →
`OK SAFE RESTART` → `T, STANDBY`. Whether a bridge must survive line-rate
streams is a **protocol decision now in front of the owner**; attribution
is open (cut backtrace; P27 retention re-witnessed — WDT class, no dump).
Evidence: `logs/p25_stress_20261208_201944_console.log` / `_handset.log`,
storm report `logs/p25_storm_web3.log`. **Same-night follow-up:** the owner
ruled a published command-rate limit, and the rate-ladder (`logs/p28_ladder_
20261208_*`) bracketed it: **2 Hz survived, 4 Hz JAMED** after 16 commands;
the 6/8 Hz "survivals" were **VOID** — SAFE persists across port-opens and
those arms only got `ERR safe mode` replies (corrected in §1 P28). Both real
jams came 3–4 s after `DIVE START`, and commands run inline in the TWDT task,
LittleFS I/O under the store door included. Full ladder + mechanism in §1 P28's
follow-up.

**The P25 owed leg — "logskip under real dive-row contention, metered only by
24 beats" — is now widened, exit-graded, on the release image:**
- **Mid-dive session flood** (runs 4/6, `logs/p25_stress_20261208_202720_*`,
  `..._203310_*`): 150 s dives with ~150 handset `LOG LIST` grabs at 1 cmd/s
  (the plausible handset cadence) — `logskip/surfskip/contskip` maxima **0**
  on every beat (40 beats per run), `worst=` max 10 ms, no `DEFERRED`.
- **Design bounds named, not worked around:** mid-dive the store door's
  heaviest clients are **locked out by policy** — `LOG EXPORT` and
  `/dive/N.csv` refuse with `ERR export locked in dive`/`409` (decision
  2026-11-27) — and the **web AP is down during a dive by design**
  (`wifi: radio down (dive in progress)`); run 3 proved that from the client
  side: a storm launched mid-dive got 0/184 answered, refused-red by the
  tool's own teeth, while the board sat honestly dark.
- **Post-close composite (run 7, `logs/p25_run7_*console.log`,
  `logs/p25_storm_web7.log`):** 20 handset `LOG EXPORT` rounds + 8-client web
  flood + a looping `GET /surface.csv` streamer, all concurrent over a live
  console capture — web **764/768 answered, exit 0**, 76 surface streams
  completed, all 20 exports served, counters still all **0**, `worst=10 ms`.
  The 12 `HTTP 503` the streamer saw are the documented
  `export already streaming` single-slot refusals (P15 design), and the
  console's `style.css/app.js does not exist` lines are the P10 named-noise
  class — nothing counted moved.
- **Bench-PC limit, named:** the PC's Wi-Fi keeps un-associating mid-window
  (runs 4–6 storm reds: 0 answered while the board's AP was demonstrably up —
  `wifi: radio up` in the same capture; a manual re-join answered HTTP 200
  seconds later). That is the documented broken-station saga (§1 P14/P16), not
  a controller behaviour; run 7 gated its storm on a verified HTTP 200 first.
- **Still open on P25:** the gate's `drainAttempts/posted` ratio is still not
  published on the beat, so the "100 ms budget wins the first pass" number
  still has no capture behind it — this leg could bound the counters, not
  that ratio.

**§1 P9's owed fault-side witness was found already sitting in yesterday's
acceptance artifacts** (`logs/accept_20261207_172148_*`): the console's named
`rail: FIRE WITHOUT RAIL … never reached 800 mV (worst window peaked at 142
mV)`, `rmiss=3`, `railstate=1` for 4 beats, `vbat 4.05` healthy — a real
fire-miss on metal from the pack-swap settling. Cited and bounded in P9's
entry; the held-dead-rail refusal half and the low-pack margin stay owed,
and that half needs the owner's hand on the boost supply.

## 2026-12-08 late night — the command-rate limit lands (host-witnessed), and the pre-flash coredump read attributes P28 and corrects P27

Owner ruled "publish a command-rate limit" and "rate-ladder first". The ladder
and its VOID-arms correction are in §1 P28's follow-up; the bracket is
**2 Hz survived / 4 Hz jammed**, twice reproduced.

**The limit, on the tree and host-witnessed (flash follows in-session):**
`proto::CommandRateGate` — token bucket capacity **10**, sustained **3 cmd/s**,
first refusal of each 2 s answers `ERR rate limit`, later refusals silent (the
overflow-ERR shape, same reason). Wired in `uart2_task.cpp` **before**
`session().handleLine`, so an over-limit line never reaches the router, the
store door, or flash. Protocol publishes it: an "Uplink rate" row in the
physical-layer table + a rule block. Constants and provenance ride the class
comment (`uart_proto.h`). Witnesses, graded today: `test/test_rategate`
9 cases — in-spec-at-limit all-execute, burst all-execute, 4 Hz loses exactly
the excess (pinned arithmetic: 200 cmds → 159 exec), no re-execution of drops,
notice cadence (≥ 2 s spacing, re-notices, never a storm), idle cannot bank
past burst, `millis()` wrap fair, **wiring scan** asserts the gate's verdict
gates `handleLine` positionally, and the notice sentence joins to the protocol
word for word; host gate **1166/1166** across `native`+`native_o2` (1148
before + 9×2, counted today). Mutation-checked five ways (`no-refill`,
`no-burst-cap`, `unbounded-notice`, `never-refuses`, **UNWIRED** — gate removed
from the transport): all five applied=1 and reddened the suite, all restores
exit 0, source restored byte-identical (`/tmp/opencode/rategate_mutation.log`,
2026-12-08; scratch-tree log, repo keeps the record not the bytes).

**The pre-flash read (rule 7 — a pending finding sat on that partition), and
what it found.** Before flashing the new image, `read_flash 0x3f0000 0x10000`
(vendored venv, exit 0, `logs/coredump_preupload_20261208.bin`) — the
partition no longer held the foreign build's core: it held an **intact core
named to the flashed shipping image `fc661f8536954f94`**, written by the 21:14:56
P28 reproduction crash. Rebuilding `2e92077` **in this same directory** hashed
to exactly that digest (a worktree rebuild did not — see the coredump section
above), so `info_corefile` exited **0**: full stacks, and THREAD 15 names
P28's mechanism — `uart2` parked in `esp_ipc_call_and_wait`, the cross-core
flash-cache handshake, inside a LittleFS read from `DiveStore::list` (one
inline `LOG LIST` on `/dive4.bin`), session lock already held (`loopTask`
queued behind it). The 12-02/12-06 exit-1 SHA-guard refusals and the md5
chain stay as read. Full write-up: §1 P27 (corrected) and §1 P28 (attributed).

**The metal leg on the gated image — red, and informative (leg exit 1).**
Flashed (`pio run -e esp32 -t upload`, exit 0, hashes verified), then
`logs/p28_gate_20261208_221331_*`: the legal 2 Hz stream inside a dive was
untouched (all answered); the 8 Hz flood jammed `uart2` again ~5 s in, with
**zero `ERR rate limit` on the wire** — the refusal path was never reached.
The crash wrote its own coredump again and it decoded exit 0
(`logs/coredump_gated_20261208*`, ELF `63cb9d61…` = this build, same-directory
rule): identical `uart2` stack, `DiveStore::list` → LittleFS open → cross-core
handshake. Then the volume probe (`logs/p28_single_20261208_221836_*`, exit
**0**): **one `LOG LIST` at the dive edge, 3 trials, no crash.** Reading that
pair together: the crash is the **pump batch** — the drain loop processes all
backlog between the once-per-pump watchdog feeds, so at 4–8 Hz one batch
crosses 3 s — and on the gated image the jam arrived at command ~11–13,
inside the gate's **burst-10 allowance: 10 heavy commands ≈ one 3 s watchdog
budget**. The gate is correct against sustained floods; it does not retire the
crash by itself. Fix options named in §1 P28 (drain-loop `wdtfeed` between
commands — the M-1 export pattern — vs shrink burst vs move exec off the
WDT task); owner's call, no firmware touched beyond the gate pending it.
Board ACK-restored after each crash; the single-command probe left it healthy
(`st=0`).

**The owner-ruled fix, flashed, and the identical drive re-run (2026-12-08,
closes the loop):** `util::wdtFeed()` after each completed command line in
the drain loop, anchor positional on effective lines (the anchor's own first
version was mutation-weak — commenting the feed kept it green by matching the
COMMENT — caught by its own mutation run and rewritten). Re-drove the exact
red leg (`logs/p28_gate_20261208_224648_*`): **320-command `LOG LIST` flood
inside a dive — no WDT, no crash** (pre-fix image died at command ~11–13),
`worst=46` ms, `logskip/surfskip/contskip` 0, dive closed after, HB `st=0`.
The leg's remaining red (zero named refusals) exposed a bench-path fact now
worth recording next to the port rules: **the handset wire goes THROUGH the
bridge MCU** — `ttyACM1` is an ESP32-S3 relay in pipe mode, not a bare tap —
and with heavy inline digesting the parsed arrival rate at the controller
sits near the gate's ceiling, so a heavy flood can pass under the gate.
Probing the gate with cheap commands instead (`GET SP2` 8 Hz, 240 cmds/34 s,
`logs/p28_gateprobe_20261208_225748_handset.log`, probe exit 0, counts
identical across two runs minutes apart):
**14 `ERR rate limit`**, first refusal ~2–3 s in — burst-10 + 3/s refill
arithmetic — notice cadence ≈ 1/2 s, only 99 answers to 240
sent (excess dropped unexecuted, probe exit 0). Both rules metal-witnessed on
their own axis: feed retires the crash, gate retires the flood. The contract
then caught its own author: the next `hw_accept` run (exit **1**) lost one
row because **the gate refused hw_accept itself** — its protocol matrix
sends faster than the published rate, and `CAL DEPTH` came back
`ERR rate limit` (correct refusal, out-of-spec tool: the deleted verb was
never reached). `hw_accept` now carries `_UplinkPacer`, a mirror of the
published bucket (cap 10, 3/s), and the identical re-run is exit **0** with
**zero** refusals on the tool's own wire (the run captured in
`logs/accept_20261208_230738_handset.log`); both mutation directions
witnessed on metal — un-paced arm IS the
23:01 failure, paced arm the green re-run — `--selftest` exit 0 both times.

## 2026-12-09 — the first 12 h soak on the fixed image dies at 72 min: a NEW watchdog class (hogged core 0 / idle0), witnessed live, decoded live, and the soak witness itself found blind

The soak (started 2026-12-08 23:12) ran 72.7 clean minutes, then
`logs/soak_20261208_231216.log` caught it end to end: 47 `tcp_accept(): _accept
failed: pcb is NULL` lines in 4 s, `task_wdt … IDLE0 (CPU 0)` un-fed with
`tiT` running on CPU 0, `abort() was called at PC 0x400fff4c`, `reset reason:
TASK_WDT`, SAFE for the following 6.6 h (4888 `st=3` beats, counters 0, ACK
restored). Full write-up §1 P29; the M-2 idle-subscription claim falsified
(§5). Owner ruling: cut the soak, chase the dump.

* **Dump read + decode, both exit 0** (`logs/coredump_p29_20261209.bin`,
  `logs/coredump_p29_20261209_info.txt`): banner ELF `93b28eb1c3af68ea` =
  this tree's `firmware.elf` hash, no rebuild needed — retention 3/3 for the
  abort class. Stacks: `tiT` interrupted by `task_wdt_isr` (work stack
  corrupted); `async_tcp` blocked in `sys_mbox_post(tcpip_mbox)` under
  `with_tcp_core_lock` in a web-response `_ack`; all firmware tasks idle —
  the per-command feed from P28 behaved; different victim, different core.
* **The instrument gap the capture exposed:** replay of the capture graded
  `boots=1, safe_boots=2, panic_lines=0` — the crash boot consumed the
  `boots<=1` startup allowance (the startup boot predated the logger's
  port-open) and the abort class printed no Guru line — so the old clean gate
  would have exited **0** around a witnessed crash. Fixed same morning:
  `twdt_lines` (the task_wdt banner under its own name — a probe build's
  deliberate `abort()` cannot print it, so the existing probe exclusion
  survives), `safe_boots` + `twdt_lines` joined `soak_is_clean`, live console
  shout added, P10's residual exemplar moved to the banner's continuation
  line (a real line from this capture).
* **Graded 2026-12-09 (re-run to quote):** `soak_logger --selftest` **56
  fixtures exit 0** (was 54); mutations both directions with `applied=1`
  asserted — increment removed reddens the banner fixture by name, gate terms
  removed redden the gate-decision fixture by name, restore byte-identical md5
  then green (`/tmp/opencode/sl_mutA2.out`, `sl_mutB2.out`, scratch tree: the
  record, not the bytes); replay of the REAL capture:
  `soak_replay.py logs/soak_20261208_231216.log --want twdt_lines=1 --want
  safe_boots=2` exit **0**, and `--want twdt_lines=0` exit **1** — the grader
  now names this crash class and refuses the old vacuous pass.

### 2026-12-09 (later) — the P29 visibility build: `wreq=`/`wchurn=` on the beat, and a dead esp_log hook caught by its own metal witness

- **Hook v1 (esp_log vprintf) refused on metal:** driver leg
  `logs/p29_webwatch_20261209_082645_console.log` — 12 churn lines printed,
  `wchurn` stayed 0, **exit 1** (the driver also failed a wreq leg on a stale
  beat read; the freshness fix is in the driver, the fold was never wrong).
  Cause from the pinned core source: arduino core 2.17.1's `log_e` →
  `log_printf` writes UART directly, never through `esp_log_write`.
- **Hook v2 (the vendor's own config point):** `-DCONFIG_ASYNC_TCP_LOG_CUSTOM=1`
  + `-Isrc/comms` make AsyncTCP pull `src/comms/AsyncTCPLoggingCustom.h` by
  name — a shim around its log macros replicating core 2.17's
  `ARDUHAL_LOG_FORMAT(E)` bytes (helper-function variant will not compile:
  the core's color macros expand to NOTHING with colors off, they only
  survive string concatenation — measured in the build log). The churn line
  printed byte-identical before vs after (`[E][AsyncTCP.cpp:2262]
  tcp_accept(): _accept failed: pcb is NULL`).
- **Metal witness, exit 0** (`logs/p29_webwatch_20261209_084930_console.log`
  + `_drive.log`): 12 well-formed GETs → HB `wreq` 1→13; 3 rounds of 16
  half-request+RST → HB `wchurn` 0→12, matching the console's 12 precursor
  lines exactly; board `st=0` throughout. The dead-hook run above is the
  same driver's red arm.
- **Host gate 2026-12-09 (re-run to quote):** `pio test -e native -e
  native_o2` exit 0, **1178 cases** (5 new `test_webwatch` cases × 2 envs);
  `soak_logger --selftest` **57 fixtures exit 0** (web tail: a full beat
  folds `max_wreq/max_wchurn`, a pre-webwatch image era-counts and invents no
  zeros); `hb_contract` exit 0 — 43 fields, 19 reader regexes. Mutations,
  each `applied=1` asserted, reddened **by name**, restores byte-identical:
  middleware feed out, `-D` flag line deleted, shim count deleted (match
  kept), inline-literal drift, the ONE literal's wording changed. The first
  flag-deletion attempt left `-D...` as a substring of `#-D...` and the test
  correctly stayed green — mutation redone as a real deletion, then red.
- No live-connections counter (this ESPAsyncWebServer 3.12.1 fork has no
  public per-request end hook; a started-minus-ended heuristic would leak on
  mid-request RST) — a true live counter is the deferred vendor-hardening
  decision's scope, not the visibility pass's.

### 2026-12-09 — §1 P24 ruled (owner, option ii N=5): the stuck latch retires — host side landed, metal legs queued for the probe batch

- Rule: `VRAIL_STUCK_CLEAR_SAMPLES=5` (`defaults.h`, provenanced) — five
  CONSECUTIVE clean undriven sweeps retire `kStuckHigh`, any high sample
  restarts the count (same debounce shape as the latch and as `miss_`'s
  good-fire retirement); only the stuck verdict retires — over-volt stays
  per-boot, fire-miss keeps its own rule; `railumax=` keeps the peak through
  retirement so a retired latch is still nameable. Pre-dive (`predive.cpp:148`)
  unchanged: it refuses while any railState is non-zero, and now that zero can
  come back on its own.
- Witnessed host-side 2026-12-09 (re-run to quote): two new `test_battery`
  fixtures — retires at N / NOT below N / restart on a high sample / retired
  but evidence kept; and a run of clean sweeps retires stuck but leaves
  over-volt standing. N pinned as a LITERAL in the fixture (the ReplyWindow
  rule: widening the constant cannot glide the suite green). Four mutations,
  each `applied=1`, reddened by name: retire deleted, retire-after-one-sweep,
  no-restart-on-high, N moved 5→9; restores byte-identical. Gate
  `pio test -e native -e native_o2` exit 0 at **591+591**, `esp32` compiles
  clean (no upload — the 12 h soak owns the console tonight).
- **Queued metal legs** (next flash batch, after the soak closes): idle board,
  inject ≥800 mV at the rail-sense node for ≥2 sweeps → latch with
  `railumax=` jumping to the injected reading (the first latch this repo can
  witness at its inputs); remove the injection → `railstate` walks 4→0 within
  ~5 s with no reboot, pre-dive back to refusing at step 5 (no gas) not step 2.
  The 2026-12-05 sighting itself stays unexplained — its readings predate
  `railumax=`; P24 closes naming that residue.

### 2026-12-09 (evening) — the 12 h P29-visibility soak CLOSED CLEAN: first soak whose gate can see the watchdog class AND the web side

- **Window:** `logs/soak_20261209_085700.log`, started 2026-12-09 08:57 (first beat
  `smp=95` — inherits the verify-round boot ~08:55, no boot banner: the port open did
  not reset the board), logger exited itself at 12 h, final beat **20:56:56** — the
  full window. **8632 HB beats**, stdout `/tmp/opencode/soak_12h_vis.out`, counters
  `logs/soak_20261209_085700_summary.json`, graded replay record
  `logs/soak_20261209_085700_replay.out`. In the capture family
  `logs/soak_20261209_085700*` the byte sidecar member (`_capture.bin`) is 0 B:
  **0 lines arrived non-UTF-8**, nothing needed it (empty sidecar = the witness).
- **Why this soak grades differently from every earlier one:** it is the **first soak
  whose gate can see the 2026-12-09 crash class** — `twdt_lines` (the hardened
  `soak_logger` crash gate, BENCH 2026-12-09 earlier) — **and the web side** —
  `hb_webwatch_lines`/`hb_webwatch_pre_lines` + `max_wreq`/`max_wchurn` from the P29
  visibility pass. The earlier 12 h/24 h closes could not name an idle-WDT hog at
  all; a repeat of 00:24's panic inside THIS window reddens the grade by counter,
  not by luck.
- **Close grade (exit 0, 2026-12-09):** `tools/soak_replay.py
  logs/soak_20261209_085700.log --want-max max_logskip=0 --want-max max_surfskip=0
  --want-max max_contskip=0 --want twdt_lines=0 --want panic_lines=0 --want boots=0
  --want safe_boots=0 --want fatal=0 --want gap_events=0 --want-min stk_floor_min=2048
  --want-max max_railumax=799 --want-max max_worst_ms=20 --want hb_webwatch_lines=8632
  --want hb_webwatch_pre_lines=0 --want hb_surflo_lines=8632 --want
  hb_surflo_pre_lines=0` → **exit 0**. The grader's non-vacuity was re-witnessed on
  the REAL crashing capture the same evening: `soak_replay.py
  logs/soak_20261208_231216.log --want twdt_lines=0` → **exit 1** (`twdt_lines = 1,
  wanted 0`), `--want twdt_lines=1 --want safe_boots=2` → exit 0. `soak_replay`'s
  print list gained the P29-era counters this close gates on (display only — the
  grade already reached them through `new_stats()`, the shared vocabulary).
- **Counters (all re-measured 2026-12-09 21:05):** boots/safe_boots/fatal/
  panic_lines/twdt_lines/gap_events **0**; max logskip/surfskip/contskip **0**;
  max_worst_ms **6** (bound 20); stk floor **2220 B** (sensor slot, same holder all
  window, bound 2048); `railstate=0` on all 8632 beats; `max_railumax` **142 mV**
  (bound 799); rail fire/overvolt/unseen/stuck/pre-fire 0/0/0/0/0; ring fill max
  250, 0 compactions, 0 pending; heap min free **146 640 B**, board floor 146 640,
  biggest block seen down to 55 284, 0 export refusals, 0 streams cut; i2cerr 0
  (keys `{}`); vbat band **4.02–4.06 V** pack-fed the whole window.
- **P29 watch (the point of the image):** `hb_webwatch_lines` 8632,
  `hb_webwatch_pre_lines` **0** — every beat carried `wreq=`/`wchurn=` for the full
  12 h, the visibility plumbing never blinked. **max_wreq 98, max_wchurn 0**: the
  benign LAN probes reached routing and produced NO accept-failure churn all day.
  Per the §1 P29 pricing, churn alone is not a gate term (00:24's crash shape was
  churn + starvation) — but the crash class it would have caught, `twdt_lines=0`, IS
  gated, and it is clean. No coredump was owed or read: no crash happened.
- **P25 witness banked from the same window:** `surflo` min/max **260/260**,
  `hb_surflo_lines` 8632 / pre 0 — zero no-tail beats across 12 h. The
  `surflo=`-never-written bug (2026-12-07's finding) stayed dead for the whole
  window; the P25 close reuses these numbers.
- **Post-soak health:** serial beat at the close — `st=0 al=0x0000`, `smp=289526`
  (strictly continuous from the soak's last beat: no reboot inside the window),
  HTTP `/` 200.
- **What this does NOT prove:** 12 h of benign traffic not reproducing the P29 crash
  says nothing about the dying-client shape — that leg needs `web_storm`-class abuse
  on demand, and the vendor-hardening-vs-accept-SAFE call stays an open owner
  decision (§1 P29). The window grades the ABSENCE of the class, not its cure.

### 2026-12-10 — §1 P29 RULED (owner): depth-hold closes mid-dive, surface SAFE priced, hardening limited to config points — the (a) audit and why it adds no flag

- **Ruling** (all four points in §1 P29's entry): (1) mid-dive exposure accepted as
  closed by the wifi depth-hold — radio off past `WIFI_OFF_DEPTH=2.0 m`
  (`settings.cpp:92-94` defaults: OFF 2.0 / ON 1.0 / `WIFI_IDLE_MIN=10`), owner
  observed the behaviour from their side; (2) the surface residual — reboot into SAFE,
  ACK to clear — accepted as priced, not hardened away; (3) hardening scope = config
  points only; (4) the storm-at-scale attempt joins the next bench batch.
- **The (a) audit (source-reading, dated; no board touched):** every `CONFIG_ASYNC_TCP_*`
  the pinned `AsyncTCP 3.6.1` exposes is `#ifndef`-guarded and three are already set
  with provenance in `platformio.ini` (`RUNNING_CORE=0` layout law, `STACK_SIZE=8192`
  for export-path stacks, `MAX_ACK_TIME=30000` because the 5 s default CLOSED bench-link
  sockets — a witnessed fix, re-tightening it would reopen an old finding). The two
  config points that would reach the witnessed chain do not exist at this layer:
  `ASYNCTCP_LISTEN_BACKLOG=5` is a bare `#define` in `AsyncTCP.cpp:179` (patching =
  option (b), declined), and the tcpip mailbox is compiled into the core's prebuilt
  lwIP binary — no `-D` reaches it on arduino 2.17.1. Pin check (web, 2026-12-10):
  `3.6.1` IS the newest release (tag 2026-11-14) and carries the null-pcb accept abort
  since 3.3.5 — the very line the crash printed. Softap `max_connection` cap considered,
  refused: one live client + ~4 connects/s was the crash shape, so a station cap is a
  placebo. **Net: no flag added — every reachable flag either doesn't reach the chain
  or re-opens a witnessed fix.**
- **Next bench batch now carries three legs** (console free): P24 injection latch +
  retirement metal legs, P25 cycleprobe `surf:post` re-measure + `drainAttempts/posted`
  publish, and the P29 storm-at-scale attempt (`web_storm` × half-request/RST shapes —
  does the 3 s hog class summon at all?). P29 closes naming its residues after that leg.

### 2026-12-10 (bench batch) — one flash, three legs closed on metal: P24 latch+retirement witnessed, P25 ratio published and bounded, P29 class chased at 50× churn

Ports named first (`tools/port_id.py --listen`: `ttyUSB0` console, `ttyACM1` handset
link LIVE); all console witnessing through one owner at a time.

- **§1 P24 CLOSED — the latch forced at its inputs, and the ruling (ii) retirement walked
  on metal.** Idle board, injected **~850 mV at the GPIO39 sense node** (inside the
  800–1255 mV stuck band, computed from `defaults.h` that morning — over-volt at 1255 mV
  pin would have tested the wrong verdict): console `the node has sat above 800 mV with
  NOTHING commanded for 2 samples` at 09:10:23, beats `railstate 0→4`, **`railumax=`
  jumped 142 → 843 → 856** — the first latch this repo ever witnessed at its own inputs.
  Removed ~09:10:35 → **`railstate` 4→0 within 5 s, no reboot** — the first metal witness
  of `VRAIL_STUCK_CLEAR_SAMPLES=5`. The evidence rode the retirement: every later beat
  still reads `railumax=856`. `CHECK` before, mid-latch and after: fire witness 3/3
  windows every time, refusal stays step 5 (no gas) — per the D4(i) law
  (`predive.cpp` tolerates code 4; see the §5 correction). Capture
  `logs/p24_metal_20261210_console.log`. Named residue: the 2026-12-05 sighting stays
  forever unexplained — its readings predate `railumax=`.
- **§1 P25 CLOSED — ratio half published as HB `surfpost=`/`surfdrain=` and bounded on
  metal.** Firmware: two counters on the beat (append-only, after `wreq=`/`wchurn=`);
  `soak_logger` gained the era-split fold (`surfpost=9 surfdrain=11` fixture arm + a
  no-tail era arm that must invent nothing); `hb_contract` grades **45 fields / 20
  regexes exit 0**; mutations on the fold reddened (wrong-regex arm dies loudly with
  IndexError exit 1 — recorded as a crash, not a named fail; era and swapped-maxima arms
  fail by name; hb_contract's renamed-regex arm names `surfpost/surfdrain` as unfolded),
  restores byte-identical; host gate 591+591 exit 0. Metal on the `esp32_cycleprobe`
  image (ELF `890ecd656b91c630`, capture `logs/p25_probe2_20261210_console.log`,
  `bench_cycleprobe.py --expect-split` **exit 0**, 14 checks 0 failures: spans n=12
  max=148 ms equal to HB's worst= max, 7 foreign store brackets refused off the control
  task, unattributed total 0 ms): **idle verdict post (pre-dive FAIL, `record 515 id 16`)
  → `surfpost=1 surfdrain=1` — the 100 ms budget wins the first pass at idle**;
  **dive-end edge (`record 516 id 17`, post during the dive-file close) → +1 post,
  +5 drain attempts** — BUSY backoff against the close's store work, landed anyway,
  `surfskip=0` both arms. So the claim is now bounded, not assumed: first-pass at idle,
  retries at the dive edge, no loss in either. Shipping image re-flashed (ELF
  `f4c9813a16095da6`) and the fields confirmed on the first beat.
- **§1 P29's chased leg — the class is NOT summonable at tried intensities.** Two
  `web_storm` runs with the console watched, both **exit 0**: (1) 24 clients + 8 half-open
  dying clients, 120 s — 1926 attempted / 1756 answered, `wreq` walked to 1691,
  **`wchurn` 884**, max `worst=` 7 ms, answered-again in 0.1 s; (2) escalated 24 + 24
  half-open, 180 s — **`wreq` 4151, `wchurn` 2361** (≈50× the 47-line burst that preceded
  the 00:24 crash), zero `task_wdt`/Guru/abort/rst-class lines in either capture, board
  after: `st=0`, heap floor 66 KB during storm, recovered 0.1 s. Captures
  `logs/p29_storm_20261210`, `logs/p29_storm2_20261210`. What it settles: the precursor
  itself fired at scale — **884 and 1 483 `pcb is NULL` lines** — and no starvation
  followed in either capture, so precursor-at-50×-scale is NOT sufficient for the class;
  what it does NOT settle is why the pcb went NULL and what tiT executed for 3 s — P29 closes
  naming those residues plus the client's identity and the failed summons.
- **Batch-wide re-measures (re-run to quote):** host gate `pio test -e native -e
  native_o2` 591+591 exit 0; `soak_logger --selftest` 57 fixtures exit 0 (ratio arms
  inside existing fixtures); `hb_contract` 45 fields / 20 regexes exit 0;
  `bench_cycleprobe --expect-split` exit 0 on the real probe capture.

### 2026-12-10 (second sitting) — one pull of the boost input closes P9's held-dead-rail half and P20's FIRE-fault half, and witnesses the fire-miss retirement on the way

Same day, same board (shipping image `f4c9813a16095da6`), console watched by a single
owner (`/tmp/opencode/p24_bench.py watch`, capture `logs/p9_deadrail_20261210_console.log`);
handset wire on `ttyACM1`. The port-open reset from the watcher opens the boot clean
(`railstate=0`), which is what lets the sequence walk from a known state.

- **Control (10:36):** `CHECK` → fire witness `3 pulse(s) delivered, 3 rail drive
  window(s) witnessed, 0 short of the pull-in line, 0 never sampled`, refusal step 5
  (no gas), `surface: record 517 id 16 value 5`. Rail alive: `rmax` peak 869 mV.
- **Arm 1 — the miss, boost input pulled (10:43):** named console sentence `rail: FIRE
  WITHOUT RAIL. The gate was high and the node never reached 800 mV (worst window peaked
  at 142 mV; 1 of 7 windows failed). Check the boost, the relay…`; fire witness `3
  pulse(s) delivered, 3 rail drive window(s) witnessed, 3 short of the pull-in line, 0
  never sampled`; **`pre-dive: FAIL step 2: coil rail stayed below its pull-in line
  while the valve was driven`** — the `railFault_=1` string from `predive.h:221`, carried
  on the solenoid/FIRE address. HB: `railstate=1`, `rmiss` 0→3, `rmax=142`.
- **Arm 2 — the held state (10:45):** second `CHECK` with the rail still dead: same
  refusal, `rmiss` 3→6, `surface: record 519 id 16 value 2`.
- **The wire half, on demand:** `GET PRE` mid-fault → **`PRE,2,2,3,0,0,0,0`** — the
  solenoid field reads 3 (fail), downstream fields 0 (never reached), `passed=0`; the
  board answers only when polled (contract §8), which this leg witnesses directly.
- **Recovery and the retirement law (10:49–10:53):** boost reconnected at 10:47:47.
  First healthy `CHECK` (10:49:24) drives 3/3 windows good (`0 short`, `rmax` back to
  857–858, `rmiss` stays 6 — no new miss) yet **still refuses step 2**: the gate reads
  the *held* `railstate=1` at entry, and `VRAIL_FIRE_CLEAR_FIRES=5` needs five
  consecutive good windows. The next `CHECK` (10:52:22) retires the miss **inside the
  check** — the 5th good window clears `rail.h`'s `miss_` before the step's arithmetic
  judges — FIRE passes, and the refusal walks back to step 5 (no gas): HB `railstate=0`,
  `surface: record 521 id 16 value 5`. One more `CHECK` (10:53:49) reproduces the
  baseline (`3/3 witnessed, 0 short`, step 5, record 522 value 5). `GET PRE` recovered:
  **`PRE,2,2,2,2,2,0,3`** — solenoid field back to 2 (pass), the failing verdict now
  sitting on the inject field. No reboot, no ACK, no human clearing: the fire-miss
  refusal is self-retiring, the same debounce philosophy as P24's ruling (ii).
- **The three-transport join, in one capture:** `/surface.csv` (reachable — the bench's
  AP works, correcting P20's stale "cannot reach" clause) rows
  `R,518…pre_dive_fail,2` `R,519…2` `R,520…2` `R,521…5` `R,522…5` agree with the
  console's `surface: record … value …` lines and with the `PRE,` fields: while the rail
  was dead the failed-step ADDRESS is 2 (solenoid/FIRE); after recovery it is 5
  (inject). Field-per-step status vs record-address rule witnessed on metal, both sides.
- **What it settles:** §1 P9's owed **held-dead-rail half** — a whole deliberate check
  against a dead boost refuses with the named sentence and holds while held — and §1
  P20's owed item 2 (FIRE's fault side on a real coil: the sim shape
  `test_predive_refuses_a_dead_boost` now has its metal twin). Bonus law: the refusal
  ages out at 5 good windows, so a transient boost fault announces and self-clears
  without touching the boot. What it does NOT settle: P9's **low-pack margin** leg and
  the 2026-12-07 17:21 miss attribution (boost re-energising neighbourhood, named
  unproven); P20's **INJECT PASS side** (gas rig) and the old-six-field-client read.
- **RULING 2026-12-10 (owner): P9 CLOSED** — "bench and coil behaves as expected. No
  further testing needed." The low-pack margin sweep and the 2026-12-07 17:21
  attribution leg are **waived, not run**. The REVIEW P9 close names what that leaves
  unproven (the 800 mV line's margin at low pack, the 17:21 miss, the sag's shape at
  the pack terminals) and transfers those questions to §1 P30 — moved, not dropped.
- **Expected-step correction, marked per §0:** P9's re-point said this check "must
  refuse the BATTERY step"; the metal refuses at **step 2 (solenoid/FIRE)** and the
  BATTERY step is never reached — the sequence stops at the first failing step, which is
  the split's own rule (P20). The quoted refusal STRING was right; the step NAME was not.

### 2026-12-10 (bench) — P1's load leg closes the item, reddens its own grader first, and opens §1 P30

Single-cell pack, DMM across the board's pack input pads (`--probe input`), image
tag `ship-f4c9813a`; points in `logs/vbat_points.jsonl`, windows
`logs/vbat_meter_20261210_*console.log`. The part C3-c waited on since 2026-11-30
(a ~10 Ω power resistor) is on the bench; it dissipates ~1.26 W at 3.55 V and runs
hot — handle with care, short duty, and it is probably underrated for that.

- **idle** (meter 3.81): all seven rows **exit 0** — node still (6 beats ≤ 0.05 V of
  median), HB optimistic by the declared residue, marker and alarm follow the meter.
- **valve-pulse load** (120 s window, a `CHECK` fired inside it — the window's own
  log carries `pre-dive fire: 3 pulse(s) delivered…`, so the load state is witnessed
  by the same file that grades it): meter during clicks **≈2.90 V, unsteady** (the
  owner's own words: "difficult to get a steady read" — itself a datum); HB median
  **4.03**, beats spread 4.00/3.96/3.89 — the bursts sometimes catch the sag, never
  fully; **0 of 26 beats carry the battery bit**. Marker and alarm rows red in both
  grading frames. A first attempt at this point (before the state mechanism was
  verified) graded red on an idle window paired with a transient meter value —
  withdrawn as vacuous: the tool's `pulses=`/`sol=` readings showed no valve
  activity in it at all. Split-out as **§1 P30**; not a P1 residue.
- **sustained load** (resistor clipped, meter 3.55): first 60 s window straddled the
  clip (beats 4.03→3.66 as the load came and went, and the load itself cut short on
  heat) — stillness row red by right. Re-run, 30 s: **12 steady beats 3.80/3.81,
  spread 0.01**, meter 3.55 → the agreement row **PASS** (residue ≤ 0.02 V):
  **HB tracks a sustained load within the declared optimism**. The marker/alarm rows
  were still red — and that was the **grader's fault**, see below. Owner ruled the
  partial-window witness settled; the point stands without a re-run (`loaded-res10-clean`).
- **Grader finding (instrument culture working): `hw_accept`'s band verdict compared
  the raw meter against the reported-frame band.** A true 3.55 V was demanded to
  assert `batlow`, but the shipped floor 3.65 = true 3.40 + declared 0.25 optimism —
  the design says a true 3.55 V is not low. The branch had never run: no 2026-11-30
  point went below-band in raw frame. Fixed — the meter's truth enters the band
  through the declared correction (`pred = meter + optimism`) — with three fixtures
  (in-band loaded point green end to end; a true 3.10 V demanded and green when the
  marker speaks; a silent board at that true voltage reddens marker AND alarm rows)
  and three mutations reddened by name — raw-frame restore, sign flip, hiding a real
  crossing — restores `cmp`/md5 byte-identical. Today `hw_accept.py --selftest`
  **375 checks, exit 0** (re-measure, don't quote).
- **What settles:** C3-c's battery row — idle and sustained loads agree with the
  meter within the declared optimism; the pulse-load point has no steady meter
  reading by nature, is named in P30, and is not hidden in a PASS. The 0.25 V the
  floor absorbs is no longer idle-only: it is metered under a sustained load too.
- **Bench state:** this pack is soft (3.81 rest, ~2.90 clicks, further drained by the
  leg) — the owner should not trust it for margin work; it may make P9's owed
  low-pack-margin leg easier to reach honestly.

### 2026-12-10 (bench) — §1 P19's last owed half: a planted sub-floor air point meets the shipping belief rule, three boots, all exit 0

The owed item since 2026-12-04 was one sentence: a stored air record whose fitted-cell
raws sit under `CELL_AIR_MIN_COUNTS` must be **rejected at boot**, in words, and not
re-seeded. Nothing on the wire can produce such a record — `CAL AIR` refuses to *write*
one, and the shipped settings registry (`src/comms/settings.cpp`, `kTable`, **36 keys**)
has no air-count key, so the leg needs a seed. That is what the owner chose.

- **The seed is a bench-probe env, not a firmware default:** `pio run -e esp32_airfloorseed
  -t upload` compiles `-DBENCH_AIRFLOOR_SEED=640` and the block in `src/main.cpp` (before
  `loadStoredAirCal()`) writes raw 640 × 3 cells, mask `0b111`, `airBar` 1.013 — positive,
  finite, valid reference, so **FLOOR** must be the verdict and neither RANGE (corrupt) nor
  MASK (nothing covered) may outrank it. The value lives in `platformio.ini` only;
  `defaults.h` untouched. Both directions checked on the images: the marker string appears
  **0** times in the `esp32` ELF, once in `esp32_airfloorseed`.
- **Instrument:** `tools/bench_airfloor_seed.py` — cold-boots through RTS→EN, watches the
  console, drives the handset bridge, and grades. Seeded mode 16 rows, clean mode 6 rows,
  clean+`--want-loaded` 8 rows.
  `~/.platformio/penv/bin/python tools/bench_airfloor_seed.py logs/<log> --mode seeded`
- **Boot 1, seeded** (`logs/airfloor_seed_20261210.log`, **exit 0**):
  `cal air: BENCH SEED WRITTEN to flash — 640 counts on all three cells, mask 007 (the floor
  is 1152 counts)` → `cal air: point on flash rejected: a fitted cell's air raw is under the
  air floor (cells 007, worst 640 counts, floor 1152, mask 007)  — factory slope until
  CAL AIR`. Rows graded on numbers and order: the refusal's worst **is** the planted 640; the
  floor it quotes **is** the shipped 1152; the point is not applied — `GET CALAIR` answers
  `CALAIR,0,0,0,0,0,0,0,0` and the boot status line carries `[CELLS UNCALIBRATED: run CAL
  AIR]`; the consequence lands on both transports — console `cal o2: REFUSED at arm - no air
  point this power-up (run CAL AIR)` and wire `CALO2,4` (`CALO2_NOAIR`), with no `CALO2,1`
  anywhere; and the seed line precedes the refusal that reads it back, which came before any
  ask. One boot marker, 13 HB beats, no abort.
- **Boot 2, un-seeded** (shipping image back on, `logs/airfloor_unseed_20261210.log`, **exit
  0**): no seed marker, `cal air: no point on flash`, `CALAIR,0`. The planted record is gone.
- **Boot 3, restored** (`logs/airfloor_restore_20261210.log`, **exit 0**): `CAL AIR` →
  `OK raw cell0=1481 cell1=1471 cell2=1476  worst spread 15 (12 samples)` → saved → a cold
  boot reloads **those** counts, console raws == wire raws cell for cell, all above the
  floor. The leg leaves the bench calibrated; the seed never reached a dive image (AGENTS
  rule 5: probe env committed, seed value never in defaults, clean boots run and recorded).
- **Mid-dive refusal of the destructive verb, witnessed while the board was in hand** (P19's
  residual (c)): `DIVE START` → `CAL AIR CLEAR` → **`ERR cal locked in dive`**, and
  `GET CALAIR` immediately before and after carries the **same** point
  (`CALAIR,10,…,1481,1471,1476`) — a refusal, not a receipt printed over a completed erase.
- **What the wire cannot see (named, not patched):** a boot that *rejected* a record and a
  boot that has *no* record both answer `CALAIR,0` with a zeroed payload. The console
  separates them in words; the wire has no code for "a point exists and this boot refused
  it". Ranked as a nice-to-have for the owner, not changed here.
- **Instrument fixes the leg forced on the same day:** the tool's first live run died in its
  own handset drain (`UnboundLocalError`), its chunk reader chopped boot lines
  (`c`, `contin`, `schema: 36`) so it was replaced with `in_waiting` + `readline()`, and the
  probe's marker printed the floor as **1151** (int truncation) where the refusal prints
  **1152** — the marker now goes through `numfmt` like the refusal does, so one witness
  cannot carry two floors.
- **Grader battery:** `bench_airfloor_seed.py --selftest` **15 rows, exit 0**; six
  weakenings reddened it (any `CALAIR` code accepted as "not applied"; refusal numbers no
  longer compared to the planted seed; clean mode stops demanding no seed marker; the
  boot-before-ask order test dropped; the write-before-read order test dropped; the
  restored-point floor margin dropped), restores `md5` byte-identical. Note honestly kept:
  the **first** battery missed the ordering row — MUT-D passed — so two ordering fixtures
  were added before the battery was trusted.
- **Re-measure, don't quote:** `pio test -e native -e native_o2` **591 + 591 exit 0** this
  sitting; `bench_airfloor_seed.py --selftest` **15 rows exit 0**.
- **What it does NOT settle:** P19's (b) `clearAirPoint()` read-back is still not
  host-compiled (`cal_store.cpp` needs `Preferences`) and rests on the post-discard cold
  boots, and (d) a router-only regression in a `CALAIR`/`CALO2` code number still reddens
  only `test_uartlink`. And no fault has ever written a sub-floor record on this bench: the
  FLOOR sentence is witnessed against a planted record, not against a naturally corrupt one.

### 2026-12-10 (bench) — P21's last residual closes: the frame trace names the DEEPEST
### CALLEE, and the vendor frames below it are printed as an unattributed gap, not hidden

- **What landed:** the `esp32_bootstack` probe grew a frame trace — `BOOTSTACK_DEEP(tag)`
  call sites inside the three tagged branches (`aircal:gate-print`, `aircal:save-call` →
  `aircal:store-put` in `cal_store.cpp`, `predive:record-post`, `predive:console-print`),
  the shared chokepoint `numfmt:render`, the entry decomposition sites
  (`probe:anchor` / `boot:entry-0` / `boot:wdt-add`), and a pure tracker
  (`bootstack::deepStep` in `bootstack.h`) that the host tests call instead of copying.
  A line prints whenever the deepest marked site moves OR a site is sampled while the
  watermark floor is at its lowest (the **doorway** — the site that was on the stack when
  the machine got deepest). Frame scale = bytes below an anchor frame in `begin()`,
  cross-checked against `alloc − watermark`; the vendor option was checked with
  `nm --defined-only` on the core's `libfreertos.a` (only the watermark is compiled), so
  no vendor ask for a task's allocation exists here.
- **Both images, both directions:** `pio run -e esp32 -e esp32_bootstack` SUCCESS;
  `strings firmware.elf | grep -cE "BOOTSTACK-DEEP|anchor_src"` → **0** on the shipping
  ELF, **2** on the probe ELF. The probe never reaches a dive image.
- **Metal, two boots, one leg** (`bench_bootstack.py --commands --seconds 115`: CAL AIR
  inside the warm-up gate at t≈8 s, CHECK before calibration at t=12 s, CAL AIR after the
  gate at t≈40 s, CHECK again): `logs/bootstack_frame2_20261210.log`,
  `logs/bootstack_frame3_20261210.log` — **19 checks, 0 failures, exit 0 on each**, and
  re-verified today by `--replay` on both (exit 0, same 19/0). Identical frame answer boot
  to boot: entry chain **1040 B** used before any repo code (banner `anchor_join`), the
  watchdog registration adds **0 B** (2364→2364 / 2496→2496), floor **2896 used / 3248
  free**, doorway **`numfmt:render`** (own frame used=368 B, sampled at floor_used=2896 B),
  **2528 B below it unattributed** — Arduino `Print` + newlib vfprintf, code this tree
  does not instrument. `deepskip=947 / 940` other-task samples dropped (the scale belongs
  to control alone). The 2026-12-04 "flash path is the deep end" memory is corrected on
  measurement: the CAL AIR NVS save ran in the same leg and never reached the floor.
- **Mutation batteries, both directions, `applied=` asserted, restores byte-identical:**
  five weakenings of `deepStep` reddened the host gate (drop the `used<0` guard; widen
  `gap<0`; `used >= d.usedAt` so ties steal; `alloc * 4` past-allocation tolerance;
  remove the doorway update), and deleting any `BOOTSTACK_DEEP` site from `main.cpp`
  reddens the site-presence case. `bench_bootstack --selftest` **39 rows exit 0**; eight
  grader weakenings each reddened it (anchor accepted anywhere non-zero; entry ordering
  dropped; row 9 relaxed to any deep line; tag-vocabulary check dropped; impossible-line
  and self-coherence rows neutered; doorway/floor join widened to 99999; the
  beat-vs-named doorway tie preference removed), restores md5-identical.
- **Re-measure, don't quote:** `pio test -e native -e native_o2` **596 + 596 = 1192 exit
  0** this sitting; `bench_bootstack.py --selftest` **39 rows exit 0**; both metal logs
  replay **19/0 exit 0**.
- **Board state after the leg:** shipping image reflashed (`-e esp32`), STANDBY on the
  bridge, air point intact (`CALAIR` raws 1480/1470/1474 — the bench point, not a leg
  rewrite); ports free.
- **What it does NOT settle:** the 2528 B under the doorway stays unattributed (no site
  can be marked inside vendor code); the *unrun*-branch question (fault paths, dive-time
  web off, web-on mid-dive traffic) is still open — the probe only sees what ran; and the
  probe's own banner print is itself an instance of the print path it measures (visible
  as the 1040→2268/2496 anchor step in the table, not smoothed away).

### 2026-12-10 (bench) — P20's last bench half closes: the OLD six-field client, built
### from git, pointed at the live board

- **What landed:** `tools/legacy_pre_read.py`. It does not re-implement the old parser —
  it checks `abc5a76:handset/handset_link.h` (last handset-lib revision before the
  sequence split) out of git, **pins the blob**
  (`c064af85eb946ffa8ffdd0cdc54799acc2a41664`; a moved "old" refuses the run), compiles
  it with g++ into a native client that calls the old `hs::parsePre` verbatim, feeds it
  the live `PRE,` answers off the handset bridge around a CHECK, and grades 7 rows on
  exit code.
- **Metal:** `logs/legacy_pre_20261210.log` — **7 checks 0 failures, exit 0**;
  `--replay` re-grades the capture green. 12 live PRE lines, verdict line
  `PRE,2,2,2,2,2,0,3`: the old grammar ACCEPTS the 8-token line (old `split()` caps at
  7 fields and returns 7, so `7 < 7` is false — the append cannot make the old parse
  fail), reads `passed`=0 and steps `2,2,2,2,2` identical to the current contract's
  parse of the same bytes, and never needs `inject=3` to get the verdict right. The
  bench's known open-loop FAIL shape is what the old client saw — verdict and step
  positions correct.
- **Mutation battery:** eight grader weakenings each reddened `--selftest` (**17 rows
  clean, exit 0**), `applied=` asserted, restore md5-identical: row 1 accepts an empty
  capture; the blob pin relaxed to "any header"; the REJECT row neutered; the
  passed-join and steps-join filters neutered; the verdict agreement neutered; the
  appended-tail row neutered; the no-OLDC-records fallback neutered. The fixtures that
  give those rows teeth: an OLDC REJECT on a live line, a step-position disagreement, an
  old-shape (7-token) verdict that cannot claim the tail row, a different-blob capture.
  One honest correction on the way: the FIRST battery's fixture asserted the old parser
  rejects an empty field on a 7-token line — it does not (strtol gives 0); the fixture
  now states that old leniency out loud instead of flattering it.
- **Re-measure, don't quote:** `legacy_pre_read --selftest` **17 rows exit 0**; the
  metal log replays **7/0 exit 0**.
- **What it does NOT settle:** a *physical* handset built from pre-split sources — the
  witness is the shipped library's parser compiled native, not a C6 sketch; and P20's
  remaining owed half (INJECT's PASS side) waits for the gas rig with P5/P7.

## C3-d — mechanical inhibit (zero firmware cooperation)
- [ ] Actuate the inline manual O₂ inhibit with the board injecting:
      solenoid LED and `pulses=` keep counting, loop ppO₂ falls — the
      diver's bailout must work identically with the firmware brain-dead.
- [ ] Solenoid driver fails **closed**: signal lead unplugged → no O₂.

## M2/M3 bench sequence (once control firmware is flashed)

1. `CHECK` → `PRE,` steps pass, `AUTO` unlocks (a cold boot refuses it).
2. `TEST CELLS` on the jar → masks `007` with three live cells.
3. `CAL AIR` in air; `CAL O2` two-step on the bench jar at `CAL_O2_FI`.
   *Done 2026-11-23, firmware `m2-depth-detect`+cal air:* first bench CAL
   AIR — the command had been acknowledged by the router but nothing in the
   firmware consumed it; the sampler (`cal::AirCal`, 1 Hz × 12, spread-limited
   *as it was then* — the stability rule was rewritten on 2026-11-26 to judge
   each cell against its own trend, see §3 of `docs/HANDSET_PROTOCOL.md`)
   closed the gap. Result recorded: raw cell0=1503 cell1=1506 cell2=1511
   counts, worst spread 12 (band 40), vote then 0.210–0.212 = true air.
   Refused before warmup (30 s as shipped since 2026-12-03); the air point is volatile by design —
   CAL AIR belongs to every dive session, and CAL O2 (slope) comes later.
4. Descend the jar: SP bands cross at the right depths (±0.2 m),
   CellProof arms >`CELLPROOF_DEPTH` and passes with honest cells.
5. Fault drills the sim already proves the firmware should survive:
   disconnect one cell (drift exclusion), yank I2C mid-dive (injection
   stops, no reset), stick the valve (stuck-open alarm, duty cap).
