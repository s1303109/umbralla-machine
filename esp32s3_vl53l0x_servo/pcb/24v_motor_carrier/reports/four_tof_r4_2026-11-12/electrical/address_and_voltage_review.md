# R4 四顆 ToF：獨立電氣／地址審閱

本頁審閱 PCB 方案與未來啟動前提；不代表既有裝置程式已實作，也不代表模組或實體 PCB 已通電驗證。實際逐腳、銅箔與跨檔案結果分別見 `pin_audit.json`、`all_120_pins.csv`、`copper_audit.json`。

| Sensor | 插座 | I²C bus | SDA / SCL GPIO | XSHUT GPIO | 目標 7-bit address |
|---|---|---:|---|---:|---|
| ToF1 | J3 | 0 | 8 / 9 | 10 | 0x30 |
| ToF3 | J12 | 0 | 8 / 9 | 5 | 0x31 |
| ToF2 | J4 | 1 | 11 / 12 | 無，原四線模組 | 0x30 |
| ToF4 | J13 | 1 | 11 / 12 | 6 | 0x31 |

兩條獨立 bus 可以重用 0x30、0x31；地址只需在同一 bus 內唯一。ST 文件的預設 0x52 是含 R/W 位格式的 write address，對應本報告使用的 7-bit 0x29。既有 driver 的 `vl53l0x_set_address()` 已將傳入 7-bit 地址左移一位後交給 ST API。[ST VL53L0X datasheet, §3](https://www.st.com/resource/en/datasheet/vl53l0x.pdf)

冷啟動應先讓 GPIO10/5/6 以 open-drain 驅動低並等待模組 reset，所有讀寫延後至隔離完成。Bus0 釋放 ToF1，待 boot 後將 0x29 改成 0x30；再釋放 ToF3，將 0x29 改成 0x31。Bus1 必須保持 ToF4 低，先讓無 XSHUT 的 ToF2 由 0x29 改成 0x30，才釋放 ToF4 改成 0x31。每步要驗證成功，失敗時不得繼續釋放下一顆。這是 ST 逐顆解除 reset／改址方法對本板非對稱 bus1 的推導。[ST AN4846, §2.1–2.2](https://www.st.com/resource/en/application_note/an4846-using-multiple-vl53l0x-in-a-single-design-stmicroelectronics.pdf)

MCU 單獨重啟時，外部供電中的 ToF2 可能保留 0x30。應先 hold ToF4 低，辨識 ToF2 是否在 0x29 或既有 0x30，再建立正確地址的通訊 handle、恢復感測器狀態並驗證，最後才重新啟動 ToF4。若地址／識別／bus 狀態不明，採故障處理，不能直接釋放兩顆或假設它們都回到 0x29。沒有 ToF2 XSHUT／受控電源時，無法保證軟體可復原所有 stuck-bus 或失聯故障；共同斷電重啟仍是必要的恢復選項。

現有 `components/vl53l0x_idf/src/vl53l0x.c` 的 `vl53l0x_create()` 固定建立 0x29 handle。因此上述 warm-reset 策略還需要未來支援綁定既有地址的路徑；「有 address setter」並不等於目前已有 warm-reset recovery。這是對現有原始碼的只讀查核，未修改 driver。

J12/J13 的腳序固定為 **1=3V3、2=GND、3=SCL、4=SDA、5=NC、6=XSHUT**。J3/J4 原 VIN 選擇跳線保留，裝配條件仍為 JP2/JP3 的 1–2 接 3V3。J12/J13 直接由 3V3 供電，沒有 5V 選擇。J13 佔用舊 J5 的位置，不代表可以沿用舊 HC 線束腳序。

三條 XSHUT 只連至對應 GPIO 與插座，不加 carrier 3V3 上拉，不再保留 GPIO6 的 ECHO 分壓。未來控制採 open-drain LOW／release，關閉 ESP32 內部上拉；release 必須由實際模組的原生、合法電壓上拉提供已知高態，不能以未量測的浮接當作高態。ST 的裸感測器文件要求 XSHUT 為已知狀態，並區分正常 I/O 電壓條件與 absolute maximum；模組 VIN=3.3V 不能證明每一個 XSHUT 腳可由 ESP32 推挽輸出 3.3V。實際模組的上拉、穩壓與電平轉換需量測確認。[ST VL53L0X datasheet, §1.3、§4.1–4.2](https://www.st.com/resource/en/datasheet/vl53l0x.pdf)

每 bus 兩片模組上的 I²C pull-up 會並聯；實際總阻值、線長／電容、上升時間與 sink current 需要一併確認。四顆感測器加上原有 3V3 負載的穩壓器餘裕、光學互相干擾也仍是實體 bring-up 項目。條件模型與參數掃描在相鄰 `../simulation/`，不當作實測額定值。

現有 `main/main.c` 仍將 GPIO5 當作 HC TRIG 推挽脈衝、GPIO6 當作 HC ECHO，且只建立兩顆預設 0x29 的 ToF。GPIO5 脈衝會反覆影響新 ToF3 的 XSHUT；既有 ToF1 reset 也使用推挽高態。因此保留中的裝置程式不相容於 R4 四顆配置。此次範圍僅 PCB 與模擬，沒有改寫、編譯或燒錄裝置程式。

GPIO 總數保持 24：LCD 13 + relay 2 + DHT11 1 + water ADC 1 + bus0 SDA/SCL/XSHUT×2 4 + bus1 SDA/SCL/XSHUT 3。GPIO1 仍為 WATER_ADC，GPIO42 仍為 DHT11；GPIO35/36/37 與未使用的 strapping pins 保持 NC。

來源保存於相鄰 `../simulation/sources/`；`catalog.json` 記錄 ST 原始文件版本、快取副本 provenance 和 SHA-256。當前 web 搜尋服務回傳 HTTP500，直接 ST 下載 timeout，未把快取文件冒稱為當日成功下載。
