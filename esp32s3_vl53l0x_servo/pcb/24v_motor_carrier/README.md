# ESP32-S3／24V 馬達載板：R4 四顆 ToF 試製版

**目前 PCB 是 R4：四顆 ToF 外接、移除超聲波。** 第三顆使用 J12，第四顆新增 J13；兩組都是 6P／2.54 mm 排母。使用者已確認新增兩片為同款、有 XSHUT 的 6 腳模組。

**本次只改 PCB 與電路模擬，沒有修改、編譯或燒錄現有程式。現行兩顆 ToF＋HC-SR04 韌體不相容 R4；要讓四顆實際運作，仍須另行完成四顆 ToF 韌體與實測。** 本版檢查支持少量裸板試製，不代表實體送電或整機帶載通過。

## 本版檔案

- **[R4 送廠 ZIP](fabrication/prototype_r4_2026-11-12_final/ESP32S3_CARRIER_PROTOTYPE_FAB.zip)**：FR-4、雙層、91.44 × 76.20 mm、板厚 1.6 mm、外層 1 oz；綠色阻焊／白字／過孔蓋油。建議少量試製並要求工廠短路／斷路電測。
- [R4 完整報告](reports/four_tof_r4_2026-11-12/README.md)／[電路模擬 DEMO](reports/four_tof_r4_2026-11-12/simulation/demo.html)。
- [R4 正面預覽](reports/four_tof_r4_2026-11-12/mechanical/pcb_front_r4.png)／[1:1 孔位 PDF](reports/four_tof_r4_2026-11-12/mechanical/dimension_check_r4_1to1.pdf)。
- [接頭腳位表](connector_pinout.csv)／[元件料表](bom.csv)／[全板網路表](wiring_matrix.csv)。
- [收板檢查順序](reports/four_tof_r4_2026-11-12/first_powerup_checklist.md)。

ZIP SHA-256：`aed72f337e115b2876c526766fd26c9bf325e305f791ee82a44668c438d561b2`。

舊 `prototype_r3_2026-10-31_final` 是兩顆 ToF＋超聲波、第三顆預留的歷史製造包；若要本次四顆方案，請交付上方 **R4** ZIP。既有 `visualization3d/` 的完整裝配與裸板圖片仍是 R3，請用本頁 R4 預覽核對此次新增孔位。

## 四顆 ToF 的接法

| 插座 | 對應模組 | 從第 1 腳起的功能順序 | XSHUT |
|---|---|---|---|
| J3，6P | ToF1，原有 | VIN／GND／SCL9／SDA8／NC／XSHUT10 | GPIO10 |
| J4，4P | ToF2，原有 | VIN／GND／SCL12／SDA11 | 原模組無此接腳 |
| J12，6P | ToF3，新增 | **3V3／GND／SCL9／SDA8／NC／XSHUT5** | GPIO5 |
| J13，6P | ToF4，新增 | **3V3／GND／SCL12／SDA11／NC／XSHUT6** | GPIO6 |

第 1 腳為方形焊盤。模組以線束外接，依實物絲印逐根核對，不以接頭朝向推定線序。第 5 腳 NC 留空；模組上的 GPIO1／INT 不是 ESP32 的水位 GPIO1。

- JP2／JP3 均使用 **1–2＝3.3V**；J12／J13 的 VIN 已固定接 3V3。
- **J5、R4、R5 已移除**；GPIO6 不再經 ECHO 分壓。J13 雖放在舊 J5 附近，其腳數、供電與用途都已改變，不能沿用超聲波線束按位置插接。
- XSHUT 只直接連到相應 GPIO，載板沒有新增 3V3 上拉；未來韌體應拉低或以開漏方式放開，並核對模組本身的上拉電位。

## GPIO 與未來韌體

外接功能共 **24 個不同 GPIO**：LCD 13、兩路繼電器 2、DHT／水位 2、兩組 I²C 4、XSHUT 3。USB、UART、Flash／PSRAM 與開機設定腳的保留規劃未變。

| 匯流排 | 模組 | 規劃的 7-bit 位址 |
|---|---|---|
| I²C0，SDA8／SCL9 | ToF1／ToF3 | 0x30／0x31 |
| I²C1，SDA11／SCL12 | ToF2／ToF4 | 0x30／0x31 |

這是待實作的韌體配置。冷開機時，先將三條 XSHUT 拉低；bus0 依序啟用 ToF1、ToF3 並改址。bus1 的 ToF2 沒有 XSHUT，須先讓它單獨由 0x29 改成 0x30，再啟用 ToF4、由 0x29 改成 0x31。不同 bus 可以重複使用位址。

MCU 單獨重啟而感測器未斷電時，ToF2 可能仍在 0x30；現有驅動建立 handle 固定從 0x29 開始，未來需加入既有位址恢復方式。詳細條件見 [位址與電位審查](reports/four_tof_r4_2026-11-12/electrical/address_and_voltage_review.md)。模擬中的位址狀態模型不等於已完成韌體。

## 其餘接頭

| 接頭 | 腳位／設定 |
|---|---|
| J1，電源 3P | 1 外部＋5V、2 COM/GND、3 ＋24V |
| JP1 | 外部 5V 接至＋5V_ESP；外部供電模式接入前移除 USB |
| J2，LCD 16P | GND／＋5V_ESP／RST4／CS38／RS39／WR40／RD41／D0～D7＝13,14,15,16,17,18,21,47／NC |
| J6，K1 3P | ＋5V_IN／GND／IN GPIO7；H 觸發 |
| J7，K2 3P | ＋5V_ESP／GND／IN；GPIO2 經 Q2 拉低觸發 |
| J8，K2 接點 2P | 1 → K2 COM（＋24V）、2 ← K2 NO |
| J9，馬達 2P | 1 馬達＋、2 GND；沿用 JGB37-555 24V 外接方案 |
| J10，DHT11 3P | 3V3／DAT42／GND |
| J11，水位 3P | S GPIO1／3V3／GND |

R1＝1.5kΩ、R2＝47kΩ、R3＝4.7kΩ；Q2 為 S9014 C331，須按真實 E/B/C 對應焊盤。D1 為 GW627 1N5408，有環 K 接 MOTOR_SW24、A 接 GND。110V、L/N/PE 與 K1 市電接點都在板外。

USB 單獨檢查時，外部 5V／24V 斷開、JP1 開路、J7 拔除、負載隔離；不能假設 USB 會向載板 5V 排針反供。四顆 ToF 接入前須先完成相容韌體。

## 本次驗證與實物界限

原生正常及全忽略規則啟用的 ERC／DRC／未連線／原理圖一致性均為 0。123 個焊盤、34 個功能網路已逐項核對；送廠 ZIP 兩面銅箔另行重建，未發現斷路或異網短接。

188 個 ngspice 案例及 8 個抽象位址情境涵蓋 I²C 上拉／線電容、XSHUT、3V3 條件負載、Q2、供電順序與馬達續流。長線、過強上拉或供電不足存在失敗情境，報告保留原始波形；沒有虛構 ESP32、ToF 或實際穩壓器的完整模型。

仍需實物確認：四片總電流與 3V3 容量、模組上拉／XSHUT 電位、線長與光學互擾、排母裝配及承流、Q2 腳序、繼電器門檻／重置狀態、馬達啟動與 D1 溫升。既有 D-50B 的 24V 額定 1A，未證實能滿足馬達商品資料列出的 3A 堵轉需求。新 R4 PCB 尚未由本次工具實際送電。
