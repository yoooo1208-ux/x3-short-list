# -*- coding: utf-8 -*-
"""除息放空（個股期貨版）名單。只用證交所、櫃買中心、期交所公開資料，不需要金鑰。
規則凍結（ex_dividend 研究第 8 節）：現金殖利率 > 5.0568900%、只配息（沒配股）、前一天股期量 ≥ 50 口、20 日均成交金額 ≥ 1,000 萬；
除息日 08:45 股期開盤空，第 5 個交易日後 13:45 收盤補。
python exdiv/update.py"""
import sys, os, re, json, datetime as dt, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(H))
import importlib.util
_s = importlib.util.spec_from_file_location('x3', os.path.join(os.path.dirname(H), 'update.py')); X = importlib.util.module_from_spec(_s); _s.loader.exec_module(X)
HIST, OUT = os.path.join(H, 'data', 'hist.json'), os.path.join(H, 'data', 'exdiv.json')
CUT, MINV, MINA, HOLD, NEAR = .050568900126422255, 50, 1e7, 5, .0455   # NEAR：只決定網頁上「有機會」的分組，不影響規則
num, js, tick, TW = X.num, X.js, X.tick, X.TW
def iso(y): return f'{y[:4]}-{y[4:6]}-{y[6:]}'
def ymd(d): return d.strftime('%Y%m%d')
def date(y): return dt.datetime.strptime(y.replace('-', ''), '%Y%m%d').date()

# ---- 規則（純計算，離線核對也用這幾個函式） ----
def expiry(m, trade):
    """月份契約的最後交易日：第三個星期三，遇休市順延。trade(d)=是否交易日"""
    f = dt.date(int(m[:4]), int(m[4:]), 1); w = f + dt.timedelta((2 - f.weekday()) % 7 + 14)
    while not trade(w): w += dt.timedelta(1)
    return w
def shift(d, n, trade):
    s = 1 if n > 0 else -1
    while n: d += dt.timedelta(s); n -= s * trade(d)
    return d
def contract(F, exit_, trade):
    """到期日 ≥ 出場日的最近月；F={月份:[量,開,高,低,收,結算,參考]}。回傳 (月份, 量)"""
    q = sorted(m for m in F if expiry(m, trade) >= exit_)
    return (q[0], F[q[0]][0] or 0) if q else (None, None)
def judge(e, close, amt, vol):
    """回傳不符合的條件；空清單＝符合。None＝資料不足"""
    bad = []
    if e['類'] != '息': bad.append('有配股')
    if e['息'] is None: bad.append('股利未公告')
    elif not close: bad.append('沒有收盤價')
    elif not e['息'] / close > CUT: bad.append('殖利率不夠')
    if vol is None: bad.append('沒有股期')
    elif vol < MINV: bad.append('股期量不足')
    if vol is None: pass   # 沒股期已經不能做，不再看成交金額（舊資料也沒留）
    elif amt is None: bad.append('均額不足20天')
    elif amt < MINA: bad.append('成交金額太少')
    return bad
def net(o, p): return -(p / o - 1) * 100 - .004 - 50 / (o * 2000) * 100 - tick(o) / o * 100
def settle(r, fut, tx, days, trade):
    """補進出場。fut(y)={月份:列}、tx(y)={月份:列}；days＝到今天為止的交易日（含當天）"""
    D = r['除息日'].replace('-', ''); m = r['月份']
    if D not in days or r.get('結案'): return
    if r.get('進') is None:
        w = (fut(D) or {}).get(m)
        if fut(D) is None: return
        if not w or not w[1] or not w[0]: r.update(備註='開盤沒有成交，不做', 結案=True); return
        o = w[1]
        if abs(o / r['參考'] - 1) > .11: r.update(備註='股期開盤和參考價差太多，不做', 結案=True); return
        if o / r['參考'] - 1 <= -.095: r.update(備註='開盤跌停，不進場', 結案=True); return
        r['進'] = o
        for k, t in sorted((tx(D) or {}).items()):
            if expiry(k, trade) >= shift(date(D), HOLD, trade) and t[1]: r['台指月'], r['台指進'] = k, t[1]; break
    i = days.index(D); j = i + HOLD; r['已過'] = min(len(days) - 1 - i, HOLD)
    for y in reversed(days[i:]):
        w = (fut(y) or {}).get(m)
        if w and w[4]: r['現價'], r['現價日'], r['浮動'] = w[4], iso(y), round(net(r['進'], w[4]), 2); break
    if j >= len(days): return
    z = expiry(m, trade); out = None; late = False; at = 'c'; prev = None
    for k in range(j, len(days)):
        y = days[k]; F = fut(y)
        if F is None: r['備註'] = f'{iso(y)} 缺股期資料，待補'; return
        w = F.get(m)
        if k == j:
            if w and w[0] and w[4]:
                pv = w[6]
                if not (pv and w[4] / pv - 1 >= .095 and w[2] <= w[4] + 1e-6): out = w[4]
        elif w and w[1] and w[0] and not (prev and w[1] / prev - 1 >= .095) and date(y) < z: out, at = w[1], 'o'
        if out is None and date(y) >= z: out, at = (w[5] or w[4]) if w else None, 'c'; late = k > j
        if out is not None: late = late or k > j; break
        prev = (w[5] or w[4] if w else None) or prev
    if out is None: r['備註'] = '沒成交或鎖漲停，順延到下一個能補的開盤'; return
    r.pop('備註', None); r.update(出=out, 出日=iso(y), 結果=round(net(r['進'], out), 2), 結案=True)
    if late: r['備註'] = '延後回補'
    t = (tx(y) or {}).get(r.get('台指月')); q = t and t[1 if at == 'o' else 4]
    if q and r.get('台指進'): r['對沖'] = round(r['結果'] + (q / r['台指進'] - 1) * 100 - 4 / r['台指進'] * 100, 2)
    for k in ('現價', '現價日', '浮動'): r.pop(k, None)

# ---- 抓資料 ----
def forecast():
    """上市、上櫃除權息預告（只收 4 碼普通股）。任一邊失敗回傳 None，不動舊名單"""
    o = {}
    a = js('https://www.twse.com.tw/rwd/zh/exRight/TWT48U?response=json'); b = js('https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost')
    if not (isinstance(a, dict) and a.get('stat') == 'OK' and a.get('data')) or not isinstance(b, list) or not b: print('除息預告抓不到', type(a).__name__, len(b or [])); return None
    def put(d, c, n, t, cash, rate):
        t = t.replace('除', '')
        if not re.fullmatch(r'[1-9]\d{3}', c) or '息' not in t and not cash: return
        o[c + d] = dict(代號=c, 名稱=n.strip().rstrip('*'), 除息日=iso(d), 類='息' if t == '息' and not rate else '權息', 息=cash or None)
    for r in a['data']:
        y, m, d = re.findall(r'\d+', r[0]); put(f'{int(y) + 1911}{m}{d}', r[1].strip(), r[2], r[3].strip(), num(r[7]), (num(r[4]) or 0) + (num(r[5]) or 0))
    for x in b:
        s = x['ExRrightsExDividendDate']; put(f'{int(s[:-4]) + 1911}{s[-4:]}', x['SecuritiesCompanyCode'].strip(), x['CompanyName'], x['ExRrightsExDividend'].strip(), num(x['CashDividend']), (num(x['StockDividendRatio']) or 0) + (num(x['SubscriptionRatioToNewSharesIssued']) or 0))
    return o
def stocks(y, day):
    """收盤與成交金額（全部 4 碼股票）。回傳 True＝有開市"""
    s = f'{y[:4]}/{y[4:6]}/{y[6:]}'
    if '市' not in day['ok']:
        j = js(f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={y}&type=ALLBUT0999&response=json'); d = X.table(j, y, 800)
        if not d: day['無'] = bool(j.get('stat')); return False
        day['s'].update({r[0].strip(): [num(r[8]), num(r[4])] for r in d if re.fullmatch(r'[1-9]\d{3}', r[0].strip())}); day['ok'].append('市')
    if '櫃' not in day['ok']:
        d = X.table(js(f'https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date={s}&type=EW&response=json'), y, 500)
        if d: day['s'].update({r[0].strip(): [num(r[2]), num(r[8])] for r in d if re.fullmatch(r'[1-9]\d{3}', r[0].strip())}); day['ok'].append('櫃')
    return True
def month(s, y): v = int(y[:4]) // 10 * 10 + int(s[1]); return str((v + 10 if v < int(y[:4]) else v) * 100 + ord(s[0]) - 64)
def quick(y, inv):
    """期交所即時報價站的日盤行情（下午就有）"""
    def q(st, kind, cid=''):
        for i in range(3):
            try: time.sleep(1.5); r = X.S.post('https://mis.taifex.com.tw/futures/api/getQuoteList', json={'MarketType': '0', 'SymbolType': st, 'KindID': kind, 'CID': cid, 'ExpireMonth': '', 'RowSize': '全部', 'PageNo': '', 'SortColumn': '', 'AscDesc': 'A'}, timeout=40); r.raise_for_status(); return r.json()['RtData']['QuoteList'] or []
            except (X.requests.RequestException, ValueError, KeyError, TypeError) as e: err = e; time.sleep(5 * (i + 1))
        print('即時報價失敗', st, type(err).__name__); return []
    A, B, T = q('F', '4'), q('FS', '4'), q('F', '1', 'TXF')
    if len(A) < 800 or len(B) < 300 or any(x.get('CDate') != y for x in A): print('即時報價不能用', len(A), len(B), {x.get('CDate') for x in A}); return None
    sp, F, X_ = {}, {}, {}
    for x in B:
        m = re.fullmatch(r'([A-Z]{2}F)([A-L]\d)/([A-L]\d)-F', x['SymbolID'])
        if m:
            for k in m.groups()[1:]: sp[m[1], k] = sp.get((m[1], k), 0) + (num(x['CTotalVolume']) or 0)
    def row(x, a=0): return [int((num(x['CTotalVolume']) or 0) + a), *[num(x[k]) or None for k in ('COpenPrice', 'CHighPrice', 'CLowPrice', 'CLastPrice', 'SettlementPrice', 'CRefPrice')]]
    for x in A:
        m = re.fullmatch(r'([A-Z]{2}F)([A-L]\d)-F', x['SymbolID'])
        if m and m[1] in inv: F.setdefault(inv[m[1]], {})[month(m[2], y)] = row(x, sp.get((m[1], m[2]), 0))
    for x in T:
        m = re.fullmatch(r'TXF([A-L]\d)-F', x['SymbolID'])
        if m and x['CDate'] == y: X_[month(m[1], y)] = row(x)
    if len(F) < 100 or sum(v[0] for f in F.values() for v in f.values()) < 10000: print('即時報價成交量太少', len(F)); return None
    return F, X_
def official(y, inv):
    """期交所官方日檔：開放資料只有最新一天；自己電腦上可補更早的日子"""
    rows = [(x['Contract'], x['ContractMonth(Week)'].strip(), x['Volume'], x['Open'], x['High'], x['Low'], x['Last'], x['SettlementPrice'], x['Change']) for x in X.taifex_latest() if x['Date'] == y and x['TradingSession'] == '一般']
    if not rows and not X.CLOUD:
        s = f'{y[:4]}/{y[4:6]}/{y[6:]}'; r = X.get('https://www.taifex.com.tw/cht/3/futDataDown', data=dict(down_type='1', commodity_id='all', queryStartDate=s, queryEndDate=s)); L = [l.split(',') for l in (r.content.decode('cp950', 'ignore').splitlines()[1:] if r is not None else [])]
        rows = [(x[1].strip(), x[2].strip(), x[9], x[3], x[4], x[5], x[6], x[10], x[7]) for x in L if len(x) >= 18 and x[0].replace('/', '') == y and x[17].strip() == '一般']
    F, T = {}, {}
    for k, m, v, o, h, l, c, st, ch in rows:
        if not re.fullmatch(r'\d{6}', m) or k != 'TX' and k not in inv: continue
        c_, ch_ = num(c), num(ch); w = [int(num(v) or 0), num(o), num(h), num(l), c_, num(st), round(c_ - ch_, 4) if c_ and ch_ is not None else None]
        if k == 'TX': T[m] = w
        else: F.setdefault(inv[k], {})[m] = w
    return (F, T) if len(F) >= 100 and T and max(v[0] for v in T.values()) > 1000 else None
def slim(F): return {c: {m: f[m] for m in sorted(f)[:4]} for c, f in F.items()}

def main():
    now = dt.datetime.now(TW); today = now.date(); hist = json.load(open(HIST, encoding='utf-8')) if os.path.exists(HIST) else {'日': {}, '休': []}; out = json.load(open(OUT, encoding='utf-8')) if os.path.exists(OUT) else {'紀錄': []}; days = hist['日']
    hol, codes = X.holidays(), X.stock_futures()
    if len(codes) < 100: raise SystemExit('抓不到股期標的清單')
    inv = {k: c for c, k in codes.items()}; trade = lambda d: d.weekday() < 5 and d.isoformat() not in hol and ymd(d) not in hist['休']
    need, d = [], today
    while len(need) < 22:
        if trade(d): need.append(ymd(d))
        d -= dt.timedelta(1)
    warn = []
    for y in sorted(need):
        if y == ymd(today) and now.hour < 14: continue
        day = days.setdefault(y, {'ok': [], 's': {}})
        if len(day['ok']) < 2 and not stocks(y, day):
            if day.pop('無', None) and (y < ymd(today) or now.hour >= 18): hist['休'].append(y); print(y, '休市')
            del days[y]; continue
        if y >= sorted(need)[-9] and day.get('期') != '官方':
            r = official(y, inv)
            if r:
                if day.get('期') == '即時':
                    old = day['f']; bad = [f'{c}{m}' for c, f in old.items() for m, w in f.items() if (g := (r[0].get(c) or {}).get(m)) and w[4] and (w[1:5] != g[1:5] or (w[0] >= MINV) != (g[0] >= MINV))]; out['核對'] = {'日': iso(y), '檔數': len(old), '不同': bad}; print('即時報價核對', out['核對'])
                    for q in out['紀錄']:   # 用即時報價算過的，改用官方日檔重算
                        if y in (q['除息日'].replace('-', ''), (q.get('出日') or '').replace('-', '')): [q.pop(k, None) for k in ('進', '出', '出日', '結果', '對沖', '備註', '結案', '台指進', '台指月')]
                day.update(f=slim(r[0]), x=slim({'TX': r[1]})['TX'], 期='官方')
            elif day.get('期') is None and y == ymd(today):
                r = quick(y, inv)
                if r: day.update(f=slim(r[0]), x=slim({'TX': r[1]})['TX'], 期='即時')
        print(y, day['ok'], day.get('期'))
    full = [y for y in sorted(days) if len(days[y]['ok']) == 2 and days[y].get('期')]
    if not full: raise SystemExit('沒有任何一天資料齊全')
    T = full[-1]; Td = date(T); nd = shift(Td, 1, trade); ds = [y for y in sorted(days) if y <= T and days[y]['ok']][-20:]
    fc = forecast(); ev = out.get('預告', {})
    if fc is None: warn.append('除息預告這次抓不到，先沿用上次的名單。')
    else:   # 還沒到的日期以最新預告為準；已過的保留
        ev = {**{k: v for k, v in ev.items() if ymd(today - dt.timedelta(12)) <= k[4:] <= ymd(today)}, **fc}; out['預告日'] = now.strftime('%Y-%m-%d %H:%M')
    out['預告'] = ev; rows = []
    for k, e in sorted(ev.items(), key=lambda z: (z[1]['除息日'], z[0])):
        D = date(e['除息日'])
        if D < nd or (D - today).days > 31: continue
        c = e['代號']; cl = next((v[0] for y in reversed(ds) if (v := days[y]['s'].get(c)) and v[0]), None); am = [(days[y]['s'].get(c) or [0, 0])[1] or 0 for y in ds]; amt = sum(am) / 20 if len(ds) == 20 else None; ex = shift(D, HOLD, trade); m, vol = contract(days[T]['f'].get(c) or {}, ex, trade); bad = judge(e, cl, amt, vol); y_ = e['息'] / cl if e['息'] and cl else None
        rows.append(dict(代號=c, 名稱=e['名稱'], 除息日=e['除息日'], 出場日=ex.isoformat(), 類=e['類'], 息=e['息'], 收盤=cl, 殖利率=y_ and round(y_ * 100, 2), 參考=cl and e['息'] and round(cl - e['息'], 2), 門檻價=e['息'] and round(e['息'] / CUT, 2), 契約=codes.get(c), 月份=m, 量=vol, 均額=amt and round(amt / 1e8, 2), 不符=bad, 有機會=not bad or bool(y_ and y_ >= NEAR and e['類'] == '息' and c in codes)))
    cur = {'資料日': iso(T), '交易日': nd.isoformat(), '即時': days[T]['期'] == '即時', '名單': [r for r in rows if r['除息日'] == nd.isoformat() and not r['不符']], '明日其他': [r for r in rows if r['除息日'] == nd.isoformat() and r['不符']], '候選': [r for r in rows if r['除息日'] > nd.isoformat()]}
    late = T < ymd(today) and trade(today) and now.hour >= 17
    if late: warn.append('今天的收盤資料還沒抓齊，這份名單仍是用 ' + iso(T) + ' 的資料。')
    out['目前'] = cur; rec = [r for r in out['紀錄'] if not (r['除息日'] == cur['交易日'] and r.get('進') is None)]
    out['紀錄'] = rec + [{k: r[k] for k in ('代號', '名稱', '除息日', '出場日', '息', '殖利率', '參考', '契約', '月份', '量')} for r in cur['名單']]
    td = [y for y in sorted(days) if days[y]['ok'] and (y <= T)]; F = lambda c: lambda y: days[y]['f'].get(c, {}) if days.get(y, {}).get('期') else None; TX = lambda y: (days.get(y) or {}).get('x')
    for r in out['紀錄']: settle(r, F(r['代號']), TX, td, trade)
    out['警告'] = warn; out['更新'] = now.strftime('%Y-%m-%d %H:%M'); print('資料日', T, '交易日', nd, '名單', [r['代號'] for r in cur['名單']], '明日其他', [(r['代號'], r['不符']) for r in cur['明日其他']]); [print('  ', r['除息日'], r['代號'], r['名稱'], r['息'], r['殖利率'], r['量'], r['不符'], r['有機會']) for r in cur['候選']]
    keep = sorted(days)[-24:]; hist['日'] = {y: days[y] for y in keep}
    need_f = {e['代號'] for e in ev.values()} | {r['代號'] for r in out['紀錄'] if not r.get('結案')}
    for y in keep[:-13]: [days[y].pop(k, None) for k in ('f', 'x', '期')]
    for y in keep[:-2]:   # 瘦身：舊的日子只留有股期的股票，以及預告中或持有中的股期
        days[y]['s'] = {c: v for c, v in days[y]['s'].items() if c in codes or c in need_f}
        if days[y].get('f') and days[y].get('期') == '官方': days[y]['f'] = {c: v for c, v in days[y]['f'].items() if c in need_f}
    hist['休'] = sorted(hist['休'])[-20:]; os.makedirs(os.path.dirname(HIST), exist_ok=True); json.dump(hist, open(HIST, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
if __name__ == '__main__': main()
