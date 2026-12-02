#pragma once

#include <stdint.h>

struct menu_runtime {
    uint32_t animation_start_ms;
    uint8_t frame;
    uint8_t running;
};

void menu_draw_initial(void);
void menu_apply(const void *next, void *previous);
void menu_animate(void);

/* Supplied by the adapter for the specific umbrella_four_tof firmware image. */
struct menu_runtime *menu_state(void);
uint32_t menu_now_ms(void);
void menu_blit(unsigned x, unsigned y, unsigned w, unsigned h,
               const unsigned char *wire_rgb565);
