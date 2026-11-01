# 測試前韌體備份

2026-10-31，由 ESP32-S3 實機讀回 0x0～0x10ffff，包含原 bootloader、分割表、NVS/PHY 與 1MiB 應用程式區。此備份建立在燒錄 DHT11／水位 demo 之前。

原程式可能在 GPIO1 輸出 PWM；還原前必須先拔開水位板 S。此處只保留回復資料，不會自動還原。

正式整合版大於 1MiB；燒入前另外讀回尚未被改寫的尾段，與第一次讀回的資料合併為 `original-before-demo-entire-overwrite-region.bin`。這份檔案涵蓋 0x0～0x198fff，包含本次所有被改寫的區域；之後的 flash 未被本次燒錄覆寫。原分割表中的應用程式容量為 8MiB，不能把最初的 1MiB 檔案視為完整應用程式備份。各檔案大小與 SHA-256 見 `manifest.json`。
