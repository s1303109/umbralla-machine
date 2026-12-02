"""Build the display-only extension against the exact umbrella_four_tof 100 kHz app.

Use the ESP-IDF 5.5 Python environment with the xtensa-esp32s3-elf toolchain on PATH.
The input and output are factory application images, both at partition offset 0x10000.
"""
import hashlib
import io
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from elftools.elf.elffile import ELFFile
from esptool.bin_image import ESP32S3FirmwareImage

HERE = Path(__file__).resolve().parent
DIST = HERE.parents[2] / "dist"
ASSETS = HERE.parent / "r4_controller/main/assets"
BASE = DIST / "umbrella_four_tof-1.1.4-four-tof-100k.bin"
OUTPUT = DIST / "umbrella_four_tof-1.1.4-100k-menu-large-test.bin"
BASE_SHA = "17bedd44b295354cd4ea6f118ac927616090c7ef5e2bc72210bcf03010f02149"
PAGE = 0x10000
DROM = 0x3C040020
IROM = 0x42000020
RODATA_END_LITERAL = 0x420001A0
SEGMENT_LAYOUT = (
    (DROM, 115624), (0x3FC95000, 13232), (0x40374000, 2192),
    (IROM, 235384), (0x40374890, 67244), (0x50000000, 32),
)
# Only direct calls in the LCD task. The task continues to service its original
# status queue. The replacement renderer writes directly to the panel.
UI_CALLS = (
    (0x420096BA, 0x42009518, "menu_panel_init"),
    (0x420096BD, 0x420090B4, "menu_draw_initial"),
    (0x420096C2, 0x42015424, None),  # lv_refr_now(NULL)
    (0x420096C5, 0x420095AC, "menu_panel_show"),
    (0x42009779, 0x42009194, "menu_apply"),
    (0x4200977C, 0x4201AD1C, "menu_animate"),
)
ART = (
    ("menu_bg", "lvgl_background.rgb565", 480 * 320 * 2),
    ("menu_fan", "lvgl_fan_frames.rgb565", 36 * 114 * 106 * 2),
    ("menu_states", "lvgl_states.rgb565", 22984),
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def align(value, size):
    return (value + size - 1) // size * size


def read_image(data):
    image = ESP32S3FirmwareImage(io.BytesIO(data))
    require(image.append_digest and image.stored_digest == image.calc_digest, "image SHA-256 mismatch")
    require(image.checksum == image.calculate_checksum(), "ESP image checksum mismatch")
    require(image.data_length + 32 == len(data), "unexpected data after application")
    for seg in image.segments:
        if image.is_flash_addr(seg.addr):
            require((seg.file_offs + 8) % PAGE == seg.addr % PAGE, "flash MMU alignment mismatch")
    return image


def link_payload(work, text_address, rodata_address):
    gcc = shutil.which("xtensa-esp32s3-elf-gcc")
    if not gcc:
        raise SystemExit("Activate ESP-IDF before building (source /opt/esp/idf/export.sh).")
    linker = str(Path(gcc).with_name("xtensa-esp32s3-elf-ld"))
    art_source = ['.section .menu_assets,"a",@progbits']
    for symbol, filename, size in ART:
        path = ASSETS / filename
        require(path.stat().st_size == size, f"unexpected length of {filename}")
        # Link the source binaries directly, with no format conversion or copying to DRAM.
        art_source.extend([".balign 4", f".global {symbol}", f"{symbol}:", f'.incbin "{path}"'])
    (work / "assets.S").write_text("\n".join(art_source) + "\n")
    flags = ["-Os", "-std=gnu11", "-ffreestanding", "-fno-builtin", "-fno-common",
             "-fno-stack-protector", "-mtext-section-literals", "-mlongcalls",
             "-ffunction-sections", "-fdata-sections", "-Wall", "-Wextra", "-Werror"]
    for name in ("renderer", "transport", "scale"):
        subprocess.run([gcc, *flags, "-c", HERE / f"{name}.c", "-o", f"{name}.o"], cwd=work, check=True)
    subprocess.run([gcc, "-c", "assets.S", "-o", "assets.o"], cwd=work, check=True)
    (work / "menu.ld").write_text(f"""
ENTRY(menu_draw_initial)
PROVIDE(memset = 0x400011e8);
PROVIDE(memcpy = 0x400011f4);
SECTIONS {{
  .menu_rodata {rodata_address:#x} : {{ *(.rodata .rodata.* .srodata .srodata.*) *(.menu_assets) . = ALIGN(4); }}
  .menu_text {text_address:#x} : {{ *(.literal .literal.* .text .text.*) . = ALIGN(4); }}
  /DISCARD/ : {{ *(.comment .note* .eh_frame* .xtensa.info .xt.prop* .xt.lit*) }}
}}
""")
    libgcc = subprocess.check_output([gcc, "-print-libgcc-file-name"], text=True).strip()
    subprocess.run([linker, "--no-relax", "-T", "menu.ld", "renderer.o", "transport.o",
                    "scale.o", "assets.o", libgcc, "-o", "menu.elf"], cwd=work, check=True)
    elf = ELFFile(io.BytesIO((work / "menu.elf").read_bytes()))
    symbol_table = elf.get_section_by_name(".symtab")
    symbols = {sym.name: sym["st_value"] for sym in symbol_table.iter_symbols() if sym.name}
    for section in elf.iter_sections():
        if section["sh_flags"] & 2 and section["sh_size"]:
            require(section.name in (".menu_rodata", ".menu_text"),
                    f"unexpected allocated section {section.name} (extension cannot own static RAM)")
    text = elf.get_section_by_name(".menu_text").data()
    rodata = elf.get_section_by_name(".menu_rodata").data()
    require(align(text_address + len(text), PAGE) == 0x42040000,
            "new instructions exceed original four IROM MMU pages")
    for symbol, file, size in ART:
        offset = symbols[symbol] - rodata_address
        require(offset % 4 == 0 and rodata[offset:offset + size] == (ASSETS / file).read_bytes(),
                f"incorrect embedded {symbol}")
    return text, rodata, symbols


def call8(pc, target):
    origin = (pc & ~3) + 4
    delta = target - origin
    require(target % 4 == 0 and -(1 << 19) <= delta < 1 << 19, "invalid Xtensa CALL8 target")
    return ((((delta // 4) & 0x3FFFF) << 6) | 0x25).to_bytes(3, "little")


def replace(data, address, old, new):
    offset = address - IROM
    require(data[offset:offset + len(old)] == old, f"base bytes differ at {address:#x}")
    require(len(old) == len(new), f"replacement changes instruction width at {address:#x}")
    data[offset:offset + len(old)] = new


def package(base_data, image, work):
    drom, _, _, irom, _, _ = image.segments
    rodata_start = DROM + len(drom.data)
    text_start = IROM + len(irom.data)
    text, rodata, symbols = link_payload(work, text_start, rodata_start)
    # Extend by whole 64 KiB pages so the original mapped IROM file offset
    # retains its MMU alignment. All three original initialized RAM images and RTC
    # image then keep their original segment addresses, sizes, and contents.
    rodata = rodata.ljust(align(len(rodata), PAGE), b"\0")
    rodata_end = rodata_start + len(rodata)
    require(rodata_end + 8 * 1024 * 1024 < 0x3E000000, "insufficient virtual space for 8 MiB PSRAM")
    edited = bytearray(irom.data)
    for pc, original, function in UI_CALLS:
        replacement = bytes.fromhex("f02000")  # Xtensa 3-byte nop
        if function:
            target = symbols[function]
            require(text_start <= target < text_start + len(text), f"not a payload function: {function}")
            replacement = call8(pc, target)
        replace(edited, pc, call8(pc, original), replacement)
    # Two IDF clients share this literal: Cache_Set_IDROM_MMU_Info and
    # s_reserve_drom_region. The other bounds with the same original value
    # delimit TLS and the startup function list and must remain unchanged.
    replace(edited, RODATA_END_LITERAL, struct.pack("<I", rodata_start), struct.pack("<I", rodata_end))
    expected = {seg.addr: seg.data for seg in image.segments}
    expected[DROM] += rodata
    expected[IROM] = bytes(edited) + text
    out = bytearray(base_data[:24])
    checksum = 0xEF
    for seg in image.segments:
        data = expected[seg.addr]
        out.extend(struct.pack("<II", seg.addr, len(data)))
        out.extend(data)
        for byte in data:
            checksum ^= byte
    out.extend(bytes((-len(out) - 1) % 16))
    out.append(checksum)
    out.extend(hashlib.sha256(out).digest())
    result = read_image(bytes(out))
    require(out[:24] == base_data[:24] and len(out) <= 0x800000, "invalid app header or factory capacity")
    require(all(s.data == expected[s.addr] for s in result.segments), "packed segment mismatch")
    require(out[32:32 + 256] == base_data[32:32 + 256], "base application metadata changed")
    print(f"LCD code {text_start:#x}..{text_start+len(text):#x}; "
          f"assets/constant data {rodata_start:#x}..{rodata_end:#x}")
    return out


def main():
    source = BASE.read_bytes()
    require(hashlib.sha256(source).hexdigest() == BASE_SHA, "source is not the approved factory image")
    base_image = read_image(source)
    require(tuple((s.addr, len(s.data)) for s in base_image.segments) == SEGMENT_LAYOUT, "base layout mismatch")
    with tempfile.TemporaryDirectory(prefix="umbrella-menu-") as work:
        packed = package(source, base_image, Path(work))
    with tempfile.NamedTemporaryFile(dir=DIST, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(packed)
            f.flush()
            os.fchmod(f.fileno(), 0o644)
            os.replace(temp, OUTPUT)
        finally:
            temp.unlink(missing_ok=True)
    print(f"{OUTPUT}  {len(packed)} bytes  SHA-256 {hashlib.sha256(packed).hexdigest()}")


if __name__ == "__main__":
    main()
