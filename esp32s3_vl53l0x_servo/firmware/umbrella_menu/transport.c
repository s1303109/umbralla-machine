/* ILI9486, ESP32-S3. The stock firmware configures and resets the same GPIOs
 * before calling menu_panel_init. Only the LCD data and control masks are used. */
#include "renderer.h"
#include "bus.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define GPIO_REG(offset) (*(volatile uint32_t *)(0x60004000u + (offset)))
#define LOW_SET   GPIO_REG(0x08)
#define LOW_CLEAR GPIO_REG(0x0c)
#define HIGH_SET  GPIO_REG(0x14)
#define HIGH_CLEAR GPIO_REG(0x18)
enum {
    CS = 1u << (38 - 32), RS = 1u << (39 - 32), WR = 1u << (40 - 32),
    RD = 1u << (41 - 32), D7 = 1u << (47 - 32),
    DATA_LOW = (0x3fu << 13) | (1u << 21)
};

/* Fixed symbols from this chip's ROM and the hash-pinned host image. */
static void delay_us(unsigned us)
{
    ((void (*)(unsigned))0x40000600u)(us);
}

struct menu_runtime *menu_state(void)
{
    /* First two 32-bit label slots from the original (now replaced) GUI. */
    _Static_assert(sizeof(struct menu_runtime) <= 8, "old GUI storage capacity");
    return (struct menu_runtime *)0x3fc98b28u;
}

uint32_t menu_now_ms(void)
{
    uint64_t us = ((uint64_t (*)(void))0x403753ecu)();
    return (uint32_t)(us / 1000u);
}

static inline void data_bus(unsigned byte)
{
    unsigned low = ((byte & 0x3fu) << 13) | ((byte & 0x40u) << 15);
    LOW_CLEAR = DATA_LOW & ~low;
    LOW_SET = low;
    if (byte & 0x80u) HIGH_SET = D7;
    else HIGH_CLEAR = D7;
}

/* Use the proven 2 us setup, strobe, and hold for commands and the first
 * full-screen transfer. Address window commands always use these timings. */
static void write_slow(unsigned byte)
{
    data_bus(byte);
    delay_us(2);
    HIGH_CLEAR = WR;
    delay_us(2);
    HIGH_SET = WR;
    delay_us(2);
}

static inline void pixel_wait(void)
{
    /* 40 CPU cycles at the original firmware's 160 MHz is at least 250 ns. */
    __asm__ volatile(".rept 40\n nop\n .endr" ::: "memory");
}

static inline void write_pixel_byte(unsigned byte)
{
    data_bus(byte);
    pixel_wait();
    HIGH_CLEAR = WR;
    pixel_wait();
    HIGH_SET = WR;
    pixel_wait();
}

static void command(unsigned cmd, const uint8_t *data, unsigned length)
{
    HIGH_CLEAR = CS | RS;
    write_slow(cmd);
    HIGH_SET = RS;
    for (unsigned i = 0; i < length; ++i) write_slow(data[i]);
    HIGH_SET = CS;
}

void menu_panel_init(void)
{
    /* The perfboard marking at the top of the user's photo is upright while
     * the old 0xe8 dashboard is upside down. MX/MY rotate it through 180°. */
    static const uint8_t orientation = 0x28;
    static const uint8_t rgb565 = 0x55;
    static const uint8_t rate[] = {0xb0, 0x11};
    static const uint8_t power1[] = {0x0e, 0x0e}, power2[] = {0x41, 0x00};
    static const uint8_t power3 = 0x55, vcom[] = {0, 0, 0, 0};
    static const uint8_t gamma_pos[] = {
        15, 31, 28, 12, 15, 8, 72, 152, 55, 10, 19, 4, 17, 13, 0};
    static const uint8_t gamma_neg[] = {
        15, 50, 46, 11, 13, 5, 71, 117, 55, 6, 16, 3, 36, 32, 0};
    HIGH_SET = CS | RS | WR | RD;
    command(0x01, NULL, 0);
    delay_us(120000);
    command(0x11, NULL, 0);
    delay_us(120000);
    command(0x3a, &rgb565, 1);
    command(0xb1, rate, sizeof(rate));
    command(0xc0, power1, sizeof(power1));
    command(0xc1, power2, sizeof(power2));
    command(0xc2, &power3, 1);
    command(0xc5, vcom, sizeof(vcom));
    command(0xe0, gamma_pos, sizeof(gamma_pos));
    command(0xe1, gamma_neg, sizeof(gamma_neg));
    command(0x20, NULL, 0);
    command(0x36, &orientation, 1);
}

void menu_panel_show(void)
{
    command(0x29, NULL, 0);
    delay_us(150000);
    ((int (*)(const char *, ...))0x400005d0u)(
        "MENU4 dashboard sent: 480x320; scale=104%%; ToF J3/J4/J12/J13; fan=36 frames\n");
}

void menu_window(unsigned x, unsigned y, unsigned w, unsigned h)
{
    unsigned right = x + w - 1, bottom = y + h - 1;
    const uint8_t columns[] = {x >> 8, x, right >> 8, right};
    const uint8_t rows[] = {y >> 8, y, bottom >> 8, bottom};
    command(0x2a, columns, sizeof(columns));
    command(0x2b, rows, sizeof(rows));
    HIGH_CLEAR = CS | RS;
    write_slow(0x2c);
    HIGH_SET = RS;
}

void menu_pixels(const uint8_t *pixels, unsigned count, bool slow)
{
    const uint8_t *end = pixels + count;
    if (slow) {
        while (pixels != end) write_slow(*pixels++);
    } else {
        while (pixels != end) write_pixel_byte(*pixels++);
    }
}

void menu_window_end(void)
{
    HIGH_SET = CS;
}
