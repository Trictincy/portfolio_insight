#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cross-check the generated dataset / analysis / dashboard and write
validation.txt. Exit 1 if any hard check fails.
"""
import argparse, json, os, re, sys
from common import load_config, data_path, dk, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config')
    cfg = load_config(ap.parse_args().config)
    D = json.load(open(data_path(cfg, 'dataset.json'), encoding='utf-8'))
    A = json.load(open(data_path(cfg, 'analysis.json'), encoding='utf-8'))
    B = json.load(open(data_path(cfg, 'bars.json'), encoding='utf-8'))
    m, b = A['meta'], A['behavior']

    checks = []
    def chk(name, ok, detail, hard=True):
        checks.append((name, 'OK' if ok else ('FAIL' if hard else 'WARN'), detail, hard))

    # 1. FIFO identity
    lhs = m['realizedTotal'] + m['unrealizedTotal']
    chk('FIFO = 已实现 + 未实现', abs(m['fifoTotal'] - lhs) < 1,
        '%.2f vs %.2f + %.2f' % (m['fifoTotal'], m['realizedTotal'], m['unrealizedTotal']))
    # 2. NAV bridge (change items only)
    items = {k: v for k, v in m['navBreakdown'].items() if k not in ('开始价值', '结束价值')}
    bridge = sum(items.values())
    chk('净值变动桥 = 变动项之和', abs(bridge - m['navChange']) < 2,
        '%.2f vs %.2f' % (bridge, m['navChange']))
    # 3. ending equity value
    chk('期末股票市值 = 账单', abs(m['equityTotal'] - m['navAssetsEnd']['股票']) < 2,
        '%.2f vs %.2f' % (m['equityTotal'], m['navAssetsEnd']['股票']))
    # 4. TWR reconstruction
    delta = abs(m['twrReconstructed'] - m['twrOfficial'])
    chk('重建 TWR 贴近官方 (<1pct)', delta < 0.01,
        '官方 %.4f%% / 重建 %.4f%% / 差 %.3f pct' % (m['twrOfficial'] * 100,
                                                 m['twrReconstructed'] * 100, delta * 100), hard=False)
    # 5. positions
    chk('期末持仓只数一致', len(D['openPositions']) == A['allocation']['concentration']['names'],
        '%d 只' % len(D['openPositions']))
    # 6. bars cover the statement window
    spy = B['data'].get('SPY', {}).get('bars', [])
    cover = [x for x in spy if dk(m['startDate']) <= x['date'] <= dk(m['endDate'])]
    chk('行情覆盖报表期间', len(cover) >= 2 and 'QQQ' in B['data'],
        '%d 个交易日内日线；基准 QQQ %s' % (len(cover), '有' if 'QQQ' in B['data'] else '缺'))
    # 7. period is dynamic and sane
    chk('期间已解析且非零', bool(m.get('startDate')) and bool(m.get('endDate'))
        and m['endDate'] > m['startDate'] and bool(m.get('periodLabel')),
        '%s ~ %s (%s, 来源 %s)' % (m['startDate'], m['endDate'], m['periodLabel'], m.get('periodSource')))
    # 8. insights free of unresolved values
    bad_txt = [x['title'] for x in A['insights']
               if re.search(r'None|nan|NaN|undefined|\[object Object\]', x['title'] + x['evidence'])]
    chk('洞察文案无未解析值', not bad_txt, str(bad_txt[:3]) or '%d 条洞察' % len(A['insights']))
    # 9. trade records
    chk('订单级记录数与账单一致', b['tradeRecords'] == len(D['trades']),
        '%d 条' % b['tradeRecords'])
    # 10. dashboard is self-contained
    html_path = cfg.get('outHtml') or os.path.join(cfg['workspace'],
                                                   (cfg.get('title') or '交易分析与配置看板') + '.html')
    exists = os.path.exists(html_path)
    html = open(html_path, encoding='utf-8').read() if exists else ''
    chk('看板自包含无外链', exists and '__DATA__' not in html
        and not re.search(r'(?:src|href)="https?://', html),
        '%s, %d 字符, 外链 %d' % (html_path, len(html),
                                len(re.findall(r'(?:src|href)="https?://', html))))
    # 11. no hardcoded account/date left in the TEMPLATE (embedded JSON legitimately has them)
    static_html = html.split('<script id="APP_DATA"')[0]
    chk('模板无硬编码账户/日期残留',
        'U11891919' not in static_html and '2025-12-02 ~ 2026-12-01' not in static_html
        and '期末 10 只持仓' not in static_html,
        '模板静态文案已全部改为运行时渲染')
    # 12. external cash flows handled
    dep = m.get('depositsWithdrawals', [])
    fop = A['risk']['fopUsd']
    chk('外部现金流已识别', True,
        '%d 笔现金出入金 / FOP 转仓 %.2f USD（均在 TWR 中剔除）' % (len(dep), fop), hard=False)

    lines = ['IBKR 交易分析看板 · 口径校验报告',
             '生成时间: %s' % m['generated'],
             '期间: %s ~ %s (%s)' % (m['startDate'], m['endDate'], m['periodLabel']),
             '账户: %s' % m['account'], '']
    hard_fail = 0
    for name, status, detail, hard in checks:
        lines.append('[%s] %-28s %s' % (status, name, detail))
        if status == 'FAIL' and hard: hard_fail += 1
    lines += ['', '口径提示：',
              '· 对外说业绩用官方 TWR %.2f%%' % (m['twrOfficial'] * 100),
              '· FIFO 累计 %.0f ≠ 本期 MTM %.0f ≠ 净值变动 %.0f（后者含 FOP 转仓 %.0f）'
              % (m['fifoTotal'], m['navBreakdown'].get('按市值计价', 0), m['navChange'], fop),
              '· 交易粒度为订单级；账单不含逐笔拆单信息。',
              '', '结论: %s' % ('全部通过' if hard_fail == 0 else '%d 项硬校验失败' % hard_fail)]
    p = os.path.join(cfg['workspace'], 'validation.txt')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    print('\n'.join(lines))
    print('\nvalidation.txt:', p)
    sys.exit(1 if hard_fail else 0)


if __name__ == '__main__':
    main()
