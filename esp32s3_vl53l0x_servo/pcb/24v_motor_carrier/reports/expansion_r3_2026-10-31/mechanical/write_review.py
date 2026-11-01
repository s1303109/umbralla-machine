"""Publish the mechanical review only after source-bound drawings exist."""
from pathlib import Path
import hashlib
import json
import subprocess
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
PCB = PROJECT / 'esp32s3_24v_carrier.kicad_pcb'


def main():
    evidence = json.loads((HERE/'dimension_review_evidence.json').read_text())
    data = json.loads((HERE/'geometry_snapshot.json').read_text())
    sha = hashlib.sha256(PCB.read_bytes()).hexdigest()
    assert evidence['source_pcb_sha256'] == data['sha256'] == sha
    parts = {p['ref']:p for p in data['components']}
    count = sum(len(c['pads']) for c in data['components'])
    rows = []
    for ref, purpose in [('J10','DHT11'),('J11','水位板'),('J12','未來第三顆 ToF')]:
        c = parts[ref]
        pads = sorted(c['pads'],key=lambda p:int(p['pin']))
        names = '／'.join('NC' if not p['net'] or str(p['net']).startswith('unconnected-')
                         else str(p['net']) for p in pads)
        rows.append(f"| {ref} {purpose} | {len(pads)} | {c['position_mm'][0]:.3f}, {c['position_mm'][1]:.3f} | {c['rotation_deg']:.1f}° | {names} |")
    width,height = data['outline_dimensions_mm']
    text = f'''# R3 尺寸與裝配核對

直接讀取本次 R3 的 KiCad 10 PCB，來源 SHA-256：`{sha}`。本機構流程只讀 CAD，沒有更改來源 PCB、原理圖或韌體。

- [1：1 裝配尺寸 PDF](dimension_check_r3_1to1.pdf)：A4 橫向，列印選「實際大小／100%」，關閉符合頁面與縮放。先確認下方 100 mm 校正尺，再把排母和開發板對準孔位乾裝。
- [向量 SVG](dimension_check_r3_1to1.svg)、[螢幕預覽](dimension_check_r3_1to1_preview.png)。
- [原生前視線路／絲印 SVG](pcb_front_r3.svg)、[原生前視預覽](pcb_front_r3.png)。
- [完整幾何快照](geometry_snapshot.json)、[逐元件尺寸 CSV](component_dimensions_r3.csv)、[比例與來源證據](dimension_review_evidence.json)。

PDF 實體頁面為 297 × 210 mm，PDF 內校正尺的向量長度為 {evidence['pdf_verified_100mm_ruler_lengths_mm'][0]:.6f} mm。這無法控制印表機縮放，紙張仍需自行量尺。圖面為元件面俯視，未鏡像。

## 新增外接母座

| 接口 | 腳數 | 錨點 X, Y（CAD 絕對 mm） | 旋轉 | 第 1 腳起網路順序 |
| --- | --- | --- | --- | --- |
{chr(10).join(rows)}

三組新增母座均已核對 **2.54 mm 孔距、Ø1.10 mm 目標鑽孔、2.00 × 2.00 mm 焊盤**，標稱環寬 0.45 mm；第 1 腳以方形焊盤辨認。它們提供線束接口，感測器模組保持在 PCB 外，不代表整片模組的外框可以直接疊在母座位置。

J10 線束依藍色 DHT11 實物的 VCC／DAT／GND；J11 依水位板 S／+／-。J12 是 ToF3 預留母座，順序為 3V3／GND／SCL／SDA／INT-NC／XSHUT，第 5 腳不接。模組上標示的 GPIO1／INT 與 ESP32 的 GPIO1 類比輸入不同，不要互接。

**HC-SR04 與 ToF3 共用 GPIO5，兩者不得同時接入。** 未來使用 ToF3 前先拔除 HC，再使用對應的三顆 ToF 韌體；目前 J12 是接口預留，第三顆 ToF 尚未實物驗證。R3 原理圖及電氣檢查不能代替該項實測。

## 機構檢查範圍

| 項目 | 本次 CAD 結果 |
| --- | --- |
| 板框／板厚 | {width:.2f} × {height:.2f} mm／{data['thickness_mm']:.2f} mm，雙層 |
| 元件與固定孔焊盤 | {count} 個中心，均逐一比對 KiCad 10 native pcbnew |
| 新增母座 F.Fab 本體包絡 | 與其他 F.Fab 包絡無交疊；包絡屬一般短段排母假設 |
| A1 開發板 | 兩排各 22 腳，2.54 mm 孔距、25.40 mm 排距、Ø1.10 mm 目標鑽孔 |
| J1／J8／J9 | 保留 R2 的 2.54 mm 排母，Ø1.10 mm 鑽孔、2.00 mm 焊盤 |
| R1～R5 | 7.62 mm 孔距、Ø0.80 mm 鑽孔；本體參考 6.8 × 2.6 mm |
| R4／R5 | 10kΩ／15kΩ，保留 ECHO 分壓修正 |
| D1 | 15.24 mm 孔距、Ø1.60 mm 鑽孔；有環 K 接馬達切換正極 |
| Q2 | S9014 C331，E/B/C 功能孔，仍需確認實物腳序與彎腳 |
| ToF1／ToF2 供電 | JP2／JP3 短接 1–2＝3.3V；圖面以藍線表示 |
| 固定孔 | 三個 Ø2.70 mm 非鍍孔，固定件外形仍需實物核對 |

**排母的塑膠本體尺寸、高度、引腳截面與公差尚無廠牌料號或實測值。** 本圖中 3P／6P 母座採短段本體包絡；若使用更長的一整條排母，額外塑膠長度必須另外核對，不能以相同 2.54 mm 腳距推定不會干涉。孔徑與孔距通過不等於實物裝配、公差及接點電流全部通過。

Q2 另沿用 R2 的條件式本體包絡核對：[詳細 JSON](q2_resistor_conditional_clearance.json)。參考最大 4.7 × 3.7 × 4.7 mm 的 TO-92 本體、平面到引腳平面 1.1～1.4 mm，兩種可能朝向與 R1～R3 本體投影均不重疊；最小條件間距 {evidence['minimum_conditional_Q2_body_gap_mm']:.2f} mm。這不辨認持有零件的廠牌，不核准任意彎腳或傾斜。焊接前仍需同時乾裝 Q2、電阻與母座。

新母座、開發板、USB 線及線束需要實物插拔／外殼空間核對。DHT11／水位板的麵包板實測證據由上層 R3 報告保存；此圖不將麵包板成功等同新製 PCB 已送電。送廠使用 R3 正式 Gerber／鑽孔 ZIP，這張尺寸圖不是製板檔。
'''
    (HERE/'README.md').write_text(text)
    for p in [HERE/'dimension_check_r3_1to1.svg',HERE/'pcb_front_r3.svg']:
        ET.parse(p)
    evidence['artifacts'].update({p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in [HERE/'pcb_front_r3.svg',HERE/'pcb_front_r3.png',HERE/'README.md']})
    (HERE/'dimension_review_evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n')
    assert hashlib.sha256(PCB.read_bytes()).hexdigest() == sha
    print('R3 mechanical report source-bound:',sha)


if __name__ == '__main__':
    main()
