"""Package checked render/model artifacts without fabrication files or backups."""
from html.parser import HTMLParser
from pathlib import Path
import hashlib
import json
import struct
import zipfile

HERE = Path(__file__).resolve().parent
RENDERS = [
    '01_overall_3d.png', '02_top_layout.png', '03_carrier_closeup.png',
    '04_esp32_exploded.png', '05_external_sensors.png',
]
FILES = [
    'README.md', 'gallery.html', 'esp32s3_complete_assembly.blend',
    'esp32s3_complete_assembly.glb', 'scene_manifest.json',
    'model_validation.json', 'build_scene.py', 'model_carrier_board.py',
    'model_external_modules.py', 'export_and_check.py', 'package_delivery.py',
] + ['renders/' + name for name in RENDERS]


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in {'src', 'href'} and value and not value.startswith(('#', 'http', 'data:')):
                self.paths.append(value)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def package():
    report = json.loads((HERE / 'model_validation.json').read_text())
    assert report['status'] == 'passed', 'Scene validation failed'
    assert report['input_blend_sha256_after'] == digest(HERE / 'esp32s3_complete_assembly.blend')
    assert report['export']['glb']['sha256'] == digest(HERE / 'esp32s3_complete_assembly.glb')
    pngs = []
    for name in RENDERS:
        path = HERE / 'renders' / name
        data = path.read_bytes()
        assert data[:8] == b'\x89PNG\r\n\x1a\n', name
        width, height = struct.unpack('>II', data[16:24])
        assert width >= 2000 and height >= 1500, (name, width, height)
        # Verify each PNG chunk's CRC, catching incomplete render output.
        import zlib
        pos = 8
        final_chunk = False
        while pos < len(data):
            size = struct.unpack('>I', data[pos:pos + 4])[0]
            kind = data[pos + 4:pos + 8]
            payload = data[pos + 8:pos + 8 + size]
            expected = struct.unpack('>I', data[pos + 8 + size:pos + 12 + size])[0]
            assert zlib.crc32(kind + payload) & 0xffffffff == expected, (name, kind)
            pos += size + 12
            if kind == b'IEND':
                final_chunk = True
                break
        assert final_chunk and pos == len(data), name
        pngs.append({'file':name, 'pixels':[width,height], 'bytes':len(data), 'sha256':digest(path)})
    links = Links()
    links.feed((HERE / 'gallery.html').read_text())
    assert all((HERE / path).is_file() for path in links.paths), 'Missing gallery asset'
    check = {'status':'passed', 'images':pngs, 'gallery_local_assets_present':True,
             'blend_matches_model_validation':True, 'glb_matches_model_validation':True}
    (HERE / 'delivery_validation.json').write_text(json.dumps(check, ensure_ascii=False, indent=2) + '\n')
    archive = HERE / 'ESP32S3_3D_Assembly.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as out:
        root = 'ESP32S3_3D_Assembly/'
        out.writestr(root + 'OPEN_GALLERY.html', '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=visualization3d/gallery.html"><a href="visualization3d/gallery.html">開啟 3D 圖集</a>')
        for name in FILES + ['delivery_validation.json']:
            out.write(HERE / name, root + 'visualization3d/' + name)
        snapshot = HERE.parent / 'reports/pre_fabrication_2026-10-31/geometry_snapshot.json'
        out.write(snapshot, root + 'reports/pre_fabrication_2026-10-31/geometry_snapshot.json')
    with zipfile.ZipFile(archive) as inp:
        assert inp.testzip() is None, 'ZIP integrity check failed'
        members = inp.namelist()
    check['archive'] = {'file':archive.name, 'bytes':archive.stat().st_size,
                        'members':len(members), 'crc_check':'passed', 'sha256':digest(archive)}
    (HERE / 'delivery_validation.json').write_text(json.dumps(check, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(check, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    package()
