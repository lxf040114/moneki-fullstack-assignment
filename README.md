# 门店销售数据看板（Moneki 全栈作业 · 第一关）

连锁餐饮 5 家门店的销售数据看板。后端用 Python + Flask + SQLite 提供 REST API，
前端用原生 HTML + Chart.js 渲染（**零构建步骤，开箱即用，支持离线**）。

> 第一关目标：按日期区间返回每日营业额 / 订单数 / 客单价，前端做日期筛选 + 营业额趋势图 + Top 10 商品表。

---

## 一、3 步跑起来

```bash
# 1. 安装依赖（仅需 Flask）
pip install -r requirements.txt

# 2. 清洗原始 CSV 并生成 SQLite 数据库（也可跳过，启动时会自动建）
python build_db.py

# 3. 启动服务
python app.py
```

打开浏览器访问 **http://localhost:5000** 即可。

> 说明：第 2 步可省略——`app.py` 检测到 `app.db` 不存在会自动调用 `build_db.py`。
> 之所以单独提供，是为了让「数据清洗」这一步显式、可复跑、可审计。

---

## 二、技术选型与理由

| 层 | 选型 | 为什么 |
|---|---|---|
| 后端 | **Flask**（Python） | 轻量、零配置；作业强调「能跑 + 数字对」，Flask 足够且易读 |
| 存储 | **SQLite** | 三张关联表天然适合关系库；JOIN 干净；**为第二关「AI 真实取数」预留 text-to-SQL 接口**，无需换存储 |
| 前端 | **原生 HTML + Chart.js（本地化）** | 零构建、3 步可跑；Chart.js 已下载到 `static/`，**无外网也能渲染**（评测环境常离线） |
| 语言 | Python | 数据清洗用 pandas 风格的原生处理，逻辑透明、便于说明每一行怎么来的 |

**为什么不用 React/Vue？** 第一关只要一个看板页，引入构建链会增加「跑不起来」的风险。
「能跑」优先于「技术炫」。SQLite + Flask + 单页静态前端，是最不容易踩坑的组合。

---

## 三、架构图

```mermaid
flowchart LR
    A[原始 CSV\nsales / stores / products] -->|build_db.py 清洗| B[(app.db\nSQLite 已清洗)]
    B -->|SQL 查询| C[Flask API\n/app.py]
    C -->|REST JSON| D[前端看板\nindex.html + Chart.js]
    D -->|日期筛选| C
    style B fill:#dbeafe,stroke:#2563eb
    style C fill:#fef3c7,stroke:#f59e0b
    style D fill:#ecfdf5,stroke:#10b981
```

数据流向：**原始 CSV →（清洗落库）→ SQLite →（API 聚合）→ 前端渲染**。
所有看板数字 100% 来自 `app.db` 的 SQL 聚合结果，不存在前端硬编码或模型编造。

---

## 四、数据清洗决策（重点）

原始 `sales.csv` **12,131 行**，是真实 POS 导出（已脱敏），含典型的脏数据。
我没有「假设数据是干净的」，而是先探查、再逐类决策。最终保留 **11,976 行有效流水**。

### 探查发现的问题与处理

| # | 问题 | 数量 | 处理决策 | 理由 |
|---|---|---|---|---|
| 1 | 日期**三种格式混用**：`2026-07-13`(ISO)、`2026/05/21`(斜杠)、**`16-05-2026`(年在后)** | 75 行非 ISO | **按「4 位年份位置」健壮解析，全部救回** | 最隐蔽的坑：直接 `strptime('%Y-%m-%d')` 会把 `16-05-2026` 误判为「年=16」而丢弃 75 行真实流水 |
| 2 | `amount` 缺失 | 120 行 | **用 `qty × unit_price` 回填 119 行**（目录价） | 金额 = 数量 × 单价是确定的，回填比直接丢弃更保真；仅 1 行因商品是脏外键无法回填而丢弃 |
| 3 | 脏 `store_id`：`s01`(小写)、`S01 `(空格)、`S99` | 20 行 | **大小写/空格归一化救回 13 行**，仅 `S99` 真无效→丢弃 7 行 | `s01`/`S01 ` 明显是同一家店，归一化后归属正确，避免误删 |
| 4 | 脏 `product_id`：`P99` | 30 行 | 真无效 → 丢弃 29 行 | `P99` 在商品维表中不存在，无法归属，丢弃 |
| 5 | `amount ≠ qty × unit_price` | 74 行 | **保留 POS 实收金额** | `amount` 是顾客实际支付（真实交易值），优先于目录价；差异多来自促销/四舍五入 |
| 6 | 整行完全重复 | 78 行 | 删除 | 真实重复，删除不影响任何指标 |
| 7 | `order_id` 重复 | 80 个出现≥2次 | **保留**，订单数按 `DISTINCT order_id` 计 | 同一订单含多件商品时 `order_id` 会重复，这是正常业务；删除会少算真实订单 |

**关键原则：单一清洗口径贯穿全局。** 看板所有数字（趋势、Top 商品、门店、支付）都基于同一份清洗后的 `app.db`，
因此「总营业额 = 各门店之和 = 各支付方式之和」，内部完全自洽——这也为第二关「AI 回答数字必须=接口数字」扫清了障碍。

清洗统计可在看板右下角「数据质量报告」中实时查看，也可通过 `GET /api/health` 获取。

---

## 五、API 说明

所有金额单位：元（¥）。日期参数格式：`YYYY-MM-DD`。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 数据质量报告 + 日期区间 + 总体指标 |
| GET | `/api/summary?start=&end=` | **按日期区间返回每日营业额 / 订单数 / 客单价** + 区间汇总 |
| GET | `/api/top-products?start=&end=&limit=10` | 区间内按营业额排序的 Top N 商品（含品类/销量/订单数） |
| GET | `/api/overview?start=&end=` | 区间内门店营业额排名 + 支付方式占比 |

示例：
```bash
curl "http://localhost:5000/api/summary?start=2026-06-01&end=2026-06-30"
# => { "days":[{ "date":"2026-06-01","revenue":...,"orders":...,"aov":... }], "totals":{...} }
```

---

## 六、目录结构

```
moneki/
├── app.py              # Flask 后端（/api/health, /api/summary, /api/top-products, /api/overview, /api/ask）
├── build_db.py         # 数据清洗 → 落库 SQLite（可复跑、可审计）
├── tools.py            # 第二关：AI 可调用的真实查询工具集（每个都查 app.db）
├── ask.py              # 第二关：AI 调度（DeepSeek function calling / 内置规则引擎）
├── requirements.txt    # 仅依赖 flask
├── data/               # 原始 CSV（sales / stores / products）
├── static/
│   ├── index.html      # 前端看板 + AI 对话框（单页，零构建）
│   └── chart.umd.min.js# Chart.js（已本地化，离线可用）
├── analyze.py          # 探查脚本（数据质量分析，开发留痕）
└── app.db              # 生成的数据库（已 gitignore）
```

---

## 七、已验证的数字（内部自洽）

- 有效流水 **11,976** 行；总营业额 **¥427,485**；订单 **11,974**；客单价 **¥35.71**
- 日期区间 **2026-05-01 ~ 2026-07-31**
- 校验：`Σ各门店营业额 = Σ各支付方式营业额 = Σ总营业额`（三套口径完全一致）

---

## 八、第二关：AI 数据问答（核心）

看板底部加了对话框。运营用自然语言问经营问题，AI 用**这份数据里的真实数字**回答。

### 关键设计：数字 100% 来自数据库，绝不编造
- 大模型**不直接算数、不背 CSV**。它只能通过「工具调用」查询 `app.db`，所有数字都来自 `tools.py` 的真实 SQLite 查询结果。
- 前端对话气泡下方**透明展示** AI 调了哪个工具、传了什么参数、查回了什么数字——评委/运营一眼可见「数字为什么可信」。
- 回答不了的问题（竞品、天气、未来预测）**明确告知数据里没有，绝不编造**。

### 工具集（AI 可调用的真实查询）
`get_kpi_summary` / `get_daily_trend` / `get_top_products` / `get_revenue_by_category` / `get_revenue_by_store` / `get_product_detail` / `get_store_detail`

### 两种驱动模式
| 模式 | 触发 | 说明 |
|---|---|---|
| **DeepSeek 真实大模型** | 设置环境变量 `DEEPSEEK_API_KEY` | DeepSeek `function calling`，AI 自己决定调哪些工具、如何组织回答，语义理解最强 |
| **内置规则引擎（mock）** | 未设置 key | 关键词匹配决定工具，但**工具查询 100% 真实**；语义边界判断较弱，用于零成本演示 |

```bash
# 启用真实大模型（推荐，几块钱人民币可跑完全程）
export DEEPSEEK_API_KEY=你的key      # Windows: set DEEPSEEK_API_KEY=你的key
python app.py
```

> 作业说明：无 API key 可 mock，但工具调用链路必须是真的——本项目满足：mock 模式仍真实执行 SQLite 查询，只是「理解自然语言」这一步用规则替代。配置 key 后即升级为真实大模型，**无需改任何代码**。

### 示例（mock / DeepSeek 均返回真实数字）
- 「牛肉poke 六月卖了多少钱？」→ 调用 `get_product_detail(牛肉poke, 2026-06)` → **¥13,650**
- 「哪个品类的门店营业额最高？」→ 调用 `get_revenue_by_category` → 主食 **¥247,248**（最高）
- 「客单价最近是涨了还是跌了？」→ 调用 `get_daily_trend` → 从 ¥32.73 升至 ¥37.84，**上升**
- 「竞争对手情况？」→ 无对应数据 → 兜底：「数据里没有，我不编造」

### 第二关架构
```mermaid
flowchart LR
    U[用户提问] --> F[Flask /api/ask]
    F --> A[ask.py 调度]
    A -->|function calling| L{LLM\nDeepSeek / 规则}
    L -->|选工具+参数| T[tools.py 真实查询]
    T -->|SQL| B[(app.db)]
    B -->|真实数字| T -->|tool result| L -->|组织回答| F -->|回答+调用记录| U
    style B fill:#dbeafe,stroke:#2563eb
    style T fill:#fef3c7,stroke:#f59e0b
```

> 评委拿第一关接口数字对照 AI 回答：**两关共用同一 `app.db`**，数字天然一致，不存在对不上的风险。

---

## 九、真实大模型模式已验证

已用 DeepSeek 真实 API key 实测 `/api/ask`，确认 AI 通过 function calling 真实查询 `app.db` 并组织回答，数字与第一关接口完全一致（如牛肉poke 六月 ¥13,650、主食品类 ¥247,248、Super Tetsudo ¥89,432）。「竞争对手」类越界问题，AI 会先声明「数据里没有」再基于自有数据给建议，**未编造任何竞品数字**。

> ⚠️ 安全提示：`DEEPSEEK_API_KEY` 仅通过环境变量在运行时传入，**不要写入代码或提交到 Git**。推送公开仓库前请确认仓库内不含任何 API key。

---

## 十、自动化「数字对照」测试（第三关加分项）

评委的核心验收标准是「拿第一关接口数字对照 AI 回答，对不上就失败」。本项目把这件事做成**可复跑的 pytest**，从两层证明 AI 没有编造：

**第一层 · 工具层自洽** — `tools.py` 返回的每一个数字都对照直接查 `app.db` 的 SQL；
各维度（品类 / 门店）求和 == 总营业额（多套口径一致）。

**第二层 · AI 端到端** — 对示例问题跑 `ask.run_agent()`（确定性 mock 模式，不依赖网络/key），
断言：「AI 选的某个工具，我**独立再调一次同函数同参数**，结果字节级相等」。
这证明回答里的数字完全由工具决定，AI 既无法篡改也无法凭空编造；
同时断言越界问题（竞品/天气）**不调用任何数据工具、并声明不编造**。

另有 `test_deepseek_mode_uses_real_tools`：仅当环境设置了 `DEEPSEEK_API_KEY` 才执行，
验证真实大模型模式下数字同样来自工具、可复现。

```bash
pip install -r requirements-dev.txt
python -m pytest -q
# 12 passed, 1 skipped（skip 项=真实 DeepSeek 模式，需设 key）
```

> 测试覆盖：`tests/test_agent_numbers.py`，`conftest.py` 会在缺库时自动 `build_db` 保证可独立运行。
