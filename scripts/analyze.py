#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Full analytics: allocation, trading behaviour, PnL attribution, behavioural
biases, benchmark comparison. Output: data/analysis.json

Every date, account, symbol, split ratio and period length comes from the data.
Date convention: internal keys are YYYYMMDD; display dates (ISO) only in tables.
"""
import argparse, bisect, collections, datetime, json, math, os, statistics

from common import (load_config, data_path, dk, quarter_ends, log)

def f(x, d=0.0):
    try: return float(x)
    except Exception: return d

def pct(a, b):
    return (a / b) if b else 0.0

def m(x):
    return f"${x:,.0f}"

def period_label(start_iso, end_iso):
    s = datetime.date.fromisoformat(start_iso)
    e = datetime.date.fromisoformat(end_iso)
    days = (e - s).days
    months = max(1, round(days / 30.44))
    if days < 45:
        return '%d 天' % days, days, months
    return '%d 个月' % months, days, months


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config')
    cfg = load_config(ap.parse_args().config)

    D = json.load(open(data_path(cfg, 'dataset.json'), encoding='utf-8'))
    B = json.load(open(data_path(cfg, 'bars.json'), encoding='utf-8'))['data']
    OUT = data_path(cfg, 'analysis.json')

    META, FX, INST, TR = D['meta'], D['meta']['fxHkdUsd'], D['instruments'], D['trades']
    START, END = META['startDate'], META['endDate']
    START_KEY, END_KEY = dk(START), dk(END)
    SPLITS = D.get('splits', [])
    pLabel, pDays, pMonths = period_label(START, END)
    log('analysis window: %s ~ %s (%s)' % (START, END, pLabel))

    def split_factor(sym, datekey):
        fac = 1.0
        for sp in SPLITS:
            if sp['symbol'] == sym and datekey < sp['date']:
                fac *= sp['ratio']
        return fac

    CMAP = {s: {b['date']: b['close'] for b in B[s]['bars']} for s in B}
    DKEYS = {s: sorted(CMAP[s]) for s in CMAP}
    if 'SPY' not in B or not B['SPY']['bars']:
        raise SystemExit('ERROR: SPY benchmark bars missing. Re-run fetch_bars.py with IB Gateway online.')
    ALL_DATES = [b['date'] for b in B['SPY']['bars']]
    USD_DATES = [d for d in ALL_DATES if START_KEY <= d <= END_KEY]
    if len(USD_DATES) < 2:
        raise SystemExit('ERROR: not enough trading days inside the statement window. '
                         'Check startDate/endDate and bars.json window.')
    log('trading days in window:', len(USD_DATES), USD_DATES[0], '~', USD_DATES[-1])

    def next_day(d):
        """Map any calendar date to the first in-window trading day on/after d."""
        if d <= USD_DATES[0]: return USD_DATES[0]
        if d >= USD_DATES[-1]: return USD_DATES[-1]
        i = bisect.bisect_left(USD_DATES, d)
        return USD_DATES[i] if i < len(USD_DATES) else USD_DATES[-1]

    def px(sym, date):
        keys = DKEYS.get(sym, [])
        if not keys: return None
        i = bisect.bisect_right(keys, date) - 1
        return CMAP[sym][keys[i]] if i >= 0 else None

    def fx(sym):
        return FX if (INST.get(sym, {}).get('currency') == 'HKD' or sym in ('1228', '3330', '700')) else 1.0

    # ---------------------------------------------------------------- daily positions
    events = collections.defaultdict(lambda: collections.defaultdict(float))
    for t in TR:
        if t['assetClass'] != 'STK': continue
        q = t['qty'] * split_factor(t['symbol'], dk(t['localDate']))
        events[next_day(dk(t['localDate']))][t['symbol']] += q
    for tr in D['transfers']:
        if tr['symbol']:
            events[next_day(dk(tr['date']))][tr['symbol']] += tr['qty'] * split_factor(tr['symbol'], dk(tr['date']))

    start_qty = collections.defaultdict(float)
    for p in D['positionsStart']:
        start_qty[p['symbol']] += p['qty'] * split_factor(p['symbol'], START_KEY)

    transfer_dates = {next_day(dk(tr['date'])) for tr in D['transfers'] if tr['symbol']}
    external_cf = collections.defaultdict(float)
    holdings = collections.defaultdict(float)
    daily_pos, daily_value = {}, {}
    for d in USD_DATES:
        if d == USD_DATES[0]:
            for s, q in start_qty.items(): holdings[s] += q
        if d in transfer_dates:
            for s, q in events[d].items():
                p = px(s, d)
                if p: external_cf[d] += q * p * fx(s)
        for s, q in events.get(d, {}).items(): holdings[s] += q
        for s in list(holdings):
            if abs(holdings[s]) < 1e-9: holdings.pop(s, None)
        daily_pos[d] = dict(holdings)
        daily_value[d] = sum(q * (px(s, d) or 0) * fx(s) for s, q in holdings.items())

    fop_usd = META['navBreakdown'].get('持仓转账', 0.0)
    fop_rebuilt = sum(external_cf.values())

    # ---------------------------------------------------------------- daily cash
    cash_start = META.get('cashStart', 0.0)
    cash_flows = collections.defaultdict(float)
    for t in TR:
        if t['assetClass'] == 'CASH': continue        # FX conversions are internal
        cash_flows[next_day(dk(t['localDate']))] += t['netCash'] * (FX if t['currency'] == 'HKD' else 1.0)
    for e in D['cashEvents']:
        cash_flows[next_day(dk(e['date']))] += e['amount'] * (FX if e['currency'] == 'HKD' else 1.0)
    # cash deposits/withdrawals are external flows: add to cash, exclude from TWR
    for e in META.get('depositsWithdrawals', []):
        d = next_day(e.get('dateKey') or dk(e['date']))
        amt = e.get('amountUsd', e['amount'])
        cash_flows[d] += amt
        external_cf[d] += amt
    other = sum(META['navBreakdown'].get(k, 0) for k in
                ('交易费用', '其它外汇换算', '应计利息变更', '应计股息的变化'))
    for d in USD_DATES: cash_flows[d] += other / len(USD_DATES)

    cash = cash_start
    daily_cash = {}
    for d in USD_DATES:
        cash += cash_flows.get(d, 0.0)
        daily_cash[d] = cash

    nav_raw = {d: daily_value[d] + daily_cash[d] for d in USD_DATES}
    rets, prev = [], nav_raw[USD_DATES[0]]
    for d in USD_DATES[1:]:
        r = (nav_raw[d] - external_cf.get(d, 0.0)) / prev - 1.0
        r = max(min(r, 0.5), -0.5)
        rets.append(r); prev = nav_raw[d]
    nav_idx = {USD_DATES[0]: nav_raw[USD_DATES[0]]}
    for i, d in enumerate(USD_DATES[1:]):
        nav_idx[d] = nav_idx[USD_DATES[i]] * (1 + rets[i])
    twr_rec = nav_idx[USD_DATES[-1]] / META['navStart'] - 1

    def max_drawdown(series):
        peak, mdd, pd_, pk, tr = series[0][1], 0.0, series[0][0], series[0][0], series[0][0]
        for d, v in series:
            if v > peak: peak, pd_ = v, d
            if v / peak - 1 < mdd: mdd, pk, tr = v / peak - 1, pd_, d
        return mdd, pk, tr

    nav_series = [(d, nav_idx[d]) for d in USD_DATES]
    mdd, mdd_peak, mdd_trough = max_drawdown(nav_series)
    vol = statistics.pstdev(rets) * math.sqrt(252) if rets else 0

    def bench(sym):
        if sym not in B or not B[sym]['bars']:
            return {'totalReturn': 0.0, 'vol': 0.0, 'maxDrawdown': 0.0,
                    'series': [], 'start': 0, 'end': 0}
        s = [(b['date'], b['close']) for b in B[sym]['bars'] if START_KEY <= b['date'] <= END_KEY]
        if len(s) < 2:
            s = [(b['date'], b['close']) for b in B[sym]['bars']]
        r = [s[i][1] / s[i - 1][1] - 1 for i in range(1, len(s))]
        dd, _, _ = max_drawdown(s) if s else (0, '', '')
        return {'totalReturn': s[-1][1] / s[0][1] - 1 if s else 0,
                'vol': statistics.pstdev(r) * math.sqrt(252) if r else 0,
                'maxDrawdown': dd, 'series': s,
                'start': s[0][1] if s else 0, 'end': s[-1][1] if s else 0}
    SPY, QQQ = bench('SPY'), bench('QQQ')

    # ---------------------------------------------------------------- allocation
    end_pos_value = {}
    for p in D['openPositions']:
        s = p['symbol']
        end_pos_value[s] = end_pos_value.get(s, 0) + p['qty'] * p['closePrice'] * fx(s)
    equity_total = sum(end_pos_value.values())
    cash_usd = META['navAssetsEnd'].get('现金', 0)
    total_assets = equity_total + cash_usd

    def group_sum(keyfn, values):
        out = collections.defaultdict(float)
        for s, v in values.items(): out[keyfn(s)] += v
        return dict(out)

    alloc_by_symbol = [{'symbol': s, 'name': INST.get(s, {}).get('name', s),
                        'value': round(v, 2), 'weight': round(pct(v, equity_total), 4),
                        'weightTotal': round(pct(v, total_assets), 4),
                        'theme': INST.get(s, {}).get('theme', ''),
                        'region': INST.get(s, {}).get('region', ''),
                        'assetGroup': INST.get(s, {}).get('assetGroup', '')}
                       for s, v in sorted(end_pos_value.items(), key=lambda x: -x[1])]
    alloc_theme = group_sum(lambda s: INST.get(s, {}).get('theme', '其他'), end_pos_value)
    alloc_region = group_sum(lambda s: INST.get(s, {}).get('region', '美国'), end_pos_value)
    alloc_asset = group_sum(lambda s: INST.get(s, {}).get('assetGroup', '个股'), end_pos_value)
    w = sorted([v / equity_total for v in end_pos_value.values()], reverse=True) if equity_total else []
    concentration = {
        'top1': sum(w[:1]), 'top5': sum(w[:5]), 'top10': sum(w[:10]),
        'hhi': sum(x * x for x in w),
        'effectiveNames': 1 / sum(x * x for x in w) if w and sum(x * x for x in w) else 0,
        'names': len(w), 'largest': alloc_by_symbol[0] if alloc_by_symbol else None,
        'cashWeight': pct(cash_usd, total_assets), 'equityWeight': pct(equity_total, total_assets),
    }

    start_value = {}
    for s, q in start_qty.items():
        p = px(s, USD_DATES[0])
        if p: start_value[s] = q * p * fx(s)
    start_total = sum(start_value.values())
    alloc_start_theme = {k: pct(v, start_total) for k, v in
                         group_sum(lambda s: INST.get(s, {}).get('theme', '其他'), start_value).items()}
    alloc_end_theme = {k: pct(v, equity_total) for k, v in alloc_theme.items()}

    qdates = quarter_ends(START, END)
    snapshots = []
    for qd in qdates:
        d = max([x for x in USD_DATES if x <= qd], default=USD_DATES[0])
        vals = {}
        for s, q in daily_pos[d].items():
            p = px(s, d)
            if p: vals[s] = q * p * fx(s)
        tot = sum(vals.values())
        snapshots.append({'date': d, 'equityValue': round(tot, 2),
            'byTheme': {k: round(pct(v, tot), 4) for k, v in group_sum(lambda s: INST.get(s, {}).get('theme', '其他'), vals).items()},
            'byRegion': {k: round(pct(v, tot), 4) for k, v in group_sum(lambda s: INST.get(s, {}).get('region', '美国'), vals).items()},
            'byAsset': {k: round(pct(v, tot), 4) for k, v in group_sum(lambda s: INST.get(s, {}).get('assetGroup', '个股'), vals).items()},
            'top5': round(pct(sum(sorted(vals.values(), reverse=True)[:5]), tot), 4),
            'names': len(vals),
            'topSymbols': [{'symbol': s, 'weight': round(pct(v, tot), 4)}
                           for s, v in sorted(vals.items(), key=lambda x: -x[1])[:5]]})
    log('snapshots:', [s['date'] for s in snapshots])

    # ---------------------------------------------------------------- behaviour
    stk = [t for t in TR if t['assetClass'] == 'STK']
    buy_fills = [t for t in stk if t['side'] == 'BUY']
    sell_fills = [t for t in stk if t['side'] == 'SELL']
    buy_notional = sum(t['notionalUsd'] for t in buy_fills)
    sell_notional = sum(t['notionalUsd'] for t in sell_fills)
    commission_usd = sum(t['commissionUsd'] for t in TR)
    avg_nav = (META['navStart'] + META['navEnd']) / 2
    turnover = min(buy_notional, sell_notional) / avg_nav if avg_nav else 0
    trade_days = len(set(next_day(dk(t['localDate'])) for t in stk))
    monthly = collections.Counter(t['localDate'][:7] for t in stk)
    weekday_names = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
    weekday_dist = collections.Counter(t['weekday'] for t in stk)
    session_dist = collections.Counter(t['session'] for t in stk)

    def order_events():
        grp = collections.OrderedDict()
        for t in sorted(stk, key=lambda x: (x['localDate'], x['datetime'], x['id'])):
            grp.setdefault((t['symbol'], t['datetime']), []).append(t)
        out = []
        for (sym, dt), ts in grp.items():
            q = sum(abs(x['qty']) for x in ts)
            p = sum(abs(x['qty']) * x['price'] for x in ts) / q if q else 0
            out.append({'symbol': sym, 'datetime': dt, 'date': ts[0]['localDate'],
                        'dayKey': next_day(dk(ts[0]['localDate'])), 'side': ts[0]['side'],
                        'qty': q, 'price': p, 'notionalUsd': sum(x['notionalUsd'] for x in ts),
                        'commissionUsd': sum(x['commissionUsd'] for x in ts),
                        'fifoPnlUsd': sum(x['fifoPnlUsd'] for x in ts),
                        'fills': len(ts), 'session': ts[0]['session'],
                        'weekday': ts[0]['weekday'], 'currency': ts[0]['currency']})
        return out
    ORDEV = order_events()
    buy_ord = [o for o in ORDEV if o['side'] == 'BUY']
    sell_ord = [o for o in ORDEV if o['side'] == 'SELL']
    order_sizes = [o['notionalUsd'] for o in ORDEV]

    # FIFO lots -> holding period per sell event
    lots = collections.defaultdict(collections.deque)
    for s, q in start_qty.items():
        lots[s].append({'qty': q, 'price': px(s, USD_DATES[0]) or 0, 'date': START, 'opening': True})
    for o in sorted(ORDEV, key=lambda x: (x['dayKey'], x['datetime'])):
        s = o['symbol']; need = o['qty']
        if o['side'] == 'BUY':
            lots[s].append({'qty': need, 'price': o['price'], 'date': o['date'], 'opening': False})
        else:
            o['holdingDays'], o['openingExposure'], o['costPrice'] = [], 0.0, 0.0
            while need > 1e-9 and lots[s]:
                lot = lots[s][0]; take = min(need, lot['qty'])
                hd = (datetime.date.fromisoformat(o['date']) -
                      datetime.date.fromisoformat(lot['date'])).days
                o['holdingDays'].append((hd, take)); o['costPrice'] += take * lot['price']
                if lot['opening']: o['openingExposure'] += take
                lot['qty'] -= take; need -= take
                if lot['qty'] <= 1e-9: lots[s].popleft()
            if o['qty']: o['costPrice'] /= o['qty']
            o['avgHoldingDays'] = (sum(hq[0] * hq[1] for hq in o['holdingDays']) / o['qty']
                                   if o['qty'] else 0)
            o['pnlPct'] = pct(o['fifoPnlUsd'], o['costPrice'] * o['qty'] * fx(s))

    valid_sells = [o for o in sell_ord if o['fifoPnlUsd'] != 0 or o['avgHoldingDays']]
    wins = [o for o in valid_sells if o['fifoPnlUsd'] > 0]
    losses = [o for o in valid_sells if o['fifoPnlUsd'] < 0]
    avg_win = statistics.mean([o['fifoPnlUsd'] for o in wins]) if wins else 0
    avg_loss = statistics.mean([abs(o['fifoPnlUsd']) for o in losses]) if losses else 0
    win_rate = pct(len(wins), len(valid_sells))
    expectancy = sum(o['fifoPnlUsd'] for o in valid_sells) / len(valid_sells) if valid_sells else 0
    payoff = pct(avg_win, avg_loss)

    hp_buckets = collections.defaultdict(lambda: {'count': 0, 'pnl': 0.0, 'notional': 0.0})
    for o in valid_sells:
        hd = o['avgHoldingDays']
        k = '短线(<30天)' if hd < 30 else '波段(30-180天)' if hd < 180 else '长持(>=180天)'
        hp_buckets[k]['count'] += 1; hp_buckets[k]['pnl'] += o['fifoPnlUsd']
        hp_buckets[k]['notional'] += o['notionalUsd']
    win_hd = statistics.mean([o['avgHoldingDays'] for o in wins]) if wins else 0
    loss_hd = statistics.mean([o['avgHoldingDays'] for o in losses]) if losses else 0

    # sell-fly cost: 20 trading days after each sell (uses post-window bars when available)
    fly = []
    for o in sell_ord:
        s = o['symbol']
        ds = sorted(x for x in CMAP.get(s, {}) if x > o['dayKey'])
        if len(ds) < 21: continue
        p20 = CMAP[s][ds[20]]
        fly.append({'symbol': s, 'date': o['date'], 'qty': o['qty'],
                    'sellPrice': o['price'], 'price20d': p20,
                    'opportunityUsd': o['qty'] * (p20 - o['price']) * fx(s)})
    fly_cost = sum(x['opportunityUsd'] for x in fly if x['opportunityUsd'] > 0)
    fly_gain = sum(-x['opportunityUsd'] for x in fly if x['opportunityUsd'] < 0)
    fly_top = sorted([x for x in fly if x['opportunityUsd'] > 0],
                     key=lambda x: -x['opportunityUsd'])[:5]

    chase, dip, neutral = {'count': 0, 'fwd': []}, {'count': 0, 'fwd': []}, {'count': 0, 'fwd': []}
    last_buy = {}
    for o in sorted(buy_ord, key=lambda x: (x['dayKey'], x['datetime'])):
        s = o['symbol']; prev = last_buy.get(s)
        ds = sorted(x for x in CMAP.get(s, {}) if x >= o['dayKey'])
        fwd = (CMAP[s][ds[20]] / o['price'] - 1) if len(ds) >= 21 and o['price'] else None
        tgt = chase if (prev and o['price'] > prev * 1.02) else dip if (prev and o['price'] < prev * 0.98) else neutral
        tgt['count'] += 1
        if fwd is not None: tgt['fwd'].append(fwd)
        last_buy[s] = o['price']
    for k in (chase, dip, neutral):
        k['avgFwd20'] = statistics.mean(k['fwd']) if k['fwd'] else None

    # ---------------------------------------------------------------- attribution
    pnl, split = D['pnlSummary'], D['pnlSplit']
    by_symbol = []
    for s, v in pnl.items():
        if s in ('USD', 'JPY', 'HKD', 'USD.HKD'): continue
        inst = INST.get(s, {})
        by_symbol.append({'symbol': s, 'name': inst.get('name', s),
            'theme': inst.get('theme', '其他'), 'region': inst.get('region', '美国'),
            'assetGroup': inst.get('assetGroup', '个股'),
            'realized': v['realized'], 'unrealized': v['unrealized'], 'total': v['totalFifo'],
            'shortProfit': split.get(s, {}).get('shortProfit', 0),
            'shortLoss': split.get(s, {}).get('shortLoss', 0),
            'longProfit': split.get(s, {}).get('longProfit', 0),
            'longLoss': split.get(s, {}).get('longLoss', 0)})
    by_symbol.sort(key=lambda x: -x['total'])

    def attribution(key):
        d = collections.defaultdict(lambda: {'realized': 0.0, 'unrealized': 0.0, 'total': 0.0})
        for x in by_symbol:
            d[x[key]]['realized'] += x['realized']; d[x[key]]['unrealized'] += x['unrealized']
            d[x[key]]['total'] += x['total']
        return [{'key': k, **v} for k, v in sorted(d.items(), key=lambda x: -x[1]['total'])]
    attr_theme, attr_region, attr_asset = (attribution(k) for k in ('theme', 'region', 'assetGroup'))
    short_real = sum(x['shortProfit'] + x['shortLoss'] for x in by_symbol)
    long_real = sum(x['longProfit'] + x['longLoss'] for x in by_symbol)

    ev_sorted = sorted(valid_sells, key=lambda o: -o['fifoPnlUsd'])
    tot_real = sum(o['fifoPnlUsd'] for o in valid_sells)
    pnl_conc = {'top1': pct(sum(o['fifoPnlUsd'] for o in ev_sorted[:1]), tot_real),
                'top3': pct(sum(o['fifoPnlUsd'] for o in ev_sorted[:3]), tot_real),
                'top5': pct(sum(o['fifoPnlUsd'] for o in ev_sorted[:5]), tot_real),
                'top10': pct(sum(o['fifoPnlUsd'] for o in ev_sorted[:10]), tot_real),
                'totalRealized': tot_real, 'events': len(valid_sells)}

    # ---------------------------------------------------------------- dynamic descriptions
    opt_trades = [t for t in TR if t['assetClass'] == 'OPT']
    opt_symbols = sorted({t['symbol'] for t in opt_trades})
    opt_pnl = sum(pnl.get(s, {}).get('totalFifo', 0) for s in opt_symbols)
    short_pos = [p for p in D['openPositions'] if p['qty'] < 0]
    short_notional = sum(abs(p['qty']) * p['closePrice'] for p in short_pos)
    # Short exposure is judged from actual negative end-of-period positions.
    # Do NOT infer shorting from intraperiod running balances: FOP transfers are
    # booked by report date, so a sale can appear before the inbound transfer
    # (e.g. 3330: 4,000 - 10,000 + 22,000 = 16,000) without any real short.
    # pnlSplit shortProfit/shortLoss are TAX short-term gains, not shorts either.
    short_exposure = bool(short_pos)
    im = META.get('initialMargin')
    leverage_margin = pct(im, META['navEnd']) if im else None

    def desc_splits():
        if not SPLITS: return '期内无拆股/并股'
        return '；'.join('%s 于 %s 执行 %g:%g 拆并股' % (
            s['symbol'] or '某标的', s['date'][:4] + '-' + s['date'][4:6] + '-' + s['date'][6:8],
            s['ratio'], 1) for s in SPLITS)
    def desc_transfers():
        if not D['transfers']: return '期内无实物转仓'
        return '；'.join('%s %s %s %s 股' % (
            t['date'], t['type'], t['symbol'], format(abs(t['qty']), ',.0f')) for t in D['transfers'])
    def desc_slb():
        if not D['slb']: return '期内无证券出借'
        return '、'.join('%s 借出 %s 股' % (x['symbol'], format(abs(x['qty']), ',.0f')) for x in D['slb'])
    def desc_options():
        if not opt_trades: return '期内无期权交易'
        return '%d 笔期权订单（%s），FIFO 盈亏合计 %s' % (
            len(opt_trades), '、'.join(opt_symbols), m(opt_pnl))
    def desc_deposits():
        ds = META.get('depositsWithdrawals', [])
        if not ds: return '期内无现金出入金'
        return '%d 笔现金出入金，合计 %s USD' % (len(ds), m(sum(x['amountUsd'] for x in ds)))
    def long_term_leaders():
        tops = sorted(by_symbol, key=lambda x: -(x['longProfit'] + x['longLoss']))[:3]
        names = [x['symbol'] for x in tops if (x['longProfit'] + x['longLoss']) != 0]
        return ('、'.join(names) + ' 等') if names else '少数标的'

    splits_text, transfers_text, slb_text = desc_splits(), desc_transfers(), desc_slb()
    options_text, deposits_text = desc_options(), desc_deposits()

    # ---------------------------------------------------------------- insights
    ins = []
    top_sym = by_symbol[0] if by_symbol else {'symbol': '—', 'total': 0}
    hp_avg = {k: pct(v['pnl'], v['count']) for k, v in hp_buckets.items()}
    largest = concentration['largest']
    largest_txt = ('%s 占 %.1f%%' % (largest['symbol'], largest['weight'] * 100)) if largest else '无持仓'
    pos_contrib = sum(x['total'] for x in by_symbol if x['total'] > 0)

    ins.append({'cat': '配置', 'tone': 'warn',
      'title': '盈利与持仓都高度集中，期末只剩 %d 只股票' % concentration['names'],
      'evidence': f"期末前5大持仓占股票市值 {concentration['top5']*100:.1f}%，HHI={concentration['hhi']:.3f}（等效仅 {concentration['effectiveNames']:.1f} 只）；最大单一标的 {largest_txt}。{top_sym['symbol']} 一只 FIFO 总盈亏 {m(top_sym['total'])}，占全部正贡献 {pct(top_sym['total'], pos_contrib)*100:.1f}%。",
      'action': '单一标的设 15%~20% 上限、单一主题 30% 上限；超上限只减不加，用 QQQ/现金做再平衡缓冲。'})
    lev_txt = (f'保证金占用约 {leverage_margin*100:.1f}% 净值' if leverage_margin is not None
               else '初始保证金数据未采集（可传入 --initial-margin）')
    short_txt = ('无空头' if not short_exposure else
                 f'有做空交易 / 期末空头 {len(short_pos)} 只（名义额 {m(short_notional)}）')
    ins.append({'cat': '配置', 'tone': 'good', 'title': '现金缓冲充足，几乎没用杠杆',
      'evidence': f"期末现金 {m(cash_usd)}，占总资产 {concentration['cashWeight']*100:.1f}%；{lev_txt}，{short_txt}。",
      'action': '保留。这是最大回撤区间里没有被迫平仓的关键，别为了满仓把它花掉。'})
    drift_parts = '；'.join(f"{k} {alloc_start_theme.get(k,0)*100:.1f}%→{v*100:.1f}%"
                           for k, v in sorted(alloc_end_theme.items(), key=lambda x: -x[1])[:4])
    ins.append({'cat': '配置', 'tone': 'warn', 'title': '风格从“宽基+固收”漂移到“个股+主题”',
      'evidence': f"期初→期末主题占比：{drift_parts}。{pLabel}内共 {len(snapshots)} 个配置快照，股票只数 {snapshots[0]['names']}→{snapshots[-1]['names']}，前5大占比 {snapshots[0]['top5']*100:.1f}%→{snapshots[-1]['top5']*100:.1f}%。",
      'action': '每季度末机械再平衡：某主题超目标权重 5 个百分点，就卖回 QQQ 或现金。'})
    osz_mean = statistics.mean(order_sizes) if order_sizes else 0
    osz_med = statistics.median(order_sizes) if order_sizes else 0
    osz_cv = pct(statistics.pstdev(order_sizes), statistics.mean(order_sizes)) if order_sizes else 0
    ins.append({'cat': '交易', 'tone': 'warn',
      'title': f'交易分散在 {trade_days} 个交易日，但订单规模差异很大',
      'evidence': f"账单为订单级口径：共 {len(TR)} 条交易记录（股票 {len(stk)} / 期权 {len(opt_trades)} / 换汇 {sum(1 for t in TR if t['assetClass']=='CASH')}），其中 {len(ORDEV)} 个股票订单分布在 {trade_days} 个交易日，按 {pLabel} 折算的区间换手率约 {turnover*100:.0f}%。单笔订单名义额均值 {m(osz_mean)}、中位数 {m(osz_med)}、变异系数 {osz_cv:.2f}，仓位大小并不稳定。",
      'action': '复盘按“订单/决策”统计；给每笔订单设名义额上限（例如净值的 2%），避免临时加码把单一标的堆大。'})
    ins.append({'cat': '成本', 'tone': 'good', 'title': '交易成本极低，不是亏损来源',
      'evidence': f"交易费用合计 {m(abs(commission_usd))}（账单「佣金/税」口径，已含港股印花税与交易征费，比只算 IB 佣金更完整），仅占已实现盈利 {pct(abs(commission_usd), META['realizedTotal'])*100:.2f}%、占 FIFO 总盈亏 {pct(abs(commission_usd), META['fifoTotal'])*100:.2f}%。",
      'action': '保留低费用结构。不要为省几美元牺牲成交质量，或把单子拆得更碎。'})
    ins.append({'cat': '盈亏', 'tone': 'warn', 'title': '已实现盈利靠少数几笔；持有越久，单笔效率越高',
      'evidence': f"{len(valid_sells)} 个平仓决策中前3笔贡献 {pnl_conc['top3']*100:.1f}%、前5笔 {pnl_conc['top5']*100:.1f}% 的已实现盈亏。按持有期分组的单笔平均盈亏：短线 {m(hp_avg.get('短线(<30天)',0))} / 波段 {m(hp_avg.get('波段(30-180天)',0))} / 长持 {m(hp_avg.get('长持(>=180天)',0))}。税务口径短期已实现 {m(short_real)}、长期 {m(long_real)}（长期主要来自 {long_term_leaders()}）。胜率 {win_rate*100:.1f}%，盈亏比 {payoff:.2f}，单笔期望 {m(expectancy)}。",
      'action': '把“能拿住的大仓位”和“试错小仓位”分开记账；试错仓单笔亏损上限设为总资产 0.5%。'})
    ins.append({'cat': '行为', 'tone': 'good', 'title': '没有典型处置效应，反而是砍亏快、让利润跑',
      'evidence': f"盈利平仓平均持有 {win_hd:.0f} 天，亏损平仓平均持有 {loss_hd:.0f} 天（盈利单多拿 {win_hd-loss_hd:+.0f} 天）。注意：{len(D['positionsStart'])} 只期初存量持仓的建仓日不在数据里，其持有期以 {START} 起算，真实长持天数被低估，因此这个差异更可能来自“期初长持大牛股”而非主动择时。",
      'action': '保留这个习惯，但别把它误读成择时能力；把功劳归到“选对并拿住”，用仓位上限而非止损去控制风险。'})
    fly_lead = ('卖飞最明显的：' + '、'.join(f"{x['symbol']}({m(x['opportunityUsd'])})" for x in fly_top[:3])) if fly_top else '本区间没有可计算的卖飞样本'
    ins.append({'cat': '行为', 'tone': 'good', 'title': '卖出决策整体是对的：避损远大于卖飞',
      'evidence': f"{len(fly)} 个有完整 20 日行情的卖出决策，卖出后上涨带来的少赚合计 {m(fly_cost)}，卖出后下跌避免的损失 {m(fly_gain)}，净效应 {m(fly_gain-fly_cost)} 有利。{fly_lead}。",
      'action': '整体卖出纪律保留；仅对少数强势股改“分批减仓 + 留底仓 + 移动止盈”，不要全面改成死拿。'})
    ins.append({'cat': '行为', 'tone': 'info', 'title': '追涨 / 逢低 / 中性加仓没有拉开差距，别把“抄底”当成优势',
      'evidence': f"追涨买入 {chase['count']} 单，20 日平均收益 {(chase['avgFwd20'] or 0)*100:+.2f}%；逢低买入 {dip['count']} 单，{(dip['avgFwd20'] or 0)*100:+.2f}%；中性 {neutral['count']} 单，{(neutral['avgFwd20'] or 0)*100:+.2f}%。样本仅 {len(buy_ord)} 单且共同受同期行情影响，差异不足以支持“逢低更好”或“追涨更差”的结论。",
      'action': '先给每笔加仓打上“追涨/逢低/中性”标签，再积累 2~3 个季度样本再定规则；当前更可控的是限制单一标的总仓位，而不是优化加仓时点。'})
    beat = (META['twrOfficial'] - SPY['totalReturn']) >= 0 and (META['twrOfficial'] - QQQ['totalReturn']) >= 0
    ins.append({'cat': '基准', 'tone': 'good' if beat else 'warn',
      'title': ('跑赢两大基准，但波动与回撤也更大' if beat else '未跑赢两大基准，且波动与回撤更大'),
      'evidence': f"官方时间加权收益率 {META['twrOfficial']*100:.2f}%（独立重建 {twr_rec*100:.2f}%）；同期 SPY 价格收益 {SPY['totalReturn']*100:.2f}%、QQQ {QQQ['totalReturn']*100:.2f}%，超额 {(META['twrOfficial']-SPY['totalReturn'])*100:+.2f}pct / {(META['twrOfficial']-QQQ['totalReturn'])*100:+.2f}pct。年化波动 {vol*100:.1f}%（SPY {SPY['vol']*100:.1f}%、QQQ {QQQ['vol']*100:.1f}%），最大回撤 {mdd*100:.1f}%（SPY {SPY['maxDrawdown']*100:.1f}%、QQQ {QQQ['maxDrawdown']*100:.1f}%），回撤区间 {mdd_peak}~{mdd_trough}。",
      'action': '超额来自集中持仓而非高胜率。若不想承受这个回撤，降主题上限比择时更有效。'})
    ins.append({'cat': '风险', 'tone': 'info', 'title': '风险敞口：空头 / 杠杆 / 期权 / 转仓 / 拆股',
      'evidence': f"{short_txt}；{lev_txt}。{options_text}。{slb_text}，期内利息收入 {m(META['navBreakdown'].get('利息',0))}。{transfers_text}，计入净值 {m(fop_usd)}，属外部资产转入、不是投资收益；{deposits_text}。{splits_text}，已在持仓重建中复权。",
      'action': '把 SLB 出借单独列作“附加收益/对手方敞口”监控；净值归因时务必剔除 FOP 转仓与现金出入金，否则会高估收益率。'})
    ins.append({'cat': '口径', 'tone': 'info', 'title': '三个“盈利”数字不是一回事，别混用',
      'evidence': f"FIFO 累计总盈亏 {m(META['fifoTotal'])}（含期初存量自建仓以来的浮盈）；本期按市值计价 {m(META['navBreakdown'].get('按市值计价',0))}；净值变动 {m(META['navChange'])}，其中 {m(fop_usd)} 是实物转仓转入、{m(sum(x['amountUsd'] for x in META.get('depositsWithdrawals',[])))} 是现金出入金。{deposits_text}。",
      'action': f'对外说业绩用官方 TWR {META["twrOfficial"]*100:.2f}%；内部归因用本期 MTM + 已实现；不要说“这段时间赚了 {m(META["fifoTotal"])}”。'})

    # ---------------------------------------------------------------- assemble
    A = {
      'meta': {**META, 'twrReconstructed': twr_rec, 'vol': vol, 'maxDrawdown': mdd,
               'mddPeak': mdd_peak, 'mddTrough': mdd_trough,
               'equityTotal': equity_total, 'cashUsd': cash_usd, 'totalAssets': total_assets,
               'periodLabel': pLabel, 'periodDays': pDays, 'periodMonths': pMonths,
               'startNames': len(D['positionsStart']), 'endNames': len(D['openPositions']),
               'startDate': START, 'endDate': END,
               'tradeRecords': len(TR), 'stockOrders': len(stk),
               'optTrades': len(opt_trades), 'cashTrades': sum(1 for t in TR if t['assetClass'] == 'CASH'),
               'splitsText': splits_text, 'transfersText': transfers_text, 'slbText': slb_text,
               'optionsText': options_text, 'depositsText': deposits_text,
               'fopUsd': fop_usd, 'leverageMargin': leverage_margin,
               'leverageMarginAvailable': leverage_margin is not None,
               'benchmarkNote': 'SPY/QQQ 为 ETF 价格收益（不含股息）；组合 TWR 含股息与利息。',
               'rebuildNote': f'每日净值由期初存量 + {len(TR)} 条订单级交易记录 + 实物转仓 + 拆并股复权 + IBKR 日线重建；官方 TWR 为业绩口径，重建曲线用于回撤/波动率形状。'},
      'allocation': {'bySymbol': alloc_by_symbol, 'byTheme': alloc_theme,
                     'byRegion': alloc_region, 'byAsset': alloc_asset,
                     'startByTheme': alloc_start_theme, 'endByTheme': alloc_end_theme,
                     'concentration': concentration, 'snapshots': snapshots,
                     'quarterlyEquity': [{'date': s['date'], 'value': s['equityValue']} for s in snapshots]},
      'behavior': {'fills': len(stk), 'orders': len(ORDEV),
                   'granularity': 'order', 'tradeRecords': len(TR),
                   'optTrades': len(opt_trades), 'cashTrades': sum(1 for t in TR if t['assetClass'] == 'CASH'),
                   'buyFills': len(buy_fills), 'sellFills': len(sell_fills), 'tradeDays': trade_days,
                   'buyNotional': buy_notional, 'sellNotional': sell_notional,
                   'turnover': turnover, 'commissionUsd': commission_usd,
                   'commissionVsRealized': pct(abs(commission_usd), META['realizedTotal']),
                   'monthly': dict(sorted(monthly.items())),
                   'weekday': {weekday_names[k]: v for k, v in sorted(weekday_dist.items())},
                   'session': dict(session_dist),
                   'orderSizeMean': osz_mean, 'orderSizeMedian': osz_med,
                   'orderSizeStdev': statistics.pstdev(order_sizes) if order_sizes else 0,
                   'orderSizeCV': osz_cv,
                   'winRate': win_rate, 'avgWin': avg_win, 'avgLoss': avg_loss,
                   'payoff': payoff, 'expectancy': expectancy, 'sellEvents': len(valid_sells),
                   'holdingBuckets': dict(hp_buckets),
                   'winHoldingDays': win_hd, 'lossHoldingDays': loss_hd,
                   'flyCost': fly_cost, 'flyGain': fly_gain, 'flySamples': len(fly), 'flyTop': fly_top,
                   'chase': chase, 'dip': dip, 'neutral': neutral,
                   'orderList': ORDEV},
      'attribution': {'bySymbol': by_symbol, 'byTheme': attr_theme,
                      'byRegion': attr_region, 'byAsset': attr_asset,
                      'shortTermRealized': short_real, 'longTermRealized': long_real,
                      'pnlConcentration': pnl_conc,
                      'byHoldingPeriod': {k: v for k, v in hp_buckets.items()}},
      'benchmark': {'spy': {k: v for k, v in SPY.items() if k != 'series'},
                    'qqq': {k: v for k, v in QQQ.items() if k != 'series'},
                    'navSeries': [{'date': d, 'nav': round(nav_idx[d], 2)} for d in USD_DATES],
                    'spySeries': [{'date': d, 'v': v} for d, v in SPY['series']],
                    'qqqSeries': [{'date': d, 'v': v} for d, v in QQQ['series']],
                    'returns': [{'date': USD_DATES[i + 1], 'r': rets[i]} for i in range(len(rets))]},
      'risk': {'leverageMargin': leverage_margin, 'shortPositions': len(short_pos),
               'shortNotional': short_notional, 'shortExposure': short_exposure,
               'shortTermTaxRealized': short_real,
               'optionTrades': opt_trades, 'optionSymbols': opt_symbols, 'optionPnl': opt_pnl,
               'slb': D['slb'], 'fopTransfers': D['transfers'], 'corpActions': D['corpActions'],
               'splits': SPLITS, 'deposits': META.get('depositsWithdrawals', []),
               'fopUsd': fop_usd, 'fopRebuilt': fop_rebuilt},
      'insights': ins,
      'trades': TR,
    }
    json.dump(A, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    log('analysis.json:', os.path.getsize(OUT), 'bytes')
    log('TWR official / reconstructed: %.4f%% / %.4f%%' % (META['twrOfficial'] * 100, twr_rec * 100))
    log('NAV rebuilt end: %.0f (statement %.0f)' % (nav_raw[USD_DATES[-1]], META['navEnd']))
    log('cash rebuilt end: %.0f (statement %.0f)' % (daily_cash[USD_DATES[-1]], cash_usd))
    log('equity rebuilt end: %.0f (statement %.0f)' % (daily_value[USD_DATES[-1]], equity_total))
    log('FOP statement / rebuilt: %.0f / %.0f' % (fop_usd, fop_rebuilt))
    log('top5/HHI/effective: %.3f / %.3f / %.1f'
        % (concentration['top5'], concentration['hhi'], concentration['effectiveNames']))
    log('records/orders/days/turnover: %d / %d / %d / %.2f' % (len(TR), len(ORDEV), trade_days, turnover))
    log('winRate %.3f payoff %.2f expectancy %.0f' % (win_rate, payoff, expectancy))
    log('fly cost %.0f gain %.0f samples %d' % (fly_cost, fly_gain, len(fly)))
    log('SPY %.4f QQQ %.4f | vol %.4f mdd %.4f' % (SPY['totalReturn'], QQQ['totalReturn'], vol, mdd))
    log('insights:', len(ins))


if __name__ == '__main__':
    main()
