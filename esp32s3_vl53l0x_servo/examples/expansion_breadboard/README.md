# DHT11＋水位模組麵包板 DEMO

這是獨立 ESP-IDF 專案，僅供新增的兩片模組先做讀值測試。原本的 `main/`、PCB、Gerber 及整機控制邏輯沒有更動，也沒有燒錄或操作硬體。

| 模組接腳 | ESP32-S3 接腳 |
|---|---|
| 藍色 DHT11 `VCC` | `3V3` |
| 藍色 DHT11 `DAT` | `GPIO42` |
| 藍色 DHT11 `GND` | `GND` |
| Funduino 水位板 `+` | `3V3` |
| Funduino 水位板 `S` | `GPIO1`，ADC1 channel 0 |
| Funduino 水位板 `-` | `GND` |

依模組上的文字配線，不要依外殼方向或杜邦線顏色判斷正負。照片藍色板右側由上到下標的是 VCC／DAT／GND。兩模組與 ESP32 必須共地。DHT 的資料上拉只接 3.3V；模組通常已裝上拉，若確認沒有，可加 4.7k～10kΩ 在 DAT 與 3V3 之間。先用 3.3V 測試；若無回應，不要直接改用 5V 並把 DAT 直連 ESP32。

**GPIO1 的使用條件：**舊整機韌體仍會把 GPIO1 配成伺服 PWM，載板 R2 的 GPIO1 雖未接線，但不代表舊韌體沒有使用。本獨立 DEMO 完全不初始化 PWM，才可把 GPIO1 改作 ADC。先斷電配線，在確認燒錄本 DEMO 前讓水位 `S` 保持未接；燒錄後再斷電接入 `S`。恢復舊韌體前也須斷開水位 `S`。此 DEMO 執行期間 GPIO2、GPIO7、GPIO5 固定 LOW，GPIO6 為輸入；LCD、ToF 與超聲波不啟動。USB 測試時移除外部電源與負載，保持繼電器模組斷開。

建置：

```sh
cd /workspace/esp32s3_vl53l0x_servo/examples/expansion_breadboard
. /opt/esp/idf/export.sh
idf.py set-target esp32s3
idf.py build
```

由你準備好麵包板後，再使用 ESP-IDF 的 Flash／Monitor 操作燒錄與看紀錄；本次只執行 build，沒有使用任何 serial port。

輸出約每兩秒一輪：

- DHT11：RMT 硬體接收時序；通過回應脈波、40-bit 長度、脈寬及 checksum 後才顯示溫度／濕度。失敗印 `INVALID`，不沿用前一次數值。使用 DHT11 正溫、十進位小數位元組格式；非此格式的資料明確拒絕，不能當 DHT22 通用驅動。
- 水位：32 次 ADC 取平均、最小／最大值，以及可用時的 eFuse 校正 mV。12-bit ADC 最大 4095，接近滿刻度會提示；滿刻度可能是 ADC 飽和，不等於水槽滿水。無法取得校正時只列 raw，不捏造 mV。
- 水位板需要以同一杯水記錄乾燥、局部浸入及較深浸入的差異。它是導電式類比探針，**沒有做高度／容量校正，也沒有水位百分比或自動控制門檻**。斷線／浮接的 ADC 也可能產生數值，須核對接線並用電表比較。只讓感測電極區碰水，電子元件與排針區保持乾燥，短時間示範後斷電。

原始位元／脈波解碼的桌面測試：

```sh
cc -std=c11 -Wall -Wextra -Werror -Imain tests/test_dht11_decode.c main/dht11_decode.c -o /tmp/test_dht11_decode
/tmp/test_dht11_decode
```

桌面測試使用合成脈波；建置成功與合成測試成功都不能代表已取得實體模組讀值。三顆 ToF 的共用 I²C／XSHUT 改址與新 PCB 接口，留待獨立確認與後續整機韌體改版。
