# 质量 AI Copilot · 质量分析与风险预警 Demo

演示日目标：2026-12-04。本仓库主路径是 **基于 MOM 的 AI 智能质量分析与风险预警助手（Quality AI Copilot）**：从 MOM 或明确标注的模拟数据计算检验合格率、不良分布与趋势，由 LangGraph Agent 按中间结果选择工具、迭代调查，再结合 DEMO 规则与演示知识给出有证据的风险判断和建议。

SMT 与 LED 封装共用同一套分析框架，靠场景配置区分。未找到可复用的独立「组件良率分析 / GetFGYieldRate」工程，因此 LED「良率」由已核实的拉力/推力检验记录推导；SMT 无已核实 SPI/AOI 接口，只提供明确标注的模拟数据或显示「数据不具备」。不要把统计预警写成已验证的机器学习预测，也不要给出虚构预测概率。

**拉力 / 推力 XGBoost + SHAP 预测工作台仍然保留**，作为可选专项入口（`/pull-force`），不是每次质量分析的必要步骤。模型仍在模拟数据上训练，不能当作产线正式精度。现场未做焊线/固晶数采，这不是「机台设定值 → 质量」模型，也不再查询 MDM/EDC 编造设定值。分光标签未拿到，不做色温或 BIN 预测。

全流程过站、配粉配方与实称、点胶/固晶胶物料与参数、拉推标准和 SPC 单值，可在拉力专项详情中作为对照证据，也可由 `get_batch_trace` 做有限追溯；不是完整物料图谱，也不是第三条预测场景。

> 交接原文对子代理为私有附件，实现按任务书与已核实只读接口完成。若与原手册的 API 路径或目录细节有出入，以本 README 与代码为准。

## 已完成 / 未完成

| 项 | 状态 |
| --- | --- |
| 模拟 MOM（SQLite 真查询）初始化 | 已完成 |
| 拉力/推力时间切分训练、评估产物、XGBoost 推理 | 已完成（需先跑训练脚本） |
| SHAP TreeExplainer | 已完成 |
| DEMO 规则 + Markdown 场景知识（SOP/案例）+ search_knowledge | 已完成（演示知识，非正式 SOP） |
| LangGraph 质量分析 Agent（按中间结果选工具并迭代；可调用本机 Magpie WorkBuddy hy4flash，只发送工具汇总；失败则降级为规则 + 统计 + 知识） | 已完成 |
| 拉力专项诊断 Agent（规则 + 知识 + LLM 润色 / 降级为规则 + SHAP） | 已完成（保留） |
| 前端工作台 + 详情页（中文） | 已完成（新增质量分析工作台与风险分析详情；原预测页保留在 /pull-force） |
| DataProvider：MockMOMProvider / MOMApiProvider | 已完成（真实适配器已实现，工厂网联调见下） |
| 预测结果独立库，不写 MOM | 已完成 |
| 模拟/真实来源醒目标记；真实失败不回退冒充 | 已完成 |
| 真实接口只读短时缓存（默认 120 秒） | 已完成（仅缓存成功响应；登录 token 内存缓存约 20 分钟，遇 401 刷新） |
| 真实白光接口只读抽检 | 未在本环境验证（需办公电脑工厂网）。适配器已按已核实契约编写 |
| 焊线/固晶机台设定参数 | 现场未做数采，本周不作为特征，不查询 MDM/EDC，不编造 |
| SMT 场景配置、模拟检验数据与分析工具 | 已完成（明确标注模拟，无真实 SPI/AOI 接口） |
| 色温/BIN 模型、P2（AutoML、MLflow、向量库、完整 SPC 平台、权限） | 不做 |

## 目录

```
quality-ai-demo/
  backend/app/            FastAPI、DataProvider、训练/推理、SHAP、Agent
  backend/scripts/        init_mock_mom.py、train_pull_force.py
  backend/knowledge/led/sop.md     DEMO 场景知识（非正式 SOP）
  backend/knowledge/led/cases.md   DEMO 案例（非真实归档）
  backend/knowledge/rules_pull_force_demo.yaml
  backend/tests/
  frontend/               Vue 3 + TS + Vite + Element Plus + ECharts
  data/models/            训练产物（本地生成，不提交密钥或生产数据）
  .env.example
```

## 本地启动（模拟模式）

需要 Python 3.11+（开发环境为 3.13）和 Node 18+。

```bash
cd quality-ai-demo
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export PYTHONPATH="$PWD/backend"
export MPLBACKEND=Agg
export DATA_SOURCE=mock

python -m scripts.init_mock_mom --force
python -m scripts.train_pull_force

# 终端 1：后端 http://127.0.0.1:8000  （文档 /docs）
uvicorn app.main:app --app-dir backend --reload --port 8000

# 终端 2：前端 http://127.0.0.1:5173
cd frontend && npm install && npm run dev
```

也可使用 `scripts/run_backend.sh` 与 `scripts/run_frontend.sh`。

打开前端后，默认进入 **AI 质量分析工作台**：http://127.0.0.1:5173/ 。可切换 LED / SMT，选择演示案例或时间窗口，查看检验数量、合格率、趋势、柏拉图、设备/工序对比和 DEMO 风险列表，再点击「AI 自动分析」。分析详情在 http://127.0.0.1:5173/analysis/{id} ，展示可审计的工具调用记录、规则、知识、风险、假设、建议与数据缺口，不展示隐藏思维链。

两个演示案例（均为明确标注的模拟/演示数据，即使系统已接真实 MOM 也不会用案例数据冒充真实 SMT/现场批次）：

- `smt-equipment-concentration`：近 24 小时单台设备不良集中。Agent 会优先走不良分布与设备对比。
- `led-material-yield-drop`：近一周检验合格率下降且同一物料批次在多台设备上偏差。Agent 会优先走趋势、异常检测与有限批次追溯。

拉力/推力预测专项仍在 http://127.0.0.1:5173/pull-force 。查询检测样本 → 预测本页或勾选预测 → 查看「预计规格内 / 接近边界 / 预计超限」→ `/detail/{id}` 看 SHAP、过站、配粉、胶材、标准和专项诊断。

质量分析 Agent 与专项诊断若已配置本机 Magpie WorkBuddy `hy4flash`（`LLM_BASE_URL=http://127.0.0.1:3425/v1`），会用大模型润色说明。**只向该外部路径发送工具汇总与聚合指标，不发送原始条码清单、批次明细、账号、密码或 Token。** 未配置或调用失败时页面会标明已降级。

检查时间源数据为 UTC Z，界面按 **Asia/Shanghai** 显示。

## 训练说明

- 只训练一个模型：`python -m scripts.train_pull_force`
- **不要**训练 SMT 或色温模型，仓库也不再提供这些脚本。SMT 本周只做质量分析框架与标注模拟数据，不做机器学习预测。
- 按检测时间切分（前约 80% 训练，后约 20% 测试），不用随机打乱
- 标签是 `force`；`result`、`passForce` 只作对照，不作为预测输入
- 特征只用产品属性（型号、线材规格、焊线方式、测试项目等）、测试标准（上下限/安全点）和批次，以及工单能与配粉 OrderNo 对齐时的配方基准与实称（去后缀 `-01`）。线体/机台名称可在界面展示，不入模。
- 评估指标写入 `data/models/pull_force/eval_report.json`，只证明工程闭环，不代表产线正式精度
- **当前模型在模拟数据上训练。** 切换到真实 MOM 后，预测仍使用该模型处理真实记录的特征，只作演示对照，不要把它当成产线正式精度，也默认不要用真实数据重新训练（除非模型文件损坏无法加载）

## 配置真实 API（只读）

1. 复制 `.env.example` 为 `.env`，填写 `MOM_LOGIN_ACCOUNT` / `MOM_LOGIN_PASSWORD` 等。**不要提交 .env。**
2. `DATA_SOURCE=real`。可选 `CACHE_TTL_SEC`（默认 120）、`STANDARDS_CACHE_TTL_SEC`（默认 600）、`TOKEN_TTL_SEC`（默认 1200）。
3. 工厂网目前只在办公电脑可达。本 Demo 的适配器不会在真实失败时改用模拟数据还标成真实。
4. 只读 HTTP 使用进程内短时缓存：按 method + URL + 请求体/参数缓存成功响应；失败或异常不当成数据缓存。登录 token 只放在内存里，到期或遇到 401 再重新登录，不会写入日志或文件。列表接口会带 `cached`、`cache_ttl_sec`、`cached_at`（Asia/Shanghai），健康检查含缓存状态（不含 token）。前端在真实模式下会标明「真实 MOM（只读）」以及列表可能来自短时缓存。
5. 缓存只作用于源数据读取，不会改写或编造预测力值、SHAP 或 Agent 诊断。当前模型若仍是模拟数据训练产物，真实记录上的预测只作演示，不代表产线精度。
6. 已核实接口（只读）：
   - 登录：`POST http://10.21.1.68:32080/imes/msmService/open-all/v1/auth/login`，头 `Content-Type: application/json`、`Authorization-Type: 1`；体 `loginPwd`、`loginAccount`、`tenantId`、`siteid`；token 取 `data.token` 并去掉换行；后续用裸 `Authorization`（不要 Bearer），并带 `renterid`、`siteid`、`time-zone: Asia/Shanghai`、`Origin: http://10.21.1.68:32080`
   - 白光基址：`http://10.21.1.68:30080/baiguang`
   - `POST /pull-push-force/page`，体 `{type:1|2, current, size}`。`type` 1=WB 焊线，2=PB 固晶；行内 type 常为 null。拉/推项目是 `testType`：1 管芯推力，2 金线拉力，3 金球推力
   - `POST /v1/push-pull-force-standard-config/page`
   - `POST /wholeProcessTracking/getWholeProcessTracking`，体 `{barcode}`
   - `POST /pull-push-force-spc-info/page`（单值只作对照）
   - 配粉看板 GET `http://10.21.1.140:8888/KanBanHandler.ashx?Class=KanBanApi&Method=...&Data=JSON`，日期必须 `yyyy-MM-dd HH:mm:ss`。对齐键 `OrderNo = woNo`（去掉 `-01`）。对不上就标明缺失。不要 POST `http://10.121.0.70:8080/api/v1/WorkOrderSync`

## 主要 API

质量分析（主路径）：

- `GET /api/quality/overview` 场景汇总（合格率、趋势、柏拉图、分组、DEMO 风险），指标与页面一致
- `GET /api/quality/cases` 两个演示案例
- `POST /api/agent/analyze` 动态工具循环分析；可传 `case_id` 或时间窗口
- `GET /api/analyses`、`GET /api/analyses/{id}` 分析记录

拉力专项（保留）：

- `GET /api/health`、`GET /api/scenarios`（含 led / smt / pull_force）
- `GET /api/samples` 支持 `pull_force` / `led` / `smt`（未知场景如 color_temp 仍 400）
- `POST /api/predict` 仅 `pull_force` 执行回归；led/smt 返回 409，引导使用 `/api/agent/analyze`
- `GET /api/predictions`、`GET /api/predictions/{id}`、`GET /api/predictions/{id}/shap`
- `GET /api/evidence?barcode=&wo_no=&record_id=` 过站 / 配粉 / 胶材 / 标准 / SPC
- `POST /api/agent/diagnose` `{prediction_id}`（专项诊断）
- `GET /api/knowledge/search?scenario=led|smt|pull_force&q=`
- `GET /api/metrics`

所有业务响带 `data_source` / `data_source_label`。SMT 与演示案例会标明模拟来源，即使系统已接真实 MOM。真实模式的列表还会带 `cached` / `cache_ttl_sec` / `cached_at`（Asia/Shanghai）。

## 测试

```bash
source .venv/bin/activate
export PYTHONPATH="$PWD/backend" MPLBACKEND=Agg DATA_SOURCE=mock
pytest backend/tests -q
```

测试使用临时模拟库，不会走真实网络，也不会写入 MOM。

## 缺口

- 2026-12-01（Asia/Shanghai）在办公电脑 DESKTOP-2N2JDJS 上只读探测：门户 10.21.1.68:32080、白光 API 10.21.1.68:30080、配粉看板 10.21.1.140:8888 的 TCP 可达，门户与配粉 HTTP 为 200。该次探测的 shell 中未设置 MOM_LOGIN_ACCOUNT / MOM_LOGIN_PASSWORD，因此没有做登录后的拉力分页抽检。适配器已按契约实现；真实模式在缺凭证或请求失败时会显示未接入/错误，不会回退成模拟还标成真实。
- 现场未做数采，没有焊线/固晶机台设定参数；本周不作为特征，不查询 MDM/EDC，不编造。以后若补数采再加。
- 配粉不是每个拉力工单都有记录。
- 全流程过站真实字段名若与适配器解析不完全一致，详情会尽量展示原始键并列出缺口，而不是编造步骤或设定值。
- Agent 可调用本机 Magpie 反代的 WorkBuddy `hy4flash`（`LLM_BASE_URL=http://127.0.0.1:3425/v1`，`LLM_MODEL=workbuddy/hy4flash`）。该路径视为外部 LLM：只发送聚合/工具汇总，不发送原始生产明细或凭证。未配置或失败时诚实降级，不会假装调用成功。DEMO 规则与 SOP/案例不是工厂正式工艺标准。
- 未找到独立组件良率系统。真实拉力列表没有已核实的时间窗口请求参数，趋势与窗口统计在本地筛选，可能不完整。`test_type` 会尝试从 `testType`/`checkItem`/「测试项目」等已出现字段解析，缺失时保持「未知项目」，不编造。
