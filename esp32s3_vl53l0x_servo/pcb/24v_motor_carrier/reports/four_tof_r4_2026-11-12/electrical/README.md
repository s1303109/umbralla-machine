# R4 獨立逐腳／銅箔審核：PASS

審核來源為正式 R4 PCB 與 `fabrication/prototype_r4_2026-11-12_final/reports/netlist.xml`，沒有修改 CAD 或裝置程式。

- PCB SHA-256：`2f0963df86f80f6db493ab3c2e5b6da7f98210de30319bbc4a7342c1cdd62ef2`
- Native XML SHA-256：`2ecdce22f3cb7cf3adbb2f131ae05a23f7cbfb162d9aeef7f656ac936eb9e4c9`
- [23 項逐腳查核](pin_audit.json)全部通過：24 footprints、120 PTH + 3 NPTH = 123 pads、17 NC、34 functional nets、24 application GPIO。
- [120 腳逐列對照](all_120_pins.csv)：實際 PCB、原生 schematic XML、contract、connector CSV、wiring CSV／BOM 與獨立手列期望值一致。期望表在 [expected_r4.py](expected_r4.py)，不由 contract 生成。
- J5/R4/R5 與 HC nets 已移除；GPIO5/6 分別只連 ToF3/4 XSHUT，無分壓或板端拉高；J12/J13 pin1 為 3V3、pin5 為獨立 NC。Motor+/−、D1 K/A、relay、LCD、DHT11、water 配置保持預期。
- [獨立銅箔幾何查核](copper_audit.json)重建 pads、430 tracks、57 vias、8 filled-zone polygons；2550 個同層異 net 配對全部通過，最小距離 **0.227062640 mm**。各 layer 計入同一 PTH／via 的銅箔，因此 JSON 中 pad/via shape count 為實體數量的兩倍。
- 新 J13 pin5 NC 與 +5V_IN 的距離為 F.Cu **0.270 mm**、B.Cu **0.353899052 mm**；沒有接觸。所有 J13 與 XSHUT 焊盤對其他 net 的最近距離均列在銅箔 JSON。

上述是靜態 CAD 與幾何證據。實際模組供電、上拉電壓、總 I²C 負載、四顆光學互擾與實體整機尚未驗證。現有 HC 韌體原樣保留，與 R4 四 ToF 配置不相容；完整啟動與 MCU-only reset 前提見 [地址／電壓審閱](address_and_voltage_review.md)。

從 repo root 重跑只讀查核：

```sh
/tmp/kicad10-runtime/python pcb/24v_motor_carrier/reports/four_tof_r4_2026-11-12/electrical/audit_pins.py --netlist pcb/24v_motor_carrier/fabrication/prototype_r4_2026-11-12_final/reports/netlist.xml
/tmp/kicad10-runtime/python pcb/24v_motor_carrier/reports/four_tof_r4_2026-11-12/electrical/audit_copper.py
```

工具需要 KiCad 10 `pcbnew`；銅箔腳本另需 Shapely。JSON 記錄目前 source hashes，來源有變更時應重新審核。
