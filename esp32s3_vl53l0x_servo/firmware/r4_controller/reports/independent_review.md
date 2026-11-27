# R4 控制程式：獨立唯讀審查

**在本次檢閱的來源版本中，未發現阻擋燒錄測試的腳位衝突、缺感測器卻啟動繼電器的路徑，或四卡 LCD 新增陣列越界。** 這不代表已接上四片感測器及負載驗收。

已核對：

- 24個GPIO逐一對照R4原生netlist；GPIO5/6只有XSHUT用途，LCD／DHT11／水位／繼電器腳位正確。
- 四顆都必須有效、0 < 距離 < 100mm且未過期；滿三次完整新樣本週期才啟動兩個繼電器。零值、100mm邊界、無效、過期或inhibit不能啟動。
- fault_epoch保留兩次supervisor snapshot之間出現的壞樣本；快取樣本重讀不計入新的啟動週期。
- 10ms supervisor與I²C、LCD及日誌分離。初始化先預設OFF；GPIO API失敗或task配置失敗會禁止再啟動。
- ToF bank先隔離XSHUT，分別配置0x30/0x31，無XSHUT的ToF2可綁定重啟後保留的0x30。改址／識別失敗不放開下一顆。
- driver的warm-reset停止流程已與本地ST API對照；通訊錯誤計數避免PAL覆寫錯誤碼後被誤當成功。
- sensors索引0～3、state_images[2][布林值]與36張風扇影格均在範圍內；三份嵌入圖檔長度分別為307200、870048、20608 bytes，和程式宣告相符。

需保留的限制：

- 「立即停止」是下一次名義10ms監督迴圈對已觀測故障反應，無更新資料500ms到期；不是零延遲或硬體安全認證。
- K1在ROM／reset／掉壓時的實體狀態、繼電器接點故障與供電模式，仍需實板量測，不能由程式初始化保證。
- 四片實物的冷／暖啟動、校正、I²C電位與上拉、3V3帶載、實際測距仍待測；無XSHUT的ToF2在部分故障後可能需要完整斷電。
- LCD驅動只有寫入，沒有偵測面板的能力；缺LCD時初始化返回成功不表示實際顯示成功。

本審查未修改來源、未執行編譯或燒錄、未操作USB。完整來源SHA256與檢查項目見 [independent_review.json](independent_review.json)。若之後來源變更，應按該清單重新核對。

## 日誌文字修正複核

重新核對 `main/expansion_sensors.c:344`：將繼承的「HC-SR04／ToF／LCD」啟動訊息改成「R4 four-ToF/LCD controller; DHT11 and water diagnostics do not control loads」。反向替換這一個字串即可精確還原原檔 SHA256，其餘已審來源雜湊全數不變，因此本次修正沒有控制邏輯或腳位行為變更。JSON 已更新該檔案雜湊，先前審查版本另存於本輪硬體報告的 `r4_initial_console_wording_attempt`。

本附錄只複核來源文字變更；實機監控的啟動期與穩態記憶體判定由 root 另行記錄，未將初次監控判定覆寫成通過。
