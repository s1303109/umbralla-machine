# R3 正式韌體：保留超聲波，加入 DHT11／水位診斷

**已依使用者澄清「只暫緩 ToF 更換，現在整合 DHT／水位」完成正式程式整合及 ESP-IDF v5.5.1 編譯。HC-SR04、兩顆 ToF、LCD 和原繼電器判斷保留；GPIO1 的舊伺服 PWM 已移除。** 本報告作者沒有操作串列埠或燒錄；主代理執行的正式韌體燒錄與實機回應，應以其另外保存的實測紀錄為準。

之前暫緩所有正式整合的說明已被使用者這次澄清取代，舊版保存在 `history_before_user_clarification/`，不是目前狀態。

## 已完成的正式變更

- 水位板 S 使用 GPIO1／ADC1_CH0，3.3V 模組供電，12-bit／12dB 衰減，每輪取32次平均並記錄最小／最大值。有 eFuse 曲線校正時顯示 mV，否則只顯示 raw；接近滿刻度會另外標示。
- DHT11 DAT 使用 GPIO42，使用與獨立 demo 相同的1MHz RMT 接收與解碼，檢查回應、40bit、脈寬和 checksum。資料格式限定本次 DHT11 的正溫／十進位小數位元組；不是 DHT22 通用驅動。
- 在100Hz系統 tick 下，開始 LOW 使用 `pdMS_TO_TICKS(20)+1`，補償最多一個不完整 tick，確保至少20ms，避免不同排程相位讓開始訊號短於18ms。
- 新增獨立 `expansion_diag` 工作，priority1、4096bytes stack、約兩秒一輪。DHT 開始等待及接收沒有直接塞進原測距迴圈。
- 診斷狀態包含各自的有效旗標、錯誤、時間戳與讀值，以 critical section 提供一致快照。每輪失敗不沿用上一輪數據；ADC 讀取成功也不能證明探針沒有斷線。
- 移除 GPIO1 的 LEDC 初始化、脈波排程與服務。即使 ADC 初始化失敗，這版也只把 GPIO1 留作輸入，不會恢復 PWM。
- **DHT／水位只作診斷，不加入任何新的繼電器啟停條件，也沒有換算水位百分比或高度。** 原 LCD 畫面沒有新增欄位，可在串列紀錄查看診斷。

## 保留的正式功能

| 功能 | 目前正式程式 |
|---|---|
| ToF1 | SDA8、SCL9、XSHUT10；原初始化與量測保留 |
| ToF2 | SDA11、SCL12，獨立 I²C 匯流排；原初始化與量測保留 |
| 超聲波 HC-SR04 | TRIG5、ECHO6；量測、無效值與65mm門檻保留 |
| 啟停判斷 | 兩顆 ToF 各小於101mm、HC小於65mm，連續3輪才要求啟動；任一無效／離開門檻即要求停止 |
| K1／Q2-K2 | GPIO7／GPIO2，原控制方向保留 |
| LCD | 原始 `lcd_display.c/.h` 完全未修改，保留原三路畫面 |
| 第三顆 ToF | 僅預留 PCB 接口；本次沒有加入替換 HC 的程式或模式 |

`source_comparison.json` 比較 R2 封存來源：HC、ToF、顯示狀態、停止處理等9個函式內容完全相同；`evaluate_all_sensors()` 唯一差異是拿掉舊伺服服務呼叫。GPIO、101／65mm及連續3輪等常數均未改。

## 建置與測試證據

- [完整建置紀錄](build.log)：ESP-IDF v5.5.1，離線沿用原本固定的 LVGL v8.4.0。
- [開始脈波 tick 保護修正後的最終建置](build_timing_guard.log)：成功，沒有編譯 warning／error。
- [DHT11 解碼合成脈波測試](decoder_test.log)：有效資料／小數／抖動通過；checksum、截斷、不合法時序／電位、缺前導及不支援格式會被拒絕。正式解碼檔與獨立 demo 的已測檔完全一致。
- [來源保留與產物雜湊](source_comparison.json)、[機器可讀相容性報告](firmware_compatibility.json)。

最終 app：`build/esp32s3_vl53l0x_servo.bin`，**1,605,840bytes**，SHA256：

`a398cd8993591b0eb5cfbbe8c102a2959e47393acabb1fc0c79ec1745d574cb9`

此 image 大於獨立 demo 的1MiB app分割區，應使用正式專案同一輪的 bootloader、partition table 與 app（偏移0／0x8000／0x10000，正式app分割區8MiB）。**不要把正式 app 單獨寫到 demo 的1MiB分割區配置。** 對應資料在 `build/flasher_args.json`。

## 仍需分開驗證的項目

編譯、來源比較及合成解碼通過，不等於整合後的正式韌體已在所有硬體工況通過。本次兩片模組的獨立 demo 實測另有原始串列紀錄；正式程式恢復 LCD／兩 ToF／HC 後的同時運作、實體 R3 PCB、第三顆 ToF 與整機帶負載，都要使用各自的實測證據。

新工作及 RMT 中斷、ADC和日誌會增加少量排程負載；沒有聲稱原迴圈的實際最壞延遲已量測或固定50ms。感測器初始化／讀取失敗會顯示 INVALID／錯誤；診斷失敗本身不新增啟停負載條件。

日後只有在使用者通知更換超聲波後，才移除 HC 量測、使用新 ToF3 的 XSHUT5，整合共享 I²C、逐片改址、第三路門檻和 LCD 名稱。現在不可把 ToF 直接替插到舊 HC 插座，也不可讓兩個功能同時占用 GPIO5。

歷史備份的舊正式韌體仍有 GPIO1 PWM。**若日後還原舊備份，先拔開水位板 S**；這個警告針對舊版，新的整合來源已移除衝突。原檔仍完整保存在上層 `source_before_r3.zip`。
