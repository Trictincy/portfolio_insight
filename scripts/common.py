#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the IBKR portfolio insight pipeline.

Nothing in this module hardcodes an account, a date, a symbol list, or a period
length. All runtime parameters come from config.json (written by pipeline.py).
"""
import csv, datetime, json, os, re, sys

# ------------------------------------------------------------------ config
DEFAULT_CONFIG_NAME = 'config.json'

def skill_dir():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load_config(path=None):
    """Resolve config from explicit --config, env var, or nearest workspace."""
    p = path or os.environ.get('IBKR_INSIGHT_CONFIG')
    if not p:
        # allow running a single script from inside its workspace
        for cand in (os.path.join(os.getcwd(), DEFAULT_CONFIG_NAME),
                     os.path.join(os.getcwd(), 'data', DEFAULT_CONFIG_NAME)):
            if os.path.exists(cand):
                p = cand
                break
    if not p or not os.path.exists(p):
        raise SystemExit('ERROR: config.json not found. Run pipeline.py first, '
                         'or pass --config /path/to/config.json')
    with open(p, encoding='utf-8') as f:
        cfg = json.load(f)
    cfg['_configPath'] = os.path.abspath(p)
    cfg.setdefault('workspace', os.path.dirname(os.path.abspath(p)))
    cfg.setdefault('dataDir', os.path.join(cfg['workspace'], 'data'))
    cfg.setdefault('skillDir', skill_dir())
    os.makedirs(cfg['dataDir'], exist_ok=True)
    return cfg

def save_config(cfg):
    p = cfg.get('_configPath') or os.path.join(cfg['workspace'], DEFAULT_CONFIG_NAME)
    out = {k: v for k, v in cfg.items() if not k.startswith('_')}
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return p

def data_path(cfg, name):
    return os.path.join(cfg['dataDir'], name)

# ------------------------------------------------------------------ csv utils
def g(r, i, default=''):
    return r[i] if len(r) > i else default

def num(x, default=0.0):
    if x is None: return default
    s = str(x).strip()
    if s in ('', '--', '-', 'N/A'): return default
    try:
        return float(s.replace(',', '').replace('%', '').replace(' ', ''))
    except ValueError:
        return default

def read_csv(path):
    with open(path, encoding='utf-8-sig') as f:
        return [r for r in csv.reader(f) if r]

# Section names may differ between Chinese and English statement exports.
# Extend this map when a new export language is encountered; never guess column indexes.
SECTION_ALIASES = {
    'Statement':        ('Statement',),
    '账户信息':          ('账户信息', 'Account Information'),
    '净资产值':          ('净资产值', 'Net Asset Value'),
    '净资产值变更':       ('净资产值变更', 'Change in NAV'),
    '按市值计算的表现总结': ('按市值计算的表现总结', 'Performance Summary in Base Currency', 'MTM Performance Summary'),
    '未平仓持仓':         ('未平仓持仓', 'Open Positions'),
    '已实现和未实现的表现总结': ('已实现和未实现的表现总结', 'Realized & Unrealized Performance Summary'),
    '交易':              ('交易', 'Trades'),
    '金融产品信息':       ('金融产品信息', 'Financial Instrument Information'),
    '本月和本年截至现在表现总结': ('本月和本年截至现在表现总结', 'Month & Year to Date Performance Summary'),
    '外汇结余':          ('外汇结余', 'Foreign Currency Balances'),
    '现金报告':          ('现金报告', 'Cash Report'),
    '公司行动':          ('公司行动', 'Corporate Actions'),
    '转账':              ('转账', 'Transfers'),
    '股票收益提升计划股证券出借': ('股票收益提升计划股证券出借', 'Stock Yield Enhancement Program Securities Lent'),
    '股息':              ('股息', 'Dividends'),
    '代扣税':            ('代扣税', 'Withholding Tax'),
    '利息':              ('利息', 'Interest'),
    '交易费用':          ('交易费用', 'Trading Fees'),
}

def sec(rows, key, kind='Data'):
    """Rows of a named section, optionally filtered by row type (col 1)."""
    names = SECTION_ALIASES.get(key, (key,))
    out = []
    for r in rows:
        if not r or r[0] not in names: continue
        if kind is None or g(r, 1) == kind: out.append(r)
    return out

# ------------------------------------------------------------------ period
CN_MONTHS = {'一月':1,'二月':2,'三月':3,'四月':4,'五月':5,'六月':6,
             '七月':7,'八月':8,'九月':9,'十月':10,'十一月':11,'十二月':12}
EN_MONTHS = {m.lower(): i+1 for i, m in enumerate(
    ['January','February','March','April','May','June','July','August',
     'September','October','November','December'])}
EN_MONTHS.update({m[:3].lower(): i+1 for i, m in enumerate(
    ['January','February','March','April','May','June','July','August',
     'September','October','November','December'])})

def _parse_one_date(s):
    s = (s or '').strip()
    m = re.match(r'^(\d{4})[-/](\d{1,2})[-/](\d{1,2})', s)
    if m:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.match(r'^([\u4e00-\u9fffA-Za-z]+)\s+(\d{1,2}),\s*(\d{4})', s)
    if m:
        key = m.group(1)
        mon = CN_MONTHS.get(key) or EN_MONTHS.get(key.lower())
        if mon:
            return datetime.date(int(m.group(3)), mon, int(m.group(2)))
    # "2 December 2025"
    m = re.match(r'^(\d{1,2})\s+([\u4e00-\u9fffA-Za-z]+)\s+(\d{4})', s)
    if m:
        key = m.group(2)
        mon = CN_MONTHS.get(key) or EN_MONTHS.get(key.lower())
        if mon:
            return datetime.date(int(m.group(3)), mon, int(m.group(1)))
    return None

def parse_period(text):
    """Return (start, end) ISO strings from Statement.Period, or (None, None)."""
    if not text: return None, None
    parts = re.split(r'\s+[-–—~]\s+|\s+to\s+', str(text).strip())
    if len(parts) < 2: return None, None
    a, b = _parse_one_date(parts[0]), _parse_one_date(parts[1])
    if not a or not b: return None, None
    if a > b: a, b = b, a
    return a.isoformat(), b.isoformat()

def period_from_filename(path):
    base = os.path.basename(path or '')
    m = re.search(r'(\d{8})[_\-](\d{8})', base)
    if m:
        try:
            a = datetime.datetime.strptime(m.group(1), '%Y%m%d').date()
            b = datetime.datetime.strptime(m.group(2), '%Y%m%d').date()
            return a.isoformat(), b.isoformat()
        except ValueError:
            pass
    return None, None

def period_from_trades(rows):
    ds = []
    for r in rows:
        if r and r[0] in SECTION_ALIASES['交易'] and g(r, 1) == 'Data' and g(r, 2) == 'Order':
            m = re.match(r'^(\d{4}-\d{2}-\d{2})', g(r, 6))
            if m: ds.append(m.group(1))
    if not ds: return None, None
    return min(ds), max(ds)

def resolve_period(cfg, rows):
    """Explicit --start/--end > Statement.Period > filename > trades."""
    if cfg.get('start') and cfg.get('end'):
        return cfg['start'], cfg['end'], 'command line override'
    meta = {}
    for r in sec(rows, 'Statement'):
        meta[g(r, 2)] = g(r, 3)
    for r in sec(rows, '账户信息'):
        meta[g(r, 2)] = g(r, 3)
    a, b = parse_period(meta.get('Period') or meta.get('期间'))
    if a: return a, b, 'Statement.Period'
    a, b = period_from_filename(cfg.get('statement'))
    if a: return a, b, 'filename'
    a, b = period_from_trades(rows)
    if a: return a, b, 'trade dates (fallback; may understate the statement window)'
    raise SystemExit('ERROR: cannot determine statement period. Pass --start/--end explicitly.')

# ------------------------------------------------------------------ classification
def load_classification(cfg):
    p = cfg.get('classification') or os.path.join(cfg['skillDir'], 'assets', 'classification.json')
    with open(p, encoding='utf-8') as f:
        return json.load(f)

def classify(sym, cls, is_option=False, currency=None):
    if is_option:
        s = cls['optionSector']
    else:
        s = cls['sectors'].get(sym) or cls['currencySector'].get(sym) or (
            cls['currencySector'].get(currency) if currency else None) or cls['default']
    name = s['sector']
    asset = ('ETF' if 'ETF' in name else '期权' if name == '期权'
             else '外汇' if name == '外汇' else '个股')
    return {'sector': name, 'region': s['region'], 'theme': s['theme'], 'assetGroup': asset}

def hk_symbols(cls):
    return set(cls.get('hkSymbols', []))

# ------------------------------------------------------------------ dates / tz
def dk(x):
    """ISO or YYYYMMDD -> YYYYMMDD."""
    return (x or '').replace('-', '')[:8]

def iso(x):
    x = dk(x)
    return x[:4] + '-' + x[4:6] + '-' + x[6:8] if len(x) == 8 else x

try:
    from zoneinfo import ZoneInfo
    NY = ZoneInfo('America/New_York')
    HK = ZoneInfo('Asia/Hong_Kong')
    HAS_TZ = True
except Exception:
    HAS_TZ = False

def local_time(dtstr, is_hk, fallback_date):
    """Statement timestamps are America/New_York wall clock.
    HKD-denominated instruments are shown in Asia/Hong_Kong local time.
    Returns (localized datetime or None, local ISO date, decimal hour).
    """
    try:
        d, t = dtstr.split(';')
        naive = datetime.datetime.strptime(d + t, '%Y%m%d%H%M%S')
    except Exception:
        return None, fallback_date, 0.0
    if HAS_TZ:
        loc = naive.replace(tzinfo=NY).astimezone(HK if is_hk else NY)
        return loc, loc.strftime('%Y-%m-%d'), loc.hour + loc.minute / 60.0
    off = 12 if is_hk else 0        # rough fallback when zoneinfo is unavailable
    loc = naive + datetime.timedelta(hours=off)
    return loc, loc.strftime('%Y-%m-%d'), loc.hour + loc.minute / 60.0

def session_of(is_hk, hour):
    if is_hk:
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

def stmt_dt(s):
    """'2026-01-12, 21:06:57' -> ('20260112;210657', '20260112')"""
    try:
        d, t = s.split(',')
        d, t = d.strip(), t.strip()
        return d.replace('-', '') + ';' + t.replace(':', ''), d.replace('-', '')
    except Exception:
        return '', ''

# ------------------------------------------------------------------ misc
def quarter_ends(start_iso, end_iso):
    """Adaptive snapshot dates inside the actual statement window.

    Long windows -> calendar quarter ends. Short windows -> month ends.
    Always includes the first and last trading-day-aligned dates, and never
    returns fewer than 2 points (so start-vs-end charts still render).
    """
    s = datetime.date.fromisoformat(start_iso)
    e = datetime.date.fromisoformat(end_iso)
    months = (e.year - s.year) * 12 + (e.month - s.month)
    qends = []
    y, m = s.year, s.month
    while (y, m) <= (e.year, e.month):
        if m in (3, 6, 9, 12):
            qends.append(datetime.date(y, m, 31 if m in (3, 12) else 30))
        m += 1
        if m == 13: y, m = y + 1, 1
    pts = [d for d in qends if s <= d <= e]
    if months < 6 or len(pts) < 2:
        mend = []
        y, m = s.year, s.month
        while (y, m) <= (e.year, e.month):
            nxt = datetime.date(y + (m == 12), 1 if m == 12 else m + 1, 1)
            last = nxt - datetime.timedelta(days=1)
            if s <= last <= e: mend.append(last)
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        pts = mend if len(mend) > len(pts) else pts
    out = [s] + [d for d in pts if d > s and d < e] + [e]
    # de-duplicate, keep order
    seen, res = set(), []
    for d in out:
        if d.isoformat() not in seen:
            seen.add(d.isoformat()); res.append(d.strftime('%Y%m%d'))
    return res

def log(*a):
    print(*a, flush=True)
