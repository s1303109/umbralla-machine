# 麵包板 DEMO：已完成硬體測試與正式程式整合

2026-10-31 更新。此目錄的 [原 README](README.md) 與 [reports/verification.json](reports/verification.json) 是第一次建置、尚未接觸硬體時的紀錄，包含當時的 README／程式 hash，原樣保留。本頁記錄其後已完成的操作；舊檔中的「未燒錄／未測試」不是目前狀態。

已先備份原韌體，實際燒錄這個獨立 demo，以藍色 DHT11（DAT＝GPIO42）及 Funduino 水位板（S＝GPIO1／ADC1_CH0）在 3.3V 下測試。四個使用者確認狀態各擷取 17 筆：乾燥 raw 0、局部浸入 1769～1966、更深浸入 1991～2051、取出擦乾 raw 0。DHT11 共 68 筆有效，28～28.5°C／76～78%RH，錯誤 0。見 [實測結果 JSON](../../pcb/24v_motor_carrier/reports/expansion_r3_2026-10-31/hardware_test_result.json)、[說明](../../pcb/24v_motor_carrier/reports/expansion_r3_2026-10-31/hardware_test.md) 及 [原始擷取檔](reports/hardware_2026-10-31/)。

其後正式 `main/` 已移除 GPIO1 舊伺服 PWM，整合 GPIO1 水位 ADC 與 GPIO42 DHT11 診斷 task，保留原雙 ToF、HC-SR04、LCD 與繼電器控制條件。最終 app SHA256 為 `a398cd8993591b0eb5cfbbe8c102a2959e47393acabb1fc0c79ec1745d574cb9`，已實際燒錄。正式程式擷取到 251 輪有效三路距離、16 筆 DHT11、16 筆水位，錯誤 0；使用者確認 LCD 畫面恢復、數值正常更新。見 [正式整合執行結果](../../pcb/24v_motor_carrier/reports/expansion_r3_2026-10-31/integrated_runtime_result.json)。

目前使用正式整合程式；若重新燒這個獨立 demo，LCD／ToF／HC 及原整機控制不會啟動。若還原歷史 R2 整機程式，先斷電並拔開水位 S，避免舊 GPIO1 PWM 與類比訊號衝突。

R3 PCB 已加入 J10 DHT11、J11 水位與 J12 未來第三 ToF 母座。**HC 現在繼續使用；J12 留空，與 HC 共用 GPIO5、不能同時接用。** 第三顆 ToF 程式待使用者通知後再改。完整接線和 R3 檔案入口見 [接線文件](../../docs/wiring/expansion_breadboard/README.md)。

以上是原有洞洞板／麵包板的輸入與程式回測，並未對新製成的 PCB 送電，也未做馬達／市電負載驗證。水位未校正成高度或百分比，DHT／水位目前不參與控制條件。
