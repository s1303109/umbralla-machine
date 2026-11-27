#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "r4_control_policy.h"

static unsigned checks;
#if R4_TWO_TOF_RELAY_TEST
enum { expected_sensors = 2 };
#elif R4_THREE_TOF_MOTOR_TEST
enum { expected_sensors = 3 };
#else
enum { expected_sensors = 4 };
#endif
#define REQUIRE(expr) do { ++checks; if (!(expr)) { \
    fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #expr); exit(1); } } while (0)

#if R4_J3_ONLY_RELAY_TEST || R4_J4_ONLY_RELAY_TEST || R4_J12_ONLY_RELAY_TEST || R4_J13_ONLY_RELAY_TEST
#if R4_J3_ONLY_RELAY_TEST
enum { single_slot = 0, connector = 3 };
#elif R4_J4_ONLY_RELAY_TEST
enum { single_slot = 1, connector = 4 };
#elif R4_J12_ONLY_RELAY_TEST
enum { single_slot = 2, connector = 12 };
#else
enum { single_slot = 3, connector = 13 };
#endif
int main(void)
{
    r4_control_state_t state;
    r4_control_snapshot_t s = {0};
    r4_control_init(&state);
    REQUIRE(R4_REQUIRED_SENSOR_COUNT == 1 && R4_FIRST_CONTROL_SENSOR == single_slot &&
            R4_CONTROL_SENSOR_END == single_slot + 1);
    for (unsigned i = 0; i < R4_SENSOR_COUNT; ++i) {
        if (i == single_slot) continue;
        r4_control_observe(&s, i, true, 25, 90, 0);
        REQUIRE(!s.sensor[i].valid);
    }
    for (unsigned i = 0; i < 3; ++i) {
        ++s.complete_cycle;
        REQUIRE(!r4_control_step(&state, &s, 100));
    }
    r4_control_observe(&s, single_slot, true, 100, 110, 0);
    ++s.complete_cycle;
    REQUIRE(!r4_control_step(&state, &s, 110));
    for (unsigned i = 0; i < 3; ++i) {
        uint32_t now = 120 + 10 * i;
        r4_control_observe(&s, single_slot, true, 99, now, 0);
        ++s.complete_cycle;
        REQUIRE(r4_control_step(&state, &s, now) == (i == 2));
        REQUIRE(r4_control_step(&state, &s, now) == (i == 2)); // same cached shot
    }
    for (unsigned i = 0; i < R4_SENSOR_COUNT; ++i) {
        if (i == single_slot) continue;
        r4_control_observe(&s, i, false, 0, 141, 255);
        REQUIRE(!s.sensor[i].valid);
        REQUIRE(r4_control_step(&state, &s, 141));
    }
    r4_control_observe(&s, single_slot, false, 0, 150, 4);
    r4_control_observe(&s, single_slot, false, 0, 160, 4);
    REQUIRE(r4_control_step(&state, &s, 160));
    REQUIRE(r4_control_step(&state, &s, 640)); // last valid in-range sample was at 140
    REQUIRE(!r4_control_step(&state, &s, 641));
    REQUIRE(state.reason_mask & R4_STOP_STALE);
    for (unsigned i = 0; i < 3; ++i) {
        uint32_t now = 650 + 10 * i;
        r4_control_observe(&s, single_slot, true, 80, now, 0);
        ++s.complete_cycle;
        REQUIRE(r4_control_step(&state, &s, now) == (i == 2));
    }
    r4_control_observe(&s, single_slot, true, 120, 680, 0);
    REQUIRE(r4_control_step(&state, &s, 680));
    r4_control_observe(&s, single_slot, true, 120, 690, 0);
    REQUIRE(!r4_control_step(&state, &s, 690));
    REQUIRE(state.reason_mask & R4_STOP_DISTANCE);
    printf("PASS %u J%d-only relay policy assertions\n", checks, connector);
    return 0;
}
#else
static r4_control_snapshot_t fresh(uint32_t now)
{
    r4_control_snapshot_t s = {0};
    for (unsigned i = 0; i < R4_SENSOR_COUNT; ++i) {
        s.sensor[i] = (r4_control_reading_t){.distance_mm = 99, .sample_ms = now, .valid = true};
    }
    return s;
}

static void advance(r4_control_snapshot_t *s, uint32_t now)
{
    ++s->complete_cycle;
    for (unsigned i = 0; i < R4_SENSOR_COUNT; ++i) {
        s->sensor[i].sample_ms = now;
    }
}

static void start(r4_control_state_t *state, r4_control_snapshot_t *s, uint32_t now)
{
    r4_control_init(state);
    *s = fresh(now);
    for (unsigned i = 0; i < 3; ++i) {
        advance(s, now);
        REQUIRE(r4_control_step(state, s, now) == (i == 2));
    }
}

#if R4_TEST_WITH_BLOWER
static bool observe_near_cycle(r4_control_state_t *state, r4_control_snapshot_t *s,
                               uint32_t time_ms)
{
    for (unsigned i = 0; i < expected_sensors; ++i)
        r4_control_observe(s, i, true, i == 0 ? 1 : 99, time_ms, 0);
    ++s->complete_cycle;
    return r4_control_step(state, s, time_ms);
}

static void start_observed(r4_control_state_t *state, r4_control_snapshot_t *s)
{
    r4_control_init(state);
    *s = (r4_control_snapshot_t){0};
    REQUIRE(!observe_near_cycle(state, s, 100));
    REQUIRE(!observe_near_cycle(state, s, 110));
    REQUIRE(observe_near_cycle(state, s, 120));
}

static void test_blower_distance_filter(void)
{
    r4_control_state_t state;
    r4_control_snapshot_t s;
    for (unsigned sensor = 0; sensor < expected_sensors; ++sensor) {
        start_observed(&state, &s);
        r4_control_observe(&s, sensor, true, 100, 130, 0);
        REQUIRE(r4_control_step(&state, &s, 130));
        r4_control_observe(&s, sensor, true, 119, 140, 0);
        REQUIRE(r4_control_step(&state, &s, 140));

        r4_control_observe(&s, sensor, true, 120, 150, 0);
        for (uint32_t now = 150; now < 160; ++now)
            REQUIRE(r4_control_step(&state, &s, now));
        unsigned other = (sensor + 1) % expected_sensors;
        r4_control_observe(&s, other, true, 125, 160, 0);
        REQUIRE(r4_control_step(&state, &s, 160));

        // Returning into the hold band cancels this sensor's first far reading.
        r4_control_observe(&s, sensor, true, 119, 170, 0);
        r4_control_observe(&s, sensor, true, 121, 180, 0);
        REQUIRE(r4_control_step(&state, &s, 180));
        r4_control_observe(&s, sensor, true, 120, 190, 0);
        REQUIRE(!r4_control_step(&state, &s, 190));

        // A confirmed exit is still seen if recovery precedes the supervisor tick.
        start_observed(&state, &s);
        r4_control_observe(&s, sensor, true, 120, 130, 0);
        r4_control_observe(&s, sensor, true, 120, 140, 0);
        r4_control_observe(&s, sensor, true, 99, 150, 0);
        REQUIRE(!r4_control_step(&state, &s, 150));
        REQUIRE(!observe_near_cycle(&state, &s, 160));
        REQUIRE(!observe_near_cycle(&state, &s, 170));
        REQUIRE(observe_near_cycle(&state, &s, 180));

        // A single outlier does not extend the age of the last holdable sample.
        r4_control_observe(&s, sensor, true, 119, 200, 0);
        r4_control_observe(&s, sensor, true, 120, 699, 0);
        for (unsigned i = 0; i < expected_sensors; ++i)
            if (i != sensor) r4_control_observe(&s, i, true, 99, 699, 0);
        REQUIRE(r4_control_step(&state, &s, 700));
        REQUIRE(!r4_control_step(&state, &s, 701));
        REQUIRE(state.reason_mask & R4_STOP_STALE);

        // Invalid data takes effect on its first observation, even during filtering.
        start_observed(&state, &s);
        r4_control_observe(&s, sensor, true, 120, 130, 0);
        r4_control_observe(&s, sensor, false, 0, 140, 255);
        REQUIRE(!r4_control_step(&state, &s, 140));
        start_observed(&state, &s);
        r4_control_observe(&s, sensor, true, 120, 130, 0);
        s.inhibit = true;
        REQUIRE(!r4_control_step(&state, &s, 130));

        // A short excursion into the band before startup resets qualification.
        r4_control_init(&state);
        s = (r4_control_snapshot_t){0};
        REQUIRE(!observe_near_cycle(&state, &s, 100));
        REQUIRE(!observe_near_cycle(&state, &s, 110));
        r4_control_observe(&s, sensor, true, 100, 120, 0);
        r4_control_observe(&s, sensor, true, 99, 130, 0);
        REQUIRE(!r4_control_step(&state, &s, 130));
        REQUIRE(!observe_near_cycle(&state, &s, 140));
        REQUIRE(!observe_near_cycle(&state, &s, 150));
        REQUIRE(observe_near_cycle(&state, &s, 160));
    }
}

static void test_rejected_echoes(void)
{
    r4_control_state_t state;
    r4_control_snapshot_t s;
    const uint8_t optical_status[] = {1, 2, 4};
    for (unsigned sensor = 0; sensor < expected_sensors; ++sensor) {
        for (unsigned i = 0; i < sizeof(optical_status); ++i) {
            uint8_t status = optical_status[i];
            start_observed(&state, &s);
            r4_control_observe(&s, sensor, true, 119, 200, 0);
#if R4_TWO_TOF_RELAY_TEST
            r4_control_observe(&s, sensor, false, 0, 450, status);
            REQUIRE(r4_control_step(&state, &s, 450));
#endif
            r4_control_observe(&s, sensor, false, 0, 699, status);
            for (unsigned other = 0; other < expected_sensors; ++other)
                if (other != sensor) r4_control_observe(&s, other, true, 99, 699, 0);
            REQUIRE(!s.sensor[sensor].valid);
            REQUIRE(s.sensor[sensor].distance_mm == 0);
            REQUIRE(s.sensor[sensor].range_status == status);
            REQUIRE(s.sensor[sensor].last_in_range_ms == 200);
            REQUIRE(r4_control_step(&state, &s, 700)); // last good sample is 500 ms old
            REQUIRE(!r4_control_step(&state, &s, 701));
            REQUIRE(state.reason_mask & R4_STOP_STALE);

            // An isolated optical failure must not survive a valid in-range recovery.
            start_observed(&state, &s);
            r4_control_observe(&s, sensor, false, 0, 130, status);
            REQUIRE(r4_control_step(&state, &s, 130));
            unsigned other = (sensor + 1) % expected_sensors;
            r4_control_observe(&s, other, false, 0, 135, status);
            REQUIRE(r4_control_step(&state, &s, 135));
            r4_control_observe(&s, sensor, true, 119, 140, 0);
            r4_control_observe(&s, sensor, false, 0, 150, status);
            REQUIRE(r4_control_step(&state, &s, 150));
            r4_control_observe(&s, sensor, false, 0, 160, optical_status[(i + 1) % 3]);
#if R4_TWO_TOF_RELAY_TEST
            REQUIRE(r4_control_step(&state, &s, 160));
            REQUIRE(!s.sensor[sensor].valid && s.sensor[sensor].last_in_range_ms == 140);
            r4_control_observe(&s, sensor, false, 0, 170, optical_status[(i + 2) % 3]);
            REQUIRE(!r4_control_step(&state, &s, 170));

            // A hard failure during the two rejected shots latches even if the sensor recovers.
            const uint8_t hard_status[] = {0, 3, 5, 255};
            for (unsigned hard = 0; hard < sizeof(hard_status); ++hard) {
                start_observed(&state, &s);
                r4_control_observe(&s, sensor, false, 0, 130, status);
                r4_control_observe(&s, sensor, false, 0, 140, status);
                REQUIRE(r4_control_step(&state, &s, 140));
                r4_control_observe(&s, sensor, false, 0, 150, hard_status[hard]);
                r4_control_observe(&s, sensor, true, 99, 160, 0);
                REQUIRE(!r4_control_step(&state, &s, 160));
                REQUIRE(state.reason_mask & R4_STOP_OBSERVED_FAULT);
            }
#else
            REQUIRE(!r4_control_step(&state, &s, 160));
#endif

            // One far reading and one optical failure stop in either order.
            start_observed(&state, &s);
            r4_control_observe(&s, sensor, false, 0, 130, status);
            REQUIRE(r4_control_step(&state, &s, 130));
            r4_control_observe(&s, sensor, true, 120, 140, 0);
            REQUIRE(!r4_control_step(&state, &s, 140));
            start_observed(&state, &s);
            r4_control_observe(&s, sensor, true, 120, 130, 0);
            REQUIRE(r4_control_step(&state, &s, 130));
            r4_control_observe(&s, sensor, false, 0, 140, status);
            r4_control_observe(&s, sensor, true, 99, 150, 0);
            REQUIRE(!r4_control_step(&state, &s, 150)); // recovery before the supervisor tick

            r4_control_init(&state);
            s = (r4_control_snapshot_t){0};
            REQUIRE(!observe_near_cycle(&state, &s, 100));
            REQUIRE(!observe_near_cycle(&state, &s, 110));
            r4_control_observe(&s, sensor, false, 0, 120, status);
            ++s.complete_cycle;
            REQUIRE(!r4_control_step(&state, &s, 120));
            REQUIRE(state.consecutive_cycles == 0);
            REQUIRE(!observe_near_cycle(&state, &s, 130));
            REQUIRE(!observe_near_cycle(&state, &s, 140));
            REQUIRE(observe_near_cycle(&state, &s, 150));
        }
    }
}
#endif

int main(void)
{
    r4_control_state_t c;
    r4_control_snapshot_t s = {0};
    r4_control_init(&c);
    REQUIRE(!r4_control_step(&c, &s, 0));
    REQUIRE(c.reason_mask & R4_STOP_INVALID);

    // Exercise every validity combination for all four physical connectors.
    const unsigned required_mask = (1U << expected_sensors) - 1U;
    for (unsigned mask = 0; mask < 16; ++mask) {
        r4_control_init(&c);
        s = fresh(100);
        for (unsigned sensor = 0; sensor < 4; ++sensor) {
            s.sensor[sensor].valid = (mask & (1U << sensor)) != 0;
        }
        for (unsigned cycle = 0; cycle < 3; ++cycle) {
            advance(&s, 100);
            const bool enabled = r4_control_step(&c, &s, 100);
            REQUIRE(enabled == ((mask & required_mask) == required_mask && cycle == 2));
        }
    }

    // Even a valid reading at the threshold stops qualification for that connector.
    for (unsigned near_mask = 0; near_mask < 16; ++near_mask) {
        r4_control_init(&c);
        s = fresh(200);
        for (unsigned i = 0; i < 4; ++i)
            s.sensor[i].distance_mm = (near_mask & (1U << i)) ? 99 : 100;
        for (unsigned cycle = 0; cycle < 3; ++cycle) {
            advance(&s, 200);
            REQUIRE(r4_control_step(&c, &s, 200) ==
                    ((near_mask & required_mask) == required_mask && cycle == 2));
        }
    }

#if R4_THREE_TOF_MOTOR_TEST
    // Inactive sockets have no samples at startup and cannot fault the relay policy.
    start(&c, &s, 1000);
    for (unsigned i = expected_sensors; i < R4_SENSOR_COUNT; ++i) {
        s.sensor[i] = (r4_control_reading_t){0};
        REQUIRE(r4_control_step(&c, &s, 1000));
        REQUIRE(c.reason_mask == 0);
        r4_control_observe(&s, i, false, 0, 1001, 255);
        REQUIRE(r4_control_step(&c, &s, 1001));
        r4_control_observe(&s, i, true, 250, 1001, 0);
        REQUIRE(!s.sensor[i].valid && s.sensor[i].distance_mm == 0);
        REQUIRE(r4_control_step(&c, &s, 1001));
    }
#endif

    // Exercise actual sensor callbacks, including faults that recover before supervision.
    for (unsigned sensor = 0; sensor < expected_sensors; ++sensor) {
        start(&c, &s, 100);
        r4_control_observe(&s, sensor, true, 0, 101, 0);
        r4_control_observe(&s, sensor, true, 99, 102, 0);
        REQUIRE(!r4_control_step(&c, &s, 102));
#if !R4_TEST_WITH_BLOWER
        start(&c, &s, 100);
        r4_control_observe(&s, sensor, true, 100, 101, 0);
        REQUIRE(!r4_control_step(&c, &s, 101));
        start(&c, &s, 100);
        r4_control_observe(&s, sensor, true, 100, 101, 0);
        r4_control_observe(&s, sensor, true, 99, 102, 0);
        REQUIRE(!r4_control_step(&c, &s, 102));
#endif
    }

    // Hardware, unknown, absent, and unrecognized status values stop all modes immediately.
#if R4_TEST_WITH_BLOWER
    const uint8_t immediate_stops[] = {0, 3, 5, 6, 255};
#else
    const uint8_t immediate_stops[] = {0, 1, 2, 3, 4, 5, 6, 255};
#endif
    for (unsigned sensor = 0; sensor < expected_sensors; ++sensor) {
        for (unsigned i = 0; i < sizeof(immediate_stops); ++i) {
            start(&c, &s, 100);
            r4_control_observe(&s, sensor, false, 0, 101, immediate_stops[i]);
            REQUIRE(!s.sensor[sensor].valid);
            REQUIRE(!r4_control_step(&c, &s, 101));
        }
    }

    // Hundreds of supervisor ticks with the same data are still ONE cycle.
    r4_control_init(&c);
    s = fresh(100);
    advance(&s, 100);
    for (unsigned tick = 0; tick < 200; ++tick) {
        REQUIRE(!r4_control_step(&c, &s, 100));
        REQUIRE(c.consecutive_cycles == 1);
    }
    advance(&s, 100);
    REQUIRE(!r4_control_step(&c, &s, 100));
    advance(&s, 100);
    REQUIRE(r4_control_step(&c, &s, 100));

    // Any one invalid reading must turn OFF without waiting for cycle completion.
    for (unsigned sensor = 0; sensor < expected_sensors; ++sensor) {
        start(&c, &s, 100);
        s.sensor[sensor].valid = false;
        REQUIRE(!r4_control_step(&c, &s, 100));
        REQUIRE(c.consecutive_cycles == 0);
        s.sensor[sensor].valid = true;
        REQUIRE(!r4_control_step(&c, &s, 100));
        for (unsigned cycle = 0; cycle < 3; ++cycle) {
            advance(&s, 100);
            REQUIRE(r4_control_step(&c, &s, 100) == (cycle == 2));
        }
    }

    // A directly supplied out-of-range reading without pending confirmation stops.
    for (unsigned sensor = 0; sensor < expected_sensors; ++sensor) {
#if R4_TEST_WITH_BLOWER
        const uint32_t distances[] = {0, 120, 121, UINT32_MAX};
#else
        const uint32_t distances[] = {0, 100, 101, UINT32_MAX};
#endif
        for (unsigned i = 0; i < sizeof(distances) / sizeof(distances[0]); ++i) {
            start(&c, &s, 100);
            s.sensor[sensor].distance_mm = distances[i];
            REQUIRE(!r4_control_step(&c, &s, 100));
            REQUIRE(c.consecutive_cycles == 0);
        }
    }

    // Supervisor freshness must work even if the sensor worker has stopped.
    for (unsigned sensor = 0; sensor < expected_sensors; ++sensor) {
        start(&c, &s, 100);
        for (unsigned i = 0; i < 4; ++i) s.sensor[i].sample_ms = 600;
        s.sensor[sensor].sample_ms = 100;
        REQUIRE(r4_control_step(&c, &s, 600)); // exactly 500 ms remains fresh
        REQUIRE(!r4_control_step(&c, &s, 601));
        REQUIRE(c.reason_mask & R4_STOP_STALE);
    }

    // A fault followed by quick recovery cannot disappear between supervisor ticks.
    start(&c, &s, 100);
    ++s.fault_epoch;
    REQUIRE(!r4_control_step(&c, &s, 100));
    REQUIRE(c.reason_mask & R4_STOP_OBSERVED_FAULT);
    REQUIRE(!r4_control_step(&c, &s, 100));
    REQUIRE(c.consecutive_cycles == 0);
    for (unsigned i = 0; i < 3; ++i) {
        advance(&s, 100);
        REQUIRE(r4_control_step(&c, &s, 100) == (i == 2));
    }

    // Missing supervisor observations never count as multiple successful cycles.
    r4_control_init(&c);
    s = fresh(100);
    s.complete_cycle = 6;
    REQUIRE(!r4_control_step(&c, &s, 100));
    REQUIRE(c.consecutive_cycles == 1);
    advance(&s, 100);
    REQUIRE(!r4_control_step(&c, &s, 100));
    advance(&s, 100);
    REQUIRE(r4_control_step(&c, &s, 100));

    // Unsigned millisecond timestamps remain safe across the 49.7-day wrap.
    start(&c, &s, UINT32_MAX - 100U);
    REQUIRE(r4_control_step(&c, &s, 99)); // age 200 ms
    REQUIRE(r4_control_step(&c, &s, 399)); // age 500 ms
    REQUIRE(!r4_control_step(&c, &s, 400)); // age 501 ms
    REQUIRE(c.reason_mask & R4_STOP_STALE);
    start(&c, &s, 100);
    s.sensor[expected_sensors - 1].sample_ms = 101; // Impossible future timestamp fails closed.
    REQUIRE(!r4_control_step(&c, &s, 100));

    // Full-cycle and fault counters can also wrap without losing a transition.
    r4_control_init(&c);
    s = fresh(100);
    c.last_complete_cycle = UINT32_MAX - 1U;
    s.complete_cycle = UINT32_MAX - 1U;
    for (unsigned i = 0; i < 3; ++i) {
        advance(&s, 100);
        REQUIRE(r4_control_step(&c, &s, 100) == (i == 2));
    }
    c.last_fault_epoch = UINT32_MAX;
    s.fault_epoch = 0;
    REQUIRE(!r4_control_step(&c, &s, 100));
    REQUIRE(c.reason_mask & R4_STOP_OBSERVED_FAULT);

    // A fault during qualification invalidates earlier good cycles.
    r4_control_init(&c);
    s = fresh(100);
    for (unsigned i = 0; i < 2; ++i) {
        advance(&s, 100);
        REQUIRE(!r4_control_step(&c, &s, 100));
    }
    ++s.fault_epoch;
    REQUIRE(!r4_control_step(&c, &s, 100));
    for (unsigned i = 0; i < 3; ++i) {
        advance(&s, 100);
        REQUIRE(r4_control_step(&c, &s, 100) == (i == 2));
    }

    // A critical task allocation/GPIO failure disables control even when all
    // four readings keep becoming fresh and valid in another worker.
    start(&c, &s, 100);
    s.inhibit = true;
    REQUIRE(!r4_control_step(&c, &s, 100));
    REQUIRE(c.reason_mask & R4_STOP_INHIBITED);
    for (unsigned cycle = 0; cycle < 10; ++cycle) {
        advance(&s, 100);
        REQUIRE(!r4_control_step(&c, &s, 100));
        REQUIRE(c.consecutive_cycles == 0);
    }
    // The application latches inhibit until reset; this lower-level policy
    // also requires three entirely new cycles if a caller ever releases it.
    s.inhibit = false;
    REQUIRE(!r4_control_step(&c, &s, 100));
    for (unsigned cycle = 0; cycle < 3; ++cycle) {
        advance(&s, 100);
        REQUIRE(r4_control_step(&c, &s, 100) == (cycle == 2));
    }

#if R4_TEST_WITH_BLOWER
    test_blower_distance_filter();
    test_rejected_echoes();
#endif
    printf("PASS R4 control policy: %u assertions; %u required sensors, start below 100mm, "
           "three real cycles, range status handling, 500ms staleness, transient "
           "fault latching, skipped cycles, counter/time wrap and critical-failure inhibit\n",
           checks, (unsigned)expected_sensors);
    return 0;
}
#endif
