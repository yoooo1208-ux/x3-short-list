# -*- coding: utf-8 -*-
"""X1 除權息日當沖放空名單。股價與股期量共用 X3 的 data/hist.json，只另外抓除權息預告，不需要金鑰。要在 X3 的 update.py 之後跑。
規則凍結（daytrade_lab 第 57 輪）：除權息參考價比昨收低 ≥1%、昨收 ≥10 元、近月股期前一天與前 5 日均量都 ≥100 口、結算日不做、依 5 日均量取前 10 檔；
除權息日 08:45 股期開盤空，13:45 收盤補（鎖漲停隔天開盤補）。
python x1/update.py"""
import sys, os, re, json, math, datetime as dt
import importlib.util
H = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(H)
_s = importlib.util.spec_from_file_location('x3', os.path.join(ROOT, 'update.py')); U = importlib.util.module_from_spec(_s); _s.loader.exec_module(U)
OUT = os.path.join(H, 'data', 'x1.json'); num, js = U.num, U.js
CUT, MINV, TOP, NEAR = 1., 100, 10, .9   # NEAR：只決定網頁上「有機會」的分組，不影響規則
def ymd(d): return d.strftime('%Y%m%d')
def date(s): return dt.datetime.strptime(s.replace('-', ''), '%Y%m%d').date()

# ---- 規則（純計算） ----
def refprice(close, e):
    """除權息參考價（交易所算法，捨去到小數兩位）。股利或增資認購價還沒公布＝None"""
    if e['息'] is None or e['增資'] and e['認購價'] is None: return None
    return math.floor((close - e['息'] + e['增資'] * (e['認購價'] or 0)) / (1 + e['配股'] + e['增資']) * 100 + 1e-6) / 100
def judge(e, eff, hist, T, codes, hol):
    """一個除權息事件在 T 收盤後的判定。eff＝實際交易日"""
    c = e['代號']; ds = sorted(k for k in hist if k <= T)[-5:]; nof = not U.fut(hist[T]); cl = next((hist[k]['s'][c]['c'] for k in reversed(ds) if (hist[k]['s'].get(c) or {}).get('c')), None)
    fv = [(hist[d]['f'].get(c) or [0])[0] or 0 for d in (ds[:-1] if nof else ds)]; av = sum(fv) / len(fv); rf = refprice(cl, e) if cl else None; dr = (1 - rf / cl) * 100 if rf else None; bad = []
    if c not in codes: bad.append('沒有股期')
    elif cl is None: bad.append('沒有收盤價')
    else:
        if rf is None: bad.append('參考價待公布')
        elif dr < CUT - 1e-9: bad.append('幅度不夠')
        if cl < 10: bad.append('股價低於 10 元')
        if av < MINV or not nof and fv[-1] < MINV: bad.append('股期量不足')
    if U.settle(eff, hol): bad.append('結算日不做')
    return dict(代號=c, 名稱=e['名稱'], 除權息日=eff.isoformat(), 類=e['類'], 息=e['息'], 收盤=cl, 參考=rf, 幅度=None if dr is None else round(dr, 2), 契約=codes.get(c), 股期量=None if nof or c not in codes else int(fv[-1]), 五日均量=int(av) if c in codes else None, 不符=bad, 有機會=not bad or c in codes and '結算日不做' not in bad and cl is not None and cl >= 10 and (dr is None or dr >= NEAR))
def calc(ev, hist, T, nd, codes, hol, last):
    """T 收盤後，nd 的名單與之後到 last 的候選。遇臨時休市，除權息順延到下一個交易日"""
    R = []
    for e in ev.values():
        D = date(e['日'])
        if not date(T) < D <= last: continue
        eff = max(D, nd)
        while eff.weekday() > 4 or eff.isoformat() in hol: eff += dt.timedelta(1)
        R.append(judge(e, eff, hist, T, codes, hol))
    n = nd.isoformat(); L = sorted((r for r in R if r['除權息日'] == n and not r['不符']), key=lambda r: -r['五日均量'])
    return L[:TOP], [{**r, '不符': ['排在第 10 名之後']} for r in L[TOP:]] + sorted((r for r in R if r['除權息日'] == n and r['不符']), key=lambda r: r['代號']), sorted((r for r in R if r['除權息日'] > n), key=lambda r: (r['除權息日'], -(r['五日均量'] or 0)))
def settle(rec, hist):
    """補上結果：08:45 開→13:45 收；收盤鎖漲停用隔天開盤。先用即時報價，官方日檔出來再重算"""
    ds = sorted(hist)
    for r in rec:
        d = r['交易日'].replace('-', '')
        if d not in hist or not U.fut(hist[d]): continue
        if r.pop('即時', None) and '股期' in hist[d]['ok']:
            for s in r['名單']: [s.pop(k, None) for k in ('進', '出', '結果', '備註')]
        if hist[d].get('快'): r['即時'] = True
        for s in r['名單']:
            if s.get('結果') is not None or s.get('備註') == '開盤跌停，不進場': continue
            f = hist[d]['f'].get(s['代號'])
            if not f or not f[1] or not f[2] or not f[4]: s['備註'] = '沒有成交'; continue
            o, c, ref = f[1], f[4], s['參考']; s.pop('備註', None)
            if o / ref - 1 <= -.095: s['備註'] = '開盤跌停，不進場'; continue
            if c >= f[2] and c / ref - 1 >= .09:
                nx = [k for k in ds if k > d and U.fut(hist[k])]; g = nx and hist[nx[0]]['f'].get(s['代號'])
                if not g or not g[1]: s['備註'] = '鎖漲停，待隔日回補'; continue
                c = g[1]; s['備註'] = '鎖漲停，隔日開盤回補'
            s['進'], s['出'] = o, c; s['結果'] = round((1 - c / o) * 100 - .004 - 40 / (o * 2000) * 100 - U.tick(o) / o * 100, 2)

# ---- 抓資料 ----
def forecast():
    """上市、上櫃除權息預告（4 碼普通股）。任一邊失敗回傳 None，沿用舊名單"""
    a = js('https://www.twse.com.tw/rwd/zh/exRight/TWT48U?response=json'); b = js('https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost'); o = {}
    if not (isinstance(a, dict) and a.get('stat') == 'OK' and a.get('data')) or not isinstance(b, list) or not b: print('除權息預告抓不到'); return None
    def put(d, c, n, t, stk, sub, price, cash):
        if not re.fullmatch(r'[1-9]\d{3}', c): return
        t = t.replace('除', ''); o[c + d] = dict(代號=c, 名稱=n.strip().rstrip('*'), 日=f'{d[:4]}-{d[4:6]}-{d[6:]}', 類=t, 息=cash if cash or '息' not in t else None, 配股=stk or 0, 增資=sub or 0, 認購價=price or None)
    for r in a['data']: y, m, d = re.findall(r'\d+', r[0]); put(f'{int(y) + 1911}{m}{d}', r[1].strip(), r[2], r[3].strip(), num(r[4]), num(r[5]), num(r[6]), num(r[7]) or 0)
    for x in b: s = x['ExRrightsExDividendDate']; put(f'{int(s[:-4]) + 1911}{s[-4:]}', x['SecuritiesCompanyCode'].strip(), x['CompanyName'], x['ExRrightsExDividend'].strip(), num(x['StockDividendRatio']), num(x['SubscriptionRatioToNewSharesIssued']), num(x['SubscriptionPricePerShare']), num(x['CashDividend']) or 0)
    return o
def load(p, d): return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else d

def main():
    now = dt.datetime.now(U.TW); today = now.date(); hist = load(U.HIST, {}); out = load(OUT, {'紀錄': []}); x3 = load(U.OUT, {}).get('目前') or {}; warn = []
    hol, codes = U.holidays(), U.stock_futures()
    if len(codes) < 100: raise SystemExit('抓不到股期標的清單')
    full = [k for k in hist if U.ready(hist, k)]
    if not full: raise SystemExit('X3 的歷史資料不足')
    T = max(full); nd = date(x3['交易日']) if x3.get('資料日') == date(T).isoformat() else U.next_day(date(T), hol)   # 臨時休市由 X3 判斷
    fc, ev = forecast(), out.get('預告', {})
    if fc is None: warn.append('除權息預告這次抓不到，先沿用上次的名單。')
    else: ev = {**{k: v for k, v in ev.items() if ymd(today - dt.timedelta(12)) <= k[4:] <= ymd(today)}, **fc}
    L, other, near = calc(ev, hist, T, nd, codes, hol, max(nd, today + dt.timedelta(31))); st = U.settle(nd, hol); nof = not U.fut(hist[T])
    if T < ymd(today) and today.weekday() < 5 and today.isoformat() not in hol and now.hour >= 17 and nd <= today: warn.append('今天的收盤資料還沒抓齊，這份名單仍是用 ' + date(T).isoformat() + ' 的資料。')
    n = nd.isoformat(); state = '休息' if st else '暫定' if nof or fc is None else '確定'
    out['目前'] = {'資料日': date(T).isoformat(), '交易日': n, '狀態': state, '結算日': st, '缺量': nof, '即時': bool(hist[T].get('快')), '名單': L, '其他': other, '候選': near}
    rec = [r for r in out['紀錄'] if r['交易日'] <= date(T).isoformat()]   # 尚未到的日子每次重寫，臨時休市的舊日期會自動拿掉
    if L and state == '確定': rec.append({'資料日': date(T).isoformat(), '交易日': n, '名單': [{k: r[k] for k in ('代號', '名稱', '類', '收盤', '參考', '幅度', '契約', '五日均量')} for r in L]})
    settle(rec, hist); out.update(紀錄=rec, 預告=ev, 警告=warn, 更新=now.strftime('%Y-%m-%d %H:%M'))
    print('資料日', T, '交易日', n, state, '名單', [(r['代號'], r['幅度']) for r in L], '其他', [(r['代號'], r['不符']) for r in other]); [print('  ', r['除權息日'], r['代號'], r['名稱'], r['類'], r['收盤'], r['參考'], r['幅度'], r['五日均量'], r['不符'], r['有機會']) for r in near]
    os.makedirs(os.path.dirname(OUT), exist_ok=True); json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
if __name__ == '__main__': main()
