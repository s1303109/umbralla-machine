#include "r4_control_policy.h"

#include <string.h>

void r4_control_init(r4_control_state_t *state)
{
    memset(state, 0, sizeof(*state));
    state->reason_mask = R4_STOP_INVALID;
}

void r4_control_observe(r4_control_snapshot_t *snapshot, unsigned index,
                        bool valid, uint32_t distance_mm, uint32_t sample_ms, uint8_t range_status)
{
    if (index - R4_FIRST_CONTROL_SENSOR >= R4_REQUIRED_SENSOR_COUNT) return;
    valid = valid && range_status == 0 && distance_mm > 0;
    r4_control_reading_t next = {
        .valid = valid,
        .distance_mm = valid ? distance_mm : 0,
        .sample_ms = valid ? sample_ms : 0,
        .range_status = range_status,
    };
    const bool far = valid && distance_mm >= R4_RELEASE_DISTANCE_MM;
#if R4_TEST_WITH_BLOWER
    const r4_control_reading_t *previous = &snapshot->sensor[index];
    // VL53L0X PAL codes 1, 2 and 4 reject a shot for sigma, signal or phase quality.
    const bool optical_miss = !valid && (range_status == 1 || range_status == 2 || range_status == 4);
    if ((far || optical_miss) && previous->valid && previous->distance_mm < R4_RELEASE_DISTANCE_MM) {
        next.pending_release = (uint32_t)(sample_ms - previous->sample_ms) <= R4_MAX_SAMPLE_AGE_MS;
        next.last_in_range_ms = previous->sample_ms;
    }
#if R4_TWO_TOF_RELAY_TEST
    // Only a second optical rejection can reuse the original last-good sample.
    // A distant reading or a transport fault never extends this exception.
    if (optical_miss && previous->pending_release && previous->optical_miss_streak == 1) {
        next.pending_release = (uint32_t)(sample_ms - previous->last_in_range_ms) <= R4_MAX_SAMPLE_AGE_MS;
        next.last_in_range_ms = previous->last_in_range_ms;
    }
    if (optical_miss && next.pending_release) {
        next.optical_miss_streak = previous->optical_miss_streak + 1U;
    }
#endif
#endif
    snapshot->sensor[index] = next;
    if ((!valid || far) && !next.pending_release) {
        ++snapshot->fault_epoch;
    } else if (!valid || distance_mm >= R4_TRIGGER_DISTANCE_MM) {
        // Remember excursions between supervisor ticks when qualifying a new start.
        ++snapshot->start_break_epoch;
    }
}

bool r4_control_step(r4_control_state_t *state,
                     const r4_control_snapshot_t *snapshot, uint32_t now_ms)
{
    uint32_t reason = snapshot->inhibit ? R4_STOP_INHIBITED : 0;
    const uint32_t limit = state->relay_enabled ? R4_RELEASE_DISTANCE_MM : R4_TRIGGER_DISTANCE_MM;
    for (unsigned i = R4_FIRST_CONTROL_SENSOR; i < R4_CONTROL_SENSOR_END; ++i) {
        const r4_control_reading_t *reading = &snapshot->sensor[i];
        const bool holding_last_good = state->relay_enabled && reading->pending_release;
        if ((!reading->valid || reading->distance_mm == 0) && !holding_last_good) {
            reason |= R4_STOP_INVALID;
        }
        if (reading->distance_mm >= limit && !holding_last_good) {
            reason |= R4_STOP_DISTANCE;
        }
        // Unsigned subtraction is intentional: the 32-bit millisecond clock
        // wraps after ~49.7 days. Future/invalid timestamps also fail closed.
        const uint32_t evidence_ms = holding_last_good ? reading->last_in_range_ms : reading->sample_ms;
        if ((uint32_t)(now_ms - evidence_ms) > R4_MAX_SAMPLE_AGE_MS) {
            reason |= R4_STOP_STALE;
        }
    }
    if (snapshot->fault_epoch != state->last_fault_epoch ||
        (!state->relay_enabled && snapshot->start_break_epoch != state->last_start_break_epoch)) {
        reason |= R4_STOP_OBSERVED_FAULT;
    }
    state->last_fault_epoch = snapshot->fault_epoch;
    state->last_start_break_epoch = snapshot->start_break_epoch;
    const uint32_t cycle_delta = snapshot->complete_cycle - state->last_complete_cycle;
    state->last_complete_cycle = snapshot->complete_cycle;
    if (reason != 0) {
        state->consecutive_cycles = 0;
        state->relay_enabled = false;
        state->reason_mask = reason;
        return false;
    }
#if R4_TEST_WITH_BLOWER
    if (state->relay_enabled) {
        // Cycle counting qualifies startup; fresh in-range evidence sustains a running output.
        state->reason_mask = 0;
        return true;
    }
#endif
    if (cycle_delta != 0) {
        if (cycle_delta != 1) {
            // Never give credit for complete cycles the supervisor did not see.
            state->consecutive_cycles = 1;
        } else if (state->consecutive_cycles < R4_REQUIRED_START_CYCLES) {
            ++state->consecutive_cycles;
        }
    }
    state->relay_enabled = state->consecutive_cycles >= R4_REQUIRED_START_CYCLES;
    state->reason_mask = state->relay_enabled ? 0 : R4_WAIT_START_CYCLES;
    return state->relay_enabled;
}
