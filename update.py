# -*- coding: utf-8 -*-
"""X3 明日放空名單。只用證交所、櫃買中心、期交所公開資料，不需要金鑰。
python update.py            更新今天
python update.py 20261223   以指定日當「今天」重算（測試用，不寫檔）"""
import sys, os, re, io, json, time, datetime as dt
import requests
from concurrent.futures import ThreadPoolExecutor
H = os.path.dirname(os.path.abspath(__file__)); HIST = os.path.join(H, 'data', 'hist.json'); OUT = os.path.join(H, 'data', 'x3.json')
TW = dt.timezone(dt.timedelta(hours=8)); S = requests.Session(); S.headers['User-Agent'] = 'Mozilla/5.0'
CLOUD = bool(os.environ.get('GITHUB_ACTIONS'))
PARTS = ('價_市', '價_櫃', '投信_市', '投信_櫃', '當沖_市', '當沖_櫃', '股期')

def get(url, **k):
    for i in range(3):
        try:
            time.sleep(1.5); r = S.post(url, timeout=40, **k) if 'data' in k else S.get(url, timeout=40); r.raise_for_status(); return r
        except requests.RequestException as e: err = e; time.sleep(5 * (i + 1))
    print('連線失敗', url.split('?')[0], type(err).__name__); return None
def js(url):
    r = get(url)
    try: return r.json() if r is not None else {}
    except ValueError: return {}
def num(s):
    try: return float(re.sub(r'<[^>]+>|,|\s|\+', '', str(s)))
    except ValueError: return None
def table(j, ymd, n):
    """只收日期相符、筆數夠多的表"""
    if str(j.get('date', '')).replace('/', '') not in (ymd, ''): return []
    for t in j.get('tables') or [j]:
        if len(t.get('data') or []) >= n and re.search('代號', ''.join(t.get('fields') or [])): return t['data']
    return []

def mis(ymd, codes, stl):
    """期交所即時報價站的日盤收盤行情：{代號: [量,開,高,低,收]}，下午就有。它的量不含價差單，要加回價差單量才等於官方日檔（2026-12-29 核對 250 檔，價格全同；CCF、CDF 另含盤後量）。"""
    def q(st):
        for i in range(3):
            try:
                time.sleep(1.5); r = S.post('https://mis.taifex.com.tw/futures/api/getQuoteList', json={'MarketType': '0', 'SymbolType': st, 'KindID': '4', 'CID': '', 'ExpireMonth': '', 'RowSize': '全部', 'PageNo': '', 'SortColumn': '', 'AscDesc': 'A'}, timeout=40); r.raise_for_status(); return r.json()['RtData']['QuoteList'] or []
            except (requests.RequestException, ValueError, KeyError, TypeError) as e: err = e; time.sleep(5 * (i + 1))
        print('即時報價失敗', st, type(err).__name__); return []
    A, B = q('F'), q('FS'); inv = {k: c for c, k in codes.items()}
    if len(A) < 800 or len(B) < 300 or any(x.get('CDate') != ymd for x in A): print('即時報價不能用', len(A), len(B), {x.get('CDate') for x in A}); return {}
    def month(s): y = int(ymd[:4]) // 10 * 10 + int(s[1]); return (y + 10 if y < int(ymd[:4]) else y) * 100 + ord(s[0]) - 64
    F, sp = {}, {}
    for x in B:
        m = re.fullmatch(r'([A-Z]{2}F)([A-L]\d)/([A-L]\d)-F', x['SymbolID'])
        if m:
            for k in m.groups()[1:]: sp[m[1], k] = sp.get((m[1], k), 0) + (num(x['CTotalVolume']) or 0)
    for x in A:
        m = re.fullmatch(r'([A-Z]{2}F)([A-L]\d)-F', x['SymbolID'])
        if not m or m[1] not in inv or stl and month(m[2]) == int(ymd[:6]): continue
        if m[1] not in F or month(m[2]) < F[m[1]][0]: F[m[1]] = [month(m[2]), (num(x['CTotalVolume']) or 0) + sp.get((m[1], m[2]), 0), *[num(x[k]) or None for k in ('COpenPrice', 'CHighPrice', 'CLowPrice', 'CLastPrice')]]
    if len(F) < 100 or sum(v[1] for v in F.values()) < 10000: print('即時報價筆數或成交量太少', len(F)); return {}
    return {inv[k]: v[1:] for k, v in F.items()}
def fut(day): return '股期' in day['ok'] or bool(day.get('快'))   # 有官方日檔，或當天先用即時報價
def check(quick, day):
    """官方日檔出來後，核對昨晚用的即時報價"""
    k = [c for c in quick if c in day['f'] and quick[c][1] and quick[c][4]]
    return {'檔數': len(k), '價格不同': [c for c in k if quick[c][1:] != day['f'][c][1:]], '量判定不同': [c for c in quick if c in day['f'] and (quick[c][0] >= 100) != ((day['f'][c][0] or 0) >= 100)]}

def exref(ymd):
    """當天除權息參考價"""
    s = f'{ymd[:4]}/{ymd[4:6]}/{ymd[6:]}'; o = {}
    for u in (f'https://www.twse.com.tw/rwd/zh/exRight/TWT49U?startDate={ymd}&endDate={ymd}&response=json', f'https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ?startDate={s}&endDate={s}&response=json'):
        j = js(u)
        for t in j.get('tables') or [j]:
            for r in t.get('data') or []: o[r[1].strip()] = (num(r[3]), num(r[4]))
    return o

def fetch(ymd, day, codes, hol):
    """day：{'ok': [...], 's': {代號: {n,o,h,l,c,v,r,t,d}}, 'f': {代號: [量,開,高,低,收]}}；只補還缺的部分"""
    s = f'{ymd[:4]}/{ymd[4:6]}/{ymd[6:]}'; q = day['s']; ok = set(day['ok']); stl = settle(dt.datetime.strptime(ymd, '%Y%m%d').date(), hol)
    def put(code, **k):
        if code in codes: q.setdefault(code, {}).update(k)
    if '價_市' not in ok:
        j = js(f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={ymd}&type=ALLBUT0999&response=json'); d = table(j, ymd, 800)
        if not d: day['無資料'] = bool(j.get('stat')); return False   # 網站有回應但沒有資料，和連線失敗分開
        ex = exref(ymd)
        for r in d:
            c, cl = r[0].strip(), num(r[8]); sg = re.sub('<[^>]+>', '', r[9]).strip(); ch = num(r[10]); prev = None
            if cl is None: continue
            if c in ex and ex[c][1]: prev = ex[c][1]
            elif sg in ('+', '-', '') and ch is not None: prev = cl - ch * (-1 if sg == '-' else 1)
            put(c, n=r[1].strip(), o=num(r[5]), h=num(r[6]), l=num(r[7]), c=cl, v=num(r[2]), r=cl / prev if prev else None)
        ok.add('價_市'); day['ex'] = {k: v for k, v in ex.items() if k in codes}
    def tpex():
        if '價_櫃' not in ok:
            d = table(js(f'https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date={s}&type=EW&response=json'), ymd, 500)
            for r in d:
                c, cl, ch = r[0].strip(), num(r[2]), num(r[3]); e = day.get('ex', {}).get(c)
                if cl is None: continue
                prev = e[1] if e and e[1] else cl - ch if ch is not None else None; put(c, n=r[1].strip(), o=num(r[4]), h=num(r[5]), l=num(r[6]), c=cl, v=num(r[7]), r=cl / prev if prev else None)
            if d: ok.add('價_櫃')
    def rest(m):
        for k, u, i, n in (('投信_市', f'https://www.twse.com.tw/rwd/zh/fund/T86?date={ymd}&selectType=ALLBUT0999&response=json', 10, 500), ('投信_櫃', f'https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&date={s}&response=json', 13, 300)):
            if k[-1] == m and k not in ok:
                d = table(js(u), ymd, n)
                for r in d: put(r[0].strip(), t=num(r[i]))
                if d: ok.add(k)
        for k, u in (('當沖_市', f'https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U?date={ymd}&selectType=All&response=json'), ('當沖_櫃', f'https://www.tpex.org.tw/www/zh-tw/intraday/stat?date={s}&type=Daily&response=json')):
            if k[-1] == m and k not in ok:
                d = [r for r in table(js(u), ymd, 300) if len(r) >= 6]
                if sum(num(r[3]) or 0 for r in d) > 0:
                    for r in d: put(r[0].strip(), d=num(r[3]))
                    ok.add(k)
    def taifex():
        if '股期' not in ok:
            F = {}; rows = [(x['Contract'], x['ContractMonth(Week)'].strip(), x['Volume'], x['Open'], x['High'], x['Low'], x['Last']) for x in taifex_latest() if x['Date'] == ymd and x['TradingSession'] == '一般']
            if not rows and not CLOUD:   # 官方 API 只有最新一天；更早的日子用網站下載（期交所網站不接受雲端主機，只在自己電腦用）
                r = get('https://www.taifex.com.tw/cht/3/futDataDown', data=dict(down_type='1', commodity_id='all', queryStartDate=s, queryEndDate=s))
                x_ = [l.split(',') for l in (r.content.decode('cp950', 'ignore').splitlines()[1:] if r is not None else [])]
                rows = [(x[1], x[2].strip(), x[9], x[3], x[4], x[5], x[6]) for x in x_ if len(x) >= 18 and x[0].replace('/', '') == ymd and x[17].strip() == '一般']
            for k, m, v, *p in rows:
                if not re.fullmatch(r'\d{6}', m) or stl and m == ymd[:6]: continue   # 結算日看次月契約
                if k not in F or m < F[k][0]: F[k] = [m, num(v) or 0, *map(num, p)]
            if F.get('TX') and F['TX'][1] > 1000:
                old = day['f'] if day.pop('快', None) else None; day['f'] = {c: F[k][1:] for c, k in codes.items() if k in F}; ok.add('股期')
                if old: day['核對'] = check(old, day); print('即時報價核對', ymd, day['核對'])
            elif not day.get('快') and ymd == dt.datetime.now(TW).strftime('%Y%m%d') and dt.datetime.now(TW).hour >= 14:
                f = mis(ymd, codes, stl)
                if f: day['f'], day['快'] = f, True; print('股期先用即時報價', len(f), '檔')
    with ThreadPoolExecutor(3) as ex_: [f.result() for f in (ex_.submit(lambda: (tpex(), rest('櫃'))), ex_.submit(rest, '市'), ex_.submit(taifex))]   # 同一網站依序，不同網站同時
    day['ok'] = [p for p in PARTS if p in ok]; return True

def taifex_latest(c={}):
    if 'd' not in c: c['d'] = js('https://openapi.taifex.com.tw/v1/DailyMarketReportFut') or []; print('期交所 API 最新日', {x['Date'] for x in c['d']})
    return c['d']
def stock_futures():
    """{證券代號: 契約代碼}，只收標準型 2,000 股。同一檔有標準型和小型時，API 沒標示，代碼在前的是標準型（2026-12-28 和期交所網站的股數欄核對 250 檔全部相符）"""
    return {x['StockCode']: x['Contract'] for x in sorted(js('https://openapi.taifex.com.tw/v1/SSFLists') or [], key=lambda x: x['Contract'], reverse=True) if re.fullmatch(r'[A-Z]{2}F', x['Contract']) and re.fullmatch(r'[1-9]\d{3}', x['StockCode']) and '普通股' in x['Type']}
def holidays():
    y = dt.datetime.now(TW).year; d = [r for i in (y, y + 1) for r in js(f'https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?date={i}&response=json').get('data') or []]
    if not any(r[0][:4] == str(y) for r in d): raise SystemExit('抓不到今年的假日表')
    return {r[0] for r in d if not re.search('開始交易|最後交易', r[1])}
def next_day(d, hol):
    d += dt.timedelta(1)
    while d.weekday() > 4 or d.isoformat() in hol: d += dt.timedelta(1)
    return d
def settle(d, hol):
    """d 是否為該月結算日（第三個星期三，遇假日順延）"""
    f = d.replace(day=1); w = f + dt.timedelta((2 - f.weekday()) % 7 + 14)
    while w.isoformat() in hol: w = next_day(w, hol)
    return d == w
def tick(p): return .01 if p < 10 else .05 if p < 50 else .1 if p < 100 else .5 if p < 500 else 1 if p < 1000 else 5

def ready(hist, ymd):
    """當天股價齊、前 4 天全部齊，才能算名單"""
    ds = sorted(k for k in hist if k <= ymd)[-5:]; P = {'價_市', '價_櫃'}
    return len(ds) == 5 and P <= set(hist[ymd]['ok']) and all(P <= set(hist[d]['ok']) and fut(hist[d]) for d in ds[:-1])
def pick(hist, ymd):
    """回傳 (符合六條的股票, 每關剩餘檔數)。資料未公布的條件值為 None＝待公布。"""
    ds = sorted(k for k in hist if k <= ymd)[-5:]; T = hist[ymd]; n = [0] * 7; L = []
    nof = not fut(T)   # 當天股期量還拿不到：先用前 4 天的量代替
    for c, x in T['s'].items():
        if any(x.get(k) is None for k in 'ohlcv') or x['c'] < 10 or x['v'] <= 0: continue
        fv = [(hist[d]['f'].get(c) or [0])[0] for d in (ds[:-1] if nof else ds)]
        if sum(fv) / len(fv) < 100 or not nof and fv[-1] < 100: continue
        r5 = 1.
        for d in ds: r5 *= (hist[d]['s'].get(c) or {}).get('r') or 1.
        a = (x['c'] / x['o'] - 1) * 100; pos = (x['c'] - x['l']) / (x['h'] - x['l']) if x['h'] > x['l'] else 0; tk = tick(x['c']) / x['c'] * 100; dr = None if x.get('d') is None else x['d'] / x['v'] * 100
        tr = x.get('t')
        if tr is None and all(p in T['ok'] for p in ('投信_市', '投信_櫃')): tr = 0   # 名單沒列＝沒有法人買賣
        if dr is None and all(p in T['ok'] for p in ('當沖_市', '當沖_櫃')): dr = 0
        cond = [True, a >= 1, r5 >= 1 - 1e-9, tk <= .2 + 1e-9, tr is None or tr <= 0, dr is None or dr >= 30, pos >= .7]
        for i, k in enumerate(cond):
            if not k: break
            n[i] += 1
        else: L.append(dict(代號=c, 名稱=x['n'], 收盤=x['c'], 盤中漲幅=round(a, 2), 五日漲幅=round((r5 - 1) * 100, 1), 收盤位置=round(pos, 2), 當沖比=None if dr is None else round(dr, 1), 投信張=None if tr is None else round(tr / 1000), 一檔=round(tk, 3), 股期量=None if nof else int(fv[-1]), 五日均量=int(sum(fv) / len(fv)), _a=a))
    L.sort(key=lambda z: -z.pop('_a')); return L, n

def settle_results(rec, hist):
    """補上已經過完的名單結果：08:45 開→13:45 收；收盤鎖漲停則用隔天開盤。"""
    ds = sorted(hist)
    for r in rec:
        d = r['交易日'].replace('-', '')
        if d not in hist or not fut(hist[d]): continue
        if r.pop('即時', None) and '股期' in hist[d]['ok']:   # 昨晚用即時報價算的，官方日檔出來後重算一次
            for s in r['名單']: [s.pop(k, None) for k in ('進', '出', '結果', '備註')]
        if hist[d].get('快'): r['即時'] = True
        for s in r['名單']:
            if s.get('結果') is not None or s.get('備註') == '開盤跌停，不進場': continue
            f = hist[d]['f'].get(s['代號'])
            if not f or not f[1] or not f[2] or not f[4]: s['備註'] = '沒有成交'; continue
            o, c = f[1], f[4]; ref = s['收盤']; e = (hist[d].get('ex') or {}).get(s['代號'])
            if e and e[1]: ref = e[1]
            if o / ref - 1 <= -.095: s['備註'] = '開盤跌停，不進場'; continue
            if c >= f[2] and c / ref - 1 >= .09:
                nx = [k for k in ds if k > d and fut(hist[k])]; g = nx and hist[nx[0]]['f'].get(s['代號'])
                if not g or not g[1]: s['備註'] = '鎖漲停，待隔日回補'; continue
                c = g[1]; s['備註'] = '鎖漲停，隔日開盤回補'
            s['進'], s['出'] = o, c; s['結果'] = round((1 - c / o) * 100 - .004 - 40 / (o * 2000) * 100 - tick(o) / o * 100, 2)
        v = [s['結果'] for s in r['名單'] if s.get('結果') is not None]; r['平均'] = round(sum(v) / len(v), 2) if v else None

def main():
    test = sys.argv[1] if len(sys.argv) > 1 else None; now = dt.datetime.now(TW); today = dt.datetime.strptime(test, '%Y%m%d').date() if test else now.date()
    hp = os.path.join(H, 'data', 'hist_test.json') if test else HIST; hist = json.load(open(hp, encoding='utf-8')) if os.path.exists(hp) else {}; out = json.load(open(OUT, encoding='utf-8')) if os.path.exists(OUT) else {'紀錄': []}
    if not test and out.get('目前', {}).get('資料日') == today.isoformat() and out['目前']['狀態'] in ('確定', '休息') and not out['目前'].get('缺'): print('今天已更新完成'); return
    hol, codes = holidays(), stock_futures()
    if len(codes) < 100: raise SystemExit('抓不到股期標的清單')
    d, need, closed = today, [], set()
    while len(need) < 6:
        if d.weekday() < 5 and d.isoformat() not in hol: need.append(d.strftime('%Y%m%d'))
        d -= dt.timedelta(1)
        if (today - d).days > 25: break
    for y in sorted(need):
        day = hist.get(y) or {'ok': [], 's': {}, 'f': {}}
        if len(day['ok']) < len(PARTS):
            if fetch(y, day, codes, hol): hist[y] = day; print(y, '已有', day['ok'])
            else:
                print(y, '沒有收盤資料'); (y < today.strftime('%Y%m%d') or now.hour >= 18) and day.get('無資料') and closed.add(y)
    full = [k for k in hist if k <= today.strftime('%Y%m%d') and ready(hist, k)]
    if not full: raise SystemExit(f"沒有任何一天的資料足夠算名單：{ {k: v['ok'] for k, v in hist.items()} }")
    ymd = max(full); miss = [p for p in PARTS if p not in hist[ymd]['ok'] and not (p == '股期' and hist[ymd].get('快'))]; T = dt.datetime.strptime(ymd, '%Y%m%d').date(); nd = next_day(T, hol)
    while nd.strftime('%Y%m%d') in closed: nd = next_day(nd, hol)   # 臨時休市（例如颱風）：往後順延
    L, n = pick(hist, ymd); st = settle(nd, hol); state = '休息' if st else '暫定' if miss else '確定'
    if state:
        cur = {'資料日': T.isoformat(), '交易日': nd.isoformat(), '狀態': state, '缺': sorted({'股期量' if p == '股期' else p[:2] for p in miss}), '名單': [] if st else [dict(z) for z in L[:5]], '候補': [] if st else L[5:], '關卡': n, '結算日': st, '即時': bool(hist[ymd].get('快'))}
        out['目前'] = cur; rec = [r for r in out['紀錄'] if r['交易日'] != cur['交易日']]
        if state == '確定': rec.append({'資料日': cur['資料日'], '交易日': cur['交易日'], '名單': [dict(z) for z in L[:5]]})
        out['紀錄'] = sorted(rec, key=lambda r: r['交易日'])
    settle_results(out['紀錄'], hist); ck = [k for k in sorted(hist) if hist[k].get('核對')]; ck and out.update(核對={'日': ck[-1], **hist[ck[-1]]['核對']}); out['更新'] = now.strftime('%Y-%m-%d %H:%M')
    print('資料日', ymd, '交易日', nd, '狀態', state, '缺', miss, '關卡', n); [print('  ', z) for z in L]
    if test: json.dump(hist, open(os.path.join(H, 'data', 'hist_test.json'), 'w', encoding='utf-8'), ensure_ascii=False); return
    hist = {k: hist[k] for k in sorted(hist)[-12:]}
    json.dump(hist, open(HIST, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
if __name__ == '__main__': main()
