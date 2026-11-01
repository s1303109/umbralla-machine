# 整體實物外觀 3D 配置（歷史模型；另附 R3 孔位圖）

這套模型把主載板、ESP32-S3、排母、電阻、電晶體、二極體，以及九個板外裝置放進同一個 Blender 場景，方便查看元件擺放、插接方式與外接設備之間的連接關係。外接感測器與繼電器保持在主載板外，以線束接到排母。

<!-- R3_CURRENT_BEGIN -->
**目前 PCB 已進入 R3 擴充版：新增 J10 DHT11、J11 水位板與 J12 未來第三顆 ToF 的外接母座。** 最新位置與孔徑請看 [R3 1：1 尺寸 PDF](../reports/expansion_r3_2026-10-31/mechanical/dimension_check_r3_1to1.pdf)、[目前孔位預覽](../reports/expansion_r3_2026-10-31/mechanical/dimension_check_r3_1to1_preview.png) 與 [原生前視圖](../reports/expansion_r3_2026-10-31/mechanical/pcb_front_r3.svg)。J12 與 HC-SR04 共用 GPIO5，必須先拔除 HC 再使用 ToF3，且第三顆 ToF 尚未實測。

**版本提醒：下列五張 3D 圖、Blender／GLB 與模型 ZIP 仍是 R2 改版前的外觀快照，沒有加入 R3 的三組新母座、DHT11 或水位板。** 這些二進位模型本次沒有重建，也不能用作 R3 孔位或製造證據。R2 已改為 2.54mm 的電力排母、15kΩ 的 R5 與 1.60mm 的 D1 孔徑，也未完整同步到舊模型。目前版本以 [PCB 說明](../README.md) 及新的原生 CAD／製造檢查為準。
<!-- R3_CURRENT_END -->

模型使用 Blender 4.5.15 LTS 建立。主載板位置取自既有 PCB 的幾何快照；板外設備依現有照片與型號建立可辨識的外觀，未實測的尺寸採近似值。周圍白色底座與設備間距是展示配置，不是實際機殼或固定座設計。

## 先看圖片

用瀏覽器開啟 [gallery.html](gallery.html)，可以一次看完五個視角，點圖片放大。也可以下載 [改版前模型與圖片 ZIP](ESP32S3_3D_Assembly.zip)，解壓縮後開啟 `OPEN_GALLERY.html`；查看圖集不需要網路。ZIP 內的說明也是建模當時快照，其中「原 PCB 尚未改為2.54mm」等敘述已被 R2 改版取代。

| 圖片 | 可以看到的內容 |
| --- | --- |
| [01 整體 3D 圖](renders/01_overall_3d.png) | 全部設備、主載板與外接線束 |
| [02 俯視配置圖](renders/02_top_layout.png) | 各裝置相對位置與線束走向 |
| [03 主載板近照](renders/03_carrier_closeup.png) | ESP32-S3、板上元件、J1～J9 排母及標註 |
| [04 ESP32 拆解圖](renders/04_esp32_exploded.png) | 開發板抬起後的兩排插座與插腳位置 |
| [05 外接感測器近照](renders/05_external_sensors.png) | 六腳 ToF、四腳 ToF、HC-SR04 的不同外形 |

## 放入的實物

載板涵蓋原始 PCB 的 23 個參考標號；其中 H1～H3 是固定孔，並附展示用支柱。

| 標號 | 模型內容 |
| --- | --- |
| A1 | YD-ESP32-S3 Type-A V1.5 開發板、44 支插腳、兩排排母、雙 USB-C、屏蔽罩、天線及按鈕 |
| J1 | 5V／GND／24V 輸入排母 |
| J2 | LCD 16P 排母 |
| J3／J4 | ToF1 6P／ToF2 4P 排母 |
| J5 | HC-SR04 4P 排母 |
| J6／J7 | K1／K2 控制排母 |
| J8／J9 | K2 接點／馬達輸出排母 |
| JP1～JP3 | 跳線排針；JP1 裝跳線帽，JP2、JP3 保持開路外觀 |
| R1～R5 | 一般 1/4W 軸向電阻，約 6 mm 本體與色環 |
| Q2 | S9014 C331 的 TO-92 外觀與成形引腳 |
| D1 | GW627 1N5408 的軸向二極體外觀及極性環 |
| H1～H3 | 固定孔及展示用尼龍支柱 |

### ToF 排母旁的三腳排針

J3、J4 旁邊的公排針是 **JP2、JP3 供電選擇跳線**，分別控制 ToF1、ToF2 的 VIN，感測器外接線仍插在母座 J3、J4。三腳依序為 `1＝3V3、2＝VIN、3＝+5V_ESP`；跳線帽的接法如下。

| 跳線帽位置 | 對應 ToF 的 VIN |
| --- | --- |
| 接通 1－2 | 3.3V |
| 接通 2－3 | 5V |
| 不裝跳線帽 | 不由此跳線供電 |

目前模型中 JP2、JP3 都沒有裝跳線帽，待確認實際 ToF 模組的 VIN 規格與 I2C 上拉電壓後，再選擇供電電壓。

九個外接模型如下。尺寸為模型的近似外觀範圍，單位 mm，不能直接當作開孔或機構加工尺寸。

| 裝置 | 外觀與布局 |
| --- | --- |
| LCD | 3.5 吋顯示器、背面排針與專案內的實際介面預覽圖；放在載板後方 |
| D-50B | 5V／24V 電源、金屬通風外殼與螺絲端子；放在左後方 |
| K1 | 大型 SLA 系列繼電器模組、紅色 PCB、黑色繼電器；放在左側 |
| K2 | HW-307 小型繼電器模組、藍色繼電器與接線端子；放在右側 |
| ToF1 | 紫色六腳長板；放在前方左側 |
| ToF2 | 紫色四腳小板；放在前方中央 |
| HC-SR04 | 藍色 PCB、兩個銀色超聲波探頭；放在前方右側 |
| JGB37-555 | 24V 齒輪馬達、馬達罐體、減速箱、輸出軸與接點；放在右前方 |
| 150FLJ7-1W2 | 110V 鼓風機、蝸殼、入風護網、出風口、馬達與腳座；放在左前方 |

## 開啟與旋轉查看

用 Blender 開啟 [esp32s3_complete_assembly.blend](esp32s3_complete_assembly.blend)。滑鼠中鍵拖曳可旋轉，滾輪縮放，`Shift`＋中鍵平移；數字鍵盤 `0` 可回到相機視角。選取物件後按數字鍵盤 `.` 可聚焦該物件。材質預覽或渲染模式可看到元件顏色與 LCD 畫面。

右上角 Outliner 的集合可分別顯示或隱藏：

| 集合 | 內容 |
| --- | --- |
| `Carrier_Assembly` | 主載板與板上元件 |
| `External_…` | 各個外接裝置，可獨立查看 |
| `20_System_Labels` | 整體圖的文字標示 |
| `21_Board_Callouts` | PCB 近照的接頭標示，整體場景預設隱藏於渲染 |
| `30_External_Harnesses` | 外接線束與插頭 |
| `31_Exploded_Guides` | ESP32 拆解圖導引線 |
| `90_Original_Photo_References` | 已打包的參考照片，預設隱藏 |

要在 Blender 中自行拆開 ESP32，選取 `ESP32_Devboard_LiftRoot` 後沿 Z 軸向上移動；其開發板與插腳會一起移動。`.blend` 已打包使用的照片、LCD 圖片與字型，不需要另找圖片檔。

另附 [esp32s3_complete_assembly.glb](esp32s3_complete_assembly.glb)，可匯入支援 GLB 的 3D 檢視器。GLB 使用公尺單位，已將 Blender 場景的 mm 座標乘以 `0.001`；線束與文字已轉成幾何，圖片嵌入檔案。完整編輯請使用 `.blend`。

## 這份圖與原 PCB 的關係

主載板外形為 **91.44 × 76.20 mm、厚 1.6 mm**。既有元件位置、固定孔與大部分焊孔位置來自 [geometry_snapshot.json](../reports/pre_fabrication_2026-10-31/geometry_snapshot.json)。建模當時來源 PCB 的 SHA-256 記錄在 [scene_manifest.json](scene_manifest.json)，當時的完整性與資產打包檢查記錄在 [model_validation.json](model_validation.json)。這些記錄是 R2 前的歷史證據，其來源雜湊已不代表目前 R2 PCB；不代表本版電氣或送廠驗證。

**建模時 J1、J8、J9 已先以需求中的 2.54mm 排母呈現；之後 R2 已把實際 PCB 也改為 2.54mm。** 這表示接口形式的意圖一致，並不表示舊模型的孔徑、焊盤與電阻值等所有細節都已同步到 R2。R2 用料／孔位以製造報告、原生 PCB 與最新 BOM 為準。你手上排母的額定電流依先前決定仍保留為待確認。

ESP32 的主要尺寸有原廠機械圖依據；照片不足的外觀細節、Q2／D1 本體，以及板外裝置的外殼、端子與安裝尺寸仍有近似成分。線束顏色與走向用來辨認連接關係，沒有表示實際線長、線徑或配線施工尺寸。K1 到鼓風機的灰色線束僅表示外接負載關係，並非完整的交流 L／N／PE 配線圖。LCD 及 ToF1 的 NC 腳未繪製連線。

## 重新產生

下列為當時的外觀建模流程，仍讀取 `pre_fabrication_2026-10-31` 舊幾何快照；即使現在直接重跑，也不能宣稱已同步 R2。要作 R2 外觀更新，先另行接入新來源、R5 值與孔徑，再重建、渲染及重驗。

保留整個專案的相對目錄，在本目錄執行以下指令。需要 Blender 4.5 LTS；重建時字型路徑為 `/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc`，若系統不同可調整 `build_scene.py` 的 `FONT_PATH`。重新渲染現有 `.blend` 不需要重新建模。

```bash
# 重建場景並產生整體圖
blender -b --python-exit-code 1 --python build_scene.py -- --phase all --view overall --quality final

# 產生其餘視角，每行可獨立執行
blender -b --python-exit-code 1 --python build_scene.py -- --phase render --view top --quality final
blender -b --python-exit-code 1 --python build_scene.py -- --phase render --view detail --quality final
blender -b --python-exit-code 1 --python build_scene.py -- --phase render --view exploded --quality final
blender -b --python-exit-code 1 --python build_scene.py -- --phase render --view sensors --quality final

# 檢查模型完整性、圖片／字型打包，並匯出 GLB
blender -b --python-exit-code 1 --python export_and_check.py
```

`model_carrier_board.py` 建立載板與板上元件，`model_external_modules.py` 建立外接設備，`build_scene.py` 負責布局、線束、相機與渲染。上述腳本只產生視覺化檔案，不修改原始 KiCad PCB、原理圖或韌體。

ZIP 提供可直接開啟的模型與圖片，以及建模程式供參考；從零重建仍需要完整專案內的 PCB 與原始照片。圖片完整性、圖集連結、模型雜湊與 ZIP CRC 檢查記錄在 [delivery_validation.json](delivery_validation.json)。
