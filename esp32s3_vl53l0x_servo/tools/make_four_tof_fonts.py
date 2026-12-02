#!/usr/bin/env python3
"""Generate the R4 LVGL distance glyphs from MENU.png for its 480 × 320 panel."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PROJECT = Path(__file__).resolve().parents[1]
ART = PROJECT.parent / "MENU.png"
OUTPUT = PROJECT / "firmware/r4_controller/main/assets/menu_fonts.c"
# Six glyphs from Inter at wght=675, opsz=14. The subset and OFL ship together.
FALLBACK = Path(__file__).parent / "menu_font/digits_subset.ttf"
# Inclusive ink bounds in the full-size artwork. The sample readouts are 82, 156, 241.
INK = {
    "8": (887, 298, 921, 346),
    "2": (928, 298, 960, 346),
    "1": (887, 531, 905, 577),
    "5": (915, 531, 948, 578),
    "6": (954, 530, 988, 578),
    "4": (923, 764, 958, 810),
    "m": (981, 325, 1009, 346),
}
# First-ink to first-ink distances in the original 82/156/241 samples,
# scaled to panel pixels. The final character's advance includes its right bearing.
ADVANCE = {"1": 9, "2": 12, "4": 13, "5": 13, "6": 13, "8": 14, "m": 11}


def sample_ink(art, char):
    left, top, right, bottom = INK[char]
    width, height = right - left + 1, bottom - top + 1
    alpha = Image.new("L", (width, height))
    # The unit is a muted gray embedded in the art. Estimate its opacity relative
    # to its own foreground color so the renderer applies the new card tint once.
    foreground = 184 if char == "m" else 253
    for row in range(height):
        y = top + row
        before = art.getpixel((left - 3, y))[1]
        after = art.getpixel((right + 3, y))[1]
        for col in range(width):
            background = before + (after - before) * (col + 3) / (width + 5)
            green = art.getpixel((left + col, y))[1]
            coverage = (green - background) / (foreground - background)
            alpha.putpixel((col, row), round(255 * max(0, min(1, coverage))))
    panel_size = (round(width * 480 / art.width), round(height * 320 / art.height))
    return alpha.resize(panel_size, Image.Resampling.LANCZOS)


def fallback_ink(font, char):
    # Render all fallback glyphs at a common scale, including the raised +/-.
    cap = font.getbbox("0", anchor="ls")
    left, top, right, bottom = font.getbbox(char, anchor="ls")
    raster = Image.new("L", (right - left, bottom - top))
    ImageDraw.Draw(raster).text((-left, -top), char, font=font, anchor="ls", fill=255)
    ink_box = raster.getbbox()
    ink = raster.crop(ink_box)
    scale_y = 14 / (cap[3] - cap[1])
    # The reference PNG was scaled from 1448:1086 to 480:320. Match its relative
    # width and the slightly narrower ink of the source digits.
    scale_x = scale_y * (480 / 1448) / (320 / 1086) * 0.96
    size = (round(ink.width * scale_x), max(1, round(ink.height * scale_y)))
    baseline_shift = round((cap[3] - (top + ink_box[3])) * scale_y)
    return ink.resize(size, Image.Resampling.LANCZOS), baseline_shift


def pack_alpha(image):
    values = [(v * 15 + 127) // 255 for v in image.tobytes()]
    if len(values) % 2:
        values.append(0)
    return bytes((a << 4) | b for a, b in zip(values[::2], values[1::2]))


def emit_font(name, glyphs, line_height):
    chars = sorted(glyphs)
    first, last = ord(chars[0]), ord(chars[-1])
    bitmap = bytearray()
    descriptors = ["    {0},"]
    for char in chars:
        image, advance, bearing, offset_y = glyphs[char]
        descriptors.append(
            f"    {{.bitmap_index={len(bitmap)}, .adv_w={advance * 16}, "
            f".box_w={image.width}, .box_h={image.height}, "
            f".ofs_x={bearing}, .ofs_y={offset_y}}},  /* {char} */"
        )
        bitmap.extend(pack_alpha(image))
    byte_rows = ["    " + ", ".join(f"0x{b:02x}" for b in bitmap[i:i + 12]) + ","
                 for i in range(0, len(bitmap), 12)]
    unicode_values = ", ".join(str(ord(char) - first) for char in chars)
    return "\n".join([
        f"static const uint8_t {name}_bitmap[] = {{", *byte_rows, "};",
        f"static const lv_font_fmt_txt_glyph_dsc_t {name}_glyphs[] = {{",
        *descriptors, "};",
        f"static const uint16_t {name}_unicode[] = {{{unicode_values}}};",
        f"static const lv_font_fmt_txt_cmap_t {name}_cmap[] = {{{{",
        f"    .range_start={first}, .range_length={last - first + 1}, .glyph_id_start=1,",
        f"    .unicode_list={name}_unicode, .list_length={len(chars)},",
        "    .type=LV_FONT_FMT_TXT_CMAP_SPARSE_TINY,", "}};",
        f"static lv_font_fmt_txt_glyph_cache_t {name}_cache;",
        f"static const lv_font_fmt_txt_dsc_t {name}_data = {{",
        f"    .glyph_bitmap={name}_bitmap, .glyph_dsc={name}_glyphs, .cmaps={name}_cmap,",
        f"    .cmap_num=1, .bpp=4, .cache=&{name}_cache,", "};",
        f"const lv_font_t {name} = {{",
        "    .get_glyph_dsc=lv_font_get_glyph_dsc_fmt_txt,",
        "    .get_glyph_bitmap=lv_font_get_bitmap_fmt_txt,",
        f"    .line_height={line_height}, .base_line=3, .dsc=&{name}_data,", "};",
    ])


def emit_wire_font(glyphs):
    """Emit the same packed masks for the small freestanding display driver."""
    packed = bytearray()
    metrics = []
    for char, (image, advance, bearing, offset_y) in sorted(glyphs.items()):
        metrics.append(f"    ['{char}' - '+'] = {{{len(packed)}, {advance}, {image.width}, "
                       f"{image.height}, {bearing}, {offset_y}}},")
        packed.extend(pack_alpha(image))
    bitmap = ["    " + ", ".join(f"0x{v:02x}" for v in packed[i:i + 12]) + ","
              for i in range(0, len(packed), 12)]
    return "\n".join([
        "/* Generated by tools/make_four_tof_fonts.py. Includes Inter fallback masks",
        " * under SIL OFL 1.1 (tools/menu_font/Inter-OFL.txt). */",
        "static const struct glyph menu_glyphs[] = {", *metrics, "};",
        "static const uint8_t menu_coverage[] = {", *bitmap, "};", "",
    ])


def main():
    art = Image.open(ART).convert("RGB")
    if art.size != (1448, 1086):
        raise ValueError("MENU.png dimensions must be 1448 × 1086 for these ink bounds")
    digits = {c: (sample_ink(art, c), ADVANCE[c], 1, 0) for c in INK if c != "m"}
    font = ImageFont.truetype(str(FALLBACK), 192)
    for char in "+-0379":
        ink, offset = fallback_ink(font, char)
        digits[char] = (ink, ink.width + 2, 1, offset)
    unit = {"m": (sample_ink(art, "m"), ADVANCE["m"], 0, 0)}
    wire_font = PROJECT / "firmware/umbrella_menu/font_masks.h"
    wire_font.write_text(emit_wire_font(digits | unit), encoding="utf-8")
    OUTPUT.write_text(
        "/* Generated by tools/make_four_tof_fonts.py. Sampled MENU artwork and\n"
        " * Inter fallback glyphs (SIL OFL 1.1, tools/menu_font/Inter-OFL.txt). */\n"
        '#include "lvgl.h"\n\n'
        + emit_font("menu_distance_font", digits, 19) + "\n\n"
        + emit_font("menu_unit_font", unit, 11) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
