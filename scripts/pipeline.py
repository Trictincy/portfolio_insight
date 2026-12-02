#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command orchestration for the IBKR portfolio insight skill.

  python3 pipeline.py --statement <activity.csv> [--deposits <deposits.csv>]
                      [--workspace <dir>] [--port 4001] [--client-id 143]
                      [--initial-margin 530895.85] [--start/--end]
                      [--skip-bars | --offline] [--check-gateway]

A gateway preflight runs BEFORE any expensive work: if the API socket is not
listening, the pipeline exits immediately with a clear instruction instead of
wasting time/tokens on a doomed run.
"""
import argparse, csv, datetime, glob, json, os, re, socket, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import skill_dir  # noqa: E402


def looks_like_statement(path):
    try:
        with open(path, encoding='utf-8-sig') as f:
            for i, line in enumerate(f):
                if i > 8: break
                if line.startswith('Statement,') or line.startswith('"Statement",'):
                    return True
    except Exception:
        pass
    return False


def auto_find(kind):
    dl = os.path.join(os.path.expanduser('~'), 'Downloads')
    if kind == 'statement':
        pats = ['U*_*.csv', '*Activity*.csv', '*activity*.csv']
    else:
        pats = ['*Deposits*Withdrawals*.csv', '*deposits*withdrawals*.csv']
    seen = []
    for p in pats:
        for f in glob.glob(os.path.join(dl, p)):
            if f not in seen: seen.append(f)
    if kind == 'statement':
        seen = [f for f in seen if looks_like_statement(f)]
    if not seen: return None
    return max(seen, key=os.path.getmtime)


def preflight(host, port, timeout=2.0):
    try:
        s = socket.create_connection((host, port), timeout=timeout)
        s.close()
        return True, 'IB Gateway %s:%d 可达' % (host, port)
    except Exception as e:
        return False, ('无法连接 IB Gateway %s:%d（%s）。\n'
                       '请先启动 IB Gateway / TWS，登录账户，并在 '
                       'Configure → Settings → API → Settings 中勾选 '
                       '"Enable ActiveX and Socket Clients"，确认 API 端口为 %d。\n'
                       '若使用 TWS 实盘/模拟盘，端口可能是 7496 / 7497，请用 --port 指定。'
                       % (host, port, type(e).__name__, port))


def run(script, cfg, extra=None):
    cmd = [sys.executable, os.path.join(HERE, script), '--config', cfg['_configPath']]
    if extra: cmd += extra
    print('\n=== %s ===' % script, flush=True)
    r = subprocess.run(cmd, cwd=HERE)
    if r.returncode != 0:
        raise SystemExit('ERROR: %s failed (exit %d). Fix the issue above and re-run.'
                         % (script, r.returncode))


def main():
    ap = argparse.ArgumentParser(description='IBKR 交易分析与配置看板 一键生成')
    ap.add_argument('--statement', help='IBKR 完整活动账单 CSV')
    ap.add_argument('--deposits', help='可选：出入金 CSV')
    ap.add_argument('--workspace', default=os.path.join(os.getcwd(), 'ibkr-insight-output'))
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=4001)
    ap.add_argument('--client-id', type=int, default=143)
    ap.add_argument('--initial-margin', type=float, default=None,
                    help='初始保证金占用 USD（可选，建议由 IBKR 只读账户摘要取得）')
    ap.add_argument('--start', default=None, help='覆盖账单期间起点 YYYY-MM-DD')
    ap.add_argument('--end', default=None, help='覆盖账单期间终点 YYYY-MM-DD')
    ap.add_argument('--fx-hkd-usd', type=float, default=None)
    ap.add_argument('--title', default='交易分析与配置看板')
    ap.add_argument('--out-html', default=None)
    ap.add_argument('--classification', default=None)
    ap.add_argument('--skip-bars', action='store_true', help='复用已有 data/bars.json')
    ap.add_argument('--offline', action='store_true', help='等价于 --skip-bars，且不要求 Gateway 在线')
    ap.add_argument('--check-gateway', action='store_true', help='只做网关预检并退出')
    a = ap.parse_args()

    skip_bars = a.skip_bars or a.offline
    ok, msg = preflight(a.host, a.port)
    print('[Gateway 预检] ' + msg, flush=True)
    if a.check_gateway:
        sys.exit(0 if ok else 1)
    if not ok and not a.offline:
        raise SystemExit('\n' + msg + '\n\n预检未通过，已中止（未执行任何分析，避免空跑）。'
                         'Gateway 就绪后重新运行即可。')
    if not ok and a.offline:
        print('[离线模式] 跳过行情拉取，复用已有 bars.json', flush=True)

    statement = a.statement or auto_find('statement')
    if not statement or not os.path.exists(statement):
        raise SystemExit('ERROR: 找不到活动账单 CSV。请用 --statement 指定路径。')
    if not looks_like_statement(statement):
        raise SystemExit('ERROR: 指定的文件不像 IBKR 完整活动账单（缺少 Statement 段）：%s' % statement)
    deposits = a.deposits or auto_find('deposits')
    if deposits and not os.path.exists(deposits): deposits = None

    ws = os.path.abspath(os.path.expanduser(a.workspace))
    data_dir = os.path.join(ws, 'data')
    os.makedirs(data_dir, exist_ok=True)
    if skip_bars and not os.path.exists(os.path.join(data_dir, 'bars.json')):
        raise SystemExit('ERROR: --skip-bars/--offline 要求 %s 已存在。请先联网跑一次。'
                         % os.path.join(data_dir, 'bars.json'))

    cfg = {
        'statement': os.path.abspath(statement),
        'deposits': os.path.abspath(deposits) if deposits else None,
        'workspace': ws, 'dataDir': data_dir,
        'skillDir': skill_dir(),
        'host': a.host, 'port': a.port, 'clientId': a.client_id,
        'initialMargin': a.initial_margin,
        'start': a.start, 'end': a.end,
        'fxHkdUsd': a.fx_hkd_usd,
        'title': a.title, 'outHtml': a.out_html,
        'classification': a.classification,
        'generatedAt': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }
    cfg_path = os.path.join(ws, 'config.json')
    with open(cfg_path, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    cfg['_configPath'] = cfg_path
    print('statement : %s' % statement, flush=True)
    print('deposits  : %s' % (deposits or '(未提供 / 期内无出入金)'), flush=True)
    print('workspace : %s' % ws, flush=True)

    run('build_dataset.py', cfg)
    if not skip_bars:
        run('fetch_bars.py', cfg)
    run('analyze.py', cfg)
    run('build_dashboard.py', cfg)
    try:
        run('validate.py', cfg)
    except SystemExit:
        print('WARNING: validation reported issues (see validation.txt).', flush=True)

    out = cfg.get('outHtml') or os.path.join(ws, (cfg.get('title') or '交易分析与配置看板') + '.html')
    print('\n=== 完成 ===', flush=True)
    print('看板：' + out, flush=True)
    print('中间数据：' + data_dir, flush=True)
    print('校验报告：' + os.path.join(ws, 'validation.txt'), flush=True)
    print(out)


if __name__ == '__main__':
    main()
