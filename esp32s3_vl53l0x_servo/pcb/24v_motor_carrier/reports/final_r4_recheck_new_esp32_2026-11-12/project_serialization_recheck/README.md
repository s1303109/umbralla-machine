# 最終封存時的 KiCad 專案序列化差異複核

當前 `.kicad_pro` 的 SHA 為 `4d7fea208172c7486ae391f6554e5c79f30821d28dead43cc05e47531349ec91`，與已凍結製造複本的 `70140d838ef5b639bda552db84048bc31d71fff278a038c67400652c54262c9d` 不同。不能宣稱所有來源檔的 bytes 完全未變。

JSON 差異精確只有 5 處：三個 teardrop_parameters 的 `td_enabled: false` 改為省略；`net_settings.net_colors` 與 `netclass_assignments` 從空物件改為 null。將這五處表示法正規化後，其餘所有值完全一致；board rules、rule severities、ERC 設定逐值相等。

這次以最新目前 CAD／元件庫／PRO 的獨立複本重新執行嚴格 KiCad ERC、DRC 及原理圖／PCB 比對，啟用全部原先忽略的規則：ERC 0、DRC 0、未連線 0、parity 0。Current PRO 檢查前後 bytes 相同，沒有回寫或強迫覆蓋使用者的專案。

- [總結果](result.json)
- [精確差異](comparison.json)
- [原生檢查與來源雜湊](strict_all_ignored_enabled/result.json)

此補充紀錄處理專案檔表示法差異，未重跑無關的電氣、機械或硬體測試，也未更改原送廠 ZIP。native/ 先前紀錄保留其當時輸入，不覆寫歷史證據。
