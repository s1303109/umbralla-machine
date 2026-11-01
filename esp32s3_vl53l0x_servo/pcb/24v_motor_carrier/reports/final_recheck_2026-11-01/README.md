# R3 最終送廠重查（2026-11-01）

**本輪重新執行檢查後，R3 可作少量裸 PCB 試製。125 個焊盤的設計接線核對、嚴格 ERC／DRC，以及送廠 ZIP 的銅箔連通性均通過；未發現必須修改 CAD 的確定錯接。新 PCB 尚未製造、焊接或實際送電，整機帶負載仍未放行。**

本次沒有操作 USB、序列埠、燒錄器或實體電源。原有 CAD、韌體與最終送廠 ZIP 維持本輪開始時的內容；本資料夾保存新的原生輸出、逐腳核對、電路模型與證據。全部輸入／輸出雜湊及檢查結果見 [最終重查 JSON](final_review.json) 和 [證據清單](evidence_manifest.json)。

## 實際送廠的檔案

使用原本這份已重新核對的 **[ESP32S3_CARRIER_PROTOTYPE_FAB.zip](../../fabrication/prototype_r3_2026-10-31_final/ESP32S3_CARRIER_PROTOTYPE_FAB.zip)**。

| 下單項目 | 本版規格 |
|---|---|
| 板材／層數 | FR-4／2 層 |
| 板框尺寸 | **91.44 × 76.20 mm**，保留右側天線切口 |
| 板厚／銅厚 | **1.6 mm／外層 1 oz** |
| 阻焊／字符 | 綠色阻焊、白色字符；過孔蓋油 |
| 表面處理 | 依下單選擇；既有擬真圖使用銀色無鉛噴錫 |
| 出貨形式 | 單片裸板，非元件組裝；先少量試製 |
| 電測 | 下單要求每片短路／斷路電測，依工廠可提供的全測方案 |

ZIP SHA-256：`1ff28e6a22b1b49a8b7753f4cbb53d0f3d8db0df7ebf2a5d9425397c80059663`。

新匯出的 Gerber／鑽孔與此 ZIP 的實際製造資料一致。比較只排除明列的產生日期；孔座標、孔徑、線寬、極性、阻焊、板框、層別與網路屬性全部保留比對。鑽孔 PDF 另作整頁像素比對。[詳細比對](manufacturing/export_comparison.json)。

## 本輪重新完成的檢查

| 項目 | 本輪結果 | 證據 |
|---|---|---|
| 原生正常規則 | ERC 0、DRC 0、未連線 0、原理圖一致性問題 0 | [正常檢查](manufacturing/normal/reports/release_audit.json) |
| 原先忽略的規則 | 在隔離副本啟用全部 7 項 DRC、4 項 ERC 忽略規則；仍為 0 問題，沒有加入排除 | [嚴格檢查](manufacturing/strict_and_frozen_summary.json) |
| 全焊盤核對 | 125／125 通過；含 122 電鍍焊盤、3 NPTH 固定孔，16 個刻意 NC 已逐一辨識 | [逐腳 CSV](electrical/pin_by_pin_125.csv)／[JSON](electrical/pin_by_pin_125.json) |
| 韌體／接頭／料表 | 24 個 GPIO、63 個接頭／跳帽端點及元件值一致；158 項靜態檢查零失敗 | [電氣審核](electrical/electrical_audit.md) |
| 送廠銅箔實際連通性 | 直接從原 ZIP 重建正反面銅箔、扣除鑽孔，再以 179 個鍍通孔接合兩層；35 組功能網路沒有開路或異網短接 | [銅箔結果](independent/factory_copper_check.json)／[122 電鍍焊盤對照](independent/factory_copper_per_pin.csv) |
| 故障偵測反證 | 在記憶體中刪除 HC_TRIG 走線會檢出斷路；加入電源跨接銅箔會檢出短路。未改原 ZIP | [故障注入結果](independent/fault_detection_check.json) |
| 幾何／鑽孔／阻焊 | 26 封裝、125 焊盤、57 via、182 鑽孔；板框閉合，元件開窗與 via 蓋油正確 | [幾何核對](manufacturing/geometry_verification.json) |
| 尺寸與原 R3 機構資料 | 重新讀取原生焊盤及封裝幾何，核對孔距、排距和原機構快照；實物尺寸仍有條件 | [機構摘要](manufacturing/mechanical_summary.json) |
| 絲印 | 45 個可見文字，高 1.00 mm、有效筆畫 0.15 mm；另按工廠門檻重跑原生檢查通過 | [絲印核對](manufacturing/silkscreen_inventory.json) |
| 模擬送電 | ngspice 42 重新執行 85 個案例；正常與負面條件皆保留，並作公式／KCL 交叉核對 | [互動波形](simulation/demo.html)／[模擬說明](simulation/README.md) |

NC 包含 A1 未使用的 13 腳，以及 J2-16／J3-5／J12-5；這些不是漏接。A1 的 USB／PSRAM 等腳在載板留空，也不代表開發板內部沒有使用。

原生幾何與 ZIP 兩條獨立檢查途徑取得相符數值：

| 實際幾何 | 最小值 |
|---|---|
| 走線線寬 | 0.254 mm |
| 異網銅箔間距 | 約 0.22706 mm |
| 銅箔到銑切板邊 | 0.25050 mm |
| 元件 PTH 焊環 | 0.35000 mm |
| via 焊環 | 0.20000 mm |
| 任兩鑽孔孔邊間距 | 約 0.77763 mm |
| 插件 PTH 彼此孔邊間距 | 1.44000 mm |
| 阻焊橋 | 0.54000 mm |

本輪直接取得的 [嘉立創官方 FR-4 製程能力](https://www.jlc.com/portal/vtechnology.html) 支援本版 1 oz 的線寬／間距、銑邊距離、插件焊環和孔間距；[HTML 快照](independent/jlc_capabilities.html) 與 [文字快照](independent/jlc_capabilities_text.txt) 已保留。這些是製造幾何條件，不是載流額定或實物插合證明。

目前工作 `.kicad_pro` 與原凍結版有 5 個序列化差異：三個原本為 false 的 `td_enabled` 欄位省略，兩個空 map 變成 null。原生規則／電氣設定相同；分別使用兩份 PRO 重查、匯出，結果與原 ZIP 一致。詳見 [差異](manufacturing/project_settings_difference.json)；本輪沒有重寫工作 PRO。

## 送電模擬能證明的範圍

- **ECHO 分壓：**目前 R4＝10k、R5＝15k。在輸入 4.75～5.25V、電阻各 ±5% 時，GPIO6 約 2.7348～3.2748V，符合明列 3V3＝3.2～3.4V 的直流條件。實際脈波高電位仍須至少約 4.43V；不是已量到這個值。
- **Q2／K2：**通用 NPN、指定輸入負載情境下可拉低 IN；另保留弱上拉、重置與兩個 5V 域不同步的情境。未知實物門檻使這些情境不能一概判為 OFF。500Ω 壓力情境約 10.967mA，已超過原定總集電電流 10mA 目標，不能把它當成已確認的正常負載。
- **馬達／D1：**理想 24V、8Ω／5mH 模型確認 D1 方向與高側切斷後續流路徑；續流約 3A 不代表實物二極體、排母或接點已通過額定／溫升驗證。
- **DHT／I²C：**加入上拉與線電容掃描。弱上拉／大電容可使 DHT 脈波漏判；400kHz I²C 也有超出上升時間限制的假設角落。實際模組上拉、電容與波形未知，沒有據此擅改阻值。
- **水位：**J11 的 S 到 GPIO1 的理想傳遞接近 1:1；ADC 的可量測範圍與可接受訊號電位分開處理。接近 3.3V 可能先達滿刻度，不能將 raw 值當成已校準水深或百分比。

模型沒有完整模擬 ESP32、LCD、ToF、DHT11 或繼電器模組的內部電路。Q2／D1 參數、馬達電感、線路電容等假設與原始數據都在 [模擬報告](simulation/README.md)；沒有用通用模型代替手上實物的廠牌證明。

## 完整裝配與帶載仍未放行的原因

| 尚缺證據 | 對實際使用的影響 |
|---|---|
| 無牌 2.54 mm 排母的腳粗、本體與額定電流 | 腳距正確仍不能保證插合或承受馬達電流；J1 GND 還有共用回流 |
| S9014 C331 真實 E／B／C、YD V1.5 實物 44 腳與尺寸 | 公開原廠腳圖／功能孔核對，仍須實物乾裝及腳序確認 |
| K1／K2 的輸入電流、門檻及重置／掉壓狀態 | 不能僅靠軟體初始化保證負載全時段 OFF；K1 的 5V 上拉是否會回灌也待確認 |
| ESP32 開發板 USB 到 5V 排針的實際供電方向 | 原廠公開圖有二極體及 0Ω 選配，不能直接假設 USB 可反供載板全部 5V 模組；收板後先量 |
| D-50B 的輕載／交叉負載與馬達啟動 | 原廠 24V 額定 1A，無法據此保證商品資料曾列 3A 堵轉的馬達啟動需求；兩路電壓須實測 |
| ToF 上拉／XSHUT、模組總負載、線束與溫升 | 基本網路相符仍不能替代電位、通訊及熱測試 |

供電資料及限制見 [Mean Well 原廠規格](https://www.meanwell.com/Upload/PDF/D-50/D-50-SPEC.PDF)；YD 電路及實物證據界限見 [電氣審核](electrical/electrical_audit.md)。這些待確認事項已列入 [收板後首次送電檢查表](electrical/first_powerup_checklist.md)，包括斷電導通、低壓限流、逐片模組、繼電器無負載及各腳實測記錄。

**目前裝配設定：**保留 HC-SR04；J12 留空；ToF1／2 各用 3.3V，JP2／JP3 均裝 1–2 跳帽。USB 單獨自檢時外部 5V／24V 斷開、JP1 開路、J7 拔除並隔離負載；完整外部供電與 USB 同時接入的運作未放行。

## 查核重建與證據

- 製造檢查：[製造說明](manufacturing/README.md)，完整 CLI 指令、隔離來源與原生 JSON 均保留。
- 逐腳：[audit_pins.py](electrical/audit_pins.py)，使用 Python 標準函式庫及專案 S-expression 解析器。
- 工廠銅箔：[check_factory_copper.py](independent/check_factory_copper.py)，需 Shapely 2；拒絕未支援的 Gerber 指令。本版使用圓／矩形 aperture、直線及填充區域。曲線近似與 0.0005 mm 數值接觸容差明列於輸出，並非 IPC 認證 CAM 工具。
- 電路：[run_simulation.py](simulation/run_simulation.py)，需 ngspice 42 或以上；波形可離線開啟。
- 完整證據核對：在專案中執行 `python3 pcb/24v_motor_carrier/reports/final_recheck_2026-11-01/verify_evidence.py`。此命令驗證雜湊與已產出結果，不會冒充重新執行 KiCad／SPICE 或實體量測。

之前的洞洞板／麵包板有效讀值與 LCD 恢復紀錄，屬於前一次實物配置的歷史證據；本輪沒有把它們標成新 R3 PCB 的送電結果。
