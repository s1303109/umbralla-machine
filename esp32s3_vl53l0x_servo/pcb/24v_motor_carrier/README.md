# ESP32-S3／24V 馬達載板：R3 裸板試製版

**R3 已完成改板與製造檔檢查，可交廠試製裸 PCB。** 本版包含 DHT11、水位板與未來第三顆 ToF 的外接母座；保留目前兩顆 ToF、HC-SR04、LCD 和繼電器接口。完整結果見 [R3 驗收摘要](reports/expansion_r3_2026-10-31/README.md)。

**送廠使用：[ESP32S3_CARRIER_PROTOTYPE_FAB.zip](fabrication/prototype_r3_2026-10-31_final/ESP32S3_CARRIER_PROTOTYPE_FAB.zip)**。尺寸為 **91.44 × 76.20 mm、雙層、板厚 1.6 mm**。這是裸板製造包，元件由使用者另行焊接；`gallery.html`、3D 模型或尺寸 PDF 不可替代此 ZIP。

麵包板已實測 DHT11／水位乾濕反應；正式韌體已整合、燒回並取得兩顆 ToF／HC／新增輸入的有效資料，使用者也確認 LCD 已恢復且數值會更新。**新 R3 實體 PCB 尚未製造、組裝或送電；第三顆 ToF、繼電器切換及馬達／市電負載仍未驗證。** 本版放行範圍為 `BARE_PCB_PROTOTYPE`，不能據此宣稱整機帶負載已正常運作。

## R3 新增接口與韌體

| 接口 | 從第 1 腳起的功能順序 | 目前用途 |
|---|---|---|
| J10，3P／2.54 mm 排母 | 3V3／DHT11 DAT（GPIO42）／GND | 藍色 DHT11 的 VCC／DAT／GND 外接線 |
| J11，3P／2.54 mm 排母 | 水位 S（GPIO1／ADC1_CH0）／3V3／GND | 對應水位板 S／+／− |
| J12，6P／2.54 mm 排母 | 3V3／GND／SCL（GPIO9）／SDA（GPIO8）／NC／XSHUT（GPIO5） | 第三顆 ToF 預留，**目前留空** |

三組新母座的孔距為 2.54 mm、目標鑽孔 Ø1.10 mm、焊盤 2.00 mm；第 1 腳用方形焊盤辨認。模組都放在板外，以依功能製作的線束接回；不能假設所有模組的實體腳序相同。見 [接頭腳位表](connector_pinout.csv) 與 [1:1 裝配尺寸 PDF](reports/expansion_r3_2026-10-31/mechanical/dimension_check_r3_1to1.pdf)。

正式程式已將 GPIO1 改為水位 ADC，移除原伺服 PWM；DHT11／水位每約兩秒作診斷，**尚未加入新的繼電器啟停條件，也沒有換算水位高度或百分比**。原 LCD 保留三路測距畫面，新增診斷目前在串列紀錄查看。已燒錄版本與證據見 [正式韌體說明](reports/expansion_r3_2026-10-31/firmware/firmware_compatibility.md)、[整合運行結果](reports/expansion_r3_2026-10-31/integrated_runtime_result.json)。若還原含 GPIO1 PWM 的舊韌體，須先拔開水位 S。

**現在繼續使用 HC-SR04，J12 不接模組。** 未來換第三顆 ToF 時，先拆除 HC，再更新三顆 ToF 的初始化、位址與判斷程式；J5 的 TRIG 與 J12 的 XSHUT 共用 GPIO5，不能同時使用。J5 的 5V／TRIG／ECHO 接法也不能直接拿來插 ToF。J12 第 5 腳 NC 留空；ToF 模組上的 GPIO1／INT 不是 ESP32 的 GPIO1 水位輸入。

## 製造資料與驗證入口

本版 [最終製造檢查](fabrication/prototype_r3_2026-10-31_final/reports/release_audit.json) 結果為 `passed_for_bare_pcb_prototype_only`。依目前規則設定，KiCad 10.0.8 的 ERC／DRC 錯誤與警告、未連線、原理圖一致性問題皆為 0；規則沿用 R2，未新增個別排除。既有忽略規則列於報告，不表示所有實物或負載條件均已檢查。

| 資料 | 用途 |
|---|---|
| [R3 驗收摘要](reports/expansion_r3_2026-10-31/README.md) | 製造、實物測試、韌體與未驗證範圍 |
| [R3 原理圖 PDF](reports/expansion_r3_2026-10-31/esp32s3_24v_carrier_r3_schematic.pdf) | 可直接閱讀的本版原生原理圖 |
| [最終 ERC](fabrication/prototype_r3_2026-10-31_final/reports/erc.json)／[最終 DRC](fabrication/prototype_r3_2026-10-31_final/reports/drc.json) | 原生設計規則檢查 |
| [Gerber／鑽孔](fabrication/prototype_r3_2026-10-31_final/gerber_drill/) | 7 個 Gerber 層、分開的 PTH／NPTH 鑽孔，共 182 孔 |
| [匯出來源快照](fabrication/prototype_r3_2026-10-31_final/source_snapshot/) | 本輪檢查及匯出的 PCB、原理圖、專案與本地庫 |
| [R3 機構核對](reports/expansion_r3_2026-10-31/mechanical/README.md) | 1:1 PDF／SVG、125 個焊盤中心與元件包絡 |
| [R3 電路模擬 demo](reports/expansion_r3_2026-10-31/simulation/demo.html)／[範圍說明](reports/expansion_r3_2026-10-31/simulation/README.md) | ECHO 分壓、Q2、供電順序及假設馬達續流，不能替代實板送電 |
| [首次送電檢查表](reports/expansion_r3_2026-10-31/first_powerup_checklist.md) | 收到 R3 實體 PCB 後逐階組裝、量測 |
| [BOM](bom.csv)／[接頭腳位表](connector_pinout.csv)／[全元件網路表](wiring_matrix.csv) | 焊接與線束對照 |

ZIP SHA-256：`1ff28e6a22b1b49a8b7753f4cbb53d0f3d8db0df7ebf2a5d9425397c80059663`。

上傳工廠後，先在 Gerber 預覽核對 **91.44 × 76.20 mm 板框、雙層、孔位及天線側切口**，確認 1.6 mm 板厚及符合審查條件的銅厚／成品孔公差，再下裸板試製單。只使用 `prototype_r3_2026-10-31_final` 內這份 ZIP，避免拿到 R2 或根目錄早期 Gerber。

## 原有接口與裝配設定

以下是載板定義的功能腳序；LCD 尤其須以功能接線，不能依原盾板排針位置盲插。

| 元件 | 腳位順序／設定 |
|---|---|
| J1 電源輸入，3P／2.54 mm 排母 | 1 外部＋5V、2 COM/GND、3 ＋24V |
| JP1 外部 5V 連結 | 1 ＋5V_IN、2 ＋5V_ESP；外部 5V 模式連接；USB 模式開路，J7 也須斷開 |
| J2 LCD，16P／2.54 mm | 1 GND、2 ＋5V_ESP、3 RST、4 CS、5 RS、6 WR、7 RD、8～15 D0～D7、16 NC |
| J3 ToF1，6P／2.54 mm | 1 VIN、2 GND、3 SCL9、4 SDA8、5 GPIO1/INT 未接、6 XSHUT10 |
| J4 ToF2，4P／2.54 mm | 1 VIN、2 GND、3 SCL12、4 SDA11 |
| JP2／JP3 ToF 供電 | 1 3V3、2 VIN、3 ＋5V_ESP；兩顆已確認用 3.3V，**兩組均裝 1–2 跳帽**；接模組前量上拉電位 |
| J5 HC-SR04，4P／2.54 mm | 1 VCC、2 TRIG5、3 ECHO、4 GND；ECHO 經 R4＝10k／R5＝15k 到 GPIO6 |
| J6 K1 控制，3P／2.54 mm | 1 DC+／＋5V_IN、2 DC−／GND、3 IN／GPIO7；模組設 H 觸發 |
| J7 K2 控制，3P／2.54 mm | 1 VCC／＋5V_ESP、2 GND、3 IN／K2_IN_L；Q2 拉低啟動 |
| J8 K2 直流接點，2P／2.54 mm 排母 | 1 → K2 COM（＋24V）、2 ← K2 NO（切換正極）；NC 不接 |
| J9 馬達輸出，2P／2.54 mm 排母 | 1 馬達＋、2 馬達− |

**USB 單獨供電：外部 5V／24V 關閉並斷開、JP1 開路、J7 K2 斷開，馬達與鼓風機負載隔離。** 電阻 R3 接＋5V_IN、K2 VCC 接＋5V_ESP；不能只拔 JP1 就宣稱 K2 必定 OFF。外部 5V 模式裝 JP1 前須移除 USB。首次空載測試先拔除全部板外模組，再按 [檢查表](reports/expansion_r3_2026-10-31/first_powerup_checklist.md) 逐一加入。

R3 沿用先前已完成的裝配修正：J1／J8／J9 為 2.54 mm 排母；R1～R5 孔距 7.62 mm、本體包絡 6.8 × 2.6 mm；**R4＝10kΩ、R5＝15kΩ（不要焊回舊 20kΩ）**；D1 孔距 15.24 mm、鑽孔目標 Ø1.60 mm。Q2 實物為 **S9014 C331**，須確認 E/B/C 真實腳序並對應功能孔；D1 **GW627 1N5408** 的有環 K 端接 MOTOR_SW24、A 端接 GND。110V、L/N/PE 與 K1 市電接點都在板外。

## 組裝及帶負載仍待確認

1. 使用者選擇保留無料號的 2.54 mm 排母；孔距已確認，但塑膠外殼、高度、腳粗／腳長、成品孔配合及額定電流尚未實測。J1／J8／J9 不能因孔距正確就認定可承受馬達電流，J1 GND 還包含各支路回流。
2. ToF 的 I²C 上拉與 XSHUT 電位、增加第三片後的 3V3 容量、位址和光學互擾仍要另測。第三片目前沒有韌體或實測放行。
3. K1 3.3V 輸入相容／reset 狀態、K2 IN 電流／門檻、真實 Q2 腳序仍待確認。本次只在串列觀察繼電器狀態 OFF，沒有執行實際切換或負載測試。
4. D-50B 的 24V 額定 1A，不能保證表列 3A 的馬達啟動／堵轉需求；5V／24V 的最低負載及交叉調節也須實測。銅厚、排母、接點、線材、D1 續流與溫升均未取得帶負載驗證。

沿用電氣審查的條件為 5V 4.75～5.25V、實際 3V3 3.2～3.4V、HC ECHO 高電位至少 4.43V。這些是待實測的驗收／模型範圍，沒有聲稱現有電源或所有模組在各種工況都符合。既有電力介面細節可查 [R2 電氣審查](reports/fabrication_release_2026-10-31/electrical_audit.md)，R3 新接口與實測範圍以上方最新報告為準。

## 工具與歷史版本

目前原生檢查使用 **KiCad 10.0.8**；專案含本地符號、封裝及 lib-table，可直接用 KiCad 10 開啟 `.kicad_pro`。本工作區隔離 CLI 為 `/tmp/kicad10-runtime/kicad-cli`，Python 包裝器為 `/tmp/kicad10-runtime/python`，暫存工具不作交付依賴。

需要重新匯出時，使用新的空目錄：

```sh
python3 scripts/release_prototype.py \
  --cli /tmp/kicad10-runtime/kicad-cli \
  --output fabrication/prototype_r3_recheck
```

其他系統將 `--cli` 換成安裝的 KiCad 10 執行檔。`build_project.py`、`route_project.py`、`finish_project.py`、`run_local.sh` 是早期 KiCad 8 草稿流程，**不要用它們覆蓋目前 R3**。

- [外觀圖集](visualization3d/gallery.html) 最上方是 R3 孔位預覽；下方五張 3D 圖與 `.blend`／`.glb` 為 R2 前的歷史模型，未加入新接口與模組。
- [R2 報告](reports/fabrication_release_2026-10-31/README.md)、[首輪尺寸報告](reports/pre_fabrication_2026-10-31/README.md) 與舊製造目錄保留原始背景，不作 R3 下單依據。
