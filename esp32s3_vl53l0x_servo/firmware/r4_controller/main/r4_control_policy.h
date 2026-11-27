#pragma once

#include <stdbool.h>
#include <stdint.h>

#define R4_SENSOR_COUNT 4U
#if R4_J4_ONLY_RELAY_TEST
#define R4_FIRST_CONTROL_SENSOR 1U
#define R4_REQUIRED_SENSOR_COUNT 1U
#elif R4_J3_ONLY_RELAY_TEST
#define R4_FIRST_CONTROL_SENSOR 0U
#define R4_REQUIRED_SENSOR_COUNT 1U
#elif R4_J12_ONLY_RELAY_TEST
#define R4_FIRST_CONTROL_SENSOR 2U
#define R4_REQUIRED_SENSOR_COUNT 1U
#elif R4_J13_ONLY_RELAY_TEST
#define R4_FIRST_CONTROL_SENSOR 3U
#define R4_REQUIRED_SENSOR_COUNT 1U
#else
#define R4_FIRST_CONTROL_SENSOR 0U
#if R4_TWO_TOF_RELAY_TEST
#define R4_REQUIRED_SENSOR_COUNT 2U
#elif R4_THREE_TOF_MOTOR_TEST
#define R4_REQUIRED_SENSOR_COUNT 3U
#else
#define R4_REQUIRED_SENSOR_COUNT R4_SENSOR_COUNT
#endif
#endif
#define R4_CONTROL_SENSOR_END (R4_FIRST_CONTROL_SENSOR + R4_REQUIRED_SENSOR_COUNT)
#define R4_TRIGGER_DISTANCE_MM 100U
#if R4_TEST_WITH_BLOWER
#define R4_RELEASE_DISTANCE_MM 120U
#else
#define R4_RELEASE_DISTANCE_MM R4_TRIGGER_DISTANCE_MM
#endif
#define R4_REQUIRED_START_CYCLES 3U
#define R4_MAX_SAMPLE_AGE_MS 500U

enum {
    R4_STOP_INVALID = 1U << 0,
    R4_STOP_DISTANCE = 1U << 1,
    R4_STOP_STALE = 1U << 2,
    R4_STOP_OBSERVED_FAULT = 1U << 3,
    R4_WAIT_START_CYCLES = 1U << 4,
    R4_STOP_INHIBITED = 1U << 5,
};

typedef struct {
    uint32_t distance_mm;
    uint32_t sample_ms;
    bool valid;
    uint8_t range_status;
    bool pending_release;
    uint32_t last_in_range_ms;
#if R4_TWO_TOF_RELAY_TEST
    uint8_t optical_miss_streak;
#endif
} r4_control_reading_t;

typedef struct {
    r4_control_reading_t sensor[R4_SENSOR_COUNT];
    uint32_t complete_cycle;
    // Preserve hard stops and broken startup qualifications between supervisor ticks.
    uint32_t fault_epoch;
    uint32_t start_break_epoch;
    bool inhibit;
} r4_control_snapshot_t;

typedef struct {
    bool relay_enabled;
    uint8_t consecutive_cycles;
    uint32_t last_complete_cycle;
    uint32_t last_fault_epoch;
    uint32_t last_start_break_epoch;
    uint32_t reason_mask;
} r4_control_state_t;

void r4_control_init(r4_control_state_t *state);
// Called once per completed measurement or invalidation, never on cached polls.
void r4_control_observe(r4_control_snapshot_t *snapshot, unsigned index,
                        bool valid, uint32_t distance_mm, uint32_t sample_ms, uint8_t range_status);
bool r4_control_step(r4_control_state_t *state,
                     const r4_control_snapshot_t *snapshot, uint32_t now_ms);
