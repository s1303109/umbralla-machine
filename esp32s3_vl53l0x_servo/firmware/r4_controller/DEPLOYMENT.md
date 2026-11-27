# 新 ESP32 使用的 R4 四顆 ToF 測試版

新板已寫入 `esp32s3_r4_four_tof_controller` **4.0.0-test100**，bootloader、分割表及應用程式均已對裝置讀回校驗。目標 MAC 是 `98:88:e0:14:74:78`；原本正常使用的另一塊 ESP32 沒有操作。此版本供日後 R4 實體載板測試使用。

控制條件是四顆都有效、都滿足 **0 < 距離 < 100 mm**，連續三個完整新測量週期後啟動兩個繼電器。100 mm 本身不觸發。任一無效、超過門檻或資料超過 500 ms 未更新，獨立監督任務會要求兩路關閉。DHT11 與水位保留診斷功能，LCD 改顯示四路 ToF；此版沒有超聲波功能。

| ToF | 接口 | SDA／SCL | XSHUT | 7-bit 位址 |
|---|---|---|---|---|
| 1 | J3 | GPIO8／9 | GPIO10 | 0x30 |
| 2 | J4 | GPIO11／12 | 無 | 0x30 |
| 3 | J12 | GPIO8／9 | GPIO5 | 0x31 |
| 4 | J13 | GPIO11／12 | GPIO6 | 0x31 |

JP2／JP3 使用 1–2 跳線選 3.3V。J12／J13 固定 3.3V，六腳依序為 3V3、GND、SCL、SDA、NC、XSHUT。請依板上第 1 腳標記接線；接線表與其他零件資訊見 [專案說明](README.md)。

本次板上只有 ESP32 接 USB。實際確認了 MCU／Flash／PSRAM 自檢、R4 啟動及缺少感測器時控制維持 OFF；尚未實測四顆 ToF、LCD 畫面、DHT11、水位、繼電器與馬達。最終兩次 R4 啟動觀察結果，以 [實機紀錄](../../pcb/24v_motor_carrier/reports/final_r4_recheck_new_esp32_2026-11-12/hardware/r4_runtime_result.json) 與 [完整複核報告](../../pcb/24v_motor_carrier/reports/final_r4_recheck_new_esp32_2026-11-12/README.md) 為準。

韌體設定腳位 LOW 不能證明繼電器接點實際斷開，也無法保證 MCU 還沒執行 app_main 的上電／重置期間狀態。收到實板後，先做未送電的短路／焊接檢查，再在馬達與其他負載斷開的條件下確認各電源軌、四顆改址與距離、逐顆故障時的實際關閉。24V 1A 電源與 JGB37-555 啟動／堵轉需求、無料號排母承流及 K1 重置狀態仍是未完成項目。

寫入檔保存在 [release/4.0.0-test100](release/4.0.0-test100/manifest.json)，與目前新板相同：

| Offset | 檔案 |
|---|---|
| 0x0000 | bootloader/bootloader.bin |
| 0x8000 | partition_table/partition-table.bin |
| 0x10000 | esp32s3_r4_four_tof_controller.bin |

Flash 參數為 DIO、16MB、40MHz；PSRAM 為 Octal、80MHz。應用程式檔案 SHA256：`35c95337fe12fba279f4a7e4d18c09ddf6a64f307a7e0ef14f431435eab9eef6`。不要把分割表、bootloader 與其他專案的應用程式混用。

重新編譯請進入本目錄，載入 ESP-IDF v5.5.1 後執行 `idf.py build`。原專案根目錄仍是舊的兩顆 ToF＋超聲波程式；兩者分開保留。若修改門檻，從 `main/r4_control_policy.h` 的 `R4_TRIGGER_DISTANCE_MM` 開始，重新執行控制測試及編譯，再確認接的是正確新板才燒錄。

新板清除前的完整 16 MiB 原內容，存於 [原 Flash 備份](../../firmware_backups/2026-11-12-new-esp32-before-selftest/README.md)。自檢程式則保留在 `examples/new_esp32_selftest`；目前留在新板內的版本是本 R4 控制測試版。
