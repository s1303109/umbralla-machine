# R4 四顆 ToF 控制程式

這是提供新 ESP32-S3 與 R4 載板使用的獨立專案。根目錄的原正式程式、原裝置及兩顆 ToF＋超聲波接線不在本次覆寫範圍內。此版本移除超聲波，保留 LCD、DHT11、水位及兩路繼電器功能；DHT11／水位僅作診斷，不參與繼電器判斷。

使用者本次確認：**四顆 ToF 都有效、距離都大於 0 且小於 100mm，連續取得三個完整四顆測量週期後，才同時開啟兩路繼電器。任一無效、超出門檻或資料超過 500ms 未更新，就關閉兩路。** 100mm 本身不觸發；目前四顆門檻皆暫設 100mm。

## J4 單顆測試

用 `idf.py -B build-j4-k1k2 -D R4_J4_ONLY_RELAY_TEST=ON build` 編譯 `4.0.7-j4-k1k2`。只有 J4 的有效距離連續三輪在 1–99 mm 時才啟動 K1、K2。J4 沿用 120 mm 停止門檻、500 ms 有效期限及 50 kHz I²C 設定。J3、J12、J13 維持 XSHUT 低電位，程式只初始化 J4 的 GPIO11／12 匯流排。這一版用於 110 V 鼓風機支路隔離時的單顆測試。

要用相同控制條件比對 J3，請用 `idf.py -B build-j3-k1k2 -D R4_J3_ONLY_RELAY_TEST=ON build` 編譯 `4.0.8-j3-k1k2`。此模式只初始化 GPIO8／9，並維持 J12、J13 的 XSHUT 為低電位。

J12 單顆比對用 `idf.py -B build-j12-k1k2 -D R4_J12_ONLY_RELAY_TEST=ON build` 編譯 `4.0.9-j12-k1k2`。只初始化 GPIO8／9，J12 在單顆模式設為 `0x30`，J3、J13 維持 XSHUT 低電位，J4 不輪詢。

J13 單顆比對用 `idf.py -B build-j13-k1k2 -D R4_J13_ONLY_RELAY_TEST=ON build` 編譯 `4.0.10-j13-k1k2`。只有 J13 的距離參與控制。J13 使用 GPIO11／12、XSHUT GPIO6、位址 `0x31`；同匯流排的 J4 若接著，只在初始化時保留在 `0x30`。J3、J12 的 XSHUT 保持低電位。

## J3、J4 雙繼電器測試

用 `idf.py -B build-two-tof-k1k2 -D R4_TWO_TOF_RELAY_TEST=ON build` 編譯 `4.0.6-2tof-k1k2`。兩顆各連續三輪新讀值落在 1–99 mm 時，K1 與 K2 同時啟動。運轉時，同一顆連續兩筆光學回波失敗可沿用最後的有效讀值，第三筆失敗或有效讀值超過 500 ms 時停止。120 mm 停止門檻與通訊失敗的停機條件沿用三顆雙路模式；兩條 I²C 的硬體尖峰過濾設為 15 個時脈，VL53L0X 一般資料交易使用 50 kHz；ESP-IDF 的位址探測使用 100 kHz。J12／J13 的 XSHUT 維持低，略過初始化與測距。

## 三顆 ToF 的 24 V 馬達測試

雙繼電器測試可用 `idf.py -B build-three-tof-k1k2 -D R4_TEST_WITH_BLOWER=ON build` 編譯 `4.0.3-3tof-k1k2`。J3、J4、J12 三顆都連續三個完整新測量週期落在 1–99 mm 時，GPIO7（K1）和 GPIO2（K2）一起啟動。運轉時，100–119 mm 仍維持輸出。同一顆連續兩筆量到至少 120 mm 或出現回波品質不佳（VL53L0X 狀態碼 1、2、4）時，兩路一起關閉，兩種狀況可混合計次。單筆異常期間，500 ms 有效期限仍從上一筆範圍內的有效讀值起算。查詢 VL53L0X 是否完成量測時，若遇到 I²C 錯誤，可在同一筆量測的 180 ms 期限內重試最多兩次。重試期間仍依上一筆有效讀值的時間判斷新鮮度。重試仍失敗、其他 I²C 操作失敗、讀值逾時或其他硬體異常時，兩路關閉，之後要重新取得三輪啟動讀值。J13 保持停用。`K1_K2_command` 顯示共同指令，`GPIO_READBACK` 顯示兩支腳位的邏輯電位。

在本目錄執行 `idf.py -B build-three-tof-k2 -D R4_THREE_TOF_MOTOR_TEST=ON build` 可另建 `4.0.0-3tof-k2`。J3、J4、J12 三顆都連續三個完整新測量週期落在 1–99 mm 時，GPIO2 導通 K2。任一顆距離達 100 mm、讀值失效或超過 500 ms 未更新，K2 即關閉。GPIO7 維持低電位。J13 的 XSHUT 保持低電位，該接頭跳過初始化和測距。

序列埠以 ToF1、ToF2、ToF3 對應 J3、J4、J12。`K2_command` 顯示控制指令，`GPIO_READBACK` 顯示 ESP32 的腳位電位。測試沿用換回這塊 ESP32 的儀表與面板驅動，J12 與 K2 的狀態從序列埠查看。

## 腳位與接線

| 功能 | 接口／GPIO | 位址或控制 |
|---|---|---|
| ToF1 | J3；SDA8、SCL9、XSHUT10 | bus0：0x30 |
| ToF2，無 XSHUT | J4；SDA11、SCL12 | bus1：0x30 |
| ToF3 | J12；SDA8、SCL9、XSHUT5 | bus0：0x31 |
| ToF4 | J13；SDA11、SCL12、XSHUT6 | bus1：0x31 |
| 主繼電器 | GPIO7 | HIGH 啟動、LOW 關閉 |
| 馬達繼電器介面 | GPIO2 經 NPN | GPIO HIGH 啟動；外部 K2 本身低觸發 |
| DHT11 | GPIO42 | 診斷資料 |
| 水位類比值 | GPIO1 | ADC 輸入，沒有伺服 PWM |
| LCD | GPIO4、13～18、21、38～41、47 | 四顆 ToF 的有效／距離／觸發狀態 |

共 24 個應用 GPIO，程式使用編譯期檢查防止腳位重疊。GPIO5、6 專用於 XSHUT，程式不再初始化任何超聲波 TRIG／ECHO。

J12/J13 是 **3V3、GND、SCL、SDA、NC、XSHUT** 六腳母座；J3/J4 的 JP2/JP3 選 3.3V。不要把舊超聲波四條線直接插入新 ToF 母座。XSHUT 採開漏拉低／釋放，不使用 GPIO 強推高或 MCU 內部上拉。

感測器初始化、位址更換、無 XSHUT 的 ToF2 在 MCU 單獨重啟後的恢復，以及匯流排重試由 `main/r4_tof_bank.c` 管理。其 observer 在感測器失效／重新初始化前立即通知控制程式，不需等待可能阻塞的初始化結束。

## 控制與錯誤處理

開機第一步將 GPIO2／7 設為 LOW。之後由一個獨立 supervisor 任務獨占繼電器寫入：核心 1、優先級 8、名義週期 10ms。這個任務不呼叫 I²C、LCD 或 logging；即使感測器任務因 I²C 卡住，也會依各筆資料的時間戳關閉繼電器。10ms 是軟體排程設定，不是經外部儀器量測的硬即時保證。

測距結果透過短暫 critical section 傳給 supervisor。每個完整週期必須包含四顆各一筆新讀值，反覆讀取快取或重複 supervisor tick 不會湊足三個週期。另有故障序號，避免「失效後快速恢復」在兩次 supervisor 取樣間被漏掉；發生故障會清除啟動累計，重新取得三個有效週期後才允許啟動。

感測器缺席時，韌體應持續啟動與輸出心跳、顯示讀值無效、保持兩路 OFF，並有界限地重試。初始化錯誤不使用 `ESP_ERROR_CHECK` 使整機反覆重新啟動。LCD／DHT11／水位錯誤會記錄，控制監督任務仍獨立工作。若繼電器 GPIO API 本身失敗，或關鍵的感測器／顯示紀錄任務建立失敗，會設置 atomic control inhibit，該次開機鎖定禁止再啟動。即使另一個任務仍取得有效感測值，監督任務仍維持關閉。

串口輸出包含 `R4_BOOT`、`PINMAP`、`POLICY`、`CONTROL`、每秒 `HEARTBEAT` 及四路 `TOF1..4 valid/distance_mm/age_ms`。未接感測器時看到無效與 OFF 是預期結果，不能把這種裸板測試當作四路測距與馬達已驗證。

## 已完成的 host 控制測試

`tests/test_control_policy.c` 直接測試正式使用的 `r4_control_policy.c`，包含 16 種有效組合、三個新週期、重複快取不累計、任一路失效／0／100mm／超門檻、500/501ms 邊界、短暫故障序號、跳過的週期、32-bit 時間／週期／故障序號回繞，以及關鍵任務失敗後持續禁止啟動。

```bash
gcc -std=c11 -Wall -Wextra -Werror -pedantic -O2 \
  -fsanitize=address,undefined -g -I main \
  tests/test_control_policy.c main/r4_control_policy.c \
  -o reports/test_control_policy
ASAN_OPTIONS=detect_leaks=1 reports/test_control_policy
```

本次 host 測試通過 657 個 assertions，AddressSanitizer／UndefinedBehaviorSanitizer 未報錯；紀錄見 `reports/control_policy_tests.log`。這些測試覆蓋控制政策，不模擬 VL53L0X 光學、實際 I²C 線路、電源餘量、繼電器接點或馬達負載。

ESP-IDF 整合建置、來源／實板接腳對照、寫入新板及實際啟動紀錄由主代理統一完成，請依該次最終建置與硬體報告判定結果。本文件不會將尚未接上的外部零件記為通過。
