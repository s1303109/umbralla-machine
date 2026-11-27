# R4 ToF bank：主機端故障測試

此處直接以 mock I²C／感測器 backend 編譯正式 `main/r4_tof_bank.c`，不是另寫一套通過條件的模擬。範圍是程式的位址順序、錯誤處理、資料新鮮度及資源所有權；不模擬 ST silicon、光學、上拉或校正效果，也不代表四片實物已驗證。

```bash
cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined -g \
  -I firmware/r4_controller/tests/tof_stubs \
  firmware/r4_controller/tests/test_r4_tof_bank.c -o /tmp/test_r4_tof_bank
/tmp/test_r4_tof_bank
python3 firmware/r4_controller/tests/test_driver_resources.py
```

結果：19 個 bank 情境與 12 個實際 driver 資源 API 情境通過，AddressSanitizer／UndefinedBehaviorSanitizer 未發現問題。包含冷開機、ToF2 保留 0x30 的 MCU 重啟、缺第一／第二片、錯 model/revision、0x29 與 0x30 同時 ACK、部分改址失敗、改址後 ID 不符、建立 handle 失敗、PAL 覆蓋底層 I²C 錯誤、測距錯誤／超時、3 秒重試節流與恢復、不刷新舊 timestamp、bus 配置失敗清理、GPIO 錯誤、反覆缺件無 handle 增長。

Driver 測試直接抽取正式 create/create_at_address/set_address/destroy 函式原文編譯，注入 allocation/add/write/remove 失敗；檢查錯誤後仍保留可清理的 handle，不留下懸空指標或漏失 I²C 裝置。

韌體策略：兩組 I²C 使用 100kHz，關閉 MCU 內部上拉；GPIO10/5/6 只做開漏拉低／釋放。bus1 在 ToF4 關閉時判別 ToF2 是 0x29 還是 0x30，兩者同時 ACK 拒絕繼續。每次改址後重新讀 model 0xEE、revision 高半位元 1，並確認 0x29 已空出，才釋放同組下一片。錯誤時在重置或耗時重試前先通知 supervisor 將該組資料判無效。

暖重啟使用 ST StopMeasurement／GetStopCompletedStatus 所採用的暫存器流程：保存 stop variable、受限等待狀態 0、恢復 stop variable，再 DataInit／StaticInit 與校正。沒有使用原 PAL 無超時的 SoftReset 迴圈。讀寫每次 100ms timeout，測距 ready deadline 180ms，錯誤後每 3 秒重試。PAL 校正自身迴圈有最大次數；控制繼電器的新鮮度檢查由另一個 task 獨立執行。

只有成功讀到新測值並清除 interrupt 後才更新 completed_us；無新資料的 poll 不更新 timestamp。四片正常量測採順序 single shot，避免同時啟動四個發射器；實物視場／環境干擾仍需檢驗。
