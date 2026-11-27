# R4 最終版原生規則與逐腳複核

本輪重新執行 KiCad 10.0.8，不是只讀取上一次的 PASS。使用獨立複本，把原先忽略的 7 項 DRC、4 項 ERC 規則全數啟用為 error。工作中的 PCB、原理圖、專案與既有正式程式均未修改。

- ERC：0；DRC：0；未連線：0；原理圖／PCB 差異：0。
- 24 元件、120 電氣接腳、3 固定孔；34 功能網路、17 刻意 NC。
- 獨立固定接腳表的 23 項檢查全部通過，包含 CSV、contract、BOM、原理圖與原生 PCB 的逐腳對照。
- 24 個應用 GPIO 無重複；LCD 13、繼電器 2、DHT11 1、水位 1、I²C 4、XSHUT 3。
- 保留啟動腳與受記憶體用途限制的 GPIO 為 NC。J12/J13 為 3.3V 外接 ToF，XSHUT 直接接 GPIO5/6，原 HC-SR04 的 J5/R4/R5 不存在。
- 本輪新匯出的 120 接腳 netlist 與凍結製造 netlist 語義完全一致。檔案 SHA 因生成時間與來源路徑不同而不同，不用字節 SHA 相等代替端點比對。
- 目前 CAD／contract／CSV 的 SHA 均與前輪 R4 版本一致。

[總結果](result.json)、[嚴格規則紀錄](strict_all_ignored_enabled/result.json)、[逐腳結果](pin_audit.json)、[逐腳 CSV](all_120_pins.csv)、[新 netlist](netlist.xml)、[來源比較](source_comparison.json)。

上述檢查只證明原理圖／走線與既定接腳設計一致，不能證明實物接線、3.3V 電源餘量、元件型號、四顆 ToF 通訊／光學效能或馬達負載正常。新 ESP32 自我檢測由另一份硬體紀錄提供；無外部元件時不能把感測器或 LCD 標成已測通過。
