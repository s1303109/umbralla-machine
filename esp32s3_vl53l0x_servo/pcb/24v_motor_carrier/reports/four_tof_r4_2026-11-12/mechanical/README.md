# R4 獨立機械／孔位審核：PASS

[機械審核 JSON](mechanical_audit.json)的 15 項查核全部通過，來源 PCB SHA-256 為 `2f0963df86f80f6db493ab3c2e5b6da7f98210de30319bbc4a7342c1cdd62ef2`。

- 板框、91.44 × 76.20 mm 外包尺寸與 1.60 mm 厚度不變。移除 J5/R4/R5 後的 117 個保留焊盤，其中心、尺寸、孔徑、形狀與方向全部不變；保留元件位置／包絡也不變。
- J13 在舊 J5 anchor **(155.254, 68.735) mm**，0°。由左至右 pin1–6 為 **3V3/GND/SCL12/SDA11/NC/XSHUT6**；pin1 方形焊盤，節距 2.54 mm、孔徑 1.10 mm、焊盤 2.00 mm。
- J13 generic F.Fab 最近元件為 J1，間隙 **5.08 mm**；courtyard 間隙 **4.22 mm**，均無重疊且全部在板內。J13 孔對其他孔的最小孔緣間隙 **1.003884 mm**。
- A1 獨立量得 22+22 孔、2.54 mm 節距、25.40 mm 排距。其 generic body 延伸到 USB 缺口內的情形與 baseline 相同，仍需實際開發板與插頭試裝。
- 元件／固定孔共 **123**（120 PTH + 3 NPTH）；另有 57 via holes，PCB 總鑽孔 **180**。1:1 裝配圖呈現 123 個元件／固定孔，沒有將過孔誤當作插座孔。
- 條件式 Q2 TO-92 body projection 與 R1/R2/R3 均不重疊；最小參考間隙 0.60 mm。這不是對手上 S9014 C331 廠牌、實際 pin order 或成形高度的確認。

可直接檢視的圖件：

- [1:1 A4 橫向孔位 PDF](dimension_check_r4_1to1.pdf)：以 Actual size／100% 列印，關閉 Fit／Shrink；先量 100 mm 標尺。已由 PDF 本身驗得頁面 297 × 210 mm、標尺 100.000153 mm。
- [1:1 圖預覽](dimension_check_r4_1to1.png)與 [SVG 原圖](dimension_check_r4_1to1.svg)；PNG 預覽不能用來保證列印比例。
- [簡潔正面配置圖](pcb_front_r4.png)與 [SVG](pcb_front_r4.svg)：J13 藍色、J12 綠色，已目視確認腳號／元件標籤。
- [123 個元件／固定孔座標 CSV](component_holes_r4.csv)：包含中心位置、孔徑、焊盤尺寸和 net。

無牌插座外殼、腳截面、接觸額定值與真實零件裝配仍需試裝／量測；本圖不證明實體板已製造或通電。`baseline_readonly.kicad_pcb` 是由唯讀 R3 備份解出的比較資料，**不是 R4 製板來源**。

從 repo root 重跑：

```sh
/tmp/kicad10-runtime/python pcb/24v_motor_carrier/reports/four_tof_r4_2026-11-12/mechanical/audit_mechanical.py
```

腳本只讀原始 CAD，僅在本資料夾寫入圖件與結果；依賴 KiCad 10 `pcbnew`、Shapely 及 `rsvg-convert`。
