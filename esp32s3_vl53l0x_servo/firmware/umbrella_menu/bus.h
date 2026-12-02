#pragma once

#include <stdbool.h>
#include <stdint.h>

void menu_window(unsigned x, unsigned y, unsigned width, unsigned height);
void menu_pixels(const uint8_t *wire_rgb565, unsigned byte_count, bool slow);
void menu_window_end(void);
