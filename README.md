# IBKR 交易分析与配置看板（ibkr-portfolio-insight）

一个把 IBKR 报表转成**单文件、离线可用、可筛选交互看板**的分析流水线。

它会回答这些问题：

- 我的持仓配置画像是什么（资产类别 / 行业 / 地区 / 主题 / 集中度）？
- 我的交易习惯如何（订单数、胜率、盈亏比、期望值、时段与星期分布、持仓周期）？
- 盈亏来自哪里（按标的、按时间、已实现 vs 未实现、卖飞成本、避损收益）？
- 有没有行为偏差（追涨 / 逢低、过度交易、仓位差异、费用拖累）？
- 相对 SPY / QQQ 是否跑赢（时间加权收益、回撤、波动率）？
- 官方 TWR 与独立重建的 TWR 是否一致？

看板是**一个自包含 HTML 文件**，不依赖 CDN、不需要联网加载资源，可直接用浏览器打开。
全流程只读：只读取本地 CSV 和 IBKR Gateway 的历史行情，**不下单、不改单、不修改账户**。

---

## 1. 需要上传的两个数据文件

### ① 活动报表（Activity Statement）—— 必需

IBKR 导出的**完整活动账单 CSV**，例如 `U11891919_20251202_20261201.csv` 这种格式。
它是分析的主数据源，包含：

- `Statement`：报告期间、生成时间
- `净资产值` / `净资产值变更`：期初/期末 NAV、官方 TWR、NAV 桥
- `已实现和未实现的表现总结`：按标的 FIFO 盈亏（盈亏归因主数据源）
- `交易`：订单级成交记录（交易明细主数据源）
- `金融产品信息`：标的元数据、期权代码别名
- `公司行动`：拆股 / 并股
- `转账`：FOP 实物转仓
- `外汇结余`：汇率
- 股息、利息、税、证券出借等现金事件

程序按**订单级颗粒度**处理：同一订单的多笔成交在账单里已合并为一行，因此不计算“拆单笔数”。
不再需要旧版的 `15个月交易记录和盈亏表现.csv`。

### ② 交易分配报表 —— 可选，但建议提供

在项目实现中，这个文件对应 IBKR 导出的**存取款 / 现金流 CSV**，文件名通常形如
`Deposits_and_Withdrawals_-_12_Months.csv`。如果你在 IBKR 界面把这类报表称为
“交易分配报表”，导出相同格式的 CSV 即可。

它的表头是：

```text
ClientAccountID, Date/Time, Type, Description, Amount, CurrencyPrimary, SettleDate
```

- 文件**只有表头、没有数据行**也合法，表示期间无现金出入金。
- 有数据行时，记录会作为**外部现金流**加入现金余额，并在时间加权收益（TWR）中剔除，
  否则出入金会污染收益率。
- 即使不提供该文件，程序仍会检查活动报表「净资产值变更」段中是否出现存款/取款并告警。

> 两个文件之外，还需要 IBKR Gateway / TWS 提供历史日线行情；这不是数据文件，而是本地服务。

---

## 2. 环境准备：启动 IBKR Gateway

行情拉取通过 IBKR 官方 `ibapi` 只读接口完成，因此运行前必须：

1. 启动 **IB Gateway** 或 **TWS** 并登录账户。
2. 进入 `Configure → Settings → API → Settings`，勾选：
   - **Enable ActiveX and Socket Clients**
3. 确认 API 端口：
   - IB Gateway 默认 **4001**
   - TWS 实盘常用 **7496**，模拟盘常用 **7497**
4. Gateway 需保持登录状态，直到行情拉取结束。

先做连通性预检，避免整条流水线空跑：

```bash
python3 scripts/pipeline.py --check-gateway --port 4001
```

预检失败时先解决 Gateway 问题，不要继续跑全流程。

---

## 3. 一键运行

```bash
python3 scripts/pipeline.py \
  --statement  "<活动报表.csv>" \
  --deposits   "<交易分配报表/存取款.csv>" \
  --workspace  "<输出目录>" \
  --port 4001 \
  --client-id 143 \
  --initial-margin <可选，初始保证金占用 USD>
```

- `--deposits` 可省略；省略时按“期内无现金出入金”处理。
- `--initial-margin` 可省略；看板会标注“未采集”。
- `--client-id` 需避开 Gateway 上已占用的 client id，默认 `143`。
- `--start` / `--end` 可覆盖账单期间解析结果，格式 `YYYY-MM-DD`。
- `--offline` 或 `--skip-bars` 可复用工作区已有 `data/bars.json` 离线复跑。

### 输出文件

```text
<workspace>/config.json                    运行参数快照
<workspace>/data/dataset.json              统一数据集
<workspace>/data/bars.json                 IBKR 日线行情快照
<workspace>/data/analysis.json             全部分析指标与洞察
<workspace>/交易分析与配置看板.html        自包含交互看板
<workspace>/validation.txt                 口径校验结果
```

打开 `交易分析与配置看板.html` 即可查看结果；里面有 9 个标签页，包括总览、
配置画像、交易习惯、盈亏归因、行为偏差、基准与净值、交易明细、数据口径、洞察报告。

### 只重跑某一步

所有脚本读同一个 `config.json`：

```bash
python3 scripts/build_dataset.py   --config <workspace>/config.json
python3 scripts/fetch_bars.py      --config <workspace>/config.json
python3 scripts/analyze.py         --config <workspace>/config.json
python3 scripts/build_dashboard.py --config <workspace>/config.json
python3 scripts/validate.py        --config <workspace>/config.json
```

---

## 4. 在 WorkBuddy 中直接使用

本仓库根目录就是一个可安装的 skill。把仓库克隆到用户级 skill 目录：

```bash
git clone https://github.com/Trictincy/portfolio_insight.git \
  ~/.workbuddy/skills/ibkr-portfolio-insight
```

之后在 WorkBuddy 里上传两个 CSV，并说“分析我的 IBKR 交易”即可触发。
skill 会**第一步提醒你打开 IBKR Gateway**，确认后才继续执行，避免空跑。

---

## 5. 重要口径

几个容易混淆的数字：

| 口径 | 含义 |
|---|---|
| 官方 TWR | 账单「净资产值」段给出的时间加权收益率，**对外业绩用这个** |
| 重建 TWR | 程序独立计算，用于校验和回撤曲线形状，通常与官方相差 < 0.1pct |
| FIFO 累计总盈亏 | 含期初存量持仓自建仓以来的浮盈 |
| 本期 MTM | 仅报告期内的按市值计价变动 |
| 净值变动 | 期末 NAV − 期初 NAV，含 FOP 转仓、现金出入金等外部流入 |

其他约定：

- 基准 SPY / QQQ 使用**价格收益**（不含股息）；组合 TWR 含股息与利息。
- 时间加权收益已剔除 FOP 转仓与现金出入金。
- 交易粒度为**订单级**，不计算逐笔成交拆分。
- 涨红跌绿，符合中国市场习惯。
- 所有金额与收益基于历史数据，**不构成投资建议**。

---

## 6. 可配置项

- `assets/classification.json`：行业 / 地区 / 主题映射与基准列表。
  遇到新标的或想改分类，编辑这个文件后重跑，不要改脚本里的判断逻辑。
- `references/statement_format.md`：活动报表各段落与列索引说明。
- `references/workflow.md`：全部参数、输出、口径、已知限制与故障排查。

---

## 7. 期间灵活性

代码里没有写死“12 个月”、账户号、标的清单或日期。

- 报告期间从 `Statement.Period` 解析，支持中文 / 英文月份。
- 行情请求区间、快照数量、前瞻缓冲都按实际区间动态计算。
- 拆股比例与生效日从「公司行动」描述解析。
- 期权代码从「金融产品信息」的别名表动态映射。
- 港股时区按成交币种 `HKD` 判断。

因此 3 个月、6 个月、24 个月或任意起止日期的同格式账单都可直接使用。

---

## 8. 已知限制

- 期初存量持仓的真实建仓日不在账单内，持有期从报告期首日起算（左截断）。
- 「卖飞成本」「追涨 vs 逢低」用卖出/买入后 20 个交易日收盘价估算，属机会成本近似。
- 证券出借（SLB）按「在 IB 的股份」计入日度净值，未单独扣除对手方抵押品风险。
- 行业 / 地区 / 主题分类来自人工映射，新标的需先补 `assets/classification.json`。
- 财报窗口检验默认不做；保留交易时段与星期分布。
- 本报告基于历史数据分析，**不构成投资建议**。

---

## 9. 仓库结构

```text
SKILL.md                       skill 定义、触发方式与第 0 步 Gateway 提醒
scripts/
  pipeline.py                  一键编排入口（含 Gateway 预检）
  common.py                    通用配置、期间解析、段名别名、分类、时区
  build_dataset.py             解析活动报表 + 出入金，生成统一数据集
  fetch_bars.py                通过 IBKR Gateway 拉取日线行情
  analyze.py                   计算指标与洞察
  build_dashboard.py           生成自包含 HTML 看板
  validate.py                  口径校验
references/
  statement_format.md          活动报表段落与列索引
  workflow.md                  参数、口径、限制、排障
assets/
  classification.json          可编辑的行业 / 地区 / 主题映射
legacy_workspace_scripts/       早期工作区脚本存档，流水线不使用
dist/
  ibkr-portfolio-insight.zip   可直接分发安装的 skill 压缩包
  ibkr-portfolio-insight.zip.b64
  rebuild_zip.py               从 Base64 重建 zip
```

---

## 10. 安全与免责声明

- 全程只读：不调用任何下单 / 改单接口，不修改账户。
- HTML 自包含、离线可用，不依赖外部 CDN。
- 基于历史数据分析，不构成任何投资建议。
