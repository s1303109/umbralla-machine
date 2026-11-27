# R4 嚴格複核、新 ESP32 自檢與四顆 ToF 韌體

本輪重新執行 PCB／Gerber 與逐條線路檢查，先對唯一以 USB 連接的新 ESP32 做完整備份、清除 Flash、獨立自我檢測與實機觀察。自檢完成後，使用者已追加授權：逐條核對後，編譯並燒入 R4 四顆 ToF 控制程式到這塊新 ESP32，保留原本正常使用的 ESP32 及舊程式。**新板仍未連接任何外部元件；沒有對實體載板、感測器、LCD、繼電器或馬達送電測試。**

最終狀態：PCB／逐條線路複核通過；自檢程式兩次開機皆 **11 項 PASS、0 FAIL**；隔離 R4 控制程式已完成建置、寫入及讀回校驗。**目前新 ESP32 內是 R4 四顆 ToF 控制測試版 4.0.0-test100**。R4 兩次 MCU 重啟後分別觀察 120／60 秒，得到 115／57 筆連續心跳；四路感測狀態皆無效，兩路控制全程 OFF，沒有當機／額外重啟，啟動 15 秒後 heap 固定為 8,644,348 bytes。這是只有 USB 的新 ESP32 缺件測試，沒有實體載板或負載參與。

自檢階段見 [runtime_result.json](hardware/runtime_result.json)；最終 R4 實機紀錄見 [r4_runtime_result.json](hardware/r4_runtime_result.json)，總結果見 [final_result.json](final_result.json)，證據雜湊見 [evidence_manifest.json](evidence_manifest.json)。

## PCB 走線複核

| 本輪重新執行項目 | 結果 |
|---|---|
| 原生 ERC／DRC；包括原先忽略的規則全部啟用 | 違規皆為 0 |
| 未連線／原理圖與 PCB 差異 | 皆為 0 |
| 獨立固定接腳表與新匯出 netlist | 23 項通過；120 電氣接腳、3 固定孔、17 NC、34 功能網路 |
| GPIO 用量與衝突 | 24 個應用 GPIO，無重複用途衝突 |
| 最終送廠 ZIP 的 Gerber＋鑽孔重建連通性 | 無斷路、無異網短接，180 個鑽孔一致 |
| 異網銅箔／板邊最小間距 | 約 0.227063 mm／0.2505 mm |

原始證據：[原生結果](native/result.json)、[獨立接腳核對](native/pin_audit.json)、[實際製造銅箔](copper/factory_copper_check.json)、[電氣限制審閱](copper/README.md)。這次使用新匯出的 netlist 重新核對，沒有只引用上一輪「通過」字樣。

目前 PCB 與原 R4 製造 ZIP 均未改動：PCB SHA256 為 `2f0963df86f80f6db493ab3c2e5b6da7f98210de30319bbc4a7342c1cdd62ef2`；ZIP 為 `aed72f337e115b2876c526766fd26c9bf325e305f791ee82a44668c438d561b2`。前次 188 個條件電路模擬及其凍結證據也核對一致；因 CAD 未改，本輪沒有重新執行那些模擬。

封存前偵測 `.kicad_pro` 有 5 處 JSON 表示法差異：三個 `td_enabled:false` 省略、兩個空物件改為 `null`。其他設定完全相等；已以最新專案檔再做一次全部規則啟用的 ERC／DRC，仍全部 0，並保留目前檔案而未回寫。[差異與補充複核](project_serialization_recheck/result.json)

依使用者追加要求，也完成 [逐條線路表](line_by_line/README.md)：34 功能網路與 17 NC 的全部端點，以及 430 段走線、57 個過孔的逐段座標、線寬／孔徑與間距，共 487 個唯一 UUID。實際 Gerber 的 792 個銅箔圖元全部接回自身網路焊盤群，沒有孤立或錯網銅箔。

## 已完成的自檢階段：備份、擦除與寫入

ROM 實際辨識為 ESP32-S3 rev0.2、16 MiB Flash、內建 8 MiB PSRAM；Secure Boot 與 Flash Encryption 均未啟用。使用者確認新開發板與原板同款，左右各 22 腳；本輪沒有量測實物兩排距離。

1. 讀回完整 16 MiB Flash，並以 esptool 對裝置核對成功。原內容有 1,781,677 bytes 不為 `0xFF`，因此不是空白 Flash。
2. 依使用者要求執行整片 Flash 擦除，再以完整 16 MiB 的 `0xFF` 資料核對擦除成功。
3. 寫入 bootloader、分割表及獨立自檢應用程式，分別核對裝置內容與檔案一致。
4. 執行兩次 MCU 重啟與串口觀察。這不是拔除 USB 的實際斷電測試。

[完整原內容備份說明](../../../../firmware_backups/2026-11-12-new-esp32-before-selftest/README.md)、[初次擦除／寫入紀錄](hardware/flash_execution.json)、[自檢 0.1.1 寫入紀錄](hardware/console_fix_flash_execution.json)。原始正式程式 `main/`、原有 sdkconfig、R4 CAD 與製造包保持不變。

第一次低速完整讀取超過等待時間，改成 2 MiB 分段讀取後取得完整備份。第一次診斷程式設為原生 USB console，但目前接線經 USB 轉 UART 橋，只能收到 ROM 的 UART 字樣；因此保留該次證據於 `hardware/initial_usb_console_attempt/`，並修正成 UART0 主輸出、USB Serial/JTAG 次輸出。該次未觀察到結果不當作硬體故障。自檢階段使用的版本是 **0.1.1**，修正 console 時沒有再做第二次整片擦除。

## 已完成的自檢實機測試範圍

| 自檢項目 | 實際測試方式 |
|---|---|
| 晶片與 Flash | 雙核心識別、Flash ID、實際／邏輯容量 16 MiB |
| 分割區與程式 | 邊界及重疊檢查、執行中映像 SHA 驗證，與寫入檔尾端映像雜湊交叉核對 |
| Flash 讀取 | 五個 4 KiB 區段重複讀取一致；另外已完成原內容完整讀回與擦除／寫入校驗 |
| 內部 SRAM | 64 KiB、8 個區塊、7 種資料 pattern 寫入後讀回 |
| PSRAM | 實際初始化為 8 MiB／80MHz；其中 4 MiB、8 個區塊、7 種 pattern 寫入後讀回 |
| 排程與 heap | 兩核心工作任務、週期定時器、heap 完整性 |
| GPIO 設定 | GPIO2/7 設 LOW、GPIO5/6/10 開漏 LOW；只核對 API 成功，沒有外部電壓或導通量測 |
| 觀察時間 | 第一輪 150 秒、142 筆心跳；再次 MCU 重啟後 60 秒、52 筆心跳。兩輪各 11 項 PASS、0 FAIL，沒有偵測到執行期錯誤標記 |

[第一輪原始串口紀錄](hardware/boot1-serial.log)、[第二輪原始串口紀錄](hardware/boot2-serial.log)、[自檢程式與建置說明](../../../../examples/new_esp32_selftest/README.md)。記憶體測試屬部分覆蓋，不能等同全部 RAM、Flash 耐久度或所有 GPIO 均經硬體測試。

## 已授權的 R4 控制韌體階段

使用者已決定在新 ESP32 使用 R4 四顆 ToF 控制程式。程式與原有兩顆 ToF＋超聲波版本分開，位於 [firmware/r4_controller](../../../../firmware/r4_controller/README.md)；原本正常使用的 ESP32 與根目錄原程式保持不變。

| 控制條件 | 本次確認與實作 |
|---|---|
| 啟動 | 四顆皆有效且 `0 < distance_mm < 100`，連續三個完整四顆新測量週期後，啟動 GPIO7／GPIO2 兩路繼電器 |
| 停止 | 任一無效、距離不符，或資料超過 500ms 未更新，關閉兩路並清除啟動累計 |
| 獨立監督 | 核心 1 的獨立任務名義每 10ms 檢查，沒有 I²C／LCD／logging 呼叫；感測器任務阻塞時仍檢查時間戳 |
| 故障處理 | 短暫感測故障以序號保留；關鍵任務或 GPIO API 失敗會鎖定禁止啟動 |
| 周邊 | LCD 顯示四路 ToF；DHT11／水位僅診斷；GPIO5／6 專用 XSHUT，不再初始化超聲波 |
| 原裝置保留 | 不寫入原本正常使用的 ESP32，不覆蓋根目錄原正式程式 |

主控制政策已通過 **657 項 host assertions**，涵蓋全四顆判斷、100mm 邊界、三個新週期、500/501ms、短暫故障、計數器／時間回繞與鎖定禁止；ASAN／UBSAN 無錯誤。這是控制政策的 host 測試，與實物測距／繼電器接點測試不同。

另外直接編譯 production ToF bank 的 mock 測試通過 19 種情境，實際 driver 的資源 API 故障測試通過 12 種情境；包括冷啟動、ToF2 保留 0x30 的重啟、缺件、改址失敗、錯 ID、通訊失敗、測距逾時與重試資源回收。這些測試沒有模擬實際光學或 ST silicon。

已由另一代理對照最新 native netlist 獨立審閱 24 GPIO、控制失效路徑、XSHUT、driver 與 LCD 圖檔／索引，11 項檢查沒有阻擋性來源問題。ESP-IDF v5.5.1 建置成功；最終應用程式 1,612,976 bytes，SHA256 為 `35c95337fe12fba279f4a7e4d18c09ddf6a64f307a7e0ef14f431435eab9eef6`。

寫入前先核對新板 MAC `98:88:e0:14:74:78`，再寫入與讀回校驗三份映像，見 [寫入紀錄](hardware/r4_flash_execution.json)。兩輪實機觀察只確認啟動與缺件停止：ToF／DHT 的錯誤符合未連接狀態，水位 ADC 浮動值不算感測器驗證，LCD 為單向寫入而無法偵測面板存在。GPIO API 回傳成功與控制 OFF 也不是繼電器接點或腳位電壓的外部量測。

首次 R4 觀察發現一行沿用舊版的 HC-SR04 啟動文字，已僅修正該文字、重建、重燒與重測。首次監測器也把第一筆心跳後 I²C bus／LVGL 的一次性配置誤列為 heap 下降；修正為觀察 15 秒後反覆重試期間的 heap 範圍。原先未通過的檢查與原始資料完整保存在 [首次紀錄說明](hardware/r4_initial_console_wording_attempt/README.md)，未刪除或冒充最終結果。

[新板使用與重燒檔案說明](../../../../firmware/r4_controller/DEPLOYMENT.md)、[來源／建置雜湊](../../../../firmware/r4_controller/build_manifest.json)、[獨立程式審查](../../../../firmware/r4_controller/reports/independent_review.md)。原專案 83 個來源／設定檔雜湊與開始前相同，原本正常使用的 ESP32 未連接、未寫入。

## 整機仍未完成的驗證

本輪沒有發現新的 CAD 走線缺陷。若要確認整機可正常使用，仍需完成下列實物驗證，不能由新 ESP32 單機通過來代替：

- R4 控制韌體在四片實物都接上後的逐顆改位址、測距與故障停止，以及無 XSHUT 的 ToF2 在 MCU 重啟時的恢復流程。相關程式已實作，實物驗證尚未完成。
- 四片 ToF 加上其他 3.3V 負載後的穩壓器餘量、模組上拉電壓／阻值、線材與光學干擾。
- K1 輸入電平與重置期間 OFF 狀態；Q2 實物腳序、K2 供電時序與輸入電流。
- 現有 D-50B 的 24V 1A 輸出是否能滿足 JGB37-555 的啟動／堵轉需求，以及無料號排母、繼電器、二極體、線材的電流與溫升。
- 實板焊接後的導通、各電源軌、插接尺寸及外部 GPIO 功能。

本輪已確認 **數位設計與製造檔逐線重查通過、新 ESP32 自檢通過、R4 控制程式已建置／燒錄／校驗，且缺件時的兩次啟動觀察通過**。整機帶負載驗收尚未完成，不能以本輪結果承諾實際上電一定無誤。
