"""Regenerate the four-channel R4 artwork from MENU.png and the legacy LVGL assets.

Run with Python 3, Pillow, and the Lato TrueType fonts installed.
"""
from pathlib import Path
import struct

from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parents[1]
LEGACY = ROOT / "main/assets"
ASSETS = ROOT / "firmware/r4_controller/main/assets"
FONT_DIR = Path("/usr/share/fonts/truetype/lato")
STACK = (276, 49, 464, 251)
SOCKETS = ("J3", "J4", "J12", "J13")
BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))


def rgb_pixels(image):
    return struct.iter_unpack("3B", image.tobytes())


def encode(image, origin):
    """Match the original menu's big-endian, ordered-dithered RGB565."""
    output = bytearray()
    for i, pixel in enumerate(rgb_pixels(image)):
        x, y = origin[0] + i % image.width, origin[1] + i // image.width
        threshold = (BAYER[y % 4][x % 4] + 0.5) / 16
        r, g, b = (min(n, int(v * n / 255 + threshold))
                   for v, n in zip(pixel, (31, 63, 31)))
        output.extend(struct.pack(">H", r << 11 | g << 5 | b))
    return output


def clean_glass(source):
    """Interpolate the smooth original glass only beneath the old markings and edges."""
    glass = source.crop(STACK)
    keep = Image.new("L", glass.size)
    draw = ImageDraw.Draw(keep)
    for top, bottom in ((0, 62), (67, 132), (136, 201)):
        draw.rounded_rectangle((2, top + 3, 185, bottom - 3), radius=8, fill=255)
    for top in (0, 67, 136):
        draw.rectangle((9, top + 7, 87, top + 34), fill=0)     # icon and two labels
        draw.rectangle((12, top + 34, 89, top + 59), fill=0)  # distance and mm
        draw.rectangle((146, top + 10, 164, top + 30), fill=0)
    # Broad interpolation recovers the colour field, then close interpolation
    # joins it smoothly to the pixels that already have the original glass.
    smooth = glass.filter(ImageFilter.GaussianBlur(11))
    for radius, rounds in ((6, 16), (2, 18), (1, 8)):
        for _ in range(rounds):
            smooth.paste(glass, (0, 0), keep)
            smooth = smooth.filter(ImageFilter.BoxBlur(radius))
    smooth.paste(glass, (0, 0), keep)
    return smooth


def print_mask(sample, ink=255):
    """Recover letter coverage against the satin sampled above and below the print."""
    green = sample.getchannel("G")
    mask = Image.new("L", sample.size)
    for x in range(sample.width):
        top = green.getpixel((x, 0))
        bottom = green.getpixel((x, sample.height - 1))
        for y in range(sample.height):
            ground = top + (bottom - top) * y / (sample.height - 1)
            alpha = 255 * (green.getpixel((x, y)) - ground - 2) / max(1, ink - ground - 2)
            mask.putpixel((x, y), max(0, min(255, round(alpha))))
    return mask


def sensor_titles(source, artwork):
    first = print_mask(source.crop((325, 59, 350, 70)))
    second = print_mask(source.crop((325, 126, 350, 137)))
    titles = [first, second]
    # MENU also contains a '3' in SENSOR 3 and a '4' in the 241 mm readout.
    # Sample these from the full-resolution original before matching the printed
    # title numeral's cap height. MENU compresses vertically on the 480x320 panel.
    for region, ink in (((353, 208, 361, 217), 164), ((305.5, 222, 318.5, 242), 255)):
        size = (artwork.width / 480, artwork.height / 320)
        box = tuple(round(c * size[i % 2]) for i, c in enumerate(region))
        glyph = print_mask(artwork.crop(box), ink)
        left, top, right, bottom = glyph.point(lambda a: 255 if a >= 65 else 0).getbbox()
        glyph = glyph.crop((left - 1, top - 1, right + 1, bottom + 1))
        title = Image.new("L", first.size)
        title.paste(first.crop((0, 0, 18, first.height)), (0, 0))
        title.paste(glyph.resize((5, 7), Image.Resampling.LANCZOS), (18, 2))
        titles.append(title)
    return titles


def make_stack(source, glass, artwork):
    size = glass.size
    scale = 4
    mask = Image.new("L", (size[0] * scale, size[1] * scale))
    edge = mask.copy()
    for i in range(len(SOCKETS)):
        box = (0, i * 51 * scale, size[0] * scale - 1, (i * 51 + 48) * scale - 1)
        ImageDraw.Draw(mask).rounded_rectangle(box, 8 * scale, fill=255)
        ImageDraw.Draw(edge).rounded_rectangle(box, 8 * scale, outline=255, width=2)
    # Recover the darker satin behind the three new gaps using the original glass tint.
    satin = glass.point([max(0, c - delta) for delta in (29, 23, 21) for c in range(256)])
    # The original satin is exposed along both outer edges. Carry it through the
    # ends of the new gaps and around the rounded corners without a vertical seam.
    left, top, right, _ = STACK
    for y in range(size[1]):
        for inset in range(10):
            weight = (10 - inset) / 10
            for x, neighbor in ((inset, left - 1), (size[0] - 1 - inset, right)):
                outside = source.getpixel((neighbor, top + y))
                inside = satin.getpixel((x, y))
                satin.putpixel((x, y), tuple(round(c + weight * (edge - c))
                                             for c, edge in zip(inside, outside)))
    cards = Image.composite(glass, satin, mask.resize(size, Image.Resampling.LANCZOS))
    cards = Image.composite(cards.point(lambda c: min(255, c + 17)), cards,
                            edge.resize(size, Image.Resampling.LANCZOS))

    # Extract the printed ToF icon from the first card as a coverage mask so the
    # four instances retain their native highlights against each card's own satin.
    icon_box = (287, 61, 318, 81)
    icon = source.crop(icon_box)
    reference = glass.crop((11, 12, 42, 32))
    alpha = Image.new("L", icon.size)
    alpha.putdata([max(0, min(255, round(255 * (c[1] - b[1] - 5) / (248 - b[1] - 5))))
                   for c, b in zip(rgb_pixels(icon), rgb_pixels(reference))])
    titles = sensor_titles(source, artwork)
    subtitle = ImageFont.truetype(str(FONT_DIR / "Lato-Regular.ttf"), 29)
    for i, socket in enumerate(SOCKETS):
        y = i * 51
        cards.paste((248, 241, 239), (11, y + 2, 42, y + 22), alpha)
        cards.paste("white", (49, y + 2, 74, y + 13), titles[i])
        caption = Image.new("L", (80, 40))
        ImageDraw.Draw(caption).text((0, 0), socket, font=subtitle, fill=152, anchor="lt")
        caption = caption.resize((23, 10), Image.Resampling.LANCZOS)
        cards.paste("#f4e8e1", (50, y + 14, 73, y + 24), caption)
    return cards


def make_lamp(cards, source, glass, row, active):
    # Transfer the pink and neutral photographic highlights onto the local glass.
    source_y = 57 if active else 124
    sample = source.crop((421, source_y, 443, source_y + 27))
    reference = glass.crop((145, source_y - 49, 167, source_y - 22))
    top = row * 51 + 1
    background = cards.crop((145, top, 167, top + 27))
    result = background.copy()
    for y in range(6, 22):
        for x in range(3, 19):
            radius = ((x - 10.5) ** 2 + (y - 13) ** 2) ** 0.5
            weight = min(1, max(0, (8 - radius) / 1.5))
            delta = [c - r for c, r in zip(sample.getpixel((x, y)), reference.getpixel((x, y)))]
            result.putpixel((x, y), tuple(max(0, min(255, round(b + d * weight)))
                            for b, d in zip(background.getpixel((x, y)), delta)))
    return result


def main():
    artwork = Image.open(ROOT.parent / "MENU.png").convert("RGB")
    source = artwork.resize((480, 320), Image.Resampling.LANCZOS)
    glass = clean_glass(source)
    cards = make_stack(source, glass, artwork)
    background = bytearray((LEGACY / "lvgl_background.rgb565").read_bytes())
    patch = encode(cards, STACK[:2])
    for y in range(cards.height):
        start = 2 * ((STACK[1] + y) * 480 + STACK[0])
        width = 2 * cards.width
        background[start:start + width] = patch[y * width:(y + 1) * width]
    (ASSETS / "lvgl_background.rgb565").write_bytes(background)
    left_states = 2 * 2 * (80 * 29 + 50 * 21)
    states = bytearray((LEGACY / "lvgl_states.rgb565").read_bytes()[:left_states])
    for row in range(len(SOCKETS)):
        for active in (False, True):
            states.extend(encode(make_lamp(cards, source, glass, row, active), (421, 50 + 51 * row)))
    (ASSETS / "lvgl_states.rgb565").write_bytes(states)


if __name__ == "__main__":
    main()
