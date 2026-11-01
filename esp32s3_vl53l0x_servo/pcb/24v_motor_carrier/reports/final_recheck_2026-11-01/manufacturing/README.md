# R3 製造資料獨立複查 — 2026-11-01

本次以隔離副本重新執行 KiCad **10.0.8** 原生 ERC、填銅、DRC、原理圖一致性與製造檔匯出。正常設定及「所有原先 ignore 規則全部啟用」兩組皆為 **0 ERC、0 DRC、0 未連接、0 原理圖/PCB 不一致**。沒有改動工作 CAD、既有報告或原送廠 ZIP。[36 個受保護原檔 SHA 核對](source_preservation.json)全部維持基準值。[機器可讀總表](manufacturing_summary.json)彙整本次證據。本結果適用於裸板試製資料；未實際組裝、通電或驗證所有實物規格。

| 本次檢查 | 結果 / 證據 |
|---|---|
| 正常原生檢查、命令與逐孔匯出核對 | [normal/reports/release_audit.json](normal/reports/release_audit.json) |
| 全部 ignore 規則啟用 | [strict_all_ignored_enabled/result.json](strict_all_ignored_enabled/result.json)：DRC 7 項、ERC 4 項啟用後仍零違規，兩份原生 JSON 的 ignored_checks 皆為空 |
| 新 netlist | [normal/reports/netlist.xml](normal/reports/netlist.xml)：26 元件，35 個功能網 + 16 個明示 NC 網，共 51 個 XML 網 |
| 元件 / pad / 孔數 | 26 footprints、125 pads、410 線段、57 vias；122 元件鍍通孔 + 57 via = 179 PTH，另有 3 NPTH，合計 182 孔 |
| 孔檔完整性 | PTH 工具 0.3/0.8/1.0/1.1/1.6 mm；NPTH 2.7 mm。每孔座標、孔徑、鍍通屬性與 PCB 配對，無 NPTH 混入 PTH |
| 原送廠 ZIP 逐層對比 | [export_comparison.json](export_comparison.json)：7 層 Gerber + 2 孔檔 + job，移除明列建立日期後文字完全一致；兩張鑽孔圖整頁 200 dpi 像素完全一致 |
| 125 個 pad 與舊 R3 機構資料 | [mechanical_summary.json](mechanical_summary.json)：中心、尺寸、形狀、孔徑、net 全部一致；26 footprint 的位置、旋轉及 F.Fab/F.CrtYd 界線一致 |
| 絲印 | [silkscreen_inventory.json](silkscreen_inventory.json)：45 個可見文字，全部高 1.0 mm、有效筆寬 0.15 mm；無低於嘉立創字高 1.0 / 筆寬 0.1 mm 要求者。以字到露銅 0.15 mm 再執行原生檢查亦零違規 |

獨立幾何量測見 [geometry_verification.json](geometry_verification.json)。以新填銅的實際 pad、線段、via 與填銅多邊形計算，並逐一比對阻焊 Gerber 圓形/矩形開窗的尺寸、位置與數量：

| 項目 | 實際最小值 | 參照嘉立創 FR4 雙面 1 oz 能力 |
|---|---:|---:|
| 走線寬 | 0.254 mm | 0.10 mm |
| 不同網銅距 | 0.227063 mm | 0.10 mm |
| 銅到銑切板邊 | 0.250500 mm | 0.20 mm |
| 元件鍍通孔焊環 | 0.350 mm | 建議 0.25 / 極限 0.18 mm |
| via 焊環 | 0.200 mm | 外徑比內徑至少大 0.10 mm（單側 0.05 mm） |
| 元件鍍通孔彼此孔邊距 | 1.440 mm | 0.45 mm |
| 全部孔彼此孔邊距 | 0.777631 mm | via 孔距 0.20 mm |
| via 與元件鍍通孔孔邊距 | 0.781061 mm | 本次保守對照 0.45 mm |
| 阻焊開窗間橋寬 | 0.540 mm | 1 oz 各顏色至少 0.13 mm |

正反面各有 125 個 pad 開窗，與原生 pad 的位置、形狀、尺寸完全配對；57 個 via 均為雙面蓋油，無 via 開窗。輪廓為單一閉合 8 邊、91.44 × 76.20 mm、1.6 mm 厚，包含右側 3.81 × 22.86 mm USB 缺口。沒有銅超出板形。

工作 PRO 與凍結 PRO 的 SHA 不同，原始 JSON 恰有 5 處差異：3 個 td_enabled:false 鍵省略，net_colors / netclass_assignments 由 {} 變成 null。數值 DRC 規則、嚴重程度與整套 ERC 設定完全相同。兩種 PRO 各自配合相同 R3 CAD 執行原生檢查皆通過，重新匯出的製造幾何都與舊 ZIP 相同，因此這些差異沒有改變**本版**檢查結果或送廠幾何；未推論未來重新編輯的所有預設偏好都相同。見 [project_settings_difference.json](project_settings_difference.json)。

幾何對比只排除 Gerber/Excellon 明示 CreationDate 與含建立時間的標頭註解、job 的 Header.CreationDate。未排除孔工具、座標、網名、光圈、極性、單位、阻焊、板框等資料。鑽孔圖使用整頁像素比較；實際孔幾何另以 Excellon 與 PCB 逐孔核對。原始與新匯出資料的 SHA 均保留。

排針腳距皆已量得符合設計：A1 兩排各 22 孔、2.54 mm 腳距、25.40 mm 排距；J1–J12 與 JP1–JP3 都是 2.54 mm；R1–R5 為 7.62 mm、D1 為 15.24 mm / 1.6 mm 孔徑。全部通用 F.Fab / F.CrtYd 界線沒有彼此重疊。A1 通用本體界線在 USB 缺口上方懸出 0.640 mm，是模組外凸的機構條件，實際接頭、線材與外殼須乾插確認。

無料號排母只確認 2.54 mm 腳距，外殼、腳粗、插孔餘量及額定電流仍未確認；YD-ESP32-S3 V1.5 的實物尺寸與 Q2 真正廠牌、腳序、引腳彎折亦未量測。Q2 以 JSCJ TO-92 的 4.7 × 3.7 mm 參考外形、兩種朝向及 lead-plane 範圍重新核對 R1、R2、R3，最小條件式本體間距 0.600 mm；此值不代表已辨認手上 S9014 C331 或核准其實際引腳折彎。

重現命令（工作目錄為載板專案目錄；所有輸出留在本目錄）：

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 reports/final_recheck_2026-11-01/manufacturing/run_normal.py
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 reports/final_recheck_2026-11-01/manufacturing/run_strict_and_frozen.py
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 reports/final_recheck_2026-11-01/manufacturing/compare_exports.py
PYTHONDONTWRITEBYTECODE=1 /tmp/kicad10-runtime/python reports/final_recheck_2026-11-01/manufacturing/inventory_silkscreen.py
PYTHONDONTWRITEBYTECODE=1 /tmp/kicad10-runtime/python reports/final_recheck_2026-11-01/manufacturing/verify_geometry.py
PYTHONDONTWRITEBYTECODE=1 /tmp/kicad10-runtime/python reports/final_recheck_2026-11-01/manufacturing/verify_mechanical.py
```

上述腳本會重建本次 recheck 目錄內的副本和結果；閱讀既有證據不需執行。正常 release 各原生命令保存在 release_audit.json；strict / frozen 命令與輸出保存在各自 result.json / *.log。新 ZIP 位於 normal/，僅供本次複查；既有正式 R3 ZIP 維持原檔，SHA256 為 `1ff28e6a22b1b49a8b7753f4cbb53d0f3d8db0df7ebf2a5d9425397c80059663`。
