# X3 明日放空名單

每個交易日晚上 8 點自動計算隔天的股期放空名單。規則、回測績效與風險請看網頁或 [report.md](report.md)。

- `update.py`：抓證交所、櫃買中心、期交所公開資料並套用六個條件，不需要金鑰。
- `.github/workflows/update.yml`：20:00 更新；投信或當沖資料晚公布時先標「暫定」，之後自動補抓。
- `build.py`：把 `report.md` 做成 `index.html`，改報告後才需要跑。

這是回測研究，不是投資建議。
