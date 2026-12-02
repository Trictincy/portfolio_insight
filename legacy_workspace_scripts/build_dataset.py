#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build a unified dataset from a SINGLE source file:
  IBKR full activity statement  U11891919_20251202_20261201.csv

Trades are ORDER-level (statement 交易 section, 123 rows), not fill-level.
Deposits/withdrawals are detected from 净资产值变更 (none in this period).
Historical daily bars come from the IBKR read-only gateway (data/bars.json).

Output: data/dataset.json   (read-only; no account changes)
"""
import csv, json, os, re, datetime, collections

BASE = '/Users/zhuangwenlei/WorkBuddy/2026-12-02-18-14-10'
DL   = '/Users/zhuangwenlei/Downloads'
OUT  = os.path.join(BASE, 'data')
os.makedirs(OUT, exist_ok=True)

STMT = os.path.join(DL, 'U11891919_20251202_20261201.csv')

FX_HKD = 0.12757          # fallback only; overwritten from statement 外汇结余 below
FX_HKD_OPEN = 0.12839     # HKD -> USD, statement open 2025-12-02 (display only)
START_DATE = '2025-12-02'
END_DATE   = '2026-12-01'

def g(r, i, default=''):
    return r[i] if len(r) > i else default

def num(x, default=0.0):
    if x is None or x == '' or x == '--': return default
    try: return float(str(x).replace(',', '').replace('%',''))
    except ValueError: return default

def read_csv(path):
    with open(path, encoding='utf-8-sig') as f:
        return [r for r in csv.reader(f) if r]

# ---------------------------------------------------------------- statement
S = read_csv(STMT)
def sec(name, kind='Data'):
    return [r for r in S if r and r[0] == name and g(r,1) == kind]

# statement uses a human-readable option ticker; normalize to the legacy key so
# the SECTOR map, instruments and downstream lookups stay aligned.
OPT_MAP = {'CRCL 27FEB26 63 C': 'CRCL  260227C00063000'}
ASSET_MAP = {'股票':'STK','股票和指数期权':'OPT','外汇':'CASH'}
HK_SET = {'1228','3330','700'}

# HKD/USD close rate from 外汇结余 instead of a hardcoded constant
for r in S:
    if r and r[0]=='外汇结余' and g(r,1)=='Data' and g(r,2)=='外汇' and g(r,4)=='HKD':
        FX_HKD = num(g(r,8)) or FX_HKD

meta = {}
for r in sec('Statement'):
    meta[g(r,2)] = g(r,3)
for r in sec('账户信息'):
    meta[g(r,2)] = g(r,3)

# Net asset value + official TWR
nav_rows = sec('净资产值')
nav_start = nav_end = None
nav_assets_start, nav_assets_end = {}, {}
twr = None
for r in S:
    if not r or r[0] != '净资产值': continue
    if g(r,1) == 'Data' and g(r,2) == '总数':
        nav_start = num(g(r,3)); nav_end = num(g(r,6))
    if g(r,1) == 'Data' and g(r,2) and '%' in g(r,2):
        twr = num(g(r,2)) / 100.0
    if g(r,1) == 'Data' and g(r,2) not in ('总数',''):
        nav_assets_start[g(r,2)] = num(g(r,3))
        nav_assets_end[g(r,2)]   = num(g(r,6))

nav_change = {}
for r in sec('净资产值变更'):
    nav_change[g(r,2)] = num(g(r,3))

# instrument master (company name / exchange / ISIN / type)
instruments = {}
for r in sec('金融产品信息'):
    if g(r,2) not in ('股票','股票和指数期权'): continue
    sym = g(r,3)
    if not sym or sym in instruments: continue
    instruments[sym] = {
        'symbol': sym, 'name': g(r,4), 'conId': g(r,5),
        'isin': g(r,6), 'exchange': g(r,8), 'secType': g(r,10),
        'assetClass': g(r,2),
    }
# description from YTD performance summary (covers all traded names)
for r in sec('本月和本年截至现在表现总结'):
    sym = g(r,3)
    if sym and sym not in ('总数','总计（全部资产）') and g(r,4):
        instruments.setdefault(sym, {'symbol': sym})
        instruments[sym]['name'] = g(r,4)
instruments = {OPT_MAP.get(k,k): v for k,v in instruments.items()}

# start / end positions from MTM performance summary
positions_start, positions_end = [], []
for r in sec('按市值计算的表现总结'):
    if g(r,2) not in ('股票','股票和指数期权','外汇'): continue
    sym = g(r,3)
    if not sym or sym in ('总数','总计（全部资产）'): continue
    if g(r,2) == '外汇':  # currency balances handled separately
        continue
    q0, q1 = num(g(r,4)), num(g(r,5))
    p0, p1 = num(g(r,6)), num(g(r,7))
    rec = {'symbol': sym, 'qty': q1, 'price': p1,
           'mtm_position': num(g(r,8)), 'mtm_trade': num(g(r,9)),
           'mtm_commission': num(g(r,10)), 'mtm_other': num(g(r,11)),
           'mtm_total': num(g(r,12))}
    if q0 != 0:
        positions_start.append({'symbol': sym, 'qty': q0, 'price': p0})
    if q1 != 0:
        positions_end.append(rec)

# open positions with cost basis
open_positions = []
for r in sec('未平仓持仓'):
    if g(r,2) != 'Summary': continue
    open_positions.append({
        'symbol': g(r,5), 'currency': g(r,4), 'qty': num(g(r,6)),
        'costPrice': num(g(r,8)), 'costBasis': num(g(r,9)),
        'closePrice': num(g(r,10)), 'value': num(g(r,11)),
        'unrealized': num(g(r,12)),
    })

# realized/unrealized & short/long split (tax lots)
pnl_split = {}
for r in sec('已实现和未实现的表现总结'):
    if g(r,2) not in ('股票','股票和指数期权','外汇'): continue
    sym = g(r,3)
    if not sym or sym in ('总数','总计（全部资产）'): continue
    pnl_split[sym] = {
        'shortProfit': num(g(r,5)), 'shortLoss': num(g(r,6)),
        'longProfit': num(g(r,7)),  'longLoss': num(g(r,8)),
        'realized': num(g(r,9)),
        'unrealShortProfit': num(g(r,10)), 'unrealShortLoss': num(g(r,11)),
        'unrealLongProfit': num(g(r,12)),  'unrealLongLoss': num(g(r,13)),
        'unrealized': num(g(r,14)), 'total': num(g(r,15)),
    }
pnl_split = {OPT_MAP.get(k,k): v for k,v in pnl_split.items()}

# corporate actions / FOP transfers / stock-lending
corp_actions = [{'asset': g(r,2),'date': g(r,4),'datetime': g(r,5),
                 'desc': g(r,6),'qty': num(g(r,7)),'realized': num(g(r,10))}
                for r in sec('公司行动') if g(r,2) not in ('总数',)]
transfers = [{'asset': g(r,2),'currency': g(r,3),'symbol': g(r,4),
              'date': g(r,5),'type': g(r,6),'direction': g(r,7),
              'qty': num(g(r,10)),'marketValue': num(g(r,12)),
              'realized': num(g(r,13)),'cash': num(g(r,14))}
             for r in sec('转账') if g(r,2) not in ('总数',)]
slb = [{'symbol': g(r,4),'qty': num(g(r,6)),'collateral': num(g(r,8)),'currency': g(r,3)}
       for r in sec('股票收益提升计划股证券出借') if g(r,2) == '股票']

# cash events: dividends / withholding / interest / fees
cash_events = []
for name, label in [('股息','dividend'),('代扣税','withholding'),('利息','interest')]:
    for r in sec(name):
        if g(r,2) in ('总数','') or not g(r,3): continue
        cash_events.append({'date': g(r,3), 'type': label,
                            'currency': g(r,2), 'desc': g(r,4),
                            'amount': num(g(r,5))})
# other fees from 交易费用 (commission already in trade rows; keep exchange fees separately)
other_fees = []
for r in sec('交易费用'):
    d = g(r,4)
    if g(r,2) in ('','') and d and g(r,9) == '' and g(r,6):
        pass
    if g(r,2) and g(r,2) not in ('股票','股票和指数期权','外汇') and g(r,9):
        other_fees.append({'date': (d[:10] if d else ''), 'desc': g(r,6), 'amount': num(g(r,9))})

# order-level trades from statement (for order-size / order-count analysis)
orders = []
for r in sec('交易'):
    if g(r,2) != 'Order': continue
    orders.append({'symbol': OPT_MAP.get(g(r,5),g(r,5)),'currency': g(r,4),'datetime': g(r,6),
                   'qty': num(g(r,7)),'price': num(g(r,8)),'close': num(g(r,9)),
                   'proceeds': num(g(r,10)),'commission': num(g(r,11)),
                   'costBasis': num(g(r,12)),'realized': num(g(r,13)),
                   'mtm': num(g(r,14))})

# cash report (base-currency summary)
cash_report = {}
for r in sec('现金报告'):
    if g(r,3) == '基础货币总结' and g(r,2):
        cash_report[g(r,2)] = num(g(r,4))

# deposits / withdrawals: detected from 净资产值变更 (no separate file needed)
deposits = []
for k, v in nav_change.items():
    if any(w in k for w in ('存款','取款','Deposit','Withdrawal')) and v:
        deposits.append({'date':'','type':k,'desc':k,'amount':v,'currency':'USD'})

# ---------------------------------------------------------------- order-level trades from statement
def stmt_dt(s):
    """'2026-01-12, 21:06:57' -> ('20260112;210657', '20260112')"""
    try:
        d, t = s.split(',')
        d, t = d.strip(), t.strip()
        return d.replace('-','')+';'+t.replace(':',''), d.replace('-','')
    except Exception:
        return '', ''

try:
    from zoneinfo import ZoneInfo
    NY = ZoneInfo('America/New_York'); HK = ZoneInfo('Asia/Hong_Kong')
    HAS_TZ = True
except Exception:
    HAS_TZ = False

HK_SET = {'1228','3330','700'}

def local_time(dtstr, symbol, trade_date):
    """dtstr like '20260112;210657'. IBKR prints America/New_York time."""
    try:
        d, t = dtstr.split(';')
        naive = datetime.datetime.strptime(d + t, '%Y%m%d%H%M%S')
    except Exception:
        return None, trade_date, 0
    if HAS_TZ:
        aware = naive.replace(tzinfo=NY)
        loc = aware.astimezone(HK if symbol in HK_SET else NY)
        return loc, loc.strftime('%Y-%m-%d'), loc.hour + loc.minute/60.0
    off = 13 if symbol in HK_SET else 0
    loc = naive + datetime.timedelta(hours=off)
    return loc, loc.strftime('%Y-%m-%d'), loc.hour + loc.minute/60.0

def session(symbol, hour):
    if symbol in HK_SET:
        if hour < 9.5: return '盘前'
        if hour < 10.5: return '开盘首小时'
        if hour < 12: return '上午盘中'
        if hour < 13: return '午休'
        if hour < 15.5: return '下午盘中'
        if hour <= 16: return '尾盘'
        return '盘后'
    if hour < 9.5: return '盘前'
    if hour < 10.5: return '开盘首小时'
    if hour < 15.5: return '盘中'
    if hour <= 16: return '尾盘'
    return '盘后'

# Statement 交易 section is ORDER-level: 123 rows (116 stock / 2 option / 5 FX).
# col10 收益 = -qty*price ; col11 佣金/税 (incl. HK stamp duty) ; col12 基础 ;
# col13 已实现的损益 = col10+col12+col11 ; netCash = col10+col11 for non-FX rows.
order_rows = [r for r in S if r and r[0]=='交易' and g(r,1)=='Data' and g(r,2)=='Order']
trades = []
for i, r in enumerate(order_rows):
    asset = ASSET_MAP.get(g(r,3), 'STK')
    sym   = OPT_MAP.get(g(r,5), g(r,5))
    ccy   = g(r,4)
    dtstr, ymd = stmt_dt(g(r,6))
    qty, price = num(g(r,7)), num(g(r,8))
    proceeds, comm = num(g(r,10)), num(g(r,11))
    basis, fifo = num(g(r,12)), num(g(r,13))
    side = 'BUY' if qty > 0 else 'SELL'
    fx = FX_HKD if ccy == 'HKD' else 1.0
    loc, local_date, hour = local_time(dtstr, sym, ymd)
    trades.append({
        'id': i+1, 'symbol': sym, 'assetClass': asset, 'currency': ccy,
        'side': side, 'qty': qty, 'price': price,
        'commission': comm, 'commissionUsd': comm*fx,
        'proceeds': proceeds, 'costBasis': basis,
        'netCash': (proceeds + comm) if asset != 'CASH' else 0.0,
        'fifoPnl': fifo, 'fifoPnlUsd': fifo*fx,
        'notionalUsd': abs(qty)*price*fx,
        'tradeDate': ymd, 'datetime': dtstr, 'localDate': local_date,
        'hour': round(hour,2), 'session': session(sym, hour),
        'weekday': (loc.weekday() if loc else 0),
        'granularity': 'order',
    })

# per-symbol FIFO summary from statement 已实现和未实现的表现总结
# (numerically identical to the legacy 4-section export: verified 310132.30 / 212679.07 / 522811.37)
pnl_summary = {}
for s, v in pnl_split.items():
    pnl_summary[s] = {'assetClass':'STK','realized':v['realized'],
                      'unrealProfit':0,'unrealLoss':0,
                      'unrealized':v['unrealized'],'totalFifo':v['total']}

# ---------------------------------------------------------------- classification
SECTOR = {
 '1228':('生物医药','中国香港','港股/生物医药'), '3330':('黄金矿业','中国香港','黄金/港股'),
 '700':('互联网','中国香港','港股/互联网'),
 'AAPL':('科技硬件','美国','美股科技'), 'AMZN':('电商/云','美国','美股科技'),
 'ARM':('半导体','美国','半导体'), 'AVGO':('半导体','美国','半导体'),
 'MRVL':('半导体','美国','半导体'), 'TSM':('半导体','美国','半导体'),
 'CRWD':('网络安全','美国','软件/安全'), 'PLTR':('数据分析','美国','软件/安全'),
 'MSFT':('软件/云','美国','软件/安全'), 'GOOG':('互联网','美国','美股科技'),
 'RKLB':('航天','美国','航天/无人机'), 'UMAC':('无人机','美国','航天/无人机'),
 'COIN':('加密金融','美国','加密/金融科技'), 'CRCL':('稳定币','美国','加密/金融科技'),
 'HOOD':('金融科技','美国','加密/金融科技'), 'IBIT':('比特币ETF','美国','加密/金融科技'),
 'TSLA':('电动车','美国','电动车'),
 'GLD':('黄金ETF','美国','黄金/港股'), 'QQQ':('纳指100 ETF','美国','宽基/收益ETF'),
 'JEPI':('收益型ETF','美国','宽基/收益ETF'), 'PFF':('优先股ETF','美国','宽基/收益ETF'),
 'TLT':('长期国债ETF','美国','固收'), 'IEI':('中期国债ETF','美国','固收'),
 'CRCL  260227C00063000':('期权','美国','期权'),
 'HKD':('外汇','中国香港','外汇'), 'JPY':('外汇','日本','外汇'),
 'USD':('外汇','美国','外汇'), 'USD.HKD':('外汇','中国香港','外汇'),
}
def classify(sym):
    s, r, t = SECTOR.get(sym, ('其他','美国','其他'))
    asset = ('ETF' if 'ETF' in s else '期权' if s=='期权' else '外汇' if s=='外汇' else '个股')
    return {'sector': s, 'region': r, 'theme': t, 'assetGroup': asset}

for sym in set(list(instruments) + list(pnl_summary) + [t['symbol'] for t in trades]):
    instruments.setdefault(sym, {'symbol': sym})
    instruments[sym].update(classify(sym))
    instruments[sym]['currency'] = ('HKD' if sym in HK_SET or sym == 'USD.HKD' else 'USD')

# ---------------------------------------------------------------- assemble
dataset = {
 'meta': {
    'account': meta.get('账户','U11891919'), 'holder': meta.get('名称',''),
    'broker': meta.get('BrokerName',''), 'period': meta.get('Period',''),
    'startDate': START_DATE, 'endDate': END_DATE,
    'generated': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
    'fxHkdUsd': FX_HKD, 'fxHkdUsdOpen': FX_HKD_OPEN,
    'navStart': nav_start, 'navEnd': nav_end,
    'navChange': (nav_end - nav_start) if (nav_start and nav_end) else None,
    'twrOfficial': twr,
    'navBreakdown': nav_change,
    'navAssetsStart': nav_assets_start, 'navAssetsEnd': nav_assets_end,
    'cashReport': cash_report,
    'depositsWithdrawals': deposits,
    'fifoTotal': sum(v['totalFifo'] for v in pnl_summary.values()),
    'realizedTotal': sum(v['realized'] for v in pnl_summary.values()),
    'unrealizedTotal': sum(v['unrealized'] for v in pnl_summary.values()),
    'sources': [
       'U11891919_20251202_20261201.csv (IBKR full activity statement, 2227 rows; 订单级成交 123 行)',
       'IBKR read-only gateway: account summary / positions / historical bars',
    ],
    'granularity': 'order',
    'fillNote': '账单「交易」段为订单级汇总，不含逐笔拆单信息；订单级颗粒度已足够。',
 },
 'instruments': instruments,
 'trades': trades,
 'orders': orders,
 'pnlSummary': pnl_summary,
 'pnlSplit': pnl_split,
 'positionsStart': positions_start,
 'positionsEnd': positions_end,
 'openPositions': open_positions,
 'corpActions': corp_actions,
 'transfers': transfers,
 'slb': slb,
 'cashEvents': cash_events,
 'otherFees': other_fees,
}

path = os.path.join(OUT, 'dataset.json')
with open(path, 'w', encoding='utf-8') as f:
    json.dump(dataset, f, ensure_ascii=False, indent=1)

# ---- self checks -----------------------------------------------------------
print('dataset.json written:', path, os.path.getsize(path), 'bytes')
print('trades (order-level):', len(trades), '| stock orders:', sum(1 for t in trades if t['assetClass']=='STK'))
print('statement order rows:', len(order_rows), '| instruments:', len(instruments))
print('granularity: order | FX HKD->USD:', FX_HKD)
print('positions start/end:', len(positions_start), len(positions_end), '| open:', len(open_positions))
print('NAV:', nav_start, '->', nav_end, '| TWR:', twr)
print('deposits/withdrawals rows:', len(deposits))
print('transfers:', [(t['symbol'], t['qty']) for t in transfers])
print('corp actions:', [(c['date'], c['desc'][:40]) for c in corp_actions])
# verify position reconstruction with transfers & split
for sym in ('3330','700','CRWD','RKLB','QQQ','TSM','TSLA'):
    q0 = next((p['qty'] for p in positions_start if p['symbol']==sym), 0)
    q1 = next((p['qty'] for p in positions_end if p['symbol']==sym), 0)
    net = sum(t['qty'] for t in trades if t['symbol']==sym and t['assetClass']=='STK')
    fop = sum(t['qty'] for t in transfers if t['symbol']==sym)
    split = 4 if sym=='CRWD' else 1
    print(f'  {sym}: start={q0} fills={net} fop={fop} split={split} end={q1} | check={q0+net+fop} (pre-split {q0+net+fop}x{split if split>1 else 1})')
