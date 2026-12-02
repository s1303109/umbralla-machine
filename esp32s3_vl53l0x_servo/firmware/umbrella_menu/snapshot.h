/* Reverse-mapped only for umbrella_four_tof 1.1.4-four-tof-100k.
 * 0x42009210 copies four 12-byte entries and stores relay state at byte 48.
 * 0x42008059..0x42008082 marks samples older than 500ms invalid before enqueue.
 * 0x42009014..0x420090b0 renders valid && !hard_fault and distance as uint16.
 */
#include <stdint.h>
#include <stddef.h>
typedef struct {
    uint32_t timestamp_ms;
    uint16_t distance_mm;
    uint8_t range_status;
    uint8_t valid;
    uint8_t hard_fault;
    uint8_t tail[3]; /* opaque, neither renderer nor adapter should read */
} umbrella_ui_sample_t;
typedef struct {
    umbrella_ui_sample_t samples[4];
    uint8_t relay_running;
    uint8_t pad[3];
} umbrella_ui_snapshot_t;
_Static_assert(sizeof(umbrella_ui_sample_t) == 12, "sample ABI");
_Static_assert(offsetof(umbrella_ui_sample_t, distance_mm) == 4, "mm ABI");
_Static_assert(offsetof(umbrella_ui_sample_t, valid) == 7, "valid ABI");
_Static_assert(offsetof(umbrella_ui_sample_t, hard_fault) == 8, "fault ABI");
_Static_assert(offsetof(umbrella_ui_snapshot_t, relay_running) == 48, "relay ABI");
_Static_assert(sizeof(umbrella_ui_snapshot_t) == 52, "snapshot ABI");
/* Target calls use normal xtensa-esp-elf windowed C ABI:
 * 0x420096bd call8 void create_dashboard(void)
 * 0x42009779 call8 void apply_snapshot(const umbrella_ui_snapshot_t *current,
 *                                     umbrella_ui_snapshot_t *previous)
 * 0x4200977c call8 uint32_t lv_timer_handler(void)
 * Original apply_snapshot updates previous via memcpy(previous,current,52).
 */
