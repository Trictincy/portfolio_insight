#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fetch daily bars for every traded instrument + benchmarks from IB Gateway.

Read-only (reqHistoricalData only). The request window is derived entirely from
the statement period, so 3-month, 12-month and multi-year statements all work.
Run via pipeline.py, or:  python3 fetch_bars.py --config <config.json>
"""
import argparse, datetime, json, math, os, sys, threading, time

from common import load_config, data_path, log

try:
    from ibapi.client import EClient
    from ibapi.wrapper import EWrapper
    from ibapi.contract import Contract
except ImportError:
    EClient = EWrapper = Contract = None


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
        try:
            reqId, code, msg = int(args[0]), int(args[1]), str(args[2])
        except Exception:
            return
        if code in (2104, 2106, 2108, 2158):  # informational farm messages
            return
        with self.lock:
            self.errors.setdefault(reqId, []).append((code, msg))
            if self.done.get(reqId) is None:
                self.done[reqId] = 'error'


def make_contract(r):
    c = Contract()
    c.symbol = r['symbol']
    c.secType = 'STK'
    c.exchange = r['exchange']
    c.currency = r['currency']
    if r.get('conId'):
        c.conId = r['conId']
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config')
    cfg = load_config(ap.parse_args().config)
    if EClient is None:
        raise SystemExit('ERROR: ibapi is not installed. Run: python3 -m pip install --user ibapi')

    DS = json.load(open(data_path(cfg, 'dataset.json'), encoding='utf-8'))
    start = datetime.date.fromisoformat(DS['meta']['startDate'])
    end = datetime.date.fromisoformat(DS['meta']['endDate'])
    today = datetime.date.today()

    PRE_DAYS, POST_DAYS = 20, 45   # pre-window for opening prices, post for 20d forward tests
    qend = min(end + datetime.timedelta(days=POST_DAYS), today)
    lo = (start - datetime.timedelta(days=PRE_DAYS)).strftime('%Y%m%d')
    hi = (end + datetime.timedelta(days=POST_DAYS)).strftime('%Y%m%d')
    span = (qend - (start - datetime.timedelta(days=PRE_DAYS))).days + 8
    if span <= 360:
        duration = '%d D' % span
    else:
        duration = '%d Y' % max(2, math.ceil(span / 360))
    # UTC notation (YYYMMDD-HH:MM:SS) works for US, HK and other exchanges alike;
    # a "US/Eastern" suffix makes IBKR reject non-US contracts (error 10314).
    end_dt = qend.strftime('%Y%m%d') + '-23:59:59'
    log('statement window: %s ~ %s' % (start, end))
    log('history request: duration=%s endDateTime=%s | keep bars %s~%s'
        % (duration, end_dt, lo, hi))

    host = cfg.get('host', '127.0.0.1')
    port = int(cfg.get('port', 4001))
    cid = int(cfg.get('clientId', 143))

    # ---- request list (dynamic) ----
    reqs = {}
    for sym, info in DS['instruments'].items():
        if info.get('assetClass') not in ('股票', 'Stocks'): continue
        if info.get('secType') not in ('COMMON', 'ADR', 'ETF'): continue
        conid = info.get('conId')
        is_hk = (info.get('currency') == 'HKD') or info.get('exchange') == 'SEHK'
        reqs[sym] = {
            'key': sym, 'symbol': sym,
            'conId': int(conid) if conid and str(conid).isdigit() else None,
            'exchange': info.get('exchange') or ('SEHK' if is_hk else 'SMART'),
            'currency': 'HKD' if is_hk else (info.get('currency') or 'USD'),
        }
    for bm in DS.get('benchmarks', []):
        reqs.setdefault(bm['key'], {'key': bm['key'], 'symbol': bm['symbol'],
                                    'conId': None, 'exchange': bm.get('exchange', 'SMART'),
                                    'currency': bm.get('currency', 'USD')})
    reqs = list(reqs.values())
    log('requests:', len(reqs), [r['key'] for r in reqs])

    app = App()
    app.connect(host, port, clientId=cid)
    t = threading.Thread(target=app.run, daemon=True)
    t.start()
    time.sleep(2.0)
    if not app.isConnected():
        raise SystemExit('ERROR: cannot connect to IB Gateway %s:%d (clientId=%d). '
                         'Start IB Gateway/TWS, enable the API socket, then retry.'
                         % (host, port, cid))
    log('connected: %s:%d clientId=%d' % (host, port, cid))

    results, failures = {}, {}
    for i, r in enumerate(reqs, start=1):
        app.reqHistoricalData(i, make_contract(r), end_dt, duration, '1 day',
                              'TRADES', 1, 1, False, [])
        deadline = time.time() + 25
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
        data = [b for b in data if lo <= b['date'] <= hi]
        if data:
            results[key] = {'meta': {'symbol': r['symbol'], 'exchange': r['exchange'],
                                     'currency': r['currency'], 'conId': r['conId']},
                            'bars': data}
            log('  [%2d/%d] %-8s %3d bars  %s~%s  last=%s'
                % (i, len(reqs), key, len(data), data[0]['date'], data[-1]['date'], data[-1]['close']))
        else:
            failures[key] = {'status': st, 'errors': errs}
            log('  [%2d/%d] %-8s FAILED  %s' % (i, len(reqs), key, errs[:2]))
        time.sleep(0.75)   # IBKR historical-data pacing

    app.disconnect()
    out = {
        'generated': DS['meta']['generated'],
        'source': 'IBKR reqHistoricalData (read-only)',
        'duration': duration, 'endDateTime': end_dt,
        'barSize': '1 day', 'whatToShow': 'TRADES',
        'window': {'statementStart': start.isoformat(), 'statementEnd': end.isoformat(),
                   'keepFrom': lo, 'keepTo': hi},
        'data': results, 'failures': failures,
    }
    path = data_path(cfg, 'bars.json')
    json.dump(out, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    log('bars.json:', path, os.path.getsize(path), 'bytes')
    log('symbols ok: %d | failed: %s' % (len(results), list(failures)))
    if 'SPY' not in results or 'QQQ' not in results:
        log('WARNING: benchmark bars missing; benchmark comparison will be degraded.')
    if failures:
        log('WARNING: %d symbol(s) failed: %s' % (len(failures), list(failures)))


if __name__ == '__main__':
    main()
