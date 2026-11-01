# R3 送廠前獨立重查：條件式 ngspice 送電示範

2026-11-01 重新執行 **ngspice 42，85 個電路案例**，包含直流、暫態、工作點掃描及獨立公式／KCL 核對。這次**沒有開啟 USB／序列埠，沒有實體送電，沒有修改 CAD 或韌體**。波形能揭示指定條件下的風險，不能證明未製作的 PCB、每個腳位或整套設備已正常運作。所有負面角落均保留。

先看 [可離線互動波形 demo.html](demo.html)；完整數值見 [results.json](results.json)，逐檔 SHA-256 見 [evidence_manifest.json](evidence_manifest.json)。

## 本次結論與仍需實測的條件

| 檢查 | 這次的定量結果 | 限制／待確認 |
|---|---|---|
| ECHO 舊 10k／20k | 4.75～5.25V、電阻各 ±5% 得 3.0593～3.6148V | 舊值高角落超過3.6V；只供前後比較，現板已是15k |
| ECHO 現板 10k／15k | 同條件得 2.7348～3.2748V | 假設3V3域3.2～3.4V，VIH裕量0.1848V、VDD+0.3上界裕量0.2252V；實際ECHO VOH需至少4.4289V |
| Q2 拉低 K2 IN | BF=60/200/600、假設輸入500Ω～5kΩ，GPIO2=2.64V時最高IN=0.04829V | 通用NPN及輸入等效電阻，無法保證手上S9014 C331／HW-307的真實門檻 |
| Q2 電流壓力 | 500Ω輸入加R3，集電電流最高10.967mA | 明確高於契約≤10mA目標，不能把這一負載視為已確認可用 |
| 上電浮動／弱偏壓 | 理想浮動或假設45k下拉時IN≈5V；**假設45k上拉＋BF600時IN=0.120V** | 這是假設負面情境，不是宣稱ESP32重置預設啟用上拉；初始化後的韌體下拉無法證明此前一定關斷 |
| JP1隔離、兩個5V域不同步 | +5V_IN=0、+5V_ESP=5，輸入等效500Ω／1kΩ／5kΩ，IN約4.519／4.123／2.423V | R3與K2 VCC不同域；未知K2閾值，不能宣稱USB或掉電時必定不動作 |
| 馬達 D1 續流 | 理想24V、8Ω／5mH靜止繞組：開路前2.996A，D1續流峰2.999A，端點最低-0.975V | D1 A=GND／K=MOTOR_SW24方向符合高側模型；實際電感、二極體、接點電弧／溫度未知 |
| 24V／1A 理想限流 | 8Ω僅能得到約8V／1A | 無法用1A額定宣稱可支援24V／3A堵轉；不是D-50B的真實控制器 |
| DHT 3.3V 接口 RC | 4.7k／100pF例：28／70µs釋放變約27.360／69.359µs；**45k／500pF例：28µs達不到0.75VDD，70µs僅剩38.825µs** | 後例不符合現有bit1 55～95µs窗口；實物外部上拉與線電容待量，45k是典型弱上拉假設 |
| 水位 J11 理想輸入 | S直接到GPIO1，0～3.3V輸出在理想接線中近1:1傳遞 | 最大衰減 ADC 指引約3100mV；3.1～3.3V可能在訊號域內卻超過測量範圍，須校正／飽和辨識。理想code不是矽晶模型 |
| ToF I²C 被動 RC | 400kHz；2.2k／100pF上升186.417ns；**4.7k／100pF=398.214ns >300ns**；45k／100pF=3812.841ns | 依30%→70%、Fast-mode上限核對；實際模組上拉並聯值與總電容未知，不能由示範直接指定更換阻值 |

**電源範圍只是模型與驗收條件。** 本報告沒有證明D-50B在輕負載／交叉負載下都維持4.75～5.25V，也沒有證明開發板3V3穩定在3.2～3.4V。低於4.43V的ECHO高態可能沒有足夠VIH裕量；ESP32無電而感測器仍有電的注入路徑、任一路訊號過衝也不由這些分壓模型驗證。

## 網表與版本綁定

本次輸入是**重新由KiCad 10.0.8匯出**的 `reports/final_recheck_2026-11-01/manufacturing/normal/reports/netlist.xml`，SHA-256：`376f46020af345724224db7cf963a0a3d4c6eea1b3219deb4d66b2d3debe6dd7`。

先獨立核對原有凍結R3網表，再核對新網表的R1～R5、Q2 E/B/C、D1 A/K、JP2/JP3、J10/J11/J12、A1 GPIO1/42的 **34 個具名端點**。進一步將所有元件ref/value/footprint與所有net/name/terminal正規化比較，**26個元件及51個網路相同**；XML來源路徑／日期不同不影響此接線比較。原凍結網表SHA-256：`4e14dc25246fc50d7a36da1b9eff2ab378ab68c9c1957f10243a0ec1a4916929`。

另獨立核對J1、JP1、開發板供電／GPIO2／ECHO、J7、J8、J9、HC、K1、兩個ToF接口的 **33 個具名端點**，合計67個明確指定的端點。讀到 R1=1.5k、R2=47k、R3=4.7k、R4=10k、R5=15k。R3 pull-up接+5V_IN、K2 VCC接+5V_ESP；Q2發射極接GND、基極經R1到GPIO2、R2下拉到GND。D1陽極接GND，陰極接MOTOR_SW24。J12腳5刻意NC。

| 本次凍結輸入 | SHA-256 |
|---|---|
| `esp32s3_24v_carrier.kicad_pcb` | `c90cee3a39f52ff74dbb1e4b639ddb88e017eac410baf414c19773d6ffb56079` |
| `esp32s3_24v_carrier.kicad_sch` | `8bda1568a840e13f73f3c9c00f049af1ddab1a422ba285bb2536714320f8f489` |
| `esp32s3_24v_carrier.kicad_pro` | `4d7fea208172c7486ae391f6554e5c79f30821d28dead43cc05e47531349ec91` |
| `design_contract.json` | `33ff918ea4a2d9ae721552c3c044bace4e15a67295846d10af888d758476696c` |

另於執行前後核對 [baseline.json](../baseline.json) 的36個檔案，包括封裝庫、接線表、原製造ZIP及相關韌體。腳本只在本模擬目錄寫入輸出；新製造網表的電氣內容與原凍結R3相同。底板的ERC／DRC及製造檔核對是 [manufacturing/normal](../manufacturing/normal/reports/release_audit.json) 的另外證據，不是ngspice結果。

## 外接設備的設定

- J10：1=3V3、2=DHT DAT GPIO42、3=GND。現有韌體為open-drain並啟用內部上拉；板上沒有額外DHT上拉電阻。脈波模型只掃總上拉與電容，不假設手上模組沒有自帶電阻。
- J11：1=水位S GPIO1/ADC1_CH0、2=3V3、3=GND。韌體12位元、ADC_ATTEN_DB_12、可用時曲線校正；理想測量範圍例取3.1V，並保留3.1～3.3V飽和及3.6V越出3.3V正常訊號域的負面例。實際ADC是取樣系統；這裡不包含取樣電容／源阻抗造成的誤差。
- 原有兩顆ToF的VIN為使用者確認的3.3V，**JP2、JP3都裝1–2跳線帽**。I²C模型電壓3.3V、頻率400kHz，沒有模擬VL53L0X內部、地址分配、光學或實際通訊。
- J12：3V3／GND／SCL9／SDA8／INT NC／GPIO5，**目前留空**。GPIO5仍供HC TRIG，未來ToF3 XSHUT需與HC擇一並配合韌體，不能同時插用。
- JP1僅隔離兩個板上5V域，不保證K2在USB模式安全關斷；電氣審核要求USB單獨使用時拔JP1及J7 K2接口。OEM YD V1.4圖的5V header經D3進內部5V，另有可選0Ω旁路；手上V1.5是否裝旁路未知，因此不能假設USB一定反供載板+5V_ESP=5V。下面5V_ESP=5V為理想角落，非反向供電能力保證。

## 上電／隔離供電的負面案例

重置模型是5V於0.1～1ms爬升、3.3V於0.1～0.8ms爬升，K2輸入等效1kΩ。GPIO未由理想輸出源驅動，經實板1.5k／47k接Q2，額外偏壓／漏電是明示假設。K1未建立可追溯模組模型，不能延伸為兩組繼電器皆保證關斷。

| GPIO2 偏壓情境 | 通用BF | 穩態GPIO2 V | 穩態K2 IN V |
|---|---|---|---|
| floating | 60 | 0.000000 | 5.000000 |
| floating | 600 | 0.000000 | 5.000000 |
| weak_PD_45k | 60 | 0.000000 | 5.000000 |
| weak_PD_45k | 600 | 0.000000 | 5.000000 |
| weak_PU_45k | 60 | 0.761244 | 3.130747 |
| weak_PU_45k | 600 | 0.788317 | 0.119987 |
| leak_source_1uA | 60 | 0.048500 | 5.000000 |
| leak_source_1uA | 600 | 0.048500 | 5.000000 |
| leak_source_5uA | 60 | 0.242498 | 5.000000 |
| leak_source_5uA | 600 | 0.242498 | 5.000000 |

JP1開路且兩域不一致的工作點如下。「無電」域以理想0V吸電流節點表示，實際斷線電源也可能浮動；表中電壓不能當成板上必然值。

| +5V_IN V | +5V_ESP V | 假設模組輸入Ω | Q2關斷時K2 IN V |
|---|---|---|---|
| 5 | 5 | 500 | 5.0000 |
| 5 | 5 | 1000 | 5.0000 |
| 5 | 5 | 5000 | 5.0000 |
| 0 | 5 | 500 | 4.5192 |
| 0 | 5 | 1000 | 4.1228 |
| 0 | 5 | 5000 | 2.4227 |
| 5 | 0 | 500 | 0.4808 |
| 5 | 0 | 1000 | 0.8772 |
| 5 | 0 | 5000 | 2.5773 |

## 圖表、模型與重跑

互動頁可切換曲線、縮放觀察範圍，所有資料內嵌，可直接離線開啟；SVG/PNG可匯出報告。

- [ECHO直流](charts/01_echo_dc.svg)、[脈波](charts/02_echo_pulse.svg)。
- [Q2直流](charts/03_q2_dc.svg)、[控制脈波](charts/04_q2_pulse.svg)、[上電／弱偏壓](charts/07_q2_reset.svg)。
- [馬達端點](charts/05_motor_terminal.svg)、[D1續流](charts/06_motor_current.svg)。
- [DHT RC](charts/08_dht_rc.svg)、[水位輸入](charts/09_water_input.svg)、[理想ADC示範](charts/10_water_ideal_adc.svg)、[I²C RC](charts/11_i2c_rc.svg)。
- `charts/ngspice_*.svg`為ngspice原生科學繪圖；`circuits/*.cir`、`raw/*.dat`、`raw/*.csv`、`raw/*.log`保留可重跑電路及完整數值。`run_simulation.py`和`extra_cases.py`保留獨立公式與KCL assertion。

```bash
python3 run_simulation.py --ngspice /path/to/ngspice \
  --netlist ../manufacturing/normal/reports/netlist.xml
```

使用Python標準函式庫及ngspice42或以上。此次隔離工具 `/tmp/pcb-ngspice-runtime/extracted/usr/bin/ngspice` 由Ubuntu Noble官方套件ngspice42+ds-3build1解包，沒有安裝到系統；版本記錄在`raw/ngspice_version.txt`，暫存執行檔不是交付內容。若有rsvg-convert會另產生PNG，沒有也可閱讀SVG及HTML。

## 不能由本模型消除的阻礙

1. S9014 C331與GW627 1N5408實物製造商仍不可追溯，Q2及D1使用通用明示SPICE參數。BF掃描不是實物容差保證。Q2負載是**繼電器模組的輸入等效**，沒有把線圈電流誤當集電負載。GPIO2=2.64V是測試情境，不是任意輸出電流下的實際VOH保證。
2. 馬達8Ω由24V/3A堵轉商品值反算，電感5mH、線電容100pF、背電勢0V是示範；無慣量、供電閉環、接點彈跳／電弧、走線寄生或EMI。理想接點瞬間導通造成數值位移電流尖峰，因此續流峰只取20～24ms開路後時窗，不能拿尖峰作器件額定證明。
3. DHT脈波只看保守0.75VDD閾值以上時間與現有解碼窗口，沒有完整封包／校驗及真實施密特門檻。水位理想ADC code沒有校準與INL/DNL。I²C只驗RC上升時間與300ns上限，沒有地址、ACK、clock-stretch或實際裝置。
4. LCD、K1、感測器及ESP32內部無可綁定模型；3V3供電容量／發熱、外接模組上拉、排母接觸電阻／電流額定、焊接品質、實際啟動和電源順序仍需成板後量測。**模型完成不等於整機每腳均正常。**
5. 先前麵包板讀值是 [2026-10-31獨立歷史證據](../../expansion_r3_2026-10-31/hardware_test.md)，不能視為這塊尚未製作R3 PCB的實測。本次只做軟體查核，沒有重做那些實物測試。

## 原廠依據與來源

- [Espressif ESP32-S3-WROOM-1/1U資料表](https://www.espressif.com/sites/default/files/documentation/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf)：專案快取v1.8表6-3的VIH=0.75VDD、輸入電位上界VDD+0.3、內部弱上／下拉典型45kΩ。快取PDF已複製到`sources/`並雜湊。
- [Espressif官方ADC指南](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/adc.html)：**ESP32-S3分頁**最大衰減列0～3100mV，不混用其他晶片分頁。當前ESP-IDF的ADC_ATTEN_DB_11為ADC_ATTEN_DB_12的棄用別名；本機`/opt/esp/idf/components/hal/include/hal/adc_types.h`有對照。頁面於本次以HTTPS取得並保存，不代表ADC精度與滿量程保證。
- [Espressif ESP-IDF ADC oneshot文件](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/adc/adc_oneshot.html)：設定、校正與驅動範圍；目前頁面快取保留。
- [NXP UM10204 I²C規格](https://www.nxp.com/docs/en/user-guide/UM10204.pdf)：表11的Fast-mode SDA/SCL最大上升時間300ns，及30%/70%時序定義。官方PDF和轉文字於本次保存；用獨立公式 `t_r=ln(0.7/0.3)RC≈0.8473RC`核對ngspice。
- [ngspice官方文件](https://ngspice.sourceforge.io/docs.html)：DC、暫態、工作點及輸出格式。通用模型沒有取得可綁定實物的原廠SPICE deck，不能用參考資料表推定手上廠牌。

來源角色與逐檔雜湊見`sources/catalog.json`；全部輸出雜湊見`evidence_manifest.json`。本次工具內建網頁搜尋回傳HTTP500，官方頁面改以HTTPS直接取得；沒有使用二手資料替代原廠來源。
