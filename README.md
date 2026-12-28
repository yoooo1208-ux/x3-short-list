# X3 明日放空名單

每個交易日晚上 8 點自動計算隔天的股期放空名單。規則、回測績效與風險請看網頁或 [report.md](report.md)。

- `update.py`：抓證交所、櫃買中心、期交所公開資料並套用六個條件，不需要金鑰。
- `.github/workflows/update.yml`：20:00 更新；投信或當沖資料晚公布時先標「暫定」，之後自動補抓。
- 期交所網站不接受雲端主機，所以用它的官方開放資料 API；API 只有最新一天，歷史靠 `data/hist.json` 每天累積。若連續漏抓超過一天，請在自己電腦跑一次 `python update.py` 再推送。
- `build.py`：把 `report.md` 做成 `index.html`，改報告後才需要跑。

這是回測研究，不是投資建議。
