---
name: ibkr-portfolio-insight
description: 基于 IBKR 完整活动账单 CSV（及可选的出入金 CSV）+ IBKR Gateway 只读历史行情，生成自包含的交互式「交易分析与配置看板」HTML（配置画像、交易习惯、盈亏归因、行为偏差、基准对比、可筛选交易明细、内嵌洞察报告）。当用户上传 IBKR 活动账单 / 对账单 / 交易记录 CSV，或要求分析持仓配置、交易习惯、盈亏原因、跑赢基准与否、生成交易分析看板/洞察报告时使用。期间长度不必是 12 个月，程序按账单 Statement.Period 自适应。触发词：IBKR 账单分析、交易分析看板、持仓配置画像、盈亏归因、交易复盘、活动账单、对账单分析、portfolio insight。
agent_created: true
version: 1.0.0
---

# IBKR 交易分析与配置看板

把 IBKR 完整活动账单转成一份单文件、离线可用、可筛选的交互式 HTML 看板，
并内嵌带数据依据的洞察报告。全程只读，不下单、不修改账户。

## 第 0 步（强制，必须最先执行）：提醒打开 IBKR Gateway

**本 skill 一被触发，第一个动作就是发出下面的提醒并等待用户确认。在用户确认之前，
禁止读取 CSV、禁止调用任何工具、禁止运行任何脚本、禁止开始分析** —— 因为行情拉取依赖
IB Gateway，网关未启动会让整条流水线空跑、白白消耗 token。

用 `AskUserQuestion`（或等价的显式提问）向用户发出：

> ⚠️ **请先启动 IB Gateway / TWS 并登录账户**，确认
> `Configure → Settings → API → Settings` 中已勾选 **Enable ActiveX and Socket Clients**，
> API 端口为 **4001**（TWS 实盘 7496 / 模拟盘 7497 时请告知我改用 `--port`）。
> Gateway 需要保持登录状态，直到行情拉取完成。

选项（三个，第一个为推荐）：

| 选项 | 后续动作 |
|---|---|
| **已启动并启用 API，继续** | 进入第 1 步，先跑 `--check-gateway` 预检，通过后再跑全流程 |
| **离线运行（用已有行情快照）** | 加 `--offline`，复用工作区已有 `data/bars.json`；若不存在则告知用户必须先联网跑一次 |
| **取消** | 直接结束，不做任何处理 |

收到「已启动」确认后，**仍要先用 `scripts/pipeline.py --check-gateway --port <port>` 做一次真实端口预检**；
预检失败时把错误原样告知用户并停止，不要自作主张继续跑后续脚本。
`pipeline.py` 本身也内置同样的预检（未通过会立即退出），属于双保险。

## 输入

- **必需**：IBKR 导出的「完整活动账单」CSV，格式与
  `U11891919_20251202_20261201.csv` 相同（含 `Statement`、`交易`、
  `已实现和未实现的表现总结`、`净资产值`、`金融产品信息` 等段）。
- **可选**：`Deposits_and_Withdrawals_-_12_Months.csv`（同格式）。只有表头也合法，
  表示期内无现金出入金；有数据行时会作为外部现金流纳入并在 TWR 中剔除。
- 用户未给出路径时，在 `~/Downloads` 自动查找（活动账单按 `U*_*.csv` 且含 `Statement` 段判定；
  出入金按 `*Deposits*Withdrawals*.csv`），取最近修改的一份，并向用户确认找到的文件。

**不要再依赖**旧的 `15个月交易记录和盈亏表现.csv`：订单级颗粒度已足够，
账单自身即含逐标的 FIFO 盈亏、期初期末持仓、拆股、转仓、汇率与官方 TWR。

## 工作流

1. **确认输入**：核对文件路径与可读性；用 `head` 或 `csv` 快速确认含 `Statement` 段。
2. **（可选）取初始保证金**：通过 IBKR 只读 MCP 的 `ib_account_summary` 取得
   `InitMarginReq`，作为 `--initial-margin` 传入；取不到就省略（看板会标注"未采集"），
   不要硬编码历史数值。
3. **执行一键流水线**（工作目录任选，输出到独立 workspace）：

   ```bash
   python3 <skill>/scripts/pipeline.py \
     --statement "<活动账单.csv>" \
     --deposits  "<出入金.csv>" \
     --workspace "<输出目录>" \
     --port 4001 --client-id 143 \
     --initial-margin <可选>
   ```

   `pipeline.py` 依次执行 `build_dataset.py` → `fetch_bars.py` → `analyze.py` →
   `build_dashboard.py` → `validate.py`，并把参数写入 `<workspace>/config.json`。
   单步重跑用 `python3 <skill>/scripts/<脚本>.py --config <workspace>/config.json`。

4. **读取 `<workspace>/validation.txt`**：确认硬校验全部通过。若重建 TWR 与官方差异
   超过 1pct 或有标的行情缺失，按 `references/workflow.md` 的「故障排查」定位，
   不要带着错误数字交付。
5. **交付**：用 `present_files` 打开生成的 HTML，并在回复中给出高信号结论摘要
   （官方 TWR、超额、最大回撤、集中度、胜率/盈亏比、行为偏差、口径提醒）。
   明确写出「基于历史数据分析，不构成投资建议」与「全程只读、未下单」。

## 期间灵活性（必须保证）

**绝不假设 12 个月，也不要把任何日期、账户号、标的、金额写进脚本或文案。**
程序已按以下方式自适应，遇到新账单只需重新运行：

- 期间从 `Statement.Period` 解析（中文/英文月份），失败时回退文件名日期、成交日期，
  仍失败才要求 `--start/--end`；
- 行情 `durationStr` 与 `endDateTime` 按实际区间长度动态计算（短区间 `N D`、跨年 `N Y`），
  并多取期末后 45 天用于「卖飞 / 追涨」的 20 日前瞻检验；
- 季度末配置快照按区间长度自适应（不足一季度自动改用月末，至少含首尾两个快照）；
- 拆股/并股比例与生效日从「公司行动」描述动态解析并复权；
- 期权代码从「金融产品信息」的「人类可读 → OCC」别名表动态映射；
- 港股时区以成交币种 `HKD` 判断；
- 现金出入金、FOP 转仓、SLB、期权、拆股等事件描述全部由数据生成。

因此 3 个月、6 个月、24 个月或任意起止日期的同格式账单都可直接使用。

## 关键口径（回复用户时务必区分）

- **对外说业绩用官方 TWR**（账单「净资产值」段给出的时间加权收益率）；
  独立重建 TWR 仅用于回撤/波动率曲线形状与校验。
- FIFO 累计总盈亏 ≠ 本期按市值计价 ≠ 净值变动；净值变动含 FOP 转仓与现金出入金，
  这些外部现金流已在时间加权收益中剔除。
- 基准是 SPY / QQQ 的**价格收益**（不含股息），组合 TWR 含股息与利息。
- 交易粒度为**订单级**：账单把同一订单的多笔成交合并为一行，不计算"拆单笔数"。

## 可编辑配置

`assets/classification.json` 是行业/地区/主题映射与基准列表。遇到新标的、
想改分类或换基准时，编辑该文件（或用 `--classification` 指向自定义 JSON）后重跑，
不要改脚本里的判断逻辑。港股代码列表仅作兜底。

## 参考文档（按需加载）

- `references/statement_format.md` — 账单各段落与列索引、金额关系、出入金表格式、
  英文版账单的段名差异处理。
- `references/workflow.md` — 全部参数、输出文件、口径、已知限制、故障排查。

## 约束

- 全程只读：只用 `reqHistoricalData` 与本地 CSV；不注册下单接口，不修改账户。
- HTML 必须单文件自包含、零外部依赖、离线可用；涨红跌绿（中国市场习惯）。
- 不在中途擅自切换数据口径；任何一步失败即停并如实报告，不假装成功。
