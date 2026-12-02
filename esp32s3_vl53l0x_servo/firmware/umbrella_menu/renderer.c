#include "renderer.h"
#include "snapshot.h"

#include <stdbool.h>

extern const unsigned char menu_bg[], menu_fan[], menu_states[];

enum {
    SCREEN_W = 480, SCREEN_H = 320, FAN_W = 114, FAN_H = 106, FAN_FRAMES = 36,
    FAN_PERIOD_MS = 1200, CHANNELS = 4, ROW_PITCH = 51,
    TEXT_X = 293, TEXT_Y = 74, TEXT_W = 96, TEXT_H = 16, STRIP_H = 4, UNIT_GAP = 5,
    COLOR_TEXT = 0xffbe, COLOR_MUTED = 0xbd95
};

struct glyph {
    uint16_t offset;
    uint8_t advance, width, height, left, above_baseline;
};
#include "font_masks.h"

struct state_patch {
    unsigned x, y, w, h, offset;
};

/* Each region has successive OFF and ON photographs. Lamps have different glass. */
static const struct state_patch blower = {178, 115, 80, 29, 0};
static const struct state_patch relay = {192, 210, 50, 21, 80 * 29 * 4};
enum { LAMPS_OFFSET = (80 * 29 + 50 * 21) * 4, LAMP_W = 22, LAMP_H = 27 };

static void draw_state(const struct state_patch *patch, bool enabled)
{
    unsigned offset = patch->offset + (enabled ? 2 * patch->w * patch->h : 0);
    menu_blit(patch->x, patch->y, patch->w, patch->h, menu_states + offset);
}

static void draw_lamp(unsigned i, bool active)
{
    const struct state_patch patch = {
        421, 50 + i * ROW_PITCH, LAMP_W, LAMP_H, LAMPS_OFFSET + i * LAMP_W * LAMP_H * 4
    };
    draw_state(&patch, active);
}

static void draw_fan(unsigned frame)
{
    menu_blit(60, 78, FAN_W, FAN_H, menu_fan + frame * FAN_W * FAN_H * 2);
}

/* Same RGB565 per-channel 5-bit-opacity interpolation as LVGL 8.4 with
 * LV_COLOR_MIX_ROUND_OFS=0. The LCD accepts the high byte first. */
static uint16_t mix_ink(uint16_t back, uint16_t ink, unsigned level)
{
    const unsigned alpha = (level * 17 + 4) >> 3;
    const unsigned inv = 32 - alpha;
    const unsigned r = ((ink >> 11) * alpha + (back >> 11) * inv) >> 5;
    const unsigned g = (((ink >> 5) & 63) * alpha + ((back >> 5) & 63) * inv) >> 5;
    const unsigned b = ((ink & 31) * alpha + (back & 31) * inv) >> 5;
    return (uint16_t)((r << 11) | (g << 5) | b);
}

static unsigned glyph_strip(uint8_t *strip, unsigned strip_y, unsigned left, char ch, uint16_t color)
{
    const struct glyph *glyph = &menu_glyphs[(unsigned char)ch - '+'];
    const unsigned top = TEXT_H - glyph->height - glyph->above_baseline;
    const unsigned first = top > strip_y ? top : strip_y;
    const unsigned bottom = top + glyph->height;
    const unsigned end = bottom < strip_y + STRIP_H ? bottom : strip_y + STRIP_H;
    for (unsigned y = first; y < end; ++y) {
        unsigned index = (y - top) * glyph->width;
        uint8_t *pixel = strip + ((y - strip_y) * TEXT_W + left + glyph->left) * 2;
        for (unsigned col = 0; col < glyph->width; ++col, ++index, pixel += 2) {
            uint8_t pair = menu_coverage[glyph->offset + index / 2];
            unsigned alpha = index & 1 ? pair & 15 : pair >> 4;
            uint16_t bg = (uint16_t)((unsigned)pixel[0] << 8 | pixel[1]);
            uint16_t result = mix_ink(bg, color, alpha);
            pixel[0] = (uint8_t)(result >> 8);
            pixel[1] = (uint8_t)result;
        }
    }
    return glyph->advance;
}

/* Up to four digits, or a saturated 9999+ readout. The string always fits in 6 bytes. */
static const char *value_text(bool valid, uint16_t mm, char text[6])
{
    if (!valid) return "---";
    if (mm > 9999) return "9999+";
    char *cursor = text + 5;
    *cursor = 0;
    do {
        *--cursor = (char)('0' + mm % 10);
        mm /= 10;
    } while (mm);
    return cursor;
}

static void draw_value(unsigned i, bool valid, uint16_t mm)
{
    char digits[6];
    const char *text = value_text(valid, mm, digits);
    const unsigned screen_y = TEXT_Y + ROW_PITCH * i;
    uint8_t strip[STRIP_H * TEXT_W * 2];
    for (unsigned y = 0; y < TEXT_H; y += STRIP_H) {
        for (unsigned row = 0; row < STRIP_H; ++row) {
            const uint8_t *bg = menu_bg + ((screen_y + y + row) * SCREEN_W + TEXT_X) * 2;
            uint8_t *dest = strip + row * TEXT_W * 2;
            for (unsigned k = 0; k < TEXT_W * 2; ++k) dest[k] = bg[k];
        }
        unsigned x = 0;
        for (const char *s = text; *s; ++s) {
            x += glyph_strip(strip, y, x, *s, valid ? COLOR_TEXT : COLOR_MUTED);
        }
        if (valid) {
            x += UNIT_GAP;
            x += glyph_strip(strip, y, x, 'm', COLOR_MUTED);
            glyph_strip(strip, y, x, 'm', COLOR_MUTED);
        }
        menu_blit(TEXT_X, screen_y + y, TEXT_W, STRIP_H, strip);
    }
}

void menu_draw_initial(void)
{
    struct menu_runtime *runtime = menu_state();
    runtime->running = false;
    runtime->frame = 0;
    runtime->animation_start_ms = 0;
    menu_blit(0, 0, SCREEN_W, SCREEN_H, menu_bg);
    draw_fan(0);
    draw_state(&blower, false);
    draw_state(&relay, false);
    for (unsigned i = 0; i < CHANNELS; ++i) {
        draw_lamp(i, false);
        draw_value(i, false, 0);
    }
}

static bool usable(const umbrella_ui_sample_t *sample)
{
    return sample->valid && !sample->hard_fault;
}

static bool near(const umbrella_ui_sample_t *sample)
{
    return usable(sample) && sample->distance_mm > 0 && sample->distance_mm < 100;
}

void menu_apply(const void *next_status, void *previous_status)
{
    const umbrella_ui_snapshot_t *next = next_status;
    umbrella_ui_snapshot_t *previous = previous_status;
    struct menu_runtime *runtime = menu_state();
    bool running = next->relay_running != 0;
    if (running != runtime->running) {
        runtime->running = running;
        runtime->animation_start_ms = menu_now_ms();
        if (runtime->frame != 0) draw_fan(0);
        runtime->frame = 0;
        draw_state(&blower, running);
        draw_state(&relay, running);
    }
    for (unsigned i = 0; i < CHANNELS; ++i) {
        const umbrella_ui_sample_t *now = &next->samples[i];
        const umbrella_ui_sample_t *old = &previous->samples[i];
        bool valid = usable(now);
        if (near(now) != near(old)) draw_lamp(i, near(now));
        if (valid != usable(old) || (valid && now->distance_mm != old->distance_mm)) {
            draw_value(i, valid, now->distance_mm);
        }
    }
    /* Preserve the GUI task's original snapshot copy, including its opaque bytes. */
    const uint8_t *source = next_status;
    uint8_t *dest = previous_status;
    for (unsigned i = 0; i < sizeof(*previous); ++i) dest[i] = source[i];
}

void menu_animate(void)
{
    struct menu_runtime *runtime = menu_state();
    if (!runtime->running) return;
    uint32_t elapsed = menu_now_ms() - runtime->animation_start_ms;
    unsigned frame = (elapsed % FAN_PERIOD_MS) * FAN_FRAMES / FAN_PERIOD_MS;
    if (frame != runtime->frame) {
        runtime->frame = (uint8_t)frame;
        draw_fan(frame);
    }
}
