# 麵包板實物測試結果

2026-10-31（Asia/Taipei），ESP32-S3 USB serial `/dev/ttyACM0`，MAC `d8:3b:da:4a:b2:00`。已先備份原韌體，實際燒錄兩模組 demo，保留 raw serial／CSV／雜湊證據。

**結果：DHT11 與水位輸入的基本實物測試通過，可以依使用者條件開始改板。** 這不是新 PCB／整機／帶負載的送電驗證。

| 使用者確認狀態 | 有效 DHT11 筆數 | 水位 ADC 原始值 | ADC 校正 mV |
|---|---:|---|---|
| dry | 17 | 0～0 | 0～0 |
| half_immersed | 17 | 1769～1966 | 1486～1649 |
| deeper_immersed | 17 | 1991～2051 | 1669～1719 |
| wiped_dry_return | 17 | 0～0 | 0～0 |

DHT11 共 68 筆，溫度 28～28.5°C，濕度 76～78%RH，無 INVALID／checksum／timeout 錯誤。水位由乾燥 0、碰水升高、更深略高，取出擦乾再回 0。

此結果只證明本次接線能讀取兩片模組並分辨測試中的乾／濕狀態。未量測水深 mm、未標定百分比／容量、未驗證長期腐蝕、未取得電表供電電壓，也未驗證新增第三顆 ToF、製成載板或馬達負載。

每段 capture 開頭都有一次 POWERON 啟動紀錄；之後沒有重啟、brownout 或 panic。由這些紀錄不能推定為不間斷跨階段長時間測試。

完整數據：[hardware_test_result.json](hardware_test_result.json)。原始檔：[demo hardware reports](../../../../examples/expansion_breadboard/reports/hardware_2026-10-31/)。
