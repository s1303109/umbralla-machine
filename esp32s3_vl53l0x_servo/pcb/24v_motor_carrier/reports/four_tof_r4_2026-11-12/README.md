# R4：四顆 ToF 載板與離線驗證

2026-11-12 完成四顆 VL53L0X 的 PCB 改版：啟用 J12 作為第三顆，新增 J13 作為第四顆，移除超聲波 J5 與分壓電阻 R4/R5。新增的兩片皆依使用者確認採用 6 腳、帶 XSHUT 的外接模組，載板焊 2.54 mm 排母。

**裸板製造資料與下列離線檢查已完成，可用於少量裸板試製。現有裝置程式依要求保留，尚不相容 R4；本次沒有實體 PCB 送電、USB 操作、韌體修改、編譯或燒錄。** 模擬使用明列的條件模型，不能代替四片實物與開發板電源的驗證。

## 使用這一份製造檔

- [R4 Gerber＋鑽孔 ZIP](../../fabrication/prototype_r4_2026-11-12_final/ESP32S3_CARRIER_PROTOTYPE_FAB.zip)
- [R4 正面預覽](mechanical/pcb_front_r4.png)、[1:1 孔位 PDF](mechanical/dimension_check_r4_1to1.pdf)
- [完整接線表](../../connector_pinout.csv)、[120 個電氣接腳核對表](electrical/all_120_pins.csv)
- [離線送電模型展示](simulation/demo.html)、[模擬條件與結果](simulation/README.md)
- [收到實板後的驗證步驟](first_powerup_checklist.md)

ZIP SHA256：`aed72f337e115b2876c526766fd26c9bf325e305f791ee82a44668c438d561b2`，90,887 bytes。包含七個 Gerber 層、分開的 PTH/NPTH 鑽孔及相關圖表。板框維持 **91.44 × 76.20 mm、雙面、1.6 mm**，材料與銅厚沿用 FR-4／1 oz。

舊 R2/R3 製造包保留。舊 `visualization3d/gallery.html` 與 Blender 圖是先前版本，核對本次插座請用上面的 **R4 預覽**。`source_before_r4.zip` 是修改前的來源備份，不是送廠檔。

## 四顆感測器的接線

| 感測器 | 母座 | 電源 | SDA | SCL | XSHUT | 未來使用的 7-bit 位址 |
|---|---|---|---|---|---|---|
| ToF1，原有 6 腳 | J3 | JP2 選 3.3V | GPIO8 | GPIO9 | GPIO10 | bus0：0x30 |
| ToF2，原有 4 腳 | J4 | JP3 選 3.3V | GPIO11 | GPIO12 | 無 | bus1：0x30 |
| ToF3，同款 6 腳 | J12 | 固定 3.3V | GPIO8 | GPIO9 | GPIO5 | bus0：0x31 |
| ToF4，同款 6 腳 | J13 | 固定 3.3V | GPIO11 | GPIO12 | GPIO6 | bus1：0x31 |

J12/J13 第 1～6 腳都是 **3V3、GND、SCL、SDA、NC、XSHUT**；第 5 腳 INT/GPIO1 不接。以方形焊盤辨認第 1 腳，線材另一端必須依模組印字逐線對應。

共使用 **24 個不同 GPIO**：LCD 13、繼電器 2、DHT11 1、水位 1、兩組 I²C 4、三條 XSHUT 3。GPIO5/6 已從超聲波用途改成直接連到 XSHUT，原分壓電路不存在；不要把舊超聲波接線直接插入新母座。其餘保留元件的孔位、位置與板框未變，J13 使用原 J5 附近位置並完成局部改線。

未來韌體要先把有 XSHUT 的感測器拉低，逐顆喚醒與改位址。bus1 必須先讓沒有 XSHUT 的 ToF2 單獨工作並改位址，再喚醒 ToF4。MCU 單獨重啟時 ToF2 可能保留 0x30；目前固定從 0x29 建立裝置的驅動需另加恢復流程。XSHUT 規劃採 **拉低／開漏釋放**，不用 GPIO 強推高或開啟內部 3.3V 上拉；外接模組本身的上拉電壓仍須實測。[位址與電壓審核](electrical/address_and_voltage_review.md)

## 已完成的檢查

| 檢查 | 結果與證據 |
|---|---|
| KiCad 10.0.8 原生 ERC、DRC、未連線、原理圖/PCB 一致性 | 全部 0；[原生結果](cad/native_cad_validation.json) |
| 將原本忽略的 7 項 DRC、4 項 ERC 規則全部啟用 | 仍無違規；[嚴格規則結果](manufacturing/strict_all_ignored_enabled/result.json) |
| 獨立逐腳比對 PCB、原生 netlist、contract、CSV、BOM | 23 項通過；120 個電氣 PTH、3 個固定孔、17 個 NC、34 個功能網路；[逐腳結果](electrical/pin_audit.json) |
| 原生銅箔幾何與新增孔位 | 異網最小間距約 0.227 mm；[銅箔審核](electrical/copper_audit.json)、[機械審核](mechanical/mechanical_audit.json) |
| 最終 ZIP 的實際 Gerber／鑽孔重新重建連通性 | 無斷路、無異網短接，焊盤開窗／過孔蓋油正確；[製造銅箔結果](independent/factory_copper_check.json) |
| Gerber／鑽孔對應來源 PCB | 七層、177 PTH（含 57 vias）＋3 NPTH，合計 180 孔；[製造匯出審核](../../fabrication/prototype_r4_2026-11-12_final/reports/release_audit.json) |
| 板邊、孔距、阻焊、絲印 | [幾何量測](manufacturing/geometry_verification.json)、[絲印檢查](manufacturing/silkscreen_inventory.json) 通過 |
| 從修改前來源重播 R4 生成器 | PCB 幾何與原理圖一致，DRC 0；[重播紀錄](cad/generator_replay_validation.json) |
| 條件電路與啟動模型 | 188 個 ngspice 電路、8 個獨立抽象位址情境；[結果](simulation/results.json) |

123 個元件／固定孔焊盤中，只有 120 個是電氣接腳；固定孔沒有電氣功能。17 個 NC 是刻意不接，不是斷線。`cad/drc_initial.json` 保留初次發現 J13 孔位與舊 5V 線衝突的診斷，該衝突已改線排除，最終結果以上表為準。

模擬保留失敗條件，而非把所有條件都判定通過。例如兩個 4.7kΩ 上拉並聯、總電容 100pF 時，上升時間約 199ns；改成 400pF 約 797ns，已超過模型採用的 400kHz 上升時間限制。3.3V 模型亦包含供電不足的情境。位址模擬是抽象狀態機，沒有執行實際四顆感測器韌體或模擬光學測距。

## 實板仍須確認

四片模組的實際耗電、開發板 3.3V 穩壓器餘量、模組上拉電阻與電壓、外接線電容、冷啟動與 MCU 單獨重啟，以及四顆同時測距的光學干擾，都需使用實物確認。既有馬達／無料號電力排母的額定電流與溫升，也沒有因本次 ToF 改版而取得認證。保留的 Q2、馬達及二極體模型僅是條件示例。

機械檢查使用 CAD 尺寸及一般排母包絡；請將 1:1 PDF 以 **100% 實際大小**列印，先量圖上的 100mm 標尺，再比對手上的排母與開發板。這不是未量測實物的尺寸保證。

## 證據核對

本目錄的 `verify_evidence.py` 僅核對凍結結果、輸入與輸出雜湊，不會重新執行電路模擬或操作裝置。從任意目錄執行：

```bash
python3 /workspace/esp32s3_vl53l0x_servo/pcb/24v_motor_carrier/reports/four_tof_r4_2026-11-12/verify_evidence.py
```

[總結 JSON](final_review.json) 與 [證據清單](evidence_manifest.json) 記錄本次可驗證的範圍。舊 `scripts/run_local.sh`、`build_project.py`、`check_project.py` 是歷史版本流程，不適用 R4；請勿用它們覆寫本次來源。R4 的修改生成器為 `scripts/prepare_four_tof_r4.py`。
