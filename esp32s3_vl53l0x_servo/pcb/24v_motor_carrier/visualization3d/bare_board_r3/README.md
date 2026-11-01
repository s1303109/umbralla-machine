# R3 裸 PCB 擬真外觀

[開啟外觀頁面](index.html) · [完整 PNG](r3_bare_board_photoreal.png) · [Blender 模型](r3_bare_board.blend)

![R3 裸 PCB](r3_bare_board_photoreal.png)

依目前 R3 板框、鑽孔、銅箔及絲印建立的 Blender 成品外觀。尺寸為 **91.44 × 76.20 mm，厚 1.6 mm**；以**綠色阻焊、白色絲印、銀色無鉛噴錫、過孔蓋油**呈現。這是製板後尚未焊接的裸板。

實際工廠的油墨色澤、噴錫表面與反光會略有不同。表面處理是本圖的外觀假設，請以下單選項為準；若改選沉金，外露焊盤會呈金色。工廠另加的追蹤編號未模擬。

## 來源與核對

- 來源為 `fabrication/prototype_r3_2026-10-31_final/source_snapshot/esp32s3_24v_carrier.kicad_pcb`，SHA-256：`c90cee3a39f52ff74dbb1e4b639ddb88e017eac410baf414c19773d6ffb56079`。
- 原生 KiCad VRML 的七組板體網格保留實際板框、切口、開窗與絲印；沒有使用先前的組裝概念模型。
- 122 個元件鍍通孔、57 個過孔、3 個非鍍通固定孔，共 182 孔。元件孔保持開放；57 個過孔在兩面加阻焊薄膜，孔內仍保留中空孔壁。
- PTH 孔壁以金屬呈現；NPTH 與板邊呈現 FR4。正反面銅箔產生微米級阻焊起伏貼圖。
- `model_input.json` 記錄來源與幾何；`render_check.json` 記錄正式渲染的孔數、材質分類、解析度及輸出雜湊。
- 本資料夾只新增視覺化檔案，沒有修改 CAD、韌體或送廠 ZIP。外觀渲染不屬於電路功能測試。

## 重建

在 PCB 專案目錄，以 KiCad 10 匯出原生板體：

```bash
kicad-cli pcb export vrml --units mm --user-origin 132.394x94.135mm \
  -o visualization3d/bare_board_r3/source/r3_native_board.wrl \
  esp32s3_24v_carrier.kicad_pcb
```

使用含 Pillow 的 Python 準備資產，再以 Blender 4.5 LTS 渲染：

```bash
python visualization3d/bare_board_r3/prepare_assets.py
blender -b --threads 10 --python visualization3d/bare_board_r3/render_bare_board.py
```

可在 Blender 指令末尾加 `-- --preview` 產生較小預覽。正式 `.blend` 已封裝銅箔貼圖，可獨立開啟；按數字鍵盤 `0` 進入相機視角、按 `F12` 重新渲染。
