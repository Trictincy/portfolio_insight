# 工作流、参数与口径详解

## 一键运行

`scripts/pipeline.py` 是唯一入口，自动完成「解析账单 → 拉行情 → 计算指标 → 生成看板 → 校验」。
所有中间产物写入 `--workspace` 指定的目录（默认当前工作区下的 `ibkr-insight-output/`）。

```bash
python3 scripts/pipeline.py \
  --statement "/Users/zhuangwenlei/Downloads/U11891919_20251202_20261201.csv" \
  --deposits  "/Users/zhuangwenlei/Downloads/Deposits_and_Withdrawals_-_12_Months.csv" \
  --workspace "/Users/zhuangwenlei/WorkBuddy/<session>/ibkr-insight-output" \
  --port 4001 --client-id 143 \
  --initial-margin 530895.85
```

`--deposits` 与 `--initial-margin` 可省略。省略出入金文件时按「期内无现金出入金」处理
（同时仍会检查账单「净资产值变更」中是否出现存款/取款项，若出现会告警）。

### 全部参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--statement` | 必填 | IBKR 完整活动账单 CSV 路径 |
| `--deposits` | 无 | 可选出入金 CSV 路径 |
| `--workspace` | `./ibkr-insight-output` | 输出目录（自动创建 `data/` 子目录） |
| `--host` | `127.0.0.1` | IB Gateway 主机 |
| `--port` | `4001` | IB Gateway API 端口（TWS 实盘常用 7496，模拟盘 7497） |
| `--client-id` | `143` | ibapi clientId，须避开网关已占用的 id |
| `--initial-margin` | 无 | 初始保证金占用（USD），用于杠杆指标；建议先由 IBKR 只读 MCP 的 `ib_account_summary` 取得后传入 |
| `--start` / `--end` | 自动 | 覆盖账单期间解析结果，格式 `YYYY-MM-DD` |
| `--skip-bars` | 否 | 复用 workspace 中已有的 `data/bars.json`（离线/复跑用） |
| `--offline` | 否 | 等价于 `--skip-bars`，且不要求 Gateway 在线 |
| `--title` | 交易分析与配置看板 | HTML 标题与文件名 |
| `--out-html` | 无 | 直接指定输出 HTML 绝对路径 |
| `--check-gateway` | 否 | 只做网关连通性预检并退出，不跑全流程 |

### 输出

```
<workspace>/config.json                 运行参数快照
<workspace>/data/dataset.json          统一数据集
<workspace>/data/bars.json             IBKR 日线行情快照
<workspace>/data/analysis.json         全部分析指标与洞察
<workspace>/交易分析与配置看板.html     自包含交互看板（单文件、离线可用）
<workspace>/validation.txt             口径校验结果
```

单独重跑某一步（都读同一个 `config.json`）：

```bash
python3 scripts/build_dataset.py   --config <workspace>/config.json
python3 scripts/fetch_bars.py      --config <workspace>/config.json
python3 scripts/analyze.py         --config <workspace>/config.json
python3 scripts/build_dashboard.py --config <workspace>/config.json
```

## 期间灵活性（重要）

**代码里没有任何写死的日期、"12 个月"、季度末列表、账户号或标的清单。**

- 报告期间从 `Statement.Period` 解析，支持中文月份（`十二月 2, 2025 - 十二月 1, 2026`）
  与英文月份；解析失败时依次回退到文件名中的 `YYYYMMDD_YYYYMMDD`、
  `交易` 段最早/最晚成交日；仍失败才要求 `--start/--end`。
- IBKR 历史行情的 `durationStr` 按 `(end-start).days + 缓冲` 动态计算：
  短区间用 `N D`，跨年用 `N Y`；行情按 `[start-缓冲, end+前瞻缓冲]` 截取，
  因此 3 个月、6 个月、24 个月都能跑。
- 季度末配置快照按实际区间自适应生成（区间短于一个季度时自动改用月末，
  并保证至少有起点与终点两个快照）。
- 拆股/并股从 `公司行动` 描述动态解析比例与生效日，按生效日前后复权持仓数量；
  没有公司行动就不做任何复权。
- 期权代码从 `金融产品信息` 的「人类可读 → OCC」别名表动态映射。
- 港股/时区判断以成交币种 `HKD` 为主，`assets/classification.json` 的 `hkSymbols` 仅作兜底。
- 所有洞察文案、HTML 标题/徽章/说明文字中的日期、账户、只数、金额、标的、
  FOP 转仓、SLB、拆股细节，全部由数据渲染，绝不写死。

## 数据源与只读保证

1. 唯一必需输入：IBKR 完整活动账单 CSV。
2. 可选输入：出入金 CSV（无数据行时等价于"无出入金"）。
3. 行情：IB Gateway / TWS 的 `reqHistoricalData`（只读），端口默认 4001。
4. 账户摘要（可选）：由调用方通过 IBKR 只读 MCP 取得 `--initial-margin` 传入。

**脚本不调用任何下单/改单接口，不注册 order tools，不修改账户。**
行情连接使用独立 clientId，并在结束后 `disconnect()`。

## 口径（三个"盈利"数字别混用）

| 口径 | 来源 | 含义 |
|---|---|---|
| FIFO 累计总盈亏 | `已实现和未实现的表现总结` col15 合计 | 含期初存量自建仓以来的浮盈 |
| 本期按市值计价 | `净资产值变更.按市值计价` | 本期 MTM 变动 |
| 净值变动 | `净资产值.总数` 期末 − 期初 | 含 FOP 实物转仓、现金出入金等外部流入 |

- **对外说业绩用官方 TWR**（`净资产值` 段给出的时间加权收益率）。
- 独立重建的 TWR 用于校验与回撤/波动率曲线形状；两者相差通常 < 0.1pct。
- 时间加权收益必须剔除外部现金流：FOP 转仓按转入当日市值、现金出入金按发生额，
  在日收益计算中从当日净值里扣除。
- 基准为 SPY / QQQ ETF **价格收益**（不含股息）；组合 TWR 含股息与利息。
- HKD→USD 用账单 `外汇结余` 的收盘汇率；期初近似用其成本基础汇率。
- 交易粒度为**订单级**：账单「交易」段把同一订单的多笔成交合并为一行，
  因此不计算"拆单笔数 / 平均每单几笔"。金额与逐笔口径完全一致。

## 已知限制

- 期初存量持仓的真实建仓日与成本不在账单内，其持有期以报告期首日起算（左截断），
  会低估长持天数；税务口径的短期/长期拆分来自 IBKR 官方数据，不受影响。
- 「卖飞成本」「追涨 vs 逢低」用卖出/买入后 20 个交易日收盘价估算，属机会成本近似；
  期末附近若取不到 20 日后续行情，该样本自动跳过（短区间时样本可能很少）。
- 财报窗口检验默认不做（原始需求已撤销）；交易时段/星期分布保留。
- 证券出借（SLB）按「在 IB 的股份」计入日度净值，未单独扣除对手方抵押品风险。
- 行业/地区/主题分类来自 `assets/classification.json`，是人工映射而非外部数据源；
  遇到新标的请先补映射再复跑，否则归入「其他」。
- 本报告基于历史数据分析，**不构成投资建议**。

## 故障排查

- **连不上 Gateway**：先确认 IB Gateway/TWS 已登录、API 已启用、端口与 `--port` 一致、
  未勾选 "Read-Only API" 以外的限制；用 `--check-gateway` 单独预检。
  注意 IBKR 每周会强制断线重连，且历史行情请求有 pacing 限制（脚本已内置 0.75s 间隔）。
- **段名对不上（英文版账单）**：打印所有段名确认实际命名，再在 `scripts/common.py`
  的 `SECTION_ALIASES` 中补充映射，不要盲改列索引。
  ```bash
  python3 -c "import csv,collections;print(collections.Counter(r[0] for r in csv.reader(open('FILE')) if r))"
  ```
- **港股拉取报 10314 "End Date/Time ... invalid"**：IBKR 对非美交易所（SEHK 等）合约
  不接受 `... US/Eastern` 这种带时区后缀的 `endDateTime`，会直接拒绝请求（美股却正常）。
  `fetch_bars.py` 已统一改用 UTC 记法 `YYYYMMDD-HH:MM:SS`（实测对 US/HK 全部有效），
  不要改回带时区的写法。
- **某个标的取不到日线**：检查 `金融产品信息` 的 conId / 交易所 / secType；
  已退市或代码变更的标的会被记入 `bars.json` 的 `failures`，持仓重建时按最近可用收盘价估值。
- **重建 TWR 与官方差异大**：多为拆股或转仓未识别。检查 `dataset.json` 的 `splits`、
  `transfers`、`depositsWithdrawals` 是否完整，必要时用 `--start/--end` 覆盖期间。
- **HTML 里出现 `NaN` / `undefined`**：运行 `python3 scripts/validate.py --config ...` 定位；
  常见原因是某分类全为空导致除零，看板渲染函数已做空值保护。
