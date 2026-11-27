# 新 ESP32-S3 自我檢測程式

本專案只測試目前由 USB 連接、尚未接外部零件的新開發板。它不是原本的兩顆 ToF＋超聲波程式，也不是 R4 四顆 ToF 正式控制程式；不會顯示 LCD 畫面、不讀取感測器、不開啟繼電器。

依本次 ROM 辨識結果設定：ESP32-S3、16 MiB SPI Flash、8 MiB AP 3.3V Octal PSRAM。ESP-IDF 5.5，Flash 使用 DIO 40MHz、PSRAM 使用 Octal 80MHz、CPU 160MHz，主 console 為 UART0／115200，另開 USB Serial/JTAG 次要輸出。此專案的設定、建置目錄均與根目錄正式程式分開。

目前連接的 USB 裝置為 VID:PID `1a86:55d3` 的 USB 轉 UART 橋，不是 ESP32 原生 USB。0.1.0 曾僅啟用原生 USB console，主機因此只收到 UART ROM 開機資訊，無法據此判定自我檢測成功或失敗；0.1.1 已修正輸出路徑。舊設定與第一次寫入紀錄由主代理保存在本次硬體報告，11 項測試原始碼沒有因修正 console 而變更。

## 實際測試範圍

| 輸出項目 | 檢查內容 |
|---|---|
| `GPIO_SAFE_CONFIGURATION_API_ONLY` | API 成功將 GPIO2/7 設成 LOW、GPIO5/6/10 設成無上拉的開漏 LOW。沒有用電表或回接線量外部腳位，因此不是 GPIO 電氣通過證明。 |
| `ESP32_S3_TWO_CORES` | 晶片型別及雙核心資訊。另輸出修訂、重啟原因及韌體資訊。 |
| `FLASH_ID_AND_16M_SIZE` | Flash ID 可讀，映像可用容量及辨識的實體容量皆為 16 MiB。 |
| `PARTITION_BOUNDS_AND_NO_OVERLAP` | 所有分割區大小非零、未重疊且在可用／實體 Flash 範圍內。 |
| `RUNNING_APP_SHA256_VERIFIED` | 使用 ESP-IDF 對 Flash 中正在執行的應用程式進行 SHA-256 映像校驗。 |
| `FLASH_FIVE_SECTORS_READ_STABLE` | 0x0、0x8000、0x10000、中間及末端各 4096 bytes 重複讀取比對。此程式本身不擦寫 Flash。 |
| `INTERNAL_SRAM_64K_SEVEN_PATTERNS` | 配置 8 × 8 KiB 內部 SRAM，逐字寫入／讀回六組固定 pattern 及一組依區塊／位置變化的 pattern，最後釋放。 |
| `OCTAL_PSRAM_8M_INITIALIZED` | 開機已初始化 PSRAM，辨識容量為 8 MiB。開機另執行 IDF 的 PSRAM 基本測試。 |
| `PSRAM_4M_SEVEN_PATTERNS` | 配置 8 × 512 KiB 外部 RAM，共 4 MiB，以七組 pattern 逐字寫入／讀回；全部區塊先寫完再讀，檢查跨區塊重疊，最後釋放。 |
| `DUAL_CORE_FREERTOS_AND_PERIODIC_TIMER` | 兩個核心各跑一個工作，配合週期定時器與延遲計時確認排程仍工作。 |
| `HEAP_INTEGRITY` | 記憶體配置器完整性檢查。 |

每項輸出 `SELFTEST PASS/FAIL 名稱`，最後輸出 `SELFTEST SUMMARY passed=11 failed=0 overall=PASS`（此行只是成功格式示例，實測以本次串口紀錄為準）。之後每秒列印 `HEARTBEAT`，包含次數、開機時間、可用內外部 RAM、最低 heap 及整體狀態。測項失敗仍保留 `overall=FAIL` 與心跳，不會把「有持續輸出」當成通過。

`CONFIG_SPIRAM_IGNORE_NOTFOUND=y` 讓未找到 PSRAM 時盡可能進入程式回報失敗；其他 PSRAM 初始化故障／開機記憶體測試失敗仍可能在 app 啟動前終止，必須從開機紀錄辨識。沒有啟用 Wi-Fi/BLE 或 ADC。

未涵蓋全部 SRAM/PSRAM 記憶胞、Flash 寫入壽命、外部 GPIO 回接、模擬電壓／電流、感測器、LCD、繼電器、馬達、載板實物與外接線。測試通過僅代表這些已執行的開發板測項通過，不能宣稱整塊 PCB 或完整機器正常。

## 建置與交付

```bash
cd /workspace/esp32s3_vl53l0x_servo/examples/new_esp32_selftest
source /opt/esp/idf/export.sh
idf.py -B build build
```

輸出：`build/bootloader/bootloader.bin`、`build/partition_table/partition-table.bin`、`build/esp32s3_new_board_selftest.bin`。分別寫入 0x0、0x8000、0x10000；參數以 `build/flasher_args.json` 為準。本次 USB 轉 UART 橋的串口需設定 **115200 baud**；若另接 ESP32 原生 USB，也可收到次要 console 輸出。

本專案沒有自動燒錄或擦除腳本。主代理會先備份新板全 Flash、記錄是否有既有內容，再依使用者指示擦除／寫入，驗證寫入雜湊並捕捉兩次啟動與穩定性紀錄。這些實機紀錄保存在載板本次複核報告，與此建置結果分開。

原本正式程式與根目錄 `sdkconfig`、既有建置輸出保持不變。要恢復正式功能，應選擇與硬體接線相符的正式韌體，不能把本檢測程式當作可直接驅動四顆 ToF 的完成版本。
