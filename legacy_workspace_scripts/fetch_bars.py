#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fetch 1Y daily bars for every traded instrument + benchmarks via IB Gateway.
Read-only (reqHistoricalData only). Saves data/bars.json.
Uses a separate clientId so the MCP read-only gateway session is untouched.
"""
import json, os, sys, time, threading
from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract

BASE = '/Users/zhuangwenlei/WorkBuddy/2026-12-02-18-14-10'
DS  = json.load(open(os.path.join(BASE, 'data/dataset.json'), encoding='utf-8'))
OUT = os.path.join(BASE, 'data/bars.json')

HK_SET = {'1228','3330','700'}

class App(EWrapper, EClient):
    def __init__(self):
        EClient.__init__(self, self)
        self.bars = {}
        self.done = {}
        self.errors = {}
        self.lock = threading.Lock()

    def historicalData(self, reqId, bar):
        with self.lock:
            self.bars.setdefault(reqId, []).append({
                'date': bar.date, 'open': bar.open, 'high': bar.high,
                'low': bar.low, 'close': bar.close, 'volume': bar.volume,
            })

    def historicalDataEnd(self, reqId, start, end):
        with self.lock:
            self.done[reqId] = 'ok'

    def error(self, *args):
        # signature varies across ibapi versions
        try:
            reqId, code, msg = int(args[0]), int(args[1]), str(args[2])
        except Exception:
            return
        # 2104/2106/2108 = informational market-data/farm messages, not failures
        if code in (2104, 2106, 2108, 2158): return
        with self.lock:
            self.errors.setdefault(reqId, []).append((code, msg))
            if self.done.get(reqId) is None:
                self.done[reqId] = 'error'

app = App()
app.connect('127.0.0.1', 4001, clientId=143)
t = threading.Thread(target=app.run, daemon=True)
t.start()
time.sleep(2.0)
if not app.isConnected():
    print('ERROR: cannot connect to IB Gateway 127.0.0.1:4001'); sys.exit(1)
print('connected, clientId=143')

# build request list from instrument master
reqs = []
for sym, info in DS['instruments'].items():
    if info.get('assetClass') != '股票': continue
    if info.get('secType') not in ('COMMON','ADR','ETF'): continue
    cid = info.get('conId')
    reqs.append({
        'key': sym, 'symbol': sym,
        'conId': int(cid) if cid and str(cid).isdigit() else None,
        'exchange': info.get('exchange') or ('SEHK' if sym in HK_SET else 'SMART'),
        'currency': 'HKD' if sym in HK_SET else 'USD',
    })
# benchmarks: S&P 500 (SPY ETF proxy) and Nasdaq-100 (QQQ ETF, already in list)
reqs.append({'key':'SPY','symbol':'SPY','conId':None,'exchange':'SMART','currency':'USD'})

print('requests:', len(reqs), [r['key'] for r in reqs])

def make_contract(r):
    c = Contract()
    c.symbol = r['symbol']
    c.secType = 'STK'
    c.exchange = r['exchange']
    c.currency = r['currency']
    if r['conId']: c.conId = r['conId']
    return c

results, failures = {}, {}
for i, r in enumerate(reqs, start=1):
    app.reqHistoricalData(i, make_contract(r), '', '1 Y', '1 day',
                          'TRADES', 1, 1, False, [])
    # wait for completion (max 20s each)
    deadline = time.time() + 20
    while time.time() < deadline:
        with app.lock:
            st = app.done.get(i)
        if st: break
        time.sleep(0.15)
    with app.lock:
        data = app.bars.get(i, [])
        errs = app.errors.get(i, [])
        st = app.done.get(i)
    key = r['key']
    if data:
        # keep only statement window
        data = [b for b in data if b['date'] <= '20261201']
        results[key] = {'meta': {'symbol': r['symbol'],'exchange': r['exchange'],
                                 'currency': r['currency'],'conId': r['conId']},
                        'bars': data}
        print(f'  [{i:2d}/{len(reqs)}] {key:6s} {len(data):3d} bars  {data[0]["date"]}~{data[-1]["date"]}  last={data[-1]["close"]}')
    else:
        failures[key] = {'status': st, 'errors': errs}
        print(f'  [{i:2d}/{len(reqs)}] {key:6s} FAILED  {errs[:2]}')
    time.sleep(0.75)   # pacing

app.disconnect()
json.dump({'generated': DS['meta']['generated'], 'source': 'IBKR reqHistoricalData (read-only)',
           'duration': '1 Y', 'barSize': '1 day', 'whatToShow': 'TRADES',
           'data': results, 'failures': failures},
          open(OUT,'w',encoding='utf-8'), ensure_ascii=False, indent=1)
print('\nbars.json written:', os.path.getsize(OUT), 'bytes')
print('symbols ok:', len(results), '| failed:', list(failures))
