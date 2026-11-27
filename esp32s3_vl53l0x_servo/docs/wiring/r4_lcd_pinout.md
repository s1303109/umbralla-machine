# R4 載板 J2 與 3.5 吋 LCD 排針對照

這條線束共接 15 條線，兩端按下表配線。載板 J2 第 16 孔留空。圖中 LCD 排針旁的數字代表該接到的**載板 J2 孔號**。[載板與 LCD 背面照片標註圖](r4_lcd_pin_locations.png)

## 先認方向

- **載板**從元件面看，轉到 J6 在左、J13 在右。中間標示 J2 的單排 16 孔，最左端方形焊盤是第 1 孔（GND），右鄰圓形焊盤是第 2 孔（+5 V），再往右是第 3 孔（LCD_RST），一路數到靠 J13 的第 16 孔。J2 旁沒有逐孔印電源與訊號名稱。[J2 全部 16 孔編號圖](r4_j2_numbered.png)
- **LCD**從藍色背面看，SD 卡座朝下，兩顆長方形 IC 在上方。黃色排針分成左上、左下、右上、右下四段。「第幾支」一律從該段最上面往下數，包含沒有印字的腳。跨過兩段之間的缺口就從第 1 支重新數起。翻到顯示面時，左右會相反。

## 逐線對照

| 載板 J2 孔 | 載板網名 | LCD 背面絲印 | LCD 黃色排針位置 | ESP32-S3 腳位 |
|---:|---|---|---|---|
| 1 | GND | GND | 左下第 2 支 | 地 |
| 2 | +5V_ESP | 5V | 左下第 4 支 | 5 V 電源 |
| 3 | LCD_RST | LCD_RST | 左上第 2 支 | GPIO4 |
| 4 | LCD_CS | LCD_CS | 左上第 3 支 | GPIO38 |
| 5 | LCD_RS | LCD_RS | 左上第 4 支 | GPIO39 |
| 6 | LCD_WR | LCD_WR | 左上第 5 支 | GPIO40 |
| 7 | LCD_RD | LCD_RD | 左上第 6 支 | GPIO41 |
| 8 | LCD_D0 | LCD_D0 | 右下第 1 支 | GPIO13 |
| 9 | LCD_D1 | LCD_D1 | 右下第 2 支 | GPIO14 |
| 10 | LCD_D2 | LCD_D2 | 右上第 3 支 | GPIO15 |
| 11 | LCD_D3 | LCD_D3 | 右上第 4 支 | GPIO16 |
| 12 | LCD_D4 | LCD_D4 | 右上第 5 支 | GPIO17 |
| 13 | LCD_D5 | LCD_D5 | 右上第 6 支 | GPIO18 |
| 14 | LCD_D6 | LCD_D6 | 右上第 7 支 | GPIO21 |
| 15 | LCD_D7 | LCD_D7 | 右上第 8 支 | GPIO47 |
| 16 | NC | — | 留空 | — |

LCD 左下第 4 支標示 **5V**，它旁邊的第 5 支 **3V3** 留空。右下排的 SD 卡訊號腳也留空。LCD_RD 依表接上，R4 的顯示韌體在寫入期間把這條線維持高電位。

實板到貨後，先將線束兩端拔下，在斷電時逐條量導通，尤其確認 J2 第 1 與第 2 孔的地線、電源線各到正確的排針且彼此絕緣。首次採外部低壓電源測試時，拔除 USB、隔離馬達和市電負載、依 R4 設計接通 JP1，先讓 LCD 保持拔除，量 J2 第 2 孔相對第 1 孔約為 +5 V，再斷電插回 LCD。13 條控制／資料線使用 ESP32 的 3.3 V 邏輯。照片可辨認兩顆 74HC245，其實際供電、輸入高態裕量與方向仍需實板核對。

孔號以 R4 送廠資料核對，LCD 端以這一片螢幕的背面絲印判讀。目前尚無 R4 成品的導通與電壓實測。[載板接頭表](../../pcb/24v_motor_carrier/connector_pinout.csv) · [送廠銅箔逐腳結果](../../pcb/24v_motor_carrier/reports/r4_factory_check_2026-11-20/evidence/factory_copper_per_pin.csv) · [R4 LCD 韌體腳位](../../firmware/r4_controller/main/lcd_display.c) · [LCD 背面原照](<../../../pin of lcd.jpg>)
