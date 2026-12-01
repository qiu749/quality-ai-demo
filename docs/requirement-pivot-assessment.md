# 质量 AI Demo 需求调整评估（2026-12-01）

评估时间：2026-12-01 14:05（Asia/Shanghai）。评估范围：本机仓库 `/workspace/quality-ai-demo`，以及办公电脑 `DESKTOP-2N2JDJS`（machineId `b4c96b41-3df8-42d2-b48d-cc2614309c02`）上的只读核对。本轮只做评估，未改代码、未重启服务、未向 MOM 写入、未调用 `/api/agent/diagnose`（避免把真实生产记录送给 LLM）。

结论先说：现有 Demo 是一条可运行的 **LED 封装焊线/固晶拉力·推力回归工作台**（XGBoost + SHAP + 固定四节点 LangGraph + DEMO 规则/知识 + Mock/Real DataProvider）。这与领导本周要验证的 **Quality AI Copilot（良率/风险分析 Agent）** 不是同一产品形态。大量底层能力可复用，但 P0 的良率工具、动态工具选择、SMT+LED 场景框架、两套新页面尚未建成。不要推倒重来，也不要删除已有机器学习模块。

---

## 1. 当前项目完成情况

### 1.1 仓库与技术栈（已核实）

仓库路径：`/workspace/quality-ai-demo`。办公电脑副本：`C:\Users\Administrator\quality-ai-demo`。

已落地且与需求仍一致的技术栈：

- 前端：Vue 3 + TypeScript + Vite + Element Plus + ECharts（`frontend/package.json`，路由在 `frontend/src/main.ts`）。
- 后端：FastAPI（`backend/app/main.py`）。
- Agent：LangGraph（`backend/app/core/agent/graph.py`）。
- 数据与模型：Pandas、NumPy、XGBoost、scikit-learn、SHAP（`requirements.txt`）。
- 规则：YAML（`backend/knowledge/rules_pull_force_demo.yaml`）。
- 知识：Markdown 轻量检索（`backend/knowledge/led/sop.md`、`cases.md`，`backend/app/core/knowledge/search.py`）。
- 本地存储：SQLite（`data/mock_mom.sqlite`、`data/predictions.sqlite`）。

需求新提到的 SciPy 目前 **不在** `requirements.txt`，仓库内也未引用。

产品定位仍写在代码与 README 中，且与本次调整前一致：**只做 LED 拉力/推力，不做 SMT，不做色温/BIN 模型**。证据：`README.md` 第 7、29 行；`backend/app/main.py` 第 21 行；`GET /api/health` 的 `scope` 为「仅 LED 封装拉力/推力，无 SMT，无色温模型」（`backend/app/api/routes_meta.py`）。

### 1.2 前端页面（已运行，但不是新需求的两页）

路由只有两个（`frontend/src/main.ts`）：

| 路由 | 文件 | 实际内容 |
| --- | --- | --- |
| `/` | `frontend/src/views/Workbench.vue` | 拉力/推力检测样本查询、本页/勾选预测、预测力值对照规格散点图、模拟训练评估指标 |
| `/detail/:id` | `frontend/src/views/Detail.vue` | 单条预测详情、SHAP 图、Agent 诊断（规则/知识/建议）、过站/配粉/胶材/标准/SPC 对照证据 |

顶栏会区分数据来源（`frontend/src/App.vue`）：「模拟 MOM」「真实 MOM（只读）」「真实 MOM 未接入或请求失败」。真实模式会提示短时缓存，并写明模型在模拟数据上训练、只作演示对照。

工作台筛选项是工序类型（WB/PB）、测试项目（管芯推力/金线拉力/金球推力）、工单、条码，**没有** SMT/LED 场景切换，也没有良率趋势、不良柏拉图、设备对比、质量风险列表、自动分析入口。详情页也没有可审计的多工具调用记录，而是一次固定诊断文本。

### 1.3 后端 API（已核实）

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/api/health`、`/api/scenarios` | 数据源、MOM 连接、缓存状态、模型评估、场景清单（目前仅 `pull_force`） |
| GET | `/api/samples` | 拉力/推力检测分页；`scenario != pull_force` 直接 400 |
| POST | `/api/predict` | 推理并写入独立预测库；非 `pull_force` 直接 400 |
| GET | `/api/predictions`、`/api/predictions/{id}`、`/api/predictions/{id}/shap`、`/api/metrics` | 预测结果、SHAP、时间切分评估 |
| GET | `/api/evidence` | 过站 / 配粉 / 胶材 / 标准 / SPC 对照 |
| POST | `/api/agent/diagnose` | 入参只有 `{prediction_id}`，走固定图 |
| GET | `/api/rules`、`/api/knowledge/search` | DEMO 规则摘要、知识检索 |

所有业务响带 `data_source` / `data_source_label`。真实列表另带 `cached` / `cache_ttl_sec` / `cached_at`（Asia/Shanghai）。预测写入 `data/predictions.sqlite`，代码明确不写 MOM（`backend/app/core/providers/base.py`、`backend/app/db/predictions.py`）。

### 1.4 DataProvider：Mock 与真实 MOM、缓存

统一协议在 `backend/app/core/providers/base.py`：`health`、`list_pull_force`、`iter_pull_force`、`get_pull_force`、`list_standards`、`get_powder_features` / `get_powder_details`、`get_process_tracking`、`list_spc`。`DATA_SOURCE=mock|real` 选择实现；真实失败禁止回退成 mock 还标成真实。

- Mock：`backend/app/core/providers/mock_mom.py` + `data/mock_mom.sqlite`。本机库表现有：`pull_push_force` 900 条、标准 9、配粉订单 28 / 明细 108、过站 2647、SPC 900。初始化脚本声明「不含 SMT，也不含色温标签」（`backend/scripts/init_mock_mom.py`）。
- Real：`backend/app/core/providers/mom_api.py`。已实现只读登录、token 内存缓存、401 刷新、力值分页、标准、过站、SPC、配粉看板对齐。禁止 POST `WorkOrderSync` 的约定写在 `README.md`，代码中未见该写入调用。
- 短时缓存：`backend/app/core/providers/http_cache.py`。成功 HTTP 响应按 method+URL+body/params 缓存；失败不缓存。默认 `CACHE_TTL_SEC=120`，标准配置 600 秒，token 1200 秒（`.env.example`、`config.py`）。token 不写日志或文件。

`list_pull_force` 虽有 `start_time` / `end_time` 形参，请求体目前只传 `current`、`size`、可选 `type`/`woNo`/`barcode`，**没有把时间窗口发给接口**。`test_type` 只在归一化后于本地过滤，也不在请求体中。归一化只读取 `testType` / `test_type`；为空时标签为「未知项目」（`backend/app/core/providers/normalize.py` 第 86–90、132–133 行）。这是已知映射缺口的代码原因，不是又退回了模拟数据。

### 1.5 Agent、规则、知识

LangGraph 图是固定四步，没有工具循环（`graph.py` `build_graph()`）：

```text
START → rules → retrieve_knowledge → llm → compose → END
```

- `node_rules`：对 **单条预测** 执行 YAML 规则（`match_rules`）。
- `node_retrieve_knowledge`：按预测/规则关键词检索 Markdown。
- `node_llm`：把已算好的预测、SHAP、规则命中和对照证据交给 OpenAI 兼容客户端写说明；无密钥或失败则明确降级，不假装调用成功。
- `node_compose`：拼诊断文本与建议。

这是「规则匹配 + 知识检索 + LLM 润色/降级摘要」，**不是**按中间结果动态选工具再继续调查。没有最大工具步数/超时以外的迭代终止（图本身只有 4 个固定节点）。入口绑定 `prediction_id`，不是「最近 24 小时产线良率是否异常」这类分析任务。

规则文件 `backend/knowledge/rules_pull_force_demo.yaml` 已标注 DEMO，针对预测超限、接近上下限、配粉偏差/缺失、点胶过站缺失、SPC 超控制限。规则引擎还残留 `volume_pct` / `bridge_risk` / `offset_r` 条件（`engine.py`），当前 YAML 未使用。知识仅有 LED 拉力演示 SOP/案例，并声明不是正式 SOP；检索会跳过文件名含 `smt`/`aoi`/`color_temp` 的文档。测试明确：`search_knowledge(scenario="smt_aoi")` 返回空列表。

### 1.6 机器学习（训练 / 推理 / SHAP）

已完成且产物存在：

- 训练：`backend/scripts/train_pull_force.py`、`backend/app/core/ml/train.py`（按检测时间约 80/20 切分，XGBRegressor）。
- 推理：`backend/app/core/ml/predict.py`。
- SHAP：`backend/app/core/ml/explain.py`（TreeExplainer）。
- 特征：产品属性、测试标准、批次、可对齐配粉；禁止 `force`/`result`/`passForce` 及机台设定值入模（`features.py`）。
- 评估产物：`data/models/pull_force/eval_report.json`。本机记录 n_train=720、n_test=180、RMSE≈12.969、MAE≈7.285、R²≈0.830、超限判定一致率≈0.906，并注明「仅证明工程闭环，不代表产线正式精度」。办公电脑 `/api/health` 返回的同模型指标数值非常接近（RMSE≈12.933，R²≈0.831），同样带该声明。
- 代码与页面均声明：**模型在模拟数据上训练**；切到真实 MOM 后只是把真实特征送进该模型做演示对照，未在真实数据上重训，不能当作产线精度。

### 1.7 办公电脑运行状态（本轮只读确认，未中断服务）

2026-12-01 约 14:03–14:04（Asia/Shanghai）对 `DESKTOP-2N2JDJS` 做只读检查时，机器在线，且：

- `http://127.0.0.1:8000/api/health` 返回 `ok`：`data_source=real`，`source_label=真实 MOM（只读）`，`provider.connected=true`，消息为「真实 MOM 登录成功（只读）」；`cache.enabled=true`，`cache_ttl_sec=120`，当时 `cache.size=17`，`token_cached=true`（响应中不含 token 内容）。
- `http://127.0.0.1:5173/` 返回 HTTP 200。
- 监听：`0.0.0.0:8000`（PID 33028）、`0.0.0.0:5173`（PID 34220）、`127.0.0.1:3425`（PID 35740，Magpie）。
- 办公电脑 `.env`（只核对待密钥项，未记录密码/JWT/账号）：`DATA_SOURCE=real`，`CACHE_TTL_SEC=120`，`LLM_BASE_URL=http://127.0.0.1:3425/v1`，`LLM_MODEL=workbuddy/hy4flash`，`LLM_API_KEY` 已配置。本机仓库 `.env` 同样是 `DATA_SOURCE=real` 且缓存 120 秒，但 **没有** LLM_* 项；LLM 接线在办公电脑。

本轮健康检查 **没有** 再次请求力值分页，因此不能在本文件中复述一个新的总条数。先前同日约 13:56（Asia/Shanghai）的交接记录是：真实登录成功，力值列表约 120344 条，部分行 `test_type` 为空、界面显示「未知项目」。该现象与当前归一化代码相符，但本轮未重新点数。随后一次补充查询时，办公电脑短暂不可达，未再重试，也未重启任何进程。

Magpie 端口已在监听且环境变量已指向 `workbuddy/hy4flash`。本轮 **未** 用真实样本调用诊断，因此不能声称 LLM 润色链路已端到端验收通过；只确认客户端、配置和端口存在。应复用 `backend/app/core/agent/llm_client.py`，不要另起一套，也不要为评估去抢占用中的 uvicorn。

---

## 2. 可复用的已有模块

不要重新搭建已经存在的能力。建议直接复用：

| 模块 | 路径 | 复用方式 |
| --- | --- | --- |
| 统一 DataProvider 协议与工厂 | `backend/app/core/providers/base.py` | 扩展方法（良率/分组/对比），保持 mock/real 可切换、真实失败不假冒 |
| Mock MOM（SQLite 真查询） | `mock_mom.py`、`backend/scripts/init_mock_mom.py`、`data/mock_mom.sqlite` | 真实数据不足时继续用模拟源；可按场景增补标注为模拟的 SMT/良率表，而不是另起数据层 |
| 真实 MOM 登录与裸 token 管理 | `mom_api.py` `_login` / `_auth_headers` / `_request` | 继续只读；登录 `POST {MOM_PORTAL}/imes/msmService/open-all/v1/auth/login`，后续 `Authorization` 为裸 token |
| 力值/标准只读 API | `POST /pull-push-force/page`、`POST /v1/push-pull-force-standard-config/page` | LED 封装质量分析的已核实数据源；`type` 1=WB、2=PB；`testType` 1/2/3 = 管芯推力/金线拉力/金球推力 |
| 过站追溯 | `POST /wholeProcessTracking/getWholeProcessTracking`（`{barcode}`） | 可包装为 `get_batch_trace` 的现有实现，但目前是条码过站，不是完整前后工序/物料批次图谱 |
| SPC 对照 | `POST /pull-push-force-spc-info/page` | 规则与偏移对照；不可标成机台设定参数或已验证 ML 预测 |
| 配粉对齐 | `GET {POWDER_BASE}?Class=KanBanApi&Method=GetOrderNoDetail`，对齐键 `OrderNo = woNo`（去 `-01`） | 物料/配方证据；对不上只标缺失 |
| 只读短时缓存 | `http_cache.py` | 新工具走同一缓存，避免重复打接口 |
| 字段归一化 | `normalize.py` | 先修 `test_type` 映射缺口，再在其上做统计，不要平行再写一套解析 |
| Vue/FastAPI/ECharts 工程、CORS、时区、envelope | `frontend/`、`main.py`、`envelope.py`、`timeutil.py` | 在现有应用内加页面与 API，不新建仓库或微服务 |
| 来源醒目标记 | `App.vue`、`ok()` envelope | 新工作台继续区分真实/模拟 |
| LangGraph 骨架与 LLM 客户端 | `graph.py`、`llm_client.py` | **改图**：增加工具节点、循环与终止条件；不要另写客户端。默认指向本机 Magpie `http://127.0.0.1:3425/v1`、`workbuddy/hy4flash` |
| 规则引擎 + DEMO YAML | `rules/engine.py`、`rules_pull_force_demo.yaml` | 扩展良率/集中/设备对比等规则，保留 DEMO 标注 |
| 知识检索 | `knowledge/search.py` + LED Markdown | 增加 SMT/LED 场景文档；去掉「跳过 smt 文件名」的限制（那是旧范围） |
| 可选 ML 工具 | `core/ml/*`、`scripts/train_pull_force.py`、`data/models/pull_force/` | **保留**，封装为可选的 `predict_quality_risk` / `explain_prediction`，本周非强制路径 |
| 独立预测库 | `db/predictions.py` | 继续与 MOM 隔离 |
| 现有拉力工作台/详情 | `Workbench.vue`、`Detail.vue` | 作为「拉力专项/可选预测」入口保留或降级入口，不要扔掉 |

已核实、可继续使用的只读接口（工厂网，仅办公电脑侧曾联通）见 README「已核实接口」：门户 `http://10.21.1.68:32080/`，白光基址 `http://10.21.1.68:30080/baiguang`，配粉 `http://10.21.1.140:8888/KanBanHandler.ashx`。未发现可复用的独立「组件良率分析」工程，见第 3 节与「数据与合规风险」。

---

## 3. 与调整后需求存在的差异

对照新 P0 / 验收标准，缺口如下。

### 3.1 产品定位

| 新需求 | 现状 |
| --- | --- |
| Quality AI Copilot：自动取数、算良率与趋势、定位异常、Agent 迭代调查、规则+知识判断风险 | 单条拉力/推力回归预测与解释工作台 |
| SMT + LED 共用框架，靠场景配置差异化 | 仅 `SCENARIOS["pull_force"]`；SMT 在 API/测试/README 中被主动拒绝 |
| ML 是可选专业工具，不是每次分析的必要步骤 | 主路径是「查询样本 → 预测 → SHAP → 诊断」；没有不经模型的良率分析任务 |

### 3.2 Agent 必须动态选工具并迭代

现状图固定为 rules → knowledge → llm → compose，每次诊断路径相同。LLM 只根据已算好的单条预测写说明，不能根据中间结果再选 `get_yield_trend` 或 `group_quality_metrics`。没有「证据不足则继续调查 / 足够则汇总」的分支，也没有面向分析任务的最大工具次数与超时。验收要求「至少两个不同根因模式走不同调查路径」，当前无法证明。

### 3.3 P0 工具对照

| 需求工具 | 现状 |
| --- | --- |
| `get_yield_summary` | 无。没有良率汇总 API，也没有用 `result`/规格自动计算良率的工具层 |
| `get_yield_trend` | 无。`list_pull_force` 的时间参数未写入请求体 |
| `get_defect_distribution` | 无柏拉图/不良类型分布工具。力值侧最多有 `result`、`break_point` 等字段，尚未做成不良分布统计 |
| `group_quality_metrics` | 无按设备/工序/产品/批次的分组统计工具（字段里已有 `machine_name`、`process_type`、`part_model`、`batch_no`，可在取得数据后计算） |
| `compare_quality_metrics` | 无时段或对象对比工具 |
| `get_batch_trace` | 有条码过站 `get_process_tracking` 与配粉对齐，不是完整批次/前后工序/物料追溯工具 |
| `get_process_parameters` | 现场无焊线/固晶数采；过站里可能带胶材参数，但代码明确不抽取/不编造机台设定值。数据不具备时必须返回「无数据」，不能编接口 |
| `detect_trend_anomaly` | 无；SciPy 未纳入依赖 |
| `evaluate_quality_rules` | 有，但规则对象是单条预测状态，不是良率连续下降、设备对比超群、不良占比上升等 |
| `search_quality_knowledge` | 有，仅 LED 拉力演示知识 |
| `predict_quality_risk` / `explain_prediction` | 本周可暂缓封装，但实现已在 ML 模块中，应保留为可选工具 |
| `detect_multivariate_anomaly` | 无，本周可暂缓 |

工具返回结构方面，`ProviderResult` 已有 `source`、`source_label`、`total`、`gaps`、`message`，可延伸为「来源、条件、时间范围、样本量、数据质量状态」；现有 Agent 诊断结果还没有可审计的 tool-call 列表。

### 3.4 场景、规则、风险、页面

- SMT：无场景配置、无 SMT 知识、无 SPI/AOI 接口客户端。此前结论是本周不接 SMT，因为未见 SPI→AOI 挂钩；新需求要共用框架，但 **在实际找到只读 API 之前，不得编造 SMT 端点**。
- LED：有固晶/焊线拉力数据与过站点胶对照；无分光光通量、色坐标、色温、VF、IR 的已核实接口，也无色温标签。
- 规则：缺良率连续下降、低于目标、设备不良率显著偏高、不良占比上升、指标靠近规格边界、同一物料批次多设备异常等配置项（部分可用现有力值字段近似，但尚未写成可执行规则）。
- 风险类型：无「风险对象/等级/现象/当前值 vs 基线/触发规则/证据/影响/建议/数据完整性」的统一输出。现有是单条「预计超限/接近边界/规格内」，不得把统计预警标成已验证 ML 预测，也不得输出虚构预测概率。
- 页面：现有两页是预测工作台 + 预测详情，不是「AI 质量分析工作台」和「风险分析详情」。缺场景切换、产量/实际良率、趋势、柏拉图、工序/设备对比、风险列表、自动分析入口、上次分析摘要、工具审计、追问（P1）。

### 3.5 组件良率分析系统：本轮未找到可复用工程

按要求在本机仓库、`/workspace`、`/tmp`、`/home/box/reference`、附件目录，以及办公电脑 `C:\Users\Administrator`（含 Desktop/Documents/Downloads，深度 3）和 `D:\`、`E:\` 根目录下检索「组件良率」「GetFGYieldRate」、yield-analysis 等名称，**没有发现**独立的组件良率分析项目或 MBM/MOM 中转服务源码。

唯一字面命中「良率」的是 `/tmp/vision-hub-mvp-read` 里视觉检测 Hub 页面的「直通良率」文案，与 MOM 组件良率分析不是同一系统，不能当作已核实的良率 API 来复用。

因此：目前可复用的是本仓库已核实的白光拉力/过站/标准/SPC/配粉能力，而不是另一套现成良率服务。若现场另有良率系统但不在上述检索范围内，需要业务方提供路径或只读契约后再接，不能猜测接口。

---

## 4. 需要保留、修改、暂缓的功能

### 保留

- 全部机器学习实现与训练产物（XGBoost 拉力/推力回归 + SHAP + 时间切分评估 + 模拟训练声明）。改为可选工具模块，**不得删除**。
- DataProvider、真实只读 MOM 客户端、缓存、登录/token 管理、配粉对齐、过站/SPC/标准查询。
- 真实失败不回退 mock、前端来源标记、密钥不进源码、预测库与 MOM 隔离、不做 WorkOrderSync。
- LangGraph 与 Magpie/WorkBuddy 客户端（`llm_client.py`）；未配置或失败时的诚实降级。
- DEMO 规则标注与「演示知识 ≠ 正式 SOP / ≠ 当前根因」的文案纪律。
- 现有拉力/推力工作台与详情：作为专项分析或「可选 ML 预测」入口保留，可从新工作台链入，不丢弃。

### 修改（本周 P0 方向）

- 产品主路径改为质量分析与风险预警，而不是每次先跑回归预测。
- Agent 图改为：接任务 → 取总览数据 → 判断异常 → 定位范围 → 假设 → 按中间结果选工具 → 证据不足继续或声明数据不够 → 风险判断 → 报告。设置最大工具次数与超时。
- 在 DataProvider / 分析层补齐良率、趋势、不良分布、分组、对比、趋势异常、规则评估、知识检索等结构化工具。
- 增加 SMT、LED 场景配置；SMT 在无真实接口时用 **明确标注的模拟数据** 或「数据不具备」，禁止编造端点。
- 规则扩展到良率/集中/设备/物料等 DEMO 规则；知识补充 SMT 与 LED 工艺/案例，并禁止把检索到的一般经验写成当前根因。
- 新建（或把现页重构为）质量分析工作台 + 风险分析详情；详情只展示可审计工具记录、证据、规则、知识、假设、建议与数据缺口，不展示隐藏思维链。
- 修复真实力值 `test_type` 映射缺口；评估是否补时间窗口查询（须先确认真实接口是否已有该参数，不臆造）。
- LLM 调用改为只发送汇总/工具结果，不发送原始批次、条码清单或 token（见文末合规说明）。
- 放开知识检索对 `smt` 文件名的排除；把「拒绝 SMT 场景」的 API/测试从「永久禁止」改为「无数据则标明不具备」。
- 需要趋势检测时再引入 SciPy，而不是另起分析栈。

### 暂缓（P1 / P2）

- P1：定时自动分析、完整批次/设备/物料追溯、多轮追问、报告导出。
- P2：完整 ML 训练平台、AutoML、MLflow、多 Agent、向量知识库管理、可视化规则平台、微服务、完整权限、设备自动控制、质量处置闭环。
- 色温/BIN 或 SPI→AOI 预测模型：标签或上游数据仍不具备时不做；把现有拉力模型标成已验证产线模型也不做。
- 查询 MDM/EDC 补机台设定值：现场未做数采，本周继续不做、不编造。

---

## 5. 本周最小开发任务清单

演示日：2026-12-04（周五）。今天是 2026-12-01。按依赖排序，每项标明复用与新建，并标出数据阻塞。

1. **固化数据与合规边界（调研，几乎不新建）**  
   复用已核实只读接口清单。书面确认：无独立组件良率工程可接；无焊线/固晶数采；无已核实 SMT SPI/AOI 接口；分光指标不具备。有新的已授权只读契约再接，否则 SMT 走标注模拟或「数据不具备」。

2. **场景配置与 DataProvider 扩展（主要新建配置，复用协议）**  
   新增 `led_packaging`、`smt` 场景配置（工序、指标、可用工具、知识目录）。扩展 Provider：在已有力值/过站上计算 LED 检验良率、不良分布、分组与对比；SMT 在找到 API 前只接模拟 Provider。先修 `test_type` 映射。工具统一返回来源、筛选、时间范围、样本量、数据质量/缺口。

3. **实现 P0 分析工具（新建计算层，复用 Provider/缓存/Pandas）**  
   必做：`get_yield_summary`、`get_yield_trend`、`get_defect_distribution`、`group_quality_metrics`、`compare_quality_metrics`、`detect_trend_anomaly`、`evaluate_quality_rules`、`search_quality_knowledge`。`get_batch_trace` 先包装现有过站+配粉，能力不够就在结果里写明。`get_process_parameters`：无数据时结构化返回不具备，不编设定值。确定性计算全部在 Python 完成。

4. **扩展 DEMO 规则与场景知识（扩展现有，不新建平台）**  
   在 YAML 中增加良率连续下降、低于目标、设备对比超群、不良集中、靠近规格边界、物料批次多设备异常等 DEMO 规则（带场景、窗口、最小样本量、风险等级、建议调查方向）。补充 SMT 演示知识与 LED 工序/不良经验；继续标注 DEMO，禁止写成正式标准或已证实根因。

5. **改造 LangGraph：单 Agent 动态工具与迭代（改现有图，复用 LLM 客户端）**  
   任务入口不再只吃 `prediction_id`。Agent 按中间结果选工具，不默认跑完全部工具。设最大步数、超时、终止条件。记录可审计 tool-call（工具名、参数、来源、样本量、摘要、缺口）。证据不足时明确说明。LLM 只综合结构化工具输出。把现有预测+SHAP 做成可选工具，默认分析路径可不调用。

6. **准备两个不同根因的验收案例（新建案例数据/脚本，复用工具与 Agent）**  
   例如：设备集中异常 vs 物料/配粉批次异常（或过站缺失），必须走出不同工具序列。真实数据若切不出两条稳定路径，使用 **明确标注的模拟 MOM** 案例，并在界面标明。

7. **前端：质量分析工作台 + 风险分析详情（新建两页，复用应用壳、来源标记、ECharts、Element Plus）**  
   工作台：场景切换、时间/工序/产线/产品筛选、MOM 状态、产量与实际良率、趋势、柏拉图、工序/设备对比、风险列表、自动分析、上次摘要；指标以后端计算为准。详情：异常信息、相关数据、趋势与分布、工具审计、规则、知识、风险、假设、建议、缺失数据；不展示隐藏思维链。原拉力工作台保留为可切换的专项页。多轮追问若来不及则标 P1。

8. **报告、数据缺口与演示纪律（改文案与返回结构）**  
   区分已发生异常、潜在风险、预测结果、待验证原因。无训练/验证时不给虚构 ML 概率。统计预警不得写成已验证机器学习预测。缺数据就写缺数据。

9. **可选（时间允许，P1）**  
   包装 `predict_quality_risk` / `explain_prediction`（复用现模型，标注模拟训练）；定时分析；更完整追溯；追问；导出。

### 数据阻塞（会影响验收怎么讲）

- **未找到组件良率系统 / GetFGYieldRate 接口**：总体「生产良率」若不能从已核实力值 `result`/规格推导并明确口径，就只能演示「拉力/推力检验合格率」，或用标注模拟良率，不能假装已接工厂良率服务。
- **无 SMT SPI→AOI 已核实接口**：SMT 场景可演示框架与模拟案例；不能声称已接入真实 SMT 产线。
- **无力值时间窗口已核实契约**：趋势工具可能要先分页再本地聚合，或等确认接口参数；不可臆造查询字段。
- **`test_type` 映射缺口**：影响按检测项目分组与不良解释，应优先修。
- **无机台设定参数 / 无分光指标**：相关分析必须显示「数据不具备」。
- **模型仍为模拟训练**：可选 ML 工具必须持续标注演示对照，不能作为正式质量预测。
- **真实 MOM 只在工厂网/办公电脑可达**：联调与周五演示以办公电脑为准；本机仓库可继续用 mock 开发。
- **外部 LLM 合规**：见下节。未获授权前，不要把原始工单/条码/明细送给 Magpie→WorkBuddy。

---

## 数据与合规风险

### 实际具备的 MOM 数据

已核实（只读）且代码已接：

- 登录与 token（内存，约 20 分钟，遇 401 刷新）。
- 白光拉力/推力分页（WB/PB），标准配置，条码全流程过站，SPC 单值对照。
- 配粉看板按工单对齐（不是每个工单都有记录）。
- 先前办公电脑真实列表曾读到约 12 万条力值记录（2026-12-01 约 13:56，Asia/Shanghai）；本轮 14:04 左右只复核了登录成功与缓存，未重新拉总数。

### 明确缺失或未找到的数据

- 焊线/固晶机台设定参数（超声、键合力、时间、线弧、程序号等）：用户已说明未做数采；代码禁止作为本周特征，也不再查 MDM/EDC 编造。
- SMT SPI / AOI 及 SPI→AOI 挂钩：在本仓库、本机与有限的办公电脑目录检索中 **未找到** 已核实接口；不能编造。
- 组件良率分析系统、GetFGYieldRate、独立 MOM/MBM 中转服务源码：本轮 **未找到**。
- 光通量、色坐标、色温、VF、IR 等分光指标与标签：未拿到，现有代码明确不做色温/BIN 模型。
- 真实力值部分行可能缺 `testType`，归一化后显示「未知项目」。
- `list_pull_force` 的时间窗口参数尚未进入请求体。

Mock 与真实必须在 UI 上持续区分。没有的数据就说没有。

### 外部 LLM 路径

办公电脑 Agent 现指向本机 Magpie 反代：`http://127.0.0.1:3425/v1`，模型 `workbuddy/hy4flash`。这是 **经本地网关转出的 WorkBuddy 模型**，按新需求应视为外部 LLM 路径，未经授权不得发送企业生产数据。

当前 `_llm_context()`（`backend/app/core/agent/graph.py`）会把条码、工单号、预测/对照力值、规格、SHAP、过站步骤、配粉对齐、胶材名称、SPC 数值等组成 JSON 发给 LLM。这已超出「仅汇总」的安全范围。

建议：

- 只发送工具级汇总：样本量、良率、趋势摘要、分组 Top N、规则命中、已脱敏的证据陈述；不发送原始批次明细、条码清单、账号或 token。
- 密钥只放环境变量，不进源码、日志或报告。本文件未记录任何密码、JWT 或 API Key。
- 未授权时允许降级为规则 + 统计 + 知识检索，并在页面标明未使用外部 LLM。
- 继续只使用已授权只读接口，不修改生产系统，不猜测未核实的业务接口。
