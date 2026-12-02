#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a unified ORDER-LEVEL dataset from an IBKR full activity statement.

No account, date, symbol, split ratio or period length is hardcoded.
Run via pipeline.py, or standalone:  python3 build_dataset.py --config <config.json>
"""
import argparse, collections, datetime, json, os, re
from common import (load_config, save_config, data_path, g, num, read_csv, sec,
                    resolve_period, load_classification, classify, hk_symbols,
                    local_time, session_of, stmt_dt, dk, log)

ASSET_MAP = {
    '股票': 'STK', '股票和指数期权': 'OPT', '外汇': 'CASH',
    'Stocks': 'STK', 'Equity and Index Options': 'OPT', 'Forex': 'CASH',
    'Options': 'OPT', 'CASH': 'CASH',
}
STMT_LIKE = ('股票', '股票和指数期权', '外汇', 'Stocks', 'Equity and Index Options', 'Forex', 'Options')


def parse_dated(s):
    m = re.match(r'^(\d{4}-\d{2}-\d{2})', str(s or '').strip())
    return m.group(1) if m else ''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config')
    cfg = load_config(ap.parse_args().config)
    cls = load_classification(cfg)
    HKS = hk_symbols(cls)

    stmt = cfg['statement']
    S = read_csv(stmt)
    log('statement rows:', len(S))

    # ---- option alias: human-readable ticker -> OCC code (from 金融产品信息) ----
    OPT_ALIAS = {}
    option_symbols = set()
    for r in sec(S, '金融产品信息', kind=None):
        if g(r, 2) in ('股票和指数期权', 'Equity and Index Options', 'Options'):
            occ, human = g(r, 3), g(r, 4)
            if occ and human:
                OPT_ALIAS[human] = occ
                option_symbols.add(occ)
    def norm(sym):
        return OPT_ALIAS.get(sym, sym)

    # ---- metadata / period ----
    meta = {}
    for key in ('Statement', '账户信息'):
        for r in sec(S, key):
            meta[g(r, 2)] = g(r, 3)
    start, end, period_source = resolve_period(cfg, S)
    account = meta.get('账户') or meta.get('Account') or ''
    log('period:', start, '~', end, '| source:', period_source, '| account:', account)

    # ---- NAV, official TWR, NAV bridge ----
    nav_start = nav_end = None
    nav_assets_start, nav_assets_end = {}, {}
    twr = None
    for r in S:
        if not r or r[0] not in ('净资产值', 'Net Asset Value'): continue
        if g(r, 1) == 'Data' and g(r, 2) == '总数':
            nav_start, nav_end = num(g(r, 3)), num(g(r, 6))
        if g(r, 1) == 'Data' and g(r, 2) and '%' in g(r, 2):
            twr = num(g(r, 2)) / 100.0
        if g(r, 1) == 'Header' and ('时间加权' in g(r, 2) or 'Time Weighted' in g(r, 2)):
            pass
        if g(r, 1) == 'Data' and g(r, 2) not in ('总数', '总计（全部资产）', ''):
            nav_assets_start[g(r, 2)] = num(g(r, 3))
            nav_assets_end[g(r, 2)] = num(g(r, 6))
    # TWR sometimes sits in a Data row whose col2 is a bare percentage
    if twr is None:
        for r in S:
            if r and r[0] in ('净资产值', 'Net Asset Value') and g(r, 1) == 'Data':
                v = g(r, 2)
                if re.fullmatch(r'-?\d+(\.\d+)?%', v): twr = num(v) / 100.0
    nav_change = {}
    for r in sec(S, '净资产值变更'):
        nav_change[g(r, 2)] = num(g(r, 3))

    # ---- FX rate from 外汇结余 (HKD row) ----
    fx_hkd = None
    fx_hkd_open = None
    for r in sec(S, '外汇结余'):
        if g(r, 2) in ('外汇', 'Forex') and g(r, 4) == 'HKD':
            fx_hkd = num(g(r, 8)) or fx_hkd
            fx_hkd_open = num(g(r, 6)) or fx_hkd_open
    if not fx_hkd:
        fx_hkd = float(cfg.get('fxHkdUsd') or 0.12757)
        log('WARNING: HKD rate not found in statement, using fallback', fx_hkd)
    if not fx_hkd_open: fx_hkd_open = fx_hkd

    # ---- instrument master ----
    instruments = {}
    for r in sec(S, '金融产品信息', kind=None):
        if g(r, 2) not in ('股票', '股票和指数期权', 'Stocks', 'Equity and Index Options', 'Options'): continue
        raw = g(r, 3)
        if not raw: continue
        sym = norm(raw)
        if sym in instruments: continue
        instruments[sym] = {'symbol': sym, 'name': g(r, 4), 'conId': g(r, 5),
                            'isin': g(r, 6), 'exchange': g(r, 8),
                            'secType': g(r, 10), 'assetClass': g(r, 2),
                            'isOption': sym in option_symbols}
    for r in sec(S, '本月和本年截至现在表现总结'):
        raw = g(r, 3)
        if raw and raw not in ('总数', '总计（全部资产）') and g(r, 4):
            sym = norm(raw)
            instruments.setdefault(sym, {'symbol': sym})
            instruments[sym]['name'] = g(r, 4)

    # ---- start / end positions ----
    positions_start, positions_end = [], []
    for r in sec(S, '按市值计算的表现总结'):
        if g(r, 2) not in ('股票', '股票和指数期权', '外汇', 'Stocks', 'Equity and Index Options', 'Forex'): continue
        if g(r, 2) in ('外汇', 'Forex'): continue
        raw = g(r, 3)
        if not raw or raw in ('总数', '总计（全部资产）'): continue
        sym = norm(raw)
        q0, q1, p0, p1 = num(g(r, 4)), num(g(r, 5)), num(g(r, 6)), num(g(r, 7))
        rec = {'symbol': sym, 'qty': q1, 'price': p1,
               'mtm_position': num(g(r, 8)), 'mtm_trade': num(g(r, 9)),
               'mtm_commission': num(g(r, 10)), 'mtm_other': num(g(r, 11)),
               'mtm_total': num(g(r, 12))}
        if q0 != 0: positions_start.append({'symbol': sym, 'qty': q0, 'price': p0})
        if q1 != 0: positions_end.append(rec)

    # ---- open positions with cost basis ----
    open_positions = []
    for r in sec(S, '未平仓持仓', kind='Data'):
        # col1 = 'Data', col2 = DataDiscriminator ('Summary' / 'Total')
        if g(r, 2) != 'Summary': continue
        sym = norm(g(r, 5))
        open_positions.append({
            'symbol': sym, 'currency': g(r, 4), 'qty': num(g(r, 6)),
            'costPrice': num(g(r, 8)), 'costBasis': num(g(r, 9)),
            'closePrice': num(g(r, 10)), 'value': num(g(r, 11)),
            'unrealized': num(g(r, 12)),
        })

    # ---- realized / unrealized & short-long split ----
    pnl_split = {}
    for r in sec(S, '已实现和未实现的表现总结'):
        if g(r, 2) not in STMT_LIKE: continue
        raw = g(r, 3)
        if not raw or raw in ('总数', '总计（全部资产）'): continue
        pnl_split[norm(raw)] = {
            'shortProfit': num(g(r, 5)), 'shortLoss': num(g(r, 6)),
            'longProfit': num(g(r, 7)), 'longLoss': num(g(r, 8)),
            'realized': num(g(r, 9)),
            'unrealShortProfit': num(g(r, 10)), 'unrealShortLoss': num(g(r, 11)),
            'unrealLongProfit': num(g(r, 12)), 'unrealLongLoss': num(g(r, 13)),
            'unrealized': num(g(r, 14)), 'total': num(g(r, 15)),
        }

    # ---- corporate actions & dynamic split detection ----
    corp_actions = []
    for r in sec(S, '公司行动'):
        if g(r, 2) in ('总数', ''): continue
        corp_actions.append({'asset': g(r, 2), 'date': g(r, 4), 'datetime': g(r, 5),
                             'desc': g(r, 6), 'qty': num(g(r, 7)),
                             'realized': num(g(r, 10))})
    splits = []
    for c in corp_actions:
        desc = c['desc'] or ''
        m = re.search(r'(反向拆股|拆股|Split|split)\s*(\d+(?:\.\d+)?)\s*[-:：/]\s*(\d+(?:\.\d+)?)', desc)
        if not m: continue
        a, b = float(m.group(2)), float(m.group(3))
        if b == 0: continue
        ratio = a / b
        sm = re.match(r'^\s*([A-Z][A-Z0-9.\-]*)\s*\(', desc)
        if not sm:
            sm = re.search(r'\(([A-Z][A-Z0-9.\-]*),\s', desc)
        sym = norm(sm.group(1)) if sm else ''
        eff = dk(parse_dated(c['datetime']) or parse_dated(c['date']))
        splits.append({'symbol': sym, 'ratio': ratio, 'date': eff,
                       'reportDate': parse_dated(c['date']),
                       'addedQty': c['qty'], 'desc': desc})
    log('detected splits:', [(s['symbol'], s['ratio'], s['date']) for s in splits] or 'none')

    transfers = []
    for r in sec(S, '转账'):
        if g(r, 2) not in ('股票', 'Stocks', '股票和指数期权', 'Equity and Index Options'): continue
        sym = norm(g(r, 4))
        if not sym: continue
        transfers.append({'asset': g(r, 2), 'currency': g(r, 3), 'symbol': sym,
                          'date': parse_dated(g(r, 5)), 'type': g(r, 6), 'direction': g(r, 7),
                          'qty': num(g(r, 10)), 'marketValue': num(g(r, 12)),
                          'realized': num(g(r, 13)), 'cash': num(g(r, 14))})
    slb = []
    for r in sec(S, '股票收益提升计划股证券出借'):
        if g(r, 2) in ('股票', 'Stocks'):
            slb.append({'symbol': norm(g(r, 4)), 'qty': num(g(r, 6)),
                        'collateral': num(g(r, 8)), 'currency': g(r, 3)})

    # ---- cash events ----
    cash_events = []
    for name, label in (('股息', 'dividend'), ('代扣税', 'withholding'), ('利息', 'interest')):
        for r in sec(S, name):
            if g(r, 2) in ('总数', '') or not g(r, 3): continue
            cash_events.append({'date': parse_dated(g(r, 3)), 'type': label,
                                'currency': g(r, 2), 'desc': g(r, 4),
                                'amount': num(g(r, 5))})
    other_fees = []
    for r in sec(S, '交易费用'):
        d = parse_dated(g(r, 4))
        if g(r, 2) and g(r, 2) not in STMT_LIKE and g(r, 9):
            other_fees.append({'date': d, 'desc': g(r, 6), 'amount': num(g(r, 9))})

    # ---- statement 交易 section (order-level) ----
    order_rows = [r for r in S if r and r[0] in ('交易', 'Trades')
                  and g(r, 1) == 'Data' and g(r, 2) in ('Order', '订单')]
    orders = []
    for r in order_rows:
        orders.append({'symbol': norm(g(r, 5)), 'currency': g(r, 4), 'datetime': g(r, 6),
                       'qty': num(g(r, 7)), 'price': num(g(r, 8)), 'close': num(g(r, 9)),
                       'proceeds': num(g(r, 10)), 'commission': num(g(r, 11)),
                       'costBasis': num(g(r, 12)), 'realized': num(g(r, 13)),
                       'mtm': num(g(r, 14))})

    cash_report = {}
    for r in sec(S, '现金报告'):
        if g(r, 3) == '基础货币总结' and g(r, 2):
            cash_report[g(r, 2)] = num(g(r, 4))

    # ---- deposits / withdrawals (optional CSV + NAV-bridge detection) ----
    deposits = []
    dep_path = cfg.get('deposits')
    if dep_path and os.path.exists(dep_path):
        for i, r in enumerate(read_csv(dep_path)):
            if i == 0 and r and r[0] == 'ClientAccountID': continue
            if not r or len(r) < 5: continue
            dt = parse_dated(g(r, 1)) or parse_dated(g(r, 6))
            amt = num(g(r, 4))
            ccy = g(r, 5) or 'USD'
            if not dt and not amt: continue
            ausd = amt * (fx_hkd if ccy == 'HKD' else 1.0)
            deposits.append({'date': dt, 'dateKey': dk(dt), 'type': g(r, 2),
                             'desc': g(r, 3), 'amount': amt, 'amountUsd': ausd,
                             'currency': ccy, 'source': os.path.basename(dep_path)})
        log('deposits file rows:', len(deposits))
    seen_dep = {(d['date'], round(d['amount'], 2)) for d in deposits}
    for k, v in nav_change.items():
        if any(w in k for w in ('存款', '取款', 'Deposit', 'Withdrawal')) and v:
            if (start, round(v, 2)) not in seen_dep:
                deposits.append({'date': start, 'dateKey': dk(start), 'type': k,
                                 'desc': k, 'amount': v, 'amountUsd': v,
                                 'currency': 'USD', 'source': '账单净资产值变更（无对应明细日期）'})
    # ---- order-level trades ----
    trades = []
    for i, r in enumerate(order_rows):
        asset = ASSET_MAP.get(g(r, 3), 'STK')
        sym = norm(g(r, 5))
        ccy = g(r, 4)
        dtstr, ymd = stmt_dt(g(r, 6))
        qty, price = num(g(r, 7)), num(g(r, 8))
        proceeds, comm = num(g(r, 10)), num(g(r, 11))
        basis, fifo = num(g(r, 12)), num(g(r, 13))
        side = 'BUY' if qty > 0 else 'SELL'
        is_hk = (ccy == 'HKD') or (sym in HKS)
        fx = fx_hkd if ccy == 'HKD' else 1.0
        loc, local_date, hour = local_time(dtstr, is_hk, ymd)
        trades.append({
            'id': i + 1, 'symbol': sym, 'assetClass': asset, 'currency': ccy,
            'side': side, 'qty': qty, 'price': price,
            'commission': comm, 'commissionUsd': comm * fx,
            'proceeds': proceeds, 'costBasis': basis,
            'netCash': (proceeds + comm) if asset != 'CASH' else 0.0,
            'fifoPnl': fifo, 'fifoPnlUsd': fifo * fx,
            'notionalUsd': abs(qty) * price * fx,
            'tradeDate': ymd, 'datetime': dtstr, 'localDate': local_date,
            'hour': round(hour, 2), 'session': session_of(is_hk, hour),
            'weekday': (loc.weekday() if loc else 0),
            'isHk': is_hk, 'granularity': 'order',
        })

    pnl_summary = {}
    for s, v in pnl_split.items():
        pnl_summary[s] = {'assetClass': 'STK', 'realized': v['realized'],
                          'unrealProfit': 0, 'unrealLoss': 0,
                          'unrealized': v['unrealized'], 'totalFifo': v['total']}

    # ---- classification ----
    for sym in set(list(instruments) + list(pnl_summary) + [t['symbol'] for t in trades]):
        instruments.setdefault(sym, {'symbol': sym})
        is_opt = sym in option_symbols or instruments[sym].get('isOption', False)
        ccy = next((t['currency'] for t in trades if t['symbol'] == sym), None)
        instruments[sym].update(classify(sym, cls, is_option=is_opt, currency=ccy))
        instruments[sym]['isOption'] = is_opt
        instruments[sym]['currency'] = ccy or ('HKD' if sym in HKS else 'USD')

    cash_start = nav_assets_start.get('现金', 0.0)
    sources = [
        '%s (IBKR full activity statement, %d rows; %d order-level trade rows)'
        % (os.path.basename(stmt), len(S), len(order_rows)),
    ]
    if dep_path and os.path.exists(dep_path):
        sources.append('%s (%d rows)' % (os.path.basename(dep_path), len(deposits)))
    sources.append('IBKR read-only gateway: historical daily bars (reqHistoricalData)')
    if cfg.get('initialMargin') is not None:
        sources.append('IBKR read-only account summary: initial margin requirement')

    dataset = {
        'meta': {
            'account': account, 'holder': meta.get('名称', ''),
            'broker': meta.get('BrokerName', ''),
            'periodText': meta.get('Period') or meta.get('期间', ''),
            'periodSource': period_source,
            'baseCurrency': meta.get('基础货币', 'USD'),
            'startDate': start, 'endDate': end,
            'generated': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
            'fxHkdUsd': fx_hkd, 'fxHkdUsdOpen': fx_hkd_open,
            'navStart': nav_start, 'navEnd': nav_end,
            'navChange': (nav_end - nav_start) if (nav_start and nav_end) else None,
            'twrOfficial': twr,
            'navBreakdown': nav_change,
            'navAssetsStart': nav_assets_start, 'navAssetsEnd': nav_assets_end,
            'cashStart': cash_start,
            'cashReport': cash_report,
            'initialMargin': cfg.get('initialMargin'),
            'depositsWithdrawals': deposits,
            'fifoTotal': sum(v['totalFifo'] for v in pnl_summary.values()),
            'realizedTotal': sum(v['realized'] for v in pnl_summary.values()),
            'unrealizedTotal': sum(v['unrealized'] for v in pnl_summary.values()),
            'sources': sources,
            'granularity': 'order',
            'fillNote': '账单「交易」段为订单级汇总，不含逐笔拆单信息；订单级颗粒度已足够。',
            'splitNote': ('；'.join('%s %g:1 @%s' % (s['symbol'], s['ratio'], s['date'])
                                   for s in splits) or '期内无拆股/并股'),
        },
        'instruments': instruments,
        'trades': trades,
        'orders': orders,
        'pnlSummary': pnl_summary,
        'pnlSplit': pnl_split,
        'positionsStart': positions_start,
        'positionsEnd': positions_end,
        'openPositions': open_positions,
        'splits': splits,
        'corpActions': corp_actions,
        'transfers': transfers,
        'slb': slb,
        'cashEvents': cash_events,
        'otherFees': other_fees,
        'optionAlias': OPT_ALIAS,
        'benchmarks': cls.get('benchmarks', []),
    }

    path = data_path(cfg, 'dataset.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(dataset, f, ensure_ascii=False, indent=1)
    # write back resolved period/account for downstream scripts
    cfg['startDate'], cfg['endDate'], cfg['account'] = start, end, account
    save_config(cfg)

    # ---- dynamic self checks ----
    log('dataset.json:', path, os.path.getsize(path), 'bytes')
    log('period: %s ~ %s | account: %s | TWR: %s' % (start, end, account, twr))
    log('trades: %d (stock %d / option %d / fx %d)'
        % (len(trades), sum(1 for t in trades if t['assetClass'] == 'STK'),
           sum(1 for t in trades if t['assetClass'] == 'OPT'),
           sum(1 for t in trades if t['assetClass'] == 'CASH')))
    log('positions start/end/open: %d / %d / %d'
        % (len(positions_start), len(positions_end), len(open_positions)))
    log('NAV: %s -> %s | cash start: %.2f | FX HKD: %s'
        % (nav_start, nav_end, cash_start, fx_hkd))
    log('deposits/withdrawals: %d | transfers: %d | SLB: %d | splits: %d'
        % (len(deposits), len(transfers), len(slb), len(splits)))
    # position reconstruction for every name appearing at period end
    def factor(sym, datekey):
        f = 1.0
        for sp in splits:
            if sp['symbol'] == sym and datekey < sp['date']:
                f *= sp['ratio']
        return f
    bad = 0
    for rec in positions_end:
        sym = rec['symbol']
        q0 = sum(p['qty'] for p in positions_start if p['symbol'] == sym)
        net = sum(t['qty'] for t in trades if t['symbol'] == sym and t['assetClass'] == 'STK')
        fop = sum(t['qty'] for t in transfers if t['symbol'] == sym)
        f0 = factor(sym, dk(start))
        # trades before a split are on pre-split share basis
        adj = 0.0
        for t in trades:
            if t['symbol'] == sym and t['assetClass'] == 'STK':
                adj += t['qty'] * factor(sym, dk(t['localDate']))
        rebuilt = q0 * f0 + adj + fop
        if abs(rebuilt - rec['qty']) > 0.02:
            bad += 1
            log('  CHECK %-8s start=%.1f(x%g) adj=%.1f fop=%.1f rebuilt=%.1f vs end=%.1f'
                % (sym, q0, f0, adj, fop, rebuilt, rec['qty']))
    log('position reconstruction mismatches:', bad)


if __name__ == '__main__':
    main()
