# R3 擴充版驗收與交付

**DHT11／水位麵包板測試已通過，R3 PCB 已完成三組外接母座、原生規則檢查及製造檔匯出，可送裸板試製。** 目前繼續使用原兩顆 ToF 與 HC-SR04，第三顆 ToF 僅保留接口。新實體 R3 PCB 尚未製造、組裝或送電；整機帶負載仍為未驗證。

送廠使用 [R3 製造 ZIP](../../fabrication/prototype_r3_2026-10-31_final/ESP32S3_CARRIER_PROTOTYPE_FAB.zip)，不是 3D 圖、尺寸 PDF 或舊 R2 製造包。ZIP SHA-256：

`1ff28e6a22b1b49a8b7753f4cbb53d0f3d8db0df7ebf2a5d9425397c80059663`

## 已完成的檢查

| 項目 | 結果與證據 |
|---|---|
| 原生原理圖 | [R3 原理圖 PDF](esp32s3_24v_carrier_r3_schematic.pdf)，供線路與接頭功能對照 |
| 原生 CAD／網路 | [KiCad 10.0.8 檢查](native_cad_validation.json)：依現有規則設定，ERC／DRC 錯誤和警告、未連線、原理圖一致性皆 0；35 個功能網路、26 個元件封裝、125 個元件／固定孔焊盤 |
| 佈線／製造 | 410 段銅線、57 個 via；182 個鑽孔＝179 PTH（122 元件孔＋57 via）＋3 NPTH；[製造檢查](../../fabrication/prototype_r3_2026-10-31_final/reports/release_audit.json) 為 `passed_for_bare_pcb_prototype_only` |
| 板框與製造層 | 91.44 × 76.20 mm、雙層、1.6 mm；7 個 Gerber 層、分開的 PTH／NPTH 鑽孔及來源快照 |
| 尺寸 | [機構報告](mechanical/README.md)、[1:1 A4 PDF](mechanical/dimension_check_r3_1to1.pdf)：125 個焊盤中心與原生 PCB 比對；新增母座 F.Fab 包絡沒有交疊；未知品牌排母實物尺寸仍待核對 |
| 獨立模組實測 | [DHT／水位實物報告](hardware_test.md)：四種狀態各 17 筆，共 68 筆有效 DHT11；水位由乾燥 0、半浸 1769～1966、深浸 1991～2051、擦乾回 0 |
| 正式韌體 | [整合說明](firmware/firmware_compatibility.md)：移除 GPIO1 PWM，加入水位 ADC／DHT11 診斷；保留原測距、LCD 與繼電器判斷；完成編譯與燒錄 |
| 整合實機運行 | [運行結果](integrated_runtime_result.json)：251 輪有效兩 ToF＋HC 測距，DHT／水位各 16 筆有效；乾燥水位 0～2；無紀錄錯誤；使用者確認 LCD 畫面恢復且數值更新 |
| 電路模型 | [R3 模擬說明](simulation/README.md)、[離線 demo](simulation/demo.html)：使用最終製造網表重新核對 34 個具名端點並執行 ngspice；模擬條件、結果與限制保留在該報告 |

上述原生檢查沿用 R2 的規則設定，沒有新增個別排除；原有忽略規則完整列在 [native_cad_validation.json](native_cad_validation.json) 和製造報告。尺寸及設計規則通過，不等同實物公差、排母載流與負載工況通過。

麵包板每段 capture 開頭有一次上電啟動，不能當成跨階段無中斷長時間測試。整合運行只觀察到繼電器狀態 **OFF**；沒有執行繼電器實際切換、馬達、鼓風機或市電負載試驗。

## 新接口與目前配置

| 接口 | 第 1 腳起的順序 | 現況 |
|---|---|---|
| J10 DHT11，3P | 3V3／DAT GPIO42／GND | 已依藍色實物 VCC／DAT／GND 測試；板外線束 |
| J11 水位，3P | S GPIO1／3V3／GND | 已依實物 S／+／− 測試；GPIO1 專用 ADC1_CH0 |
| J12 ToF3，6P | 3V3／GND／SCL GPIO9／SDA GPIO8／NC／XSHUT GPIO5 | 未來預留，現在留空 |

三組均為 2.54 mm 孔距、Ø1.10 mm 目標鑽孔、2.00 mm 焊盤；第 1 腳為方形。感測器保持在板外，不把整片模組疊放在母座位置。完整 [接頭表](../../connector_pinout.csv)、[BOM](../../bom.csv)、[網路表](../../wiring_matrix.csv)。

HC-SR04 的 TRIG 與未來 ToF3 的 XSHUT 共用 GPIO5，兩者不能同接。現在使用 HC、J12 留空；未來經使用者確認更換後，須先拆 HC，再完成三 ToF 逐片啟動／改址、判斷、LCD 及實物測試。J5 不是 ToF 插座，不可直接替插。原兩顆 ToF 均為 VIN＝3.3V；裝配接回時 JP2／JP3 都使用 **1–2＝3V3**。

正式韌體新增的 DHT11／水位目前只作串列診斷，不參與新的繼電器啟停條件；原 LCD 三路測距畫面保留。已燒錄 app SHA-256：

`a398cd8993591b0eb5cfbbe8c102a2959e47393acabb1fc0c79ec1745d574cb9`

若還原舊 GPIO1 PWM 韌體，先拔開水位 S；新韌體已移除此衝突。正式 app 應搭配同一輪的正式 bootloader／partition table，不能單獨寫入獨立 demo 的 1 MiB app 分割區，詳見韌體報告。

## 下單與收到板子後

1. 上傳上方 R3 ZIP，選裸 PCB、雙層、1.6 mm，先在工廠預覽確認 91.44 × 76.20 mm 板框、天線切口與孔位，並核對銅厚／成品孔公差條件。
2. 以 [1:1 PDF](mechanical/dimension_check_r3_1to1.pdf) 100% 列印，量 100 mm 校正尺，乾裝核對排母、ESP32、Q2／電阻及外殼空間。照片中的排母缺少料號，外殼、腳粗、腳長與額定電流仍待確認。
3. 收到裸 PCB 後依 [首次送電檢查表](first_powerup_checklist.md) 先斷電檢查，再空載限流測電源，最後逐一加入 ESP32、LCD、ToF、HC、DHT11 與水位。所有新板實測欄目前留空。

沿用 R2 已修正的 R4＝10kΩ、**R5＝15kΩ**、J1／J8／J9 2.54 mm 排母、D1 Ø1.60 mm 孔與 Q2 E/B/C 功能孔。USB 單獨模式要求外部 5V／24V 斷開、JP1 開路、J7 K2 斷開；兩組 ToF 接回前確認 JP2／JP3 為 1–2。不要把麵包板成功當成這些新 PCB 裝配步驟已經完成。

仍待實物驗證：Q2 真實腳序、K1／K2 輸入門檻和 reset 狀態、ToF 上拉／XSHUT 電位、排母與線材載流、D-50B 交叉負載及馬達啟動能力、接點 DC 感性負載能力、D1 續流／溫升。D-50B 的 24V 額定 1A 不代表能提供表列 3A 馬達啟動／堵轉需求。這些限制見 [既有電氣審查](../fabrication_release_2026-10-31/electrical_audit.md) 與 [R3 模擬限制](simulation/README.md)。

## 版本對應

本次來源 PCB SHA-256：

`c90cee3a39f52ff74dbb1e4b639ddb88e017eac410baf414c19773d6ffb56079`

[製造來源快照](../../fabrication/prototype_r3_2026-10-31_final/source_snapshot/) 與 [最終放行報告](../../fabrication/prototype_r3_2026-10-31_final/reports/release_audit.json) 保存製造對應；[外觀圖集](../../visualization3d/gallery.html) 顯示 R3 孔位預覽，下方舊 3D 模型明示為歷史版本。舊 R2 報告及備份保留原狀，本摘要與 R3 製造目錄是目前入口。
