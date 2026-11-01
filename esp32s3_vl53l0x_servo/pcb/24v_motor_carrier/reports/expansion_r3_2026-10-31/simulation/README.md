# R3 低電壓電路送電示範：ngspice 條件式模擬

本腳本已實際執行 ngspice 42；**這個模擬腳本沒有開啟 USB／序列埠，也沒有操作實體硬體。** 同一工作階段已另以實機燒錄及串列讀取完成 DHT11／水位板的麵包板測試，見 [實物測試報告](../hardware_test.md) 及 [正式韌體整合運行紀錄](../integrated_runtime_result.json)。兩者證據分開：新 R3 PCB 尚未製作／送電，這裡是電路模型的供電、開關與續流示範，不是 ESP32、感測器韌體或整套設備的完整模擬。

輸入網表：`fabrication/prototype_r3_2026-10-31_final/reports/netlist.xml`；SHA-256：`4e14dc25246fc50d7a36da1b9eff2ab378ab68c9c1957f10243a0ec1a4916929`。腳本先驗證 R1～R5、Q2 E/B/C、D1 A/K、JP2／JP3，以及新增 J10／J11／J12 和 A1 GPIO1／42 的 34 個具名接線端點，再產生 SPICE 電路。所讀電阻值為 `{'R1': 1500.0, 'R2': 47000.0, 'R3': 4700.0, 'R4': 10000.0, 'R5': 15000.0}`。目前 PCB、原理圖及設計契約的 SHA-256 另記在 `results.json` 的 `source_artifacts_sha256`；本目錄的逐檔雜湊見 [evidence_manifest.json](evidence_manifest.json)。

新增接口：J10＝3V3／DHT11 DAT42／GND；J11＝水位 S1／3V3／GND；J12 預留 ToF3 的 3V3／GND／SCL9／SDA8／INT NC／XSHUT5。GPIO5 目前仍供 HC TRIG，**保留超聲波；第三 ToF 僅預留，兩者不能同時使用 GPIO5**。上述34項是具名端點核對，不是 DHT11、ADC、探針或第三 ToF 的內部電路模擬。

兩顆原有外接 ToF 的 VIN 均已由使用者確認為 **3.3V**；裝配時 **JP2、JP3 都裝 1–2 腳跳線帽**。這是使用者確認的裝配設定與網表端點核對，沒有宣稱模擬 ToF 內部電路，也沒有據此證明 I²C 上拉、XSHUT 或 GPIO 的實際電位及通訊已正常。

## 結果

| 檢查 | 模擬結果 | 能證明的範圍 |
|---|---|---|
| HC ECHO 舊 10k／20k 分壓 | ECHO 高電位 4.75～5.25V、兩顆電阻各 ±5% 時，GPIO6 為 3.0593～3.6148V；高角落超過 3.6V | 找出原值的直流電壓餘裕缺口 |
| 修正方案 10k／15k 分壓 | 相同條件為 2.7348～3.2748V | 若 3V3 域為 3.2～3.4V，對 VIH 的最壞裕量 0.1848V，對 VDD+0.3V 上界的最壞裕量 0.2252V |
| 分壓脈波 | 5V 變為約 3V，加入示範用 30pF 節點電容 | 可看 RC 邊緣；30pF 不是已量測的線材／輸入電容 |
| Q2 控制 K2 輸入 | 通用 NPN、BF=60/200/600、輸入等效負載 500Ω～5kΩ：GPIO2=2.64V 時輸出低於 0.0483V | 支持這些模型條件下的反相拉低拓撲；不代表實際 S9014 或 HW-307 門檻保證 |
| 馬達斷電續流 | 理想 24V、8Ω／5mH 靜止電樞示範，斷開前 2.996A；D1 導通後端點約最低 -0.975V，電流衰減 | 驗證 A 接 GND、K 接 MOTOR_SW24 的方向符合此高側開關模型；無法證明實物脈衝／溫升能力 |
| 理想 24V／1A 限流示範 | 8Ω 負載約只能得到 8V／1A | 說明不能用 24V／1A 額定宣稱可供應 3A 堵轉需求；不是 D-50B 實際保護控制模型 |

R3 接 `+5V_IN`，K2 VCC 接 `+5V_ESP`。另掃描兩個 5V 網路其中一路無電、JP1 分離的條件；輸入節點不一定保持 5V。**因此一般供電下的 Q2 模擬，不能證明 USB 單獨供電、掉電或電源順序時繼電器一定不誤觸發。** 真實模組可能含 LED、光耦、上拉及保護路徑，仍待取得原理圖或量測。

這些電源角落把「無電」一路建成理想 0V 吸電流節點，表示被外部負載拉低的邊界情境；真正斷開的電源線也可能浮動，不能把表中電位當成實板實測。4.75～5.25V 及 3.2～3.4V 都是驗收／模型條件，**不是已證明現有 D-50B 在任何輕負載或交叉負載下都能維持的規格**。3V3=3.4V 時，R5=15k±5% 的 ECHO 高電位至少需 4.42895V 才滿足直流 VIH。

## 圖表與原始資料

- [可離線開啟的互動圖表](demo.html)：勾選曲線、縮放時窗；也能直接開 SVG。
- [ECHO 直流角落](charts/01_echo_dc.svg)、[ECHO 脈波](charts/02_echo_pulse.svg)。
- [Q2 直流掃描](charts/03_q2_dc.svg)、[Q2 控制脈波](charts/04_q2_pulse.svg)。
- [馬達端點電壓](charts/05_motor_terminal.svg)、[馬達／D1 續流](charts/06_motor_current.svg)。
- ngspice 原生科學繪圖輸出：[ECHO](charts/ngspice_echo_pulse_candidate.svg)、[Q2](charts/ngspice_q2_pulse.svg)、[馬達續流](charts/ngspice_motor_flyback.svg)。上述整理版 SVG 與互動圖使用相同數值資料。
- [結果 JSON](results.json)、`raw/*.csv`、`raw/*.dat`、`raw/*.log`、`circuits/*.cir`。

## 模型及限制

1. Q2 的 SPICE 參數是明示的通用 NPN 情境，沒有取得可綁定「S9014 C331」實物製造商的原廠 SPICE 模型；BF 掃描也不是容差或可靠度保證。GPIO2 的 2.64V 是測試情境，不是將原廠高阻 VOH 規格套到任意負載。
2. K2 只模擬其「控制輸入」等效阻抗；**沒有把繼電器線圈電流當成 Q2 的負載**。實際 IN 電流、閾值、保護及電源順序依模組驗證。
   500Ω 的輸入包絡加 R3 電流約為 10.97mA，是高於原契約「總集電極電流 ≤10mA」的壓力情境；不能將它當作已確認模組的正常工作電流。
3. D1 用通用整流二極體情境，未取得 GW627 1N5408 可追溯的原廠模型。電感 5mH、接線電容 100pF 為示範假設；8Ω 由 24V／3A 堵轉商品值反算，不是繞組實測。
   理想接點瞬間導通與寄生電容會產生短暫的數值位移電流尖峰；續流峰值只取斷開後 20～24ms 時窗，不能拿理想模型的導通尖峰作為實物額定值。
4. 模擬不含馬達機械慣量、背電勢動態、接點電弧／彈跳、供電器閉環、焊接品質、排母接觸電阻與溫升、PCB 寄生或 EMI。無法以這些波形認定整套設備已正常運作。
5. DHT11、水位電極、ESP32 ADC、ToF（包含預留的第三片）、LCD、K1、ESP32 內部沒有足夠可追溯模型，未宣稱其內部已模擬。麵包板實測是分開保存的實物證據，不能用本圖表替代或擴大其範圍。兩顆 ToF 的 3.3V VIN 及 JP2／JP3 1–2 跳帽設定已由使用者確認；I²C 上拉、XSHUT 電位、K1 3.3V 觸發及新製 PCB 的實體接線不由本模擬證明。現有麵包板的兩顆 ToF／超聲波通訊讀值另見正式韌體整合運行紀錄。

## 重跑

安裝 ngspice 42 或較新版本，在本目錄執行：

```bash
python3 run_simulation.py --ngspice /path/to/ngspice --netlist ../../../fabrication/prototype_r3_2026-10-31_final/reports/netlist.xml
```

本次隔離執行檔是 `/tmp/pcb-ngspice-runtime/extracted/usr/bin/ngspice`，由 Ubuntu Noble 官方套件 `ngspice 42+ds-3build1` 解包，未安裝到系統。這個暫存工具不隨報告交付；所有網表、數值資料與 SVG 不依賴它即可閱讀。重跑時以 `--netlist` 明確指定最終網表，結果會記錄該檔案雜湊，避免把舊版數值當成新板證據。

## 原始資料依據

- [Espressif ESP32-S3-WROOM-1／1U 原廠資料表](https://www.espressif.com/sites/default/files/documentation/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf)，本地 v1.8 表 6-3：VIH 下界 0.75VDD、輸入上界 VDD+0.3V、CIN 典型 2pF；不是 5V 容忍宣告。
- [JSCJ S9014 TO-92 V1.1 原廠資料表](https://www.jscj-elec.com/gallery/file/S9014%20TO-92%20V1.1.pdf)，僅參考電晶體類型與特性範圍，不把此廠牌綁定實物。
- [ngspice 原廠文件](https://ngspice.sourceforge.io/docs.html)：SPICE 電路、DC／transient／operating-point 分析及資料輸出。

上述參考資料與電路模型沿用專案保留的 R2 查核資料；本次 R3 重跑未新增網頁檢索，也未取得可綁定手上實物的原廠 SPICE 模型。
