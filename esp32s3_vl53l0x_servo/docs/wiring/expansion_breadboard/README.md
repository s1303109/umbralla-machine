# DHT11、水位板與未來第三顆 ToF：接線與實測

2026-10-31，依使用者的實物照片、實際 ESP32-S3 串列測試與 R3 原生 KiCad 圖檔更新。

**DHT11／水位板的麵包板測試已通過，R3 PCB 已加入外接母座。正式整合程式也已燒錄，使用者確認 LCD 恢復且數值會更新。** 目前仍使用原本兩顆 ToF＋HC-SR04；新增 DHT／水位只做診斷讀值，沒有加入繼電器條件，也沒有改 LCD 的原有顯示。第三顆 ToF 僅預留硬體插座，等使用者通知後再改程式、編譯及更換超聲波。

實測是在原有洞洞板／麵包板上完成。新 PCB 尚未製成、焊接或送電；馬達、繼電器負載及市電未做這次的負載驗證。

## 兩片模組的接線

本次使用最後確認的**藍色 DHT11 模組**。照片正面朝向你、排針向右時，右側由上到下為 `VCC / DAT / GND`。最早照片的黑色三腳板線序不同，不要直接照搬線束。

紅色板標示 `Funduino`、`Water Sensor`，三腳為 `S / + / -`。已用這一片實物完成 3.3V 讀取測試；其精確製造商料號／原理圖仍未取得。

| 模組 | 實物腳位 | ESP32-S3／麵包板 | R3 載板母座 |
|---|---|---|---|
| 藍色 DHT11 | VCC | 3V3 | J10 pin 1 |
| 藍色 DHT11 | DAT | GPIO42 | J10 pin 2 |
| 藍色 DHT11 | GND | GND | J10 pin 3 |
| 紅色水位板 | S | GPIO1，ADC1_CH0 | J11 pin 1 |
| 紅色水位板 | + | 3V3 | J11 pin 2 |
| 紅色水位板 | - | GND | J11 pin 3 |

**GPIO 號碼是開發板絲印的 IO1／IO42，不是從端點數第 1／42 根排針。** 本地 A1 封裝對照：GPIO1＝J2.4、GPIO42＝J2.6；這裡的 J2 是 A1 模組內部腳號，與載板 LCD 接頭 J2 不同。

兩片模組與 ESP32 共地。ESP32 的 3V3、GND 分別接麵包板正／負電源軌；電源軌若中間斷開，要確認所用區段有接通。依模組文字與載板 pin 編號配線，不以杜邦線顏色判斷。模組供電與訊號都不接 24V；DAT／S 不直接承受 5V。

R3 的 J10、J11、J12 均為 2.54mm 腳距母座，焊盤 2.00mm、鑽孔 1.10mm。腳距已由使用者確認；實物排母的腳粗、外殼及裝配仍須用現行 1：1 孔位圖試放。

## 已完成的實物測試

先實際燒錄 [獨立 demo](../../../examples/expansion_breadboard/hardware_tests_README.md)，依使用者確認的四個狀態擷取每段 17 筆。

| 實物狀態 | 有效 DHT11 | 水位 ADC raw | ADC 校正 mV |
|---|---:|---|---|
| 乾燥 | 17 | 0 | 0 |
| 局部浸入 | 17 | 1769～1966 | 1486～1649 |
| 更深浸入 | 17 | 1991～2051 | 1669～1719 |
| 取出擦乾 | 17 | 0 | 0 |

DHT11 共 68 筆有效讀取，溫度 28～28.5°C、濕度 76～78%RH，錯誤 0。水位輸出在碰水後升高，更深時略高，擦乾後回 0。mV 是 ADC 校正結果，並非電表量測。原始串列資料與 CSV 見 [hardware_test_result.json](../../../pcb/24v_motor_carrier/reports/expansion_r3_2026-10-31/hardware_test_result.json) 與 [測試說明](../../../pcb/24v_motor_carrier/reports/expansion_r3_2026-10-31/hardware_test.md)。

之後已燒錄正式整合 app，SHA256：`a398cd8993591b0eb5cfbbe8c102a2959e47393acabb1fc0c79ec1745d574cb9`。該次擷取有 251 輪有效的 ToF1／ToF2／HC 距離、16 筆有效 DHT11、16 筆水位，錯誤 0；乾燥水位 raw 為 0～2。使用者已目視確認 LCD 畫面恢復、數值持續更新。該次只觀察到繼電器 OFF，不代表已完成帶負載切換測試。詳見 [integrated_runtime_result.json](../../../pcb/24v_motor_carrier/reports/expansion_r3_2026-10-31/integrated_runtime_result.json)。

水位 raw **不是水深百分比**。本次未建立水深 mm、容量、控制門檻或遲滯，也未驗證長期電極腐蝕；DHT／水位目前不參與控制判斷。各階段各自有 POWERON 紀錄，並非連續跨四階段的長時間測試。

## GPIO1 已改為 ADC

**現在的正式整合程式已移除 GPIO1 的舊伺服 PWM，改讀水位 ADC1_CH0。** GPIO42 讀 DHT11；兩者在獨立診斷 task 執行，保留原超聲波、雙 ToF、LCD 及繼電器判斷。既有啟動條件仍為 ToF1／ToF2 各小於 101mm、HC 小於 65mm，全部有效且連續三輪成立。

歷史 R2／改版前的 `main/main.c` 會把 GPIO1 當伺服 PWM。若要恢復那份舊程式，先斷電並拔開水位 S，避免舊輸出驅動類比訊號。獨立 demo 同樣沒有初始化 GPIO1 PWM，但它不啟動 LCD／ToF／HC，也不執行原整機控制；目前硬體上運作的是已恢復 LCD 的正式整合程式。

重新接線或重測時先斷電，依上表核對 3V3／GND／DAT／S，再上電。DHT 若讀取無效，不把錯誤當成 0°C／0%RH；只讓水位板下方感測電極碰水，排針、元件與麵包板保持乾燥。可另填 [實測紀錄表](test_record.csv) 記錄後續條件。

## 現行腳位與未來預留

| 功能 | GPIO | 現在狀態 |
|---|---|---|
| DHT11 DAT | 42 | 正式程式診斷讀取，J10 |
| 水位板 S | 1／ADC1_CH0 | 正式程式診斷讀取，J11；PWM 已移除 |
| ToF1 SDA／SCL／XSHUT | 8／9／10 | 原接線與 I²C0 保留，位址 0x29 |
| ToF2 SDA／SCL | 11／12 | 原接線與 I²C1 保留，位址 0x29 |
| HC-SR04 TRIG／ECHO | 5／6 | J5 及正式程式均保留 |
| 未來 ToF3 SDA／SCL | 8／9 | J12 硬體預留，現在不接 |
| 未來 ToF3 XSHUT | 5 | 拆除 HC 並改版韌體後才使用 |
| K1／Q2-K2 控制 | 7／2 | 原有控制與門檻保留 |
| LCD | 4、13～18、21、38～41、47 | 原有顯示保留，使用者確認正常更新 |

GPIO42 不能與水位 S 對調。新增配置避開 N16R8 的 35～37、USB 的 19／20、UART0 的 43／44、板載 RGB 的 48 及開機設定腳。

## 超聲波改成第三顆 ToF：留待使用者通知

使用者確認未來是**保留原兩顆，再增加一顆與有 XSHUT 那片同款的 ToF，最後共三顆**。目前先保留 HC；以下為未執行的 VL53L0X 改版計畫，第三片實際型號與模組電路仍須確認。

R3 已預留 J12 6P 母座：

| J12 pin | 功能 |
|---|---|
| 1 | VIN＝3V3 |
| 2 | GND |
| 3 | SCL＝GPIO9，與 ToF1 共用 |
| 4 | SDA＝GPIO8，與 ToF1 共用 |
| 5 | INT／GPIO1 不接；這是感測器腳名，與 ESP32 GPIO1 不同 |
| 6 | XSHUT＝GPIO5，與 J5 HC TRIG 互斥 |

**現在讓 J12 留空。J5 HC 與 J12 ToF3 不可同時接用。** 舊 J5 為 5V／TRIG／ECHO／GND，ECHO 經過分壓，不能把 ToF 直接插上 J5。新增 J12 不表示現有程式已支援第三顆。

未來改為三顆後的位址規劃：

| ToF | SDA／SCL | XSHUT | 未來運作 7-bit 位址 |
|---|---|---|---|
| ToF1，原有 XSHUT 的那片 | GPIO8／9，I²C0 | GPIO10 | 0x30，開機設定 |
| ToF2，原四腳那片 | GPIO11／12，I²C1 | 沒引出，保持原接法 | 0x29 |
| ToF3，未來新增同款 | GPIO8／9，I²C0 | GPIO5，先拆 HC | 0x31，開機設定 |

兩片在同一匯流排不能都保持預設 0x29。未來需先將 ToF1／ToF3 的 XSHUT 拉 LOW，再依序放開、以 0x29 初始化並改為 0x30／0x31；每次重置／開機重做。這些是 7-bit 位址，勿與 8-bit 0x52 混用。XSHUT 依實物安全上拉電位採 open-drain 拉低／放開，不直接假設 VIN＝3.3V 就代表 XSHUT 可以強推到 3.3V；也須核對 SDA／SCL 上拉電位與並聯阻值。

現有 `sensor_init()` 每顆各建立匯流排、硬體 reset 固定 GPIO10，需改成共用 bus handle 和各自 sensor handle，才能支援 ToF1／ToF3 同匯流排。屆時依使用者通知修改初始化、第三路判斷與 LCD 名稱，再編譯和實測；新距離門檻、光學互相干擾與 3V3 容量另行核對。

## R3 PCB 與製板檔

J10／J11／J12 已加入 R3 原理圖與 PCB；HC J5 保留。原生 ERC、DRC、未連線與原理圖一致性均為 0，詳見 [native_cad_validation.json](../../../pcb/24v_motor_carrier/reports/expansion_r3_2026-10-31/native_cad_validation.json)。規則設定延續 R2，報告列出原有忽略的檢查類別；沒有逐筆排除項。

本次製板目錄為 [prototype_r3_2026-10-31_final](../../../pcb/24v_motor_carrier/fabrication/prototype_r3_2026-10-31_final/)。R2 製板 ZIP 不含新接口。送廠資料與第一次實體送電條件，以 [載板 README](../../../pcb/24v_motor_carrier/README.md) 及該製板目錄說明為準。

## 規劃與目前證據

目前狀態：[pin_plan.json](pin_plan.json)、[verification.json](verification.json)。最初尚未測試的驗證檔已原樣保存在 [planning_verification_before_hardware.json](planning_verification_before_hardware.json)；其中舊主程式／R2 圖檔的 hash 是歷史快照，不代表現在仍未更動。獨立 demo 的原 README／建置驗證同樣保留歷史 hash，後續硬體紀錄入口為 [hardware_tests_README.md](../../../examples/expansion_breadboard/hardware_tests_README.md)。

接線規格沿用規劃時已查閱的原著文件：

- [ESP32-S3 原廠資料表](https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf) 與 [Espressif ADC oneshot v5.5](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32s3/api-reference/peripherals/adc_oneshot.html)：GPIO1／ADC1_CH0、I/O 與 ADC 設定。
- [Aosong DHT11 原著資料表，Adafruit 託管](https://cdn-shop.adafruit.com/datasheets/DHT11-chinese.pdf)：供電、單線時序與校驗；不視為未知品牌整塊模組的規格認證。
- [ST VL53L0X 資料表](https://www.pololu.com/file/0J1187/VL53L0X.pdf)、[ST AN4846](https://www.pololu.com/file/0J1239/VL53L0X-AN4846.pdf)，均由 Pololu 託管：位址與多顆 XSHUT 啟動；[Pololu 自家模組說明](https://www.pololu.com/product/2490) 只作 reset 行為及控制方式參考，不替代使用者模組電路核對。
