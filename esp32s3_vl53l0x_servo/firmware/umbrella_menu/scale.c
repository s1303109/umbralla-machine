#include "bus.h"
#include "renderer.h"
#include <stddef.h>

/* Source (240,150) maps to panel (240,160) at 26/25 scale on both axes.
 * At destination pixel d, sample the source containing its center d + 1/2.
 * This gives floor((50*d + bias)/52), including for partial redraws. */
enum {
    PANEL_W = 480, PANEL_H = 320,
    SCALE_NUM = 26, SCALE_DEN = 25,
    STEP = 2 * SCALE_DEN, DIVISOR = 2 * SCALE_NUM,
    X_BIAS = SCALE_DEN + (2 * 240 * SCALE_NUM) - (2 * 240 * SCALE_DEN),
    Y_BIAS = SCALE_DEN + (2 * 150 * SCALE_NUM) - (2 * 160 * SCALE_DEN)
};

/* First destination pixel that samples source coordinate s or later. The
 * minimum sample is clamped to zero, extending source row zero to the top. */
static unsigned first_dest(unsigned s, int bias, unsigned panel_limit)
{
    int n = (int)s * DIVISOR - bias;
    if (s == 0 || n <= 0) return 0;
    unsigned d = ((unsigned)n + STEP - 1) / STEP;
    return d < panel_limit ? d : panel_limit;
}

static void scale_row(uint8_t *dest, unsigned count, const uint8_t *src, unsigned phase)
{
    /* Advance the source on 25 out of every 26 destination pixels. */
    for (unsigned col = 0; col < count; ++col) {
        *dest++ = src[0];
        *dest++ = src[1];
        phase += STEP;
        if (phase >= DIVISOR) {
            src += 2;
            phase -= DIVISOR;
        }
    }
}

void menu_blit(unsigned x, unsigned y, unsigned w, unsigned h, const uint8_t *source)
{
    if (x >= PANEL_W || y >= PANEL_H || !w || !h) return;
    unsigned limit_x = w < PANEL_W - x ? x + w : PANEL_W;
    unsigned limit_y = h < PANEL_H - y ? y + h : PANEL_H;
    unsigned left = first_dest(x, X_BIAS, PANEL_W);
    unsigned top = first_dest(y, Y_BIAS, PANEL_H);
    unsigned right = first_dest(limit_x, X_BIAS, PANEL_W);
    unsigned bottom = first_dest(limit_y, Y_BIAS, PANEL_H);
    if (left >= right || top >= bottom) return;

    const unsigned width = right - left;
    const unsigned x_numer = left * STEP + X_BIAS;
    const unsigned source_col = x_numer / DIVISOR - x;
    const unsigned phase = x_numer % DIVISOR;
    const bool slow = x == 0 && y == 0 && w == PANEL_W && h == PANEL_H;
    uint8_t row[PANEL_W * 2];
    unsigned previous_y = PANEL_H;
    menu_window(left, top, width, bottom - top);
    for (unsigned d = top; d < bottom; ++d) {
        int y_numer = (int)d * STEP + Y_BIAS;
        unsigned source_y = y_numer > 0 ? (unsigned)y_numer / DIVISOR : 0;
        if (source_y != previous_y) {
            size_t index = (size_t)(source_y - y) * w + source_col;
            scale_row(row, width, source + 2 * index, phase);
            previous_y = source_y;
        }
        menu_pixels(row, width * 2, slow);
    }
    menu_window_end();
}
