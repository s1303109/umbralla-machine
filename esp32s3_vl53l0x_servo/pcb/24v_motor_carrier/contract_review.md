# R4 四顆 ToF 接線契約

本頁對應 2026-11-12 R4。原理圖、PCB、原生網表、料表及接頭表已一致核對；範圍為裸板試製與條件模擬。

- 原有 ToF1／2 使用 J3／J4；第三、第四顆使用 J12／J13 外接 6P 排母。
- I²C0＝SDA8／SCL9，XSHUT10／5；I²C1＝SDA11／SCL12，原 ToF2 無 XSHUT、新 ToF4＝XSHUT6。
- J12、J13 皆為 3V3／GND／SCL／SDA／NC／XSHUT；JP2／JP3 使用 1–2＝3.3V。
- J5、R4、R5 與所有 HC 專用網路已移除，GPIO6 已直接連到 ToF4 XSHUT。
- 三條 XSHUT 沒有板上上拉或下拉；未來程式拉低／開漏放開，實物模組上拉電位須確認。
- 應用規劃共24個GPIO；LCD、DHT42、水位ADC1及兩路繼電器原腳位保留。
- R3（元件編號）仍是＋5V_IN到K2_IN_L的4.7k上拉；GPIO2經R1/Q2拉低K2，D1 K接MOTOR_SW24、A接GND。
- JGB37-555 24V馬達仍外接J9，由外部K2接點切換；電流、熱與負載驗證沒有因ToF改版而自動通過。
- A1 J1.1在原理圖標為3V3 power_out，以表達開發板穩壓輸出；載板未新增穩壓器。
- **目前 main/ 程式未修改、未編譯、未燒錄，不相容R4四ToF接法。** 四片逐顆初始化、改址、MCU單獨重啟恢復與控制條件尚待另行實作。

見 [R4報告](reports/four_tof_r4_2026-11-12/README.md)、[逐腳核對](reports/four_tof_r4_2026-11-12/electrical/README.md)、[設計契約](design_contract.json) 及 [接頭腳位](connector_pinout.csv)。
