# 新 ESP32 自我檢測前的完整備份

這份備份來自本次唯一連接的新 ESP32-S3，晶片 MAC 為 `98:88:e0:14:74:78`。使用者要求先清除板上既有內容，再燒入獨立自我檢測程式。

- `flash-full-16MiB.bin`：從位址 0 讀回的完整 16,777,216 bytes，包含原分割區及所有原資料。
- SHA256：`c7a87afd92217c9627f18a1fdba54130fc2d92b04e39ee4ce3ce50bac25f7640`。
- 已用 esptool 對原板完整 Flash 做 `verify_flash`，核對成功後才允許擦除。
- 原資料有 1,781,677 bytes 不為 `0xFF`，並非空白板；本備份未解析或列出其內容。
- `chunk-00.bin`～`chunk-07.bin` 為各 2 MiB 的讀取分段；完整檔是依位址順序合併，分段雜湊記於 `manifest.json`。

第一次 460800 baud 的整片讀取超過 300 秒等待時間，沒有進行擦除或寫入。之後改用 2000000 baud 分段讀取，成功取得完整檔並校驗；見 `initial_read_timeout.json`、各分段 log 與 `verify_backup.log`。

這是原有未知程式及資料的回復備份，不是新的正式程式或 PCB 製造檔。只應用於同一塊已辨識的新板；本次沒有執行還原。

本次擦除、寫入及實機自檢紀錄位於 [硬體測試報告](../../pcb/24v_motor_carrier/reports/final_r4_recheck_new_esp32_2026-11-12/README.md)。
