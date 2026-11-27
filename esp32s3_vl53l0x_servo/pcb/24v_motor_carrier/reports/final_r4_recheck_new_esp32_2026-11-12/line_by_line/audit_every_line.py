#!/usr/bin/env python3
"""Read every native conductor; independently compare pins and physical Gerber roots.

Writes this report folder only. No PCB, firmware or serial operations.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import csv
import hashlib
import importlib.util
import itertools
import json
import sys
import xml.etree.ElementTree as ET
import pcbnew as P

HERE = Path(__file__).resolve().parent
PCB = HERE.parents[2]
STEM = 'esp32s3_24v_carrier'
sys.path.insert(0, str(PCB / 'scripts'))
sys.path.insert(0, '/tmp/pcb-geometry-20261031/deps')
from sexpr import parse, child, children
from shapely import affinity, make_valid
from shapely.geometry import Point, LineString, Polygon, box
from shapely.ops import unary_union, polygonize


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def xy(v):
    return (P.ToMM(v.x), P.ToMM(v.y))


def normal(n):
    return n.replace('{slash}', '/')


def disk(pos, r):
    return Point(pos).buffer(r, quad_segs=128)


def csv_write(name, rows):
    with (HERE / name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


META = {
    '+24V': ('馬達電源輸入→K2 COM', '24V；原 D-50B 額定1A', '需確認啟動/堵轉電流、排母/線材承流及電源帶載電壓，商品堵轉3A未被1A電源保證'),
    '+5V_IN': ('外部5V→K1、JP1、K2輸入上拉R3', '5V；設計條件4.75～5.25V', '量待機/帶載電壓；JP1供電方式及R3與K2模組的上電時序未驗證'),
    '+5V_ESP': ('ESP32 5V端、LCD、K2與ToF跳線選擇端', '5V；不可接24V', 'JP1與USB不能形成未確認的雙電源回灌；K2外接負載與LCD供電未實測'),
    '3V3': ('ESP32穩壓器→四顆ToF及DHT11/水位', '3.3V；設計條件3.2～3.4V', '量四片加其他負載的總電流、3V3最低值與穩壓器溫升；裸ESP32自檢無法證明容量'),
    'GND': ('共地與馬達回流', '0V參考；包含馬達回流', '確認J1 COM回流、排母承流和馬達切換時的地彈跳；連通不等於低噪聲或足夠承流'),
    'MOTOR_SW24': ('K2 NO→馬達正極與D1陰極K', '繼電器接通時約24V', '確認D1有條紋端為K、馬達堵轉/飛返、繼電器DC負載額定與排母溫升'),
    'GPIO2_K2_DRIVE': ('GPIO2→R1 1.5k→Q2基極電路', 'GPIO 0/3.3V；HIGH要求K2啟動', '確認實物Q2腳序與K2 IN總下拉電流；單機GPIO自檢未驗證R1/Q2'),
    'Q2_BASE': ('R1、R2 47k與Q2 B', '受VBE與電阻限制；非固定3.3V', '確認S9014 C331實物E/B/C與腳成形；量基極/集極電流及關斷漏電'),
    'K2_IN_L': ('Q2 C、R3 4.7k及外接K2低觸發IN', 'OFF由外部5V上拉，ON由Q2拉低', 'K2取+5V_ESP而R3取+5V_IN；需測不同供電時序，USB-only時J7仍須拔除'),
    'K1_IN_H': ('GPIO7→外接K1高觸發IN', 'GPIO 0/3.3V', '無載板外部下拉；需測模組3.3V門檻、5V上拉倒灌、reset/掉壓期間是否OFF'),
    'TOF1_VIN': ('JP2中點→J3 ToF1 VIN', 'JP2必須1–2選3.3V', '確認跳帽與線束，不能因模組曾可接5V就假定所有I/O電位相容'),
    'TOF2_VIN': ('JP3中點→J4 ToF2 VIN', 'JP3必須1–2選3.3V', '確認跳帽與線束；ToF2無XSHUT，完整斷電仍是故障恢復選項'),
    'DHT11_DAT': ('GPIO42↔J10.2 DHT11資料', '模組3.3V邏輯資料線', '確認模組DAT上拉不接5V、接線順序及本輪實際溫濕度讀值'),
    'WATER_ADC': ('J11.1水位S→GPIO1 ADC1_CH0', '由3.3V供電的模組類比輸出', '不可接5V訊號；量S電壓並校正乾/濕與滿刻度；禁止舊servo PWM輸出到此腳'),
}
for bus in (1, 2):
    pair = 'ToF1/ToF3' if bus == 1 else 'ToF2/ToF4'
    for line, gpio in [('SDA', 8 if bus == 1 else 11), ('SCL', 9 if bus == 1 else 12)]:
        META[f'TOF{bus}_{line}'] = (f'GPIO{gpio}↔{pair}共享I²C {line}',
            '開漏訊號；實際高位由外接模組上拉決定',
            '量並聯上拉阻值/電壓、線長與上升時間；兩顆須逐顆改址，不能同時維持0x29')
for sensor, gpio in [(1, 10), (3, 5), (4, 6)]:
    META[f'TOF{sensor}_XSHUT'] = (f'GPIO{gpio}→ToF{sensor} XSHUT',
        '只拉低／開漏釋放；關閉ESP32內部上拉',
        '確認模組原生合法電壓上拉；不得強推3.3V；R4正式啟動與重啟流程尚未實作')
lcd_gpio = {'RST': 4, 'CS': 38, 'RS': 39, 'WR': 40, 'RD': 41,
            'D0': 13, 'D1': 14, 'D2': 15, 'D3': 16, 'D4': 17, 'D5': 18, 'D6': 21, 'D7': 47}
for signal, gpio in lcd_gpio.items():
    META['LCD_' + signal] = (f'GPIO{gpio}→LCD {signal}', 'ESP32輸出0/3.3V，LCD模組另用5V供電',
        '確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回')


def main():
    native_path = PCB / (STEM + '.kicad_pcb')
    expected_path = PCB / 'reports/four_tof_r4_2026-11-12/electrical/expected_r4.py'
    netlist_path = HERE.parent / 'native/netlist.xml'
    archive = PCB / 'fabrication/prototype_r4_2026-11-12_final/ESP32S3_CARRIER_PROTOTYPE_FAB.zip'
    source_paths = [native_path, PCB / (STEM + '.kicad_sch'), PCB / (STEM + '.kicad_pro'),
                    expected_path, netlist_path, archive]
    before = {str(p.relative_to(PCB)): sha(p) for p in source_paths}
    spec = importlib.util.spec_from_file_location('r4_expected_readonly', expected_path)
    expected_module = importlib.util.module_from_spec(spec)
    # Execute reviewed static table without writing a __pycache__ into frozen evidence.
    exec(compile(expected_path.read_text(), str(expected_path), 'exec'), expected_module.__dict__)
    expected = {(ref, pin): net for ref, pins in expected_module.EXPECTED.items() for pin, net in pins.items()}
    board = P.LoadBoard(str(native_path))
    tree = parse(native_path.read_text())
    shapes, conductors, pads = [], [], {}
    per_net = defaultdict(list)
    edges = [LineString([xy(e.GetStart()), xy(e.GetEnd())]) for e in board.GetDrawings()
             if e.GetLayer() == P.Edge_Cuts]
    outlines = list(polygonize(unary_union(edges)))
    assert len(outlines) == 1
    outline = outlines[0]
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() != P.PAD_ATTRIB_PTH:
                continue
            key = (fp.GetReference(), pad.GetNumber())
            assert key not in pads
            net = normal(pad.GetNetname())
            pos = xy(pad.GetPosition())
            w, h = xy(pad.GetSize())
            if pad.GetShape() == P.PAD_SHAPE_CIRCLE:
                assert abs(w-h) < 1e-9
                geometry = disk(pos, w/2)
            elif pad.GetShape() == P.PAD_SHAPE_RECT:
                geometry = affinity.rotate(box(pos[0]-w/2, pos[1]-h/2, pos[0]+w/2, pos[1]+h/2),
                                           -pad.GetOrientationDegrees(), origin=pos)
            else:
                raise ValueError('Unsupported pad geometry')
            pads[key] = net
            per_net[net].append(key)
            for layer in ('F.Cu', 'B.Cu'):
                shapes.append((layer, net, geometry, 'pad'))
    assert set(pads) == set(expected) and len(pads) == 120
    assert all((pads[k].startswith('unconnected-') if v is None else pads[k] == v) for k, v in expected.items())

    for item in board.GetTracks():
        uid = item.m_Uuid.AsString()
        net = normal(item.GetNetname())
        pos, end = xy(item.GetStart()), xy(item.GetEnd())
        if isinstance(item, P.PCB_VIA):
            width = P.ToMM(item.GetWidth(P.F_Cu))
            assert abs(width - P.ToMM(item.GetWidth(P.B_Cu))) < 1e-9
            geometry = disk(pos, width/2)
            layers, kind, drill = ['F.Cu', 'B.Cu'], 'via', P.ToMM(item.GetDrillValue())
        else:
            assert item.GetClass() == 'PCB_TRACK'
            width = P.ToMM(item.GetWidth())
            geometry = LineString([pos, end]).buffer(width/2, quad_segs=128)
            layers, kind, drill = [board.GetLayerName(item.GetLayer())], 'track', None
        conductors.append({'uuid': uid, 'kind': kind, 'net': net, 'layers': layers,
                           'start': pos, 'end': end, 'width': width, 'drill': drill, 'shape': geometry})
        for layer in layers:
            shapes.append((layer, net, geometry, kind))
    for zone in children(tree, 'zone'):
        net = normal(child(zone, 'net')[-1])
        for part in children(zone, 'filled_polygon'):
            vertices = [list(map(float, v[1:3])) for v in child(part, 'pts')[1:]]
            shapes.append((child(part, 'layer')[1], net, make_valid(Polygon(vertices)), 'zone'))
    groups = defaultdict(list)
    for layer, net, geometry, kind in shapes:
        groups[(layer, net)].append(geometry)
    unions = {k: unary_union(v) for k, v in groups.items()}
    track_rows = []
    for conductor in conductors:
        local = []
        for layer in conductor['layers']:
            d, nearest = min((conductor['shape'].distance(g), net) for (l, net), g in unions.items()
                             if l == layer and net != conductor['net'])
            local.append({'layer': layer, 'different_net_gap_mm': round(d, 9), 'nearest_other_net': nearest})
        minimum = min(local, key=lambda x: x['different_net_gap_mm'])
        edge_gap = conductor['shape'].distance(outline.boundary)
        outside = conductor['shape'].difference(outline).area
        track_rows.append({'uuid': conductor['uuid'], 'kind': conductor['kind'], 'net': conductor['net'],
            'layers': '/'.join(conductor['layers']), 'start_x_mm': conductor['start'][0],
            'start_y_mm': conductor['start'][1], 'end_x_mm': conductor['end'][0], 'end_y_mm': conductor['end'][1],
            'track_width_or_via_pad_mm': conductor['width'], 'via_drill_mm': conductor['drill'] or '',
            'minimum_different_net_gap_mm': minimum['different_net_gap_mm'],
            'nearest_other_net': minimum['nearest_other_net'], 'nearest_layer': minimum['layer'],
            'minimum_copper_to_board_edge_mm': round(edge_gap, 9), 'copper_outside_board_mm2': outside,
            'per_layer_clearance': json.dumps(local, ensure_ascii=False),
            'geometry_result': 'PASS' if minimum['different_net_gap_mm'] >= .199 and edge_gap >= .249 and outside < 1e-8 else 'FAIL'})
    counts = Counter(c['kind'] for c in conductors)
    assert counts == {'track': 430, 'via': 57} and len({c['uuid'] for c in conductors}) == 487
    assert len(conductors) == len(list(board.GetTracks()))
    assert all(r['geometry_result'] == 'PASS' for r in track_rows)
    csv_write('all_430_tracks_57_vias.csv', sorted(track_rows, key=lambda r: (r['net'], r['kind'], r['uuid'])))

    xml = ET.fromstring(netlist_path.read_bytes())
    xml_pins = {(node.attrib['ref'], node.attrib['pin']): net.attrib['name']
                for net in xml.findall('./nets/net') for node in net.findall('node')}
    assert pads == xml_pins
    factory = json.loads((HERE / 'factory_copper_check.json').read_text())
    assert all(factory['checks'].values()) and not factory['opens'] and not factory['shorts']
    assert factory['source_zip_sha256'] == sha(archive) and factory['fresh_netlist_sha256'] == sha(netlist_path)
    fab_rows = list(csv.DictReader((HERE / 'factory_copper_per_pin.csv').open()))
    fab_pins = {(r['reference'], r['pin']): r for r in fab_rows}
    assert set(fab_pins) == set(pads)
    assert all(fab_pins[k]['net'] == v and fab_pins[k]['plated_front_to_back'] == 'True' for k, v in pads.items())
    net_rows = []
    functional = {n for n in per_net if not n.startswith('unconnected-')}
    assert functional == set(META) and len(functional) == 34
    for net, endpoints in sorted(per_net.items()):
        nc = net.startswith('unconnected-')
        ids = sorted({int(fab_pins[k]['copper_component']) for k in endpoints})
        assert len(ids) == 1
        if nc:
            assert len(endpoints) == 1
            role, voltage, pending = '刻意不接', '不供應電源、不作訊號連線', '功能不適用；製成後確認沒有焊橋或誤插'
        else:
            role, voltage, pending = META[net]
        net_segments = [r for r in track_rows if r['net'] == net]
        net_shapes = [(layer, g) for (layer, n), g in unions.items() if n == net]
        gap = min(g.distance(other) for layer, g in net_shapes
                  for (other_layer, other_net), other in unions.items() if other_layer == layer and other_net != net)
        gpios = sorted(g for g, pad in expected_module.GPIO_TO_PAD.items() if ('A1', pad) in endpoints)
        row = {'net': net, 'kind': 'NC' if nc else 'FUNCTIONAL', 'role_zh': role,
               'pad_count': len(endpoints), 'all_endpoints': '; '.join('.'.join(k) for k in sorted(endpoints)),
               'ESP32_GPIO': ','.join(map(str, gpios)), 'track_count': sum(r['kind'] == 'track' for r in net_segments),
               'via_count': sum(r['kind'] == 'via' for r in net_segments),
               'minimum_whole_net_other_net_clearance_mm': round(gap, 9),
               'independent_expected_pinmap': 'PASS', 'fresh_schematic_vs_PCB': 'PASS',
               'actual_Gerber_connectivity': 'PASS', 'actual_Gerber_physical_component_id': ids[0],
               'electrical_operating_condition_zh': voltage,
               'physical_function_status_zh': '不適用：刻意不接' if nc else '待實物驗證，非功能PASS',
               'pending_zh': pending}
        net_rows.append(row)
    assert len(net_rows) == 51 and sum(r['kind'] == 'NC' for r in net_rows) == 17
    assert sum(r['track_count'] for r in net_rows) == 430 and sum(r['via_count'] for r in net_rows) == 57
    assert sum(r['pad_count'] for r in net_rows) == 120
    assert len({r['actual_Gerber_physical_component_id'] for r in net_rows}) == 51
    csv_write('all_34_nets_17_NC.csv', net_rows)
    unchanged = before == {str(p.relative_to(PCB)): sha(p) for p in source_paths}
    assert unchanged
    result = {'status': 'PASS_ALL_NATIVE_CONDUCTORS_AND_51_NETS_CAD_ONLY',
              'generated_utc': datetime.now(timezone.utc).isoformat(), 'source_sha256': before,
              'source_inputs_unchanged': unchanged, 'PCB_modified': False, 'physical_PCB_energized': False,
              'full_functionality_proven': False, 'native_tracks': 430, 'native_vias': 57,
              'unique_conductor_UUIDs': 487, 'plated_pads': 120, 'functional_nets': 34, 'intentional_NC': 17,
              'tagged_Gerber_features_checked': factory['tagged_copper_feature_count'],
              'orphan_or_wrong_net_Gerber_features': factory['orphan_or_wrong_net_features'],
              'conductor_geometry_failures': [r for r in track_rows if r['geometry_result'] != 'PASS'],
              'minimum_conductor_different_net_gap_mm': min(r['minimum_different_net_gap_mm'] for r in track_rows),
              'geometry_method': '128 circle segments/quadrant; all native PTH copper, tracks, vias and saved filled zones included; same-net geometry excluded from each clearance measurement; 1um numerical tolerance on 0.2mm clearance/0.25mm board-edge checks',
              'coverage': {'every_GetTracks_item_once': True, 'all_120_native_PTH_pads_vs_independent_expected_and_XML_and_Gerber': True,
                           'all_51_nets_have_distinct_physical_Gerber_roots': True, 'all_tagged_Gerber_features_join_their_own_pad_net': True},
              'nets': net_rows}
    (HERE / 'line_audit.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    lines = ['# R4 逐條線路檢驗', '',
             '本輪直接讀取 KiCad 原生 PCB 的每一段走線與過孔，並對照獨立預期腳位表、本輪原生原理圖 netlist，以及實際送廠 ZIP 重建的銅箔連通性。未修改 PCB 或韌體。', '',
             '**34 個功能網路、17 個刻意不接網路、430 段走線與 57 個過孔全部涵蓋。CAD／Gerber 檢查通過；每條線的實際電壓、電流及外接設備功能仍標為待測。**', '',
             '## 查閱明細', '',
             '- [34 條功能線＋17 條 NC 全端點／電氣條件 CSV](all_34_nets_17_NC.csv)',
             '- [全部 430 段走線＋57 過孔的座標、線寬、孔徑與逐段間距 CSV](all_430_tracks_57_vias.csv)',
             '- [逐項 JSON 結果](line_audit.json)',
             '- [實際 Gerber 每個銅箔圖元的連通性 CSV](factory_copper_features.csv)',
             '- [實際 Gerber 120 個接腳](factory_copper_per_pin.csv)', '',
             f"逐段對異網銅箔最小間距 {result['minimum_conductor_different_net_gap_mm']:.9f} mm；每段都與不同 net 的焊盤、走線、過孔及填銅比較，並檢查板邊。自身 net 不列入異網間距。銅箔曲線採每象限 128 段近似，0.20 mm／0.25 mm 門檻各保留 1µm 數值容差。", '',
             f"實際 ZIP 另外重建 {factory['tagged_copper_feature_count']} 個帶 net 的銅箔圖元；每個都必須連回自己 net 的焊盤群，未發現孤立或錯網圖元。51 組網路各有獨立物理銅箔連通群。", '',
             '## 34 條功能線：逐條列出', '',
             '表中「通過」只表示原生預期腳位、原理圖、PCB、實際 Gerber 的連通與隔離正確，不是實物功能驗收。', '',
             '| 網路 | 用途 | 全部焊盤端點 | CAD／Gerber | 實物待驗證 |',
             '|---|---|---|---|---|']
    for r in net_rows:
        if r['kind'] == 'FUNCTIONAL':
            lines.append(f"| {r['net']} | {r['role_zh']} | {r['all_endpoints']} | 通過 | {r['pending_zh']} |")
    lines += ['', '## 17 條刻意不接線', '', '| NC 網路 | 焊盤 | CAD／Gerber |', '|---|---|---|']
    for r in net_rows:
        if r['kind'] == 'NC':
            lines.append(f"| {r['net']} | {r['all_endpoints']} | 保持單獨隔離，無異網連接 |")
    lines += ['', '## 實際上電仍不能省略的確認', '',
              '1. **R4 正式韌體未完成。** 原正式程式的超聲波 GPIO5/6 與新 XSHUT 用途衝突。新 ESP32 單機自檢通過不等於四顆 ToF 控制流程已完成。',
              '2. **K1 reset 期間沒有載板外部下拉保證 OFF。** 需要確認 K1 的 3.3V 輸入門檻、是否有5V上拉、重置與掉壓狀態；軟體進入 app 後設 LOW 不能保證 ROM 啟動期間的狀態。',
              '3. **電源模式必須一致。** JP1 不是自動電源切換。K2 模組取 +5V_ESP、R3 上拉取 +5V_IN，需驗證不同上電時序；USB-only 時保持 JP1 開路、外部電源關閉與 J7 拔除。',
              '4. **Q2 要按實物 E/B/C 裝配。** S9014 C331 未知廠牌不能僅憑字樣保證腳序；D1 條紋 K 要接 MOTOR_SW24，A 接 GND。',
              '5. **四顆 ToF 共用3.3V須帶載量測。** JP2/JP3 選1–2；J12/J13固定3.3V。確認上拉電壓/阻值及開漏XSHUT，沒有XSHUT的ToF2需特殊冷／暖重啟流程。',
              '6. **馬達路徑尚無承流與溫升驗收。** D-50B的24V1A與商品3A堵轉資料不相符，無料號排母／線材與繼電器DC馬達能力未確認。這些不能從銅箔連通PASS推定。',
              '7. **GPIO1 水位只作 ADC 輸入。** 模組用3.3V；不可向此腳接5V訊號或恢復舊servo PWM。LCD為自訂J2線束，仍需逐線核對並避免5V讀回。', '',
              '使用者已確認新開發板與原板同款44腳。這項確認和新板單機自檢，仍不等於已製造載板的焊接、外接模組、電源與負載測試。收到實板後應依[送電檢查步驟](../../four_tof_r4_2026-11-12/first_powerup_checklist.md)分階段量測。', '',
              f"來源 PCB SHA256：`{sha(native_path)}`。實際製造 ZIP SHA256：`{sha(archive)}`。", '']
    (HERE / 'README.md').write_text('\n'.join(lines))
    print(json.dumps({k: result[k] for k in ('status', 'native_tracks', 'native_vias', 'unique_conductor_UUIDs',
                 'plated_pads', 'functional_nets', 'intentional_NC', 'tagged_Gerber_features_checked',
                 'minimum_conductor_different_net_gap_mm', 'physical_PCB_energized')}, indent=2))


if __name__ == '__main__':
    main()
