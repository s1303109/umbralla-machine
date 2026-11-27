# R4 四顆 VL53L0X：離線電路與啟動條件驗證

**這是離線模擬，不是實機測試。`physical_test=false`。現有韌體完全未修改／編譯／燒錄，且不相容 R4。沒有開啟任何 USB、serial 或硬體裝置。**

PCB 拓樸為兩條 I²C，各接兩片：bus0 GPIO8/9 接 ToF1(XSHUT10)、ToF3(XSHUT5/J12)；bus1 GPIO11/12 接 ToF2(既有4pin，沒有XSHUT)、ToF4(XSHUT6/J13)。四片 VIN 組裝條件皆為3.3V；JP2/JP3 必須使用 1-2 shunt，仍存在的 5V 選擇腳不可選。J5/R4/R5 及 HC 網路已移除；本報告沒有 HC/ECHO 電路或模擬。

## 結果

- 完成 188 份真實 ngspice deck；每份保留 .cir、執行 .log、原始 .dat、可讀 .csv。
- 兩片各 4.7kΩ 上拉並聯、100pF、短線模型：上升 199.1ns，符合假設下的 400kHz/300ns 邊緣條件。
- 只剩一顆 4.7kΩ、100pF：398.2ns；兩顆 4.7kΩ 並聯但 400pF：796.5ns，均超過 300ns。
- 兩顆 1kΩ 並聯低態吸電流 6.47mA，超過本報告採用的 3mA 比較範圍；快速邊緣不代表上拉越強越好。
- XSHUT10/5/6 只能下拉或高阻釋放；採模組 native rail 上拉的假設模型，不把 VIN=3.3V 當成 XSHUT 高電位證明。
- 抽象狀態模型確認兩 bus 均可依序配置原片 0x30、新片 0x31；MCU 單獨 reset 要處理無 XSHUT 的 ToF2 保留 0x30。
- 3V3 負載掃描有正常與電壓不足例；開發板 LDO 能力未知，因此不保證能供應四片。
- GPIO2/Q2/K2、24V 電源與 D1 續流沿用可讀的通用元件模型並重新執行；不代表購買元件的精準型號、繼電器啟動或馬達啟動保證。

## 輸入綁定與重現

- fresh R4 native netlist：`fabrication/prototype_r4_2026-11-12_final/reports/netlist.xml`
- SHA-256：`2ecdce22f3cb7cf3adbb2f131ae05a23f7cbfb162d9aeef7f656ac936eb9e4c9`
- 已檢查 62 個具名端點、J3/J12/J13 INT=NC、ToF2無XSHUT、R1/R2/R3值與HC元件不存在。
- `results.json` 記錄本次PCB、SCH、PRO、design_contract與所有凍結非PCB檔案雜湊；模擬前後皆再次核對。`evidence_manifest.json` 覆蓋本目錄全部產物與來源，排除自身與Python cache。
- 原生審核雜湊：`ff4730147899d5c125d88a728b9b26316816270b36925f4b74ea514b08219a96`。
- 需要 Python 3 標準函式庫與 ngspice 42；不需要 numpy、網路或韌體工具鏈。

```sh
cd /workspace/esp32s3_vl53l0x_servo/pcb/24v_motor_carrier/reports/four_tof_r4_2026-11-12/simulation
python3 run_simulation.py --ngspice /tmp/pcb-ngspice-runtime/extracted/usr/bin/ngspice --netlist /workspace/esp32s3_vl53l0x_servo/pcb/24v_motor_carrier/fabrication/prototype_r4_2026-11-12_final/reports/netlist.xml --expected-netlist-sha256 2ecdce22f3cb7cf3adbb2f131ae05a23f7cbfb162d9aeef7f656ac936eb9e4c9 --audit /workspace/esp32s3_vl53l0x_servo/pcb/24v_motor_carrier/fabrication/prototype_r4_2026-11-12_final/reports/release_audit.json
```

直接開啟 `demo.html` 可離線檢視波形、RC條件、位址狀態模型。所有圖嵌入HTML，不需CDN。原始波形在 `raw/`，電路原始碼在 `circuits/`，單張SVG在 `charts/`。

## 類比電路模型及限制

**I²C：** 兩條彼此獨立的 bus，每條有兩個模組上拉與線材支路，20pF MCU節點，總電容50/100/200/400/1000pF、每支線電阻0.1/10Ω。兩片上拉可能並聯；單片缺少上拉、弱上拉與過強上拉均納入。SDA與SCL使用同一類被動開漏電路的代表線；沒有模擬byte、ACK、clock stretching或測距。以NXP 30%至70%定義比較300ns(400kHz)、1000ns(100kHz)；3mA/0.4V是保守比較範圍。3.3V模型指主機端介面，仍假定模組具有適合的電位轉換或native上拉；僅VIN=3.3V不能證明此假設，不能把裸晶AVDD與模組VIN混同。實際模組上拉與線電容必須量測。1000pF為超出400pF例示範圍的負面情境，不能因降頻就自動宣告合格。

**XSHUT：** 理想20Ω下拉開關，釋放時接假定的模組 native 上拉(2.6/2.8/3.0V；4.7k/10k/47kΩ；50/1000pF)。主圖是2.8V/10k/100pF，並顯示初上電MCU尚未設定GPIO以及單獨reset期間的高阻狀態。缺上拉、錯接5V、3.3V主動推高對2.8V上拉、感測器上電但MCU斷電列為負例。ST資料指出裸晶I/O為failsafe，**沒有接到AVDD的保護二極體**；本模型不虛構此二極體。推高負例的回流只經假定模組上拉電阻；斷電MCU範例才使用明示的假定clamp。70%只是波形量測標記，不是假造的XSHUT VIH規格。電路無法證明韌體先前的boot GPIO狀態或外接模組電源延遲。

**3V3：** 四片各20/40/60mA、其它負載100/250mA、來源阻抗0.1/0.5/1Ω與10/47/220µF只是假設。步階增加兩片及四片同步額外電流，另掃描250/350/500/700mA假定供電上限。3.0V僅為比較標記，不是實際brownout模型。ST裸晶19mA典型、40mA尖峰也不能代替模組VIN電流或開發板LDO熱裕度。未建模真實LDO控制迴路、限流、dropout、熱保護、LCD與Wi-Fi突波；**不能得出四片一定供電足夠的結論**。

**GPIO2/Q2/K2與馬達：** R1=1.5kΩ、R2=47kΩ、R3=4.7kΩ與D1的A=GND/K=MOTOR_SW24來自R4 netlist。QGEN掃描BF60/200/600，模組輸入以500/1k/5k/open Ω等效，這不是繼電器線圈。正常推高GPIO2可下拉K2_IN，但假設reset時存在45k上拉可導致啟動；不同5V rail上電次序也保留負例。馬達例為8Ω/5mH、理想24V與理想接點、通用DGEN，忽略EMF、接點彈跳/電弧、溫升及寄生；1A供應上限例無法啟動8Ω負載的示例不是實際電源模型。

## 明示的抽象位址模型

`address_model.py` 是另外執行的 Python 狀態機，**不是真VL53L0X、I²C封包或現有韌體模擬**。所有地址使用7-bit：ST文件的8-bit write 0x52對應7-bit 0x29。

1. 在任何I²C交易前，先把GPIO10/5/6拉低，讓ToF1/3/4停止回應。
2. bus1只有ToF2仍上電：辨識預期0x29或0x30並確認裝置身份。若在0x29先改0x30；已是0x30則在該位址重新初始化。不能只盲目對0x29初始化；現有 `vl53l0x_create()` 固定從0x29建立，必須未來增加既有地址的attach/reinitialize支援，光probe不會修好目前driver。
3. bus0先釋放ToF1並等待boot，0x29→0x30；再釋放ToF3，0x29→0x31。
4. ToF2已固定0x30後，釋放ToF4，0x29→0x31。兩條bus可使用相同地址，因為電路彼此獨立。
5. 未找到ToF2、地址未知、身份不符須停止並診斷／全感測器電源循環；模型沒有假裝GPIO6能重置ToF2。

正例包含全上電、MCU單獨reset且ToF2保留0x30、初始化中斷且ToF2仍0x29。負例包含兩片同時以0x29回應、MCU reset後盲目0x29、未知ToF2地址及身份不符。模型假定XSHUT有效、地址可改與足夠boot等待；ST裸晶tBOOT最大1.2ms僅是參考，實際模組電源與韌體時序未驗證，停止既有ranging、通訊異常及bus recovery仍須未來韌體設計與實測。

## 官方依據與未確認項

來源全文保存在 `sources/`；`catalog.json`列出網址、版本、快取來源及雜湊。ST直連逾時，使用現有ST作者原文的distributor鏡像副本；NXP本次URL404，使用2026-11-01直接從官方取得的PDF，沒有把它說成今日重新下載。

- [ST VL53L0X datasheet](https://www.st.com/resource/en/datasheet/vl53l0x.pdf)：DocID029104 Rev2，p8上拉建議、p16 boot、p18地址、p22至24電氣。
- [ST AN4846](https://www.st.com/resource/en/application_note/an4846-using-multiple-vl53l0x-in-a-single-design-stmicroelectronics.pdf)：多片獨立XSHUT逐一啟用與改址。
- [NXP UM10204](https://www.nxp.com/docs/en/user-guide/UM10204.pdf)：Table10/11、§7.1上拉與rise time。
- [ESP32-S3 datasheet](https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf)：官方直接下載；無法據此推定特定開發板LDO能力。

尚未確認：真實模組電路與native上拉電壓／阻值、實際線材電容、XSHUT與I²C實測波形、開發板LDO連續與尖峰餘裕、光學干擾、馬達啟動電流與接點／二極體溫升。現有韌體仍配置兩ToF與HC，因此 **R4目前只能作PCB與離線電路設計審查，不能宣告整機運作通過**。
