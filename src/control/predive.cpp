#include "predive.h"

#include <cmath>

namespace predive {

void Sequencer::reset() {
    for (int i = 0; i < S_COUNT; ++i) st_[i] = PENDING;
    current_ = kOrder[0];
    state_ = 0;
    airStable_ = 0;
    fireReported_ = false;
    firePulses_ = fireWindows_ = fireMisses_ = fireBlind_ = 0;
    fireFault_ = 0;
    fireUnwitnessed_ = false;
    injReported_ = false;
    injOk_ = false;
    depthSilentSinceMs_ = 0;
    depthSilent_ = false;
    depthGraceExpired_ = false;
    railFault_ = 0;
}

void Sequencer::start(uint32_t nowMs) {
    reset();
    state_ = 1;
    warmStart_ = nowMs;
    st_[S_WARMUP] = RUNNING;
}

// The schedule, not the enum: `done + 1` used to be the order, and it is now a
// lookup in kOrder so a step can run in a different place without moving its
// number. S_COUNT is small and this runs once per step, so the scan costs
// nothing and stays branch-light on purpose: an unknown `done` must not walk off
// the table.
void Sequencer::advance(Step done) {
    st_[done] = PASS;
    for (int i = 0; i < S_COUNT; ++i) {
        if (kOrder[i] != done) continue;
        if (i + 1 < S_COUNT) {
            current_ = kOrder[i + 1];
            st_[current_] = RUNNING;
        } else {
            state_ = 2;  // all passed
        }
        return;
    }
    // Unreachable: every step the machine can be sitting on is in kOrder. If it
    // ever is reached, do NOT claim "all passed" on a sequence whose schedule this
    // code cannot read — leave the run neither passed nor failed.
}

void Sequencer::fail(Step s) {
    st_[s] = FAIL;
    state_ = 3;
}

void Sequencer::reportFireTest(uint16_t pulsesDelivered, uint16_t windowsJudged,
                               uint16_t windowsMissed, uint16_t windowsBlind) {
    if (state_ != 1 || current_ != S_SOLENOID) return;  // ignore out of turn
    fireReported_ = true;
    firePulses_ = pulsesDelivered;
    fireWindows_ = windowsJudged;
    fireMisses_ = windowsMissed;
    fireBlind_ = windowsBlind;
}

void Sequencer::reportInjectTest(bool riseOk, uint32_t) {
    if (state_ != 1 || current_ != S_INJECT) return;  // ignore out of turn
    injReported_ = true;
    injOk_ = riseOk;
}

void Sequencer::update(const Inputs& in, uint32_t nowMs) {
    if (state_ != 1) return;

    switch (current_) {
        case S_WARMUP:  // AUDIT: pure elapsed time, no sensor input at all.
            if (nowMs - warmStart_ >= cfg_.warmupMs) advance(S_WARMUP);
            break;

        case S_AIR: {
            // AUDIT (grace window): S_AIR consumes cells + presentMask only — no
            // depth, no pressure — so a bad depth cycle cannot condemn it. It also
            // has no failure path at all: it waits for the cells to settle, which
            // is the opposite hazard (patience owned by the operator/handset, not a
            // single-cycle verdict). Deliberately unchanged by this fix: the one
            // place this step does react to a single bad cycle is airStable_ going
            // back to zero, which costs patience, never a verdict.
            bool ok = true;
            int present = 0;
            const float tol = cfg_.airTargetBar * cfg_.airTolPct / 100.0f;
            for (int i = 0; i < 3; ++i) {
                if (!(in.presentMask & (1u << i))) continue;
                present++;
                if (std::fabs(in.cells[i] - cfg_.airTargetBar) > tol) ok = false;
            }
            if (present < 2) ok = false; // need at least two cells to trust air
            if (ok) {
                if (++airStable_ >= cfg_.airStableSamples) advance(S_AIR);
            } else {
                airStable_ = 0;
            }
            // air check does not instant-fail; it waits until timeout-ish is
            // decided by the operator/handset (cells may still be warming).
            break;
        }

        case S_SOLENOID:
            // THE FIRE STEP. The control loop drives the valve cfg_.firePulses
            // times and hands back what actually happened (reportFireTest); this
            // is where the rule lives.
            //
            // AUDIT (grace window): the evidence is pulses + rail counters + the
            // rail verdict code — nothing depth-derived — so a bad depth cycle
            // cannot condemn it. It cannot hang either: the loop's runner is
            // bounded by cfg_.fireTimeoutMs and reports once, whatever happened.
            //
            // Two halves, and the 2026-12-04 bench finding is exactly why they are
            // named separately (BENCH.md): this step used to inherit cal::PulseTest's
            // ppO2-rise verdict, so an open loop that vents the bolus FAILED the
            // pre-dive with `pulses=3 rfires=3 rmiss=0 rmax=924 mV` — the valve
            // fired and got its volts, and the machine said the check failed. The
            // gas half now belongs to S_INJECT. What is asked here:
            //   1. the valve actually moved (pulses > 0), and
            //   2. on a sensed build, the rail's own witness accounts for every
            //      pulse: windows judged == pulses, no misses, no blind drives,
            //      and the standing rail verdict is clean.
            // On a VRAIL_SENSE=0 build, 2 cannot be asked at all: the step passes
            // on 1 and fireUnwitnessed() says the electrical half is unwitnessed,
            // which the console prints. A PASS that quietly means "unmeasured" is
            // the failure mode P9 was.
            if (fireReported_) {
                fireReported_ = false;
                if (firePulses_ == 0) {
                    fireFault_ = 1;
                    fail(S_SOLENOID);
                    break;
                }
                if (cfg_.vrailSensed) {
                    // The standing verdict first: it names the specific fault
                    // (never sensed / never pulled in / over rating / stuck high)
                    // and it fails closed on an input that has produced no
                    // reading. A missed window is caught here too, and again by
                    // the arithmetic below — if the verdict is ever retired by a
                    // good run (rail.h VRAIL_FIRE_CLEAR_FIRES), the counters still
                    // hold the miss.
                    // §1 P24 option (i) — owner's decision pending on this patch. The
                    // stuck-high code (4) is a WRITE-ONCE latch on a cause nobody has
                    // witnessed: the two >=800 mV undriven reads that ever latched it on
                    // this bench were never published, and both separating legs reddened
                    // on 2026-12-05 (idle: railstate=0 in 72 beats; post-drive decay:
                    // zero >=800 mV reads in 727+740 sweeps). Refusing on the history
                    // code here means two unexplained samples lock pre-dive for the rest
                    // of a boot. The live witness below stays whole: fireWindows_/
                    // fireMisses_/fireBlind_ still have to account for every pulse, and
                    // a rail standing high NOW under command produces a short or missed
                    // window — which is exactly what the arithmetic catches. What this
                    // does NOT fix, said plainly: if a real standing rail exists at
                    // pre-dive time and the fire test somehow closes under it, the
                    // refusal goes with it. Codes 1/2/3 keep refusing unchanged, which
                    // is what hw_accept grades.
                    if (in.railState != 0 && in.railState != 4) {
                        railFault_ = in.railState;
                        fail(S_SOLENOID);
                        break;
                    }
                    if (fireWindows_ != firePulses_ || fireMisses_ != 0 || fireBlind_ != 0) {
                        fireFault_ = 2;
                        fail(S_SOLENOID);
                        break;
                    }
                    advance(S_SOLENOID);
                    break;
                }
                fireUnwitnessed_ = true;
                advance(S_SOLENOID);
                break;
            }
            break;

        case S_DEPTH:
            // Two questions, in this order: is there a depth at all, and is it
            // the surface.
            //
            // An unmeasured depth is never believed — that was finding C1 /
            // review H3, where the 0.0 m fabricated for a dead bus was exactly
            // the number this step wants, so a rig certified itself "on the
            // surface" by failing its own depth sensor. And since the grace
            // window it is no longer CONDEMNED on the single cycle it happens to
            // land on either: the step carries the silence and waits for
            // cfg_.depthGraceMs.
            //
            // Waiting is not hanging. A bus that never answers still ends in
            // FAIL, so the pre-dive always returns a verdict and the surface log
            // always carries which step stopped the dive. The bound is the same
            // patience the firmware already grants a depth sample on a dive
            // (PRESSURE_STALE_MS, main.cpp), so a shared-Wire1 hiccup or a
            // driver's first backoff steps fit inside it. ms5837's backoff tops
            // out at 4 s, past this bound: a driver that deep does lose the step,
            // and that trade is written down at PREDIVE_DEPTH_GRACE_MS rather
            // than hidden here.
            if (!in.depthValid) {
                // The grace clock starts at the first silent cycle the STEP sees,
                // not at the moment the bus died: the steps before this one have
                // their own patience and can take minutes.
                if (!depthSilent_) {
                    depthSilent_ = true;
                    depthSilentSinceMs_ = nowMs;
                }
                if (nowMs - depthSilentSinceMs_ >= cfg_.depthGraceMs) {
                    depthGraceExpired_ = true;
                    fail(S_DEPTH);
                }
                // Off the surface, off-scale or NaN while the bus is silent is all
                // equally irrelevant: the field is not a measurement, so it gets
                // neither verdict.
                break;
            }
            // A measurement landed. The silence is over — and it is over even on
            // the cycle where the grace had just run out, which is the off-by-one
            // side pinned here on purpose: the grace FAILs on a cycle whose bus is
            // STILL silent at or past depthGraceMs of continuous silence, so the
            // verdict is always a statement about the bus, never about a sample
            // that actually arrived. A dead bus therefore can never interpose its
            // own reprieve (it delivers no measurement to land on the boundary),
            // and a live one that was merely late is judged on what it measured.
            depthSilent_ = false;
            // NaN and out-of-band values are excluded by the comparison itself,
            // so no extra arithmetic is needed to distrust a wild sample: a wild
            // or off-scale reading leaves the step RUNNING, waiting the way a rig
            // that is genuinely off the surface always does.
            if (std::fabs(in.depthM) <= cfg_.depthMaxM) advance(S_DEPTH);
            break;

        case S_BATTERY:
            // AUDIT (grace window): vbat and vbatMid, no depth anywhere. The pack
            // side judges on a single cycle — a pack below vbatMin is a fault to
            // refuse now, and `start()` restarts the sequence in seconds, so there
            // is nothing for a grace to protect there.
            //
            // Three questions. Pack above the floor AND below the plausibility
            // ceiling: a reading this high is a sense node on its rail, not a
            // charged pack, and "we cannot read the pack" must never reach a PASS.
            // Then, for a series pack only, the two halves must agree — one total
            // voltage can hide one dead cell, and this is the step where that would
            // otherwise be waved through.
            //
            // The coil rail used to be a fourth question here (docs/REVIEW.md 1
            // P9), and it no longer is: the owner's 2026-12-03 sequence gave the
            // rail its own step (S_SOLENOID, the fire witness) because the `PRE,`
            // line can carry a sixth status after the passed bit. What that moved
            // out with it is written at predive::Config::vrailSensed.
            if (in.vbat < cfg_.vbatMin) { fail(S_BATTERY); break; }
            if (in.vbat > cfg_.vbatMax) { fail(S_BATTERY); break; }
            if (cfg_.vbatCells >= 2) {
                // Unusable midpoint: 0 is what an unwired or shorted sense node
                // reads, and on a series pack that is the exact condition the
                // check exists to be allowed to fail. It is not evidence of
                // matched cells.
                if (in.vbatMid <= 0.0f || in.vbatMid >= in.vbat) { fail(S_BATTERY); break; }
                const float upper = in.vbat - in.vbatMid;
                const float spread = std::fabs(in.vbatMid - upper);
                if (spread > cfg_.vbatSpreadMaxV) { fail(S_BATTERY); break; }
            }
            advance(S_BATTERY);
            break;

        case S_INJECT:
            // THE RISE STEP (was the SOLENOID step's verdict). The loop runs
            // cal::PulseTest here: the valve injects, and every fitted cell must
            // move. This is the one step of the sequence that cannot be answered
            // on an open loop — a bench that vents the bolus fails it honestly,
            // which is why it is now the LAST step and sits behind DEPTH: the
            // machine never injects a bolus unless it knows it is at the surface.
            //
            // AUDIT (grace window): the verdict is REPORTED to it by
            // cal::PulseTest, whose inputs are cells, votedBar, presentMask and
            // pulsesDelivered — nothing depth-derived — so a bad depth cycle cannot
            // condemn it. It cannot hang either: PulseTest's own
            // pulseTimeoutMs/recoverTimeoutMs bound the verdict.
            if (injReported_) {
                if (injOk_) advance(S_INJECT);
                else fail(S_INJECT);
                injReported_ = false;
            }
            break;

        default: break;
    }
}

} // namespace predive
