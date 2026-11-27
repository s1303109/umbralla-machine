# R4 逐條線路檢驗

本輪直接讀取 KiCad 原生 PCB 的每一段走線與過孔，並對照獨立預期腳位表、本輪原生原理圖 netlist，以及實際送廠 ZIP 重建的銅箔連通性。未修改 PCB 或韌體。

**34 個功能網路、17 個刻意不接網路、430 段走線與 57 個過孔全部涵蓋。CAD／Gerber 檢查通過；每條線的實際電壓、電流及外接設備功能仍標為待測。**

## 查閱明細

- [34 條功能線＋17 條 NC 全端點／電氣條件 CSV](all_34_nets_17_NC.csv)
- [全部 430 段走線＋57 過孔的座標、線寬、孔徑與逐段間距 CSV](all_430_tracks_57_vias.csv)
- [逐項 JSON 結果](line_audit.json)
- [實際 Gerber 每個銅箔圖元的連通性 CSV](factory_copper_features.csv)
- [實際 Gerber 120 個接腳](factory_copper_per_pin.csv)

逐段對異網銅箔最小間距 0.227062640 mm；每段都與不同 net 的焊盤、走線、過孔及填銅比較，並檢查板邊。自身 net 不列入異網間距。銅箔曲線採每象限 128 段近似，0.20 mm／0.25 mm 門檻各保留 1µm 數值容差。

實際 ZIP 另外重建 792 個帶 net 的銅箔圖元；每個都必須連回自己 net 的焊盤群，未發現孤立或錯網圖元。51 組網路各有獨立物理銅箔連通群。

## 34 條功能線：逐條列出

表中「通過」只表示原生預期腳位、原理圖、PCB、實際 Gerber 的連通與隔離正確，不是實物功能驗收。

| 網路 | 用途 | 全部焊盤端點 | CAD／Gerber | 實物待驗證 |
|---|---|---|---|---|
| +24V | 馬達電源輸入→K2 COM | J1.3; J8.1 | 通過 | 需確認啟動/堵轉電流、排母/線材承流及電源帶載電壓，商品堵轉3A未被1A電源保證 |
| +5V_ESP | ESP32 5V端、LCD、K2與ToF跳線選擇端 | A1.J1.21; J2.2; J7.1; JP1.2; JP2.3; JP3.3 | 通過 | JP1與USB不能形成未確認的雙電源回灌；K2外接負載與LCD供電未實測 |
| +5V_IN | 外部5V→K1、JP1、K2輸入上拉R3 | J1.1; J6.1; JP1.1; R3.1 | 通過 | 量待機/帶載電壓；JP1供電方式及R3與K2模組的上電時序未驗證 |
| 3V3 | ESP32穩壓器→四顆ToF及DHT11/水位 | A1.J1.1; A1.J1.2; J10.1; J11.2; J12.1; J13.1; JP2.1; JP3.1 | 通過 | 量四片加其他負載的總電流、3V3最低值與穩壓器溫升；裸ESP32自檢無法證明容量 |
| DHT11_DAT | GPIO42↔J10.2 DHT11資料 | A1.J2.6; J10.2 | 通過 | 確認模組DAT上拉不接5V、接線順序及本輪實際溫濕度讀值 |
| GND | 共地與馬達回流 | A1.J1.22; A1.J2.1; A1.J2.21; A1.J2.22; D1.A; J1.2; J10.3; J11.3; J12.2; J13.2; J2.1; J3.2; J4.2; J6.2; J7.2; J9.2; Q2.E; R2.2 | 通過 | 確認J1 COM回流、排母承流和馬達切換時的地彈跳；連通不等於低噪聲或足夠承流 |
| GPIO2_K2_DRIVE | GPIO2→R1 1.5k→Q2基極電路 | A1.J2.5; R1.1 | 通過 | 確認實物Q2腳序與K2 IN總下拉電流；單機GPIO自檢未驗證R1/Q2 |
| K1_IN_H | GPIO7→外接K1高觸發IN | A1.J1.7; J6.3 | 通過 | 無載板外部下拉；需測模組3.3V門檻、5V上拉倒灌、reset/掉壓期間是否OFF |
| K2_IN_L | Q2 C、R3 4.7k及外接K2低觸發IN | J7.3; Q2.C; R3.2 | 通過 | K2取+5V_ESP而R3取+5V_IN；需測不同供電時序，USB-only時J7仍須拔除 |
| LCD_CS | GPIO38→LCD CS | A1.J2.10; J2.4 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_D0 | GPIO13→LCD D0 | A1.J1.19; J2.8 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_D1 | GPIO14→LCD D1 | A1.J1.20; J2.9 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_D2 | GPIO15→LCD D2 | A1.J1.8; J2.10 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_D3 | GPIO16→LCD D3 | A1.J1.9; J2.11 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_D4 | GPIO17→LCD D4 | A1.J1.10; J2.12 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_D5 | GPIO18→LCD D5 | A1.J1.11; J2.13 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_D6 | GPIO21→LCD D6 | A1.J2.18; J2.14 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_D7 | GPIO47→LCD D7 | A1.J2.17; J2.15 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_RD | GPIO41→LCD RD | A1.J2.7; J2.7 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_RS | GPIO39→LCD RS | A1.J2.9; J2.5 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_RST | GPIO4→LCD RST | A1.J1.4; J2.3 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| LCD_WR | GPIO40→LCD WR | A1.J2.8; J2.6 | 通過 | 確認自訂J2線束與LCD邏輯門檻/上拉，沒有5V倒灌；RD維持HIGH避免未確認的LCD讀回 |
| MOTOR_SW24 | K2 NO→馬達正極與D1陰極K | D1.K; J8.2; J9.1 | 通過 | 確認D1有條紋端為K、馬達堵轉/飛返、繼電器DC負載額定與排母溫升 |
| Q2_BASE | R1、R2 47k與Q2 B | Q2.B; R1.2; R2.1 | 通過 | 確認S9014 C331實物E/B/C與腳成形；量基極/集極電流及關斷漏電 |
| TOF1_SCL | GPIO9↔ToF1/ToF3共享I²C SCL | A1.J1.15; J12.3; J3.3 | 通過 | 量並聯上拉阻值/電壓、線長與上升時間；兩顆須逐顆改址，不能同時維持0x29 |
| TOF1_SDA | GPIO8↔ToF1/ToF3共享I²C SDA | A1.J1.12; J12.4; J3.4 | 通過 | 量並聯上拉阻值/電壓、線長與上升時間；兩顆須逐顆改址，不能同時維持0x29 |
| TOF1_VIN | JP2中點→J3 ToF1 VIN | J3.1; JP2.2 | 通過 | 確認跳帽與線束，不能因模組曾可接5V就假定所有I/O電位相容 |
| TOF1_XSHUT | GPIO10→ToF1 XSHUT | A1.J1.16; J3.6 | 通過 | 確認模組原生合法電壓上拉；不得強推3.3V；R4正式啟動與重啟流程尚未實作 |
| TOF2_SCL | GPIO12↔ToF2/ToF4共享I²C SCL | A1.J1.18; J13.3; J4.3 | 通過 | 量並聯上拉阻值/電壓、線長與上升時間；兩顆須逐顆改址，不能同時維持0x29 |
| TOF2_SDA | GPIO11↔ToF2/ToF4共享I²C SDA | A1.J1.17; J13.4; J4.4 | 通過 | 量並聯上拉阻值/電壓、線長與上升時間；兩顆須逐顆改址，不能同時維持0x29 |
| TOF2_VIN | JP3中點→J4 ToF2 VIN | J4.1; JP3.2 | 通過 | 確認跳帽與線束；ToF2無XSHUT，完整斷電仍是故障恢復選項 |
| TOF3_XSHUT | GPIO5→ToF3 XSHUT | A1.J1.5; J12.6 | 通過 | 確認模組原生合法電壓上拉；不得強推3.3V；R4正式啟動與重啟流程尚未實作 |
| TOF4_XSHUT | GPIO6→ToF4 XSHUT | A1.J1.6; J13.6 | 通過 | 確認模組原生合法電壓上拉；不得強推3.3V；R4正式啟動與重啟流程尚未實作 |
| WATER_ADC | J11.1水位S→GPIO1 ADC1_CH0 | A1.J2.4; J11.1 | 通過 | 不可接5V訊號；量S電壓並校正乾/濕與滿刻度；禁止舊servo PWM輸出到此腳 |

## 17 條刻意不接線

| NC 網路 | 焊盤 | CAD／Gerber |
|---|---|---|
| unconnected-(A1-EN-PadJ1.3) | A1.J1.3 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO0-PadJ2.14) | A1.J2.14 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO19/USB_D--PadJ2.20) | A1.J2.20 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO20/USB_D+-PadJ2.19) | A1.J2.19 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO3-PadJ1.13) | A1.J1.13 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO35/RESERVED-PadJ2.13) | A1.J2.13 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO36/RESERVED-PadJ2.12) | A1.J2.12 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO37/RESERVED-PadJ2.11) | A1.J2.11 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO43/TX-PadJ2.2) | A1.J2.2 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO44/RX-PadJ2.3) | A1.J2.3 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO45-PadJ2.15) | A1.J2.15 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO46-PadJ1.14) | A1.J1.14 | 保持單獨隔離，無異網連接 |
| unconnected-(A1-GPIO48/RGB-PadJ2.16) | A1.J2.16 | 保持單獨隔離，無異網連接 |
| unconnected-(J12-INT_NC-Pad5) | J12.5 | 保持單獨隔離，無異網連接 |
| unconnected-(J13-INT_NC-Pad5) | J13.5 | 保持單獨隔離，無異網連接 |
| unconnected-(J2-NC-Pad16) | J2.16 | 保持單獨隔離，無異網連接 |
| unconnected-(J3-GPIO1_NC-Pad5) | J3.5 | 保持單獨隔離，無異網連接 |

## 實際上電仍不能省略的確認

1. **R4 正式韌體未完成。** 原正式程式的超聲波 GPIO5/6 與新 XSHUT 用途衝突。新 ESP32 單機自檢通過不等於四顆 ToF 控制流程已完成。
2. **K1 reset 期間沒有載板外部下拉保證 OFF。** 需要確認 K1 的 3.3V 輸入門檻、是否有5V上拉、重置與掉壓狀態；軟體進入 app 後設 LOW 不能保證 ROM 啟動期間的狀態。
3. **電源模式必須一致。** JP1 不是自動電源切換。K2 模組取 +5V_ESP、R3 上拉取 +5V_IN，需驗證不同上電時序；USB-only 時保持 JP1 開路、外部電源關閉與 J7 拔除。
4. **Q2 要按實物 E/B/C 裝配。** S9014 C331 未知廠牌不能僅憑字樣保證腳序；D1 條紋 K 要接 MOTOR_SW24，A 接 GND。
5. **四顆 ToF 共用3.3V須帶載量測。** JP2/JP3 選1–2；J12/J13固定3.3V。確認上拉電壓/阻值及開漏XSHUT，沒有XSHUT的ToF2需特殊冷／暖重啟流程。
6. **馬達路徑尚無承流與溫升驗收。** D-50B的24V1A與商品3A堵轉資料不相符，無料號排母／線材與繼電器DC馬達能力未確認。這些不能從銅箔連通PASS推定。
7. **GPIO1 水位只作 ADC 輸入。** 模組用3.3V；不可向此腳接5V訊號或恢復舊servo PWM。LCD為自訂J2線束，仍需逐線核對並避免5V讀回。

使用者已確認新開發板與原板同款44腳。這項確認和新板單機自檢，仍不等於已製造載板的焊接、外接模組、電源與負載測試。收到實板後應依[送電檢查步驟](../../four_tof_r4_2026-11-12/first_powerup_checklist.md)分階段量測。

來源 PCB SHA256：`2f0963df86f80f6db493ab3c2e5b6da7f98210de30319bbc4a7342c1cdd62ef2`。實際製造 ZIP SHA256：`aed72f337e115b2876c526766fd26c9bf325e305f791ee82a44668c438d561b2`。
