#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"
#define R4_TOF_COUNT 4U

typedef struct {
    /* Raw distance from a completed shot; only usable when valid. */
    uint32_t distance_mm;
    bool valid;
    /* Raw PAL status; UINT8_MAX with completed_us == 0 means no measurement. */
    uint8_t range_status;
    int64_t completed_us;
} r4_tof_sample_t;

typedef void (*r4_tof_update_cb_t)(unsigned index, const r4_tof_sample_t *sample, void *ctx);
/* Call from the single sensor worker. Observer must be nonblocking. */
void r4_tof_bank_set_observer(r4_tof_update_cb_t cb, void *ctx);
esp_err_t r4_tof_bank_init(void);
/* Bounded hardware operations; calibration can block this worker. Run relay supervision separately. */
void r4_tof_bank_poll(r4_tof_sample_t out[R4_TOF_COUNT]);
