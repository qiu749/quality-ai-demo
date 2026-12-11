"""生成精修版（v3.1）《质量 AI 助手 · 运营管理中心交流调研资料》双版本：
- 立足国星光电运营管理中心统筹视角，覆盖五大事业部（白光 / RGB / 组件 / 车载 / 光电子）
- 明确说明：目前以白光事业部为首批真实数据样板跑通闭环，底座框架通用可按需复制到五大事业部
- 通篇大白话、零技术/算法黑话，内嵌 9 张高清实景界面截图
- 支持会上直接勾选（高亮反馈）、填纪要（本地自动暂存）、一键复制会议纪要、打印 / 导出 A4 PDF
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "screenshots"
OUT_HTML = HERE / "运营管理中心调研资料.html"
OUT_MD = HERE / "运营管理中心调研资料.md"


def img_data_uri(filename: str, max_width: int = 1440, quality: int = 88) -> str:
    src = SHOTS / filename
    with Image.open(src) as im:
        im = im.convert("RGB")
        if im.width > max_width:
            new_h = int(im.height * (max_width / im.width))
            im = im.resize((max_width, new_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def build_markdown() -> Path:
    md = """# 质量 AI 助手 · 运营管理中心交流调研资料

> **30 秒看懂这份资料**  
> - **现在是什么**：一套面向公司多业务板块的可复用内网「AI 质量工作台」底座框架；目前先以**白光事业部**的真实数据（推拉力 + 配粉）跑通样板，验证了端到端闭环。  
> - **这次聊什么**：站在运营管理中心统筹**白光、RGB、组件、车载、光电子五大事业部**的视角，一起看看框架能力与延展空间，听听运营**最想先解决哪 3 件事、优先切入哪个事业部、大概多少人用**。  
> - **试跑零负担**：对现有生产和质检系统**只看不改、绝不控机台、无需采购硬件**，最快可先选 1 个重点事业部或车间并行试跑 2 周。

---

## 一、系统能力、工作原理与现状

### 1.1 系统定位：它和传统看板、通用 AI 有什么本质区别？

这套系统是部署在公司内网的**可复用 AI 质量工作台底座**，由 **5 块通用能力**构成：

1. **随问随答 · 自动出稿**：不用等拉表，直接打字提问，30 秒拉同款正常机台做对照、出结论，还能一键生成标准 **8D 报告初稿**。
2. **定时巡检 · 静默防骚扰**：按早会或周会节奏自动体检；生产平稳时静默跳过不刷屏，有明显风险才推企微/钉钉/飞书工作群。
3. **风险台账 · 闭环追踪**：巡检和分析发现的问题自动归集，同一对象连续异常自动合并计数，告别手工维护 Excel 异常表。
4. **熟读厂规 · 越用越准**：上传各事业部现行规范、历史案例和运营周报样式即自动生效；一线标过“误报/正常磨合”的对象，48 小时内自动免打扰。
5. **趋势预警 · 提前拦截**：结合历史记录提前揪出“抽检还没超规、但趋势正在滑向红线”的隐患，并跟踪现场复测闭环。

**为什么既有生产系统/看板、又有通用 AI，还需要这套工作台？**

| 对比维度 | 传统生产系统 / 静态看板 | 外部通用 AI 聊天工具 | 质量 AI 助手（本系统） |
| :--- | :--- | :--- | :--- |
| **数据来源与安全** | 有内网数据，但需人工逐表翻查、导出拼接 | 连不上公司内网，靠人工贴表，存在外泄风险 | **内网只读直连生产数据**，不改写系统、不控机台 |
| **发现问题方式** | 事后看超规红字，依赖人主动盯 | 只能被动问答，不会主动巡查 | **定时自动巡检 + 趋势提前预警**，平稳跳过、高风险推群 |
| **排查与写报告** | 只给原始数，对比、排因、写 8D 全靠人工 | 不懂本厂 SOP，问完即忘、容易瞎编 | **30 秒自动拉同款对照 + 引用本厂规范 + 一键出 8D 初稿** |
| **经验闭环能力** | 查完即止，换班易断层、同类误报反复出 | 无现场反馈闭环 | **现场核查结论自动沉淀**，标误报 48 小时降噪、越用越准 |

---

### 1.2 系统运转机制与防编造护栏

**日常 4 步闭环**

```text
① 早 8 点自动巡检 ──▶ 平稳跳过不刷屏，有风险才推工作群
         ↓
② 点开风险预警榜   ──▶ 高风险机台 / 异常工单自动排在第一行
         ↓ 点「AI 排查」
③ 30 秒出对比报告  ──▶ 自动拉同款正常机台对照 + 结合厂内 SOP 给排查步骤
         ↓ 现场复测后点「现场核查」
④ 双分支闭环：
   ├─ 标为误报 / 已处理 ──▶ 自动记入团队记忆 ──▶ 48 小时内不再重复告警
   └─ 确认真异常        ──▶ 自动记入团队记忆 ──▶ 一键生成「8D 报告初稿」导出流转
```

**为什么不用担心 AI 瞎编数据？（4 层护栏机制）**

1. **实测数据兜底，绝不凭空编数**：报告里的每一个实测值、对比表都直接来自内网只读查询；数据缺失或未采集时直接标明“暂无数据”，绝不猜测填补。
2. **按固定套路查数，拒绝随意发挥**：分析时按「模板库」固化步骤（如先看趋势、再对比同款机台、再核对规范）逐步调用数据，排查过程可展开核验，不做黑箱结论。
3. **规范与记忆严守边界**：厂内 SOP、历史案例与长期记忆仅用于聚焦排查方向和统一报告格式，**严禁替代当前批次的真实实测数据**。
4. **关键动作人工把关、全程留痕**：系统只读生产库、绝不反控机台；涉及新建巡检任务等系统变更必须弹出人工确认按钮；所有登录、核查、改配置操作按人全量留痕。

---

### 1.3 五大事业部覆盖与延展方向

国星光电包含**白光、车载、RGB、组件、光电子**五大事业部。目前仅以**白光事业部**作为首批样板接通真实数据跑通闭环，其余四个事业部尚未接入数据，具体切入哪道工序、解决哪类痛点，需结合各事业部实际情况在本次调研中共同确定。

因为底层「查数分析、定时巡检、台账闭环、知识库、汇报模板、按事业部分权隔离」已做成通用底座，**未来不需要为每个事业部重做一套系统**，主要可沿 4 个方向按需延展：

| 延展方向 | 怎么接 | 能带来的直观价值 |
| :--- | :--- | :--- |
| **1. 横向复制到更多事业部** | 选定重点事业部，接入其只读质检/生产数据，上传对应规范 | 直接多开独立事业部视图，立即复用问答查数、自动巡检、风险台账、8D 初稿、知识库全部能力，各事业部数据彼此隔离 |
| **2. 单事业部纵深串联** | 在已有数据基础上补接上下游环节数据（如白光后续若补接良率、分光等） | 从看单点抽检升级为多环节联动分析，更早发现整批波动 |
| **3. 运营管理中心横向统筹** | 汇聚多个事业部的关键指标，并把运营现行早/周/月报样式配进模板库 | 自动汇总生成跨事业部经营质量简报，减少人工跨部门要数、拼表和做 PPT 的耗时 |
| **4. 联动来料、客诉与成本** | 按需补接来料批次、客户投诉台账、报废返工损失汇总 | 异常时辅助排查是否与来料批次相关，并把质量波动折算成损失金额，对齐运营考核视角 |

---

### 1.4 当前进展与边界

| 状态分类 | 具体事项 | 进展与说明 |
| :--- | :--- | :--- |
| **已连真实数据** | **白光事业部 · 推拉力提前预警** | 作为首批样板，已只读连通白光推拉力检验记录（金线拉力、金球推力、固晶推力），监控 **125 台次**机台；在抽检超规前提前标红下滑/波动放大的机台。历史盲测：金线拉力与固晶推力 10 次约认准 **8–9 次**，金球推力下批估算误差约 **7%**。 |
| **已连真实数据** | **白光事业部 · 配粉核查与参考配比（新增）** | 已只读连通配粉看板 **2.6 万多笔**历史工单（覆盖 **3,100 多款**产品）。自动核查粉胶总比、A/B 胶比及单项荧光粉有没有称偏、有无中途反复调粉；并参考历史工单给出新单参考配比与点胶前复核建议。 |
| **通用底座已就绪** | **8 大模块与跨事业部安全分权** | 问答分析、一键 8D 初稿、自动巡检推群、风险台账、知识库（支持 PDF 表格与扫描件识字）、模板库、长期记忆、按事业部/车间分权隔离与全量留痕均已就绪，支持多人同时在线且不拖慢生产系统。 |
| **当前边界** | **尚未接入的数据与业务域** | ① **车载、RGB、组件、光电子**四个事业部的真实业务数据目前尚未接入，需本次调研决定优先从哪切入；<br>② 白光现场未采机台实时设定参数（功率/温度等），也暂未接入分光/色温（配粉模块**不做色温预测**）；<br>③ 公司级总良率、来料、客诉、报废成本暂未接入；<br>④ 知识库 SOP、8D 表单与运营周报目前为示例版，导入本厂脱敏样本后即可对齐。 |

---

### 1.5 界面实景与功能详解

#### 01｜智能分析问答 & 一键生成 8D 异常报告初稿
- **定位与入口**：系统默认首页，也是所有事业部最常用的核心入口；可随时新建对话，也可承接预警榜或风险台账一键带入的问题上下文。
- **核心功能**：
  1. **自由提问 + 多轮追问**：直接打字提问（如“排查某机台是单机退化还是同型号共性波动”），看完结论可继续追问细分维度；
  2. **证据化对比报告**：30 秒内输出关键指标卡、核心定性结论、同型号正常机台实测对比表、按厂内规范生成的排查步骤，并可展开核验查数过程；
  3. **一键 8D 初稿（D1–D5）**：针对确认异常自动整合对比数据、现场核查备注与规范条款，生成标准 8D 初稿，右上角支持一键导出文档、打印 PDF 或沉淀为长期记忆。

![智能分析单机对比排查报告](screenshots/02_report.png)

![一键生成标准 8D 异常报告初稿](screenshots/09_8d_report.png)

#### 02｜自动巡检推群 + 风险事件台账
- **自动巡检**：按天/按周/按小时灵活配置定时任务，绑定企微/钉钉/飞书工作群；开启**免打扰门槛**后，生产平稳自动跳过不刷屏，检出高风险才唤醒深度分析并推送告警卡片；每次执行结果与完整报告全留档，支持手动立即补跑或暂停。
- **风险事件台账**：自动承接问答分析与定时巡检发现的所有风险，**同一机台或对象连续异常自动合并为 1 条并累加“出现次数”**，替代手工登记 Excel 表；支持按状态（待确认 → 跟踪中 → 已关闭）、严重程度、对象筛选，点「深入分析」可携带历史证据一键回跳智能分析接力追查。

![自动质量巡检界面](screenshots/03_schedules.png)

![风险事件台账界面](screenshots/04_risks.png)

#### 03｜知识库 · 模板库 · 长期记忆
- **知识库**：直接上传厂内现行 SOP、检验标准与历史异常复盘（支持 PDF 含复杂表格与扫描件自动识字、Word、文本文件），按事业部/场景隔离存放；平时分析与写 8D 时自动检索引用并标明来源。
- **模板库（界面称「技能库」）**：开箱自带 4 套标准套路（多机台横向对标、推拉力过程审计、班次质量交接简报、良率突降五步排查），支持**一键复制改造**或用大白话**一句话新建模板**（例如把运营周报版式固化进去），确保全团队输出风格一致。
- **长期记忆**：区分「团队共享」与「个人私有」两层。既自动接收「现场核查」回流结论（标为误报/已处理的机台 **48 小时内自动静默降噪**），也可手动录入产线背景或个人汇报偏好（如“结论控制在 1 页纸内”），随时可编辑、停用或删除。

![知识库界面](screenshots/05_knowledge.png)

![模板库界面](screenshots/07_skills.png)

![长期记忆界面](screenshots/06_memories.png)

#### 04｜风险预警榜与现场核查（白光样板）
- **白光推拉力机台预警**：不只看单次抽检是否超规，而是同时监测“离规格下限还剩多少安全余量”“均值是否连续下漂”“波动是否突然放大”，把高风险机台自动置顶；右侧三键走完闭环（**AI 排查 → 现场核查 → 生成 8D 初稿**）；顶部实时统计近 7/30 天现场核查有效率、巡检省算力次数与模型每周自动更新状态。
- **白光配粉核查与参考配比（同页切换）**：对接 2.6 万多笔历史配粉单，自动核对每笔工单的粉胶总比、A/B 胶比及单项荧光粉实称克重与官方配方基准，自动识别中途多次调粉和跨工单漂移；同时给出新工单参考配比与最相似的 3 笔历史配方对照，点「AI 排查」给出点胶前拦截复核建议。

![风险预警榜](screenshots/01_workbench.png)

![现场核查反馈弹窗](screenshots/08_feedback_modal.png)

#### 05｜权限隔离与操作留痕
- 按「只读查看 / 一线分析 / 主管 / 管理员」4 级分权；按人勾选可看事业部与车间（各部互不串看，运营管理中心按授权统筹查看）；新账号首登强制改密、输错锁定、离职一键停用下线；所有登录、核查、改巡检、传规范动作全量留痕可追溯。

---

### 1.6 各岗位日常分工

| 岗位角色 | 日常主入口 | 每天/每周做什么 |
| :--- | :--- | :--- |
| **一线品质** | 风险预警榜 + 智能分析 | 早班看置顶红灯项 → 点「AI 排查」看对比 → 现场复测后点「现场核查」→ 真异常一键出 8D 初稿 |
| **车间 / 事业部主管** | 办公群 + 风险事件台账 | 早班看群里推送的重点风险卡片 → 在台账跟进处理进度到关闭 → 复杂异常点「深入分析」追查 |
| **运营管理中心** | 办公群 + 成效看板 + 智能分析 | 每日 2 分钟看群摘要，随时打字查数或出周报/月报素材；每周看闭环成效看板掌握有效率与趋势 |
| **系统管理员（IT/项目组）** | 用户与审计 + 知识库/巡检 | 开账号分事业部权限、维护定时巡检与重训计划，日常几乎零维护 |

---

## 二、运营需求调研

### 2.1 优先切入哪些事业部？

- [ ] **白光事业部**（已有推拉力与配粉真数据样板，可最快启动 2 周试跑）
- [ ] **车载事业部**（待结合实际业务痛点与数据条件评估）
- [ ] **RGB 事业部**（待结合实际业务痛点与数据条件评估）
- [ ] **组件事业部**（待结合实际业务痛点与数据条件评估）
- [ ] **光电子事业部**（待结合实际业务痛点与数据条件评估）
- **优先原因 / 具体痛点**（请运营补充该事业部当前最突出的问题，如报废损失、人工做表耗时、客户要求或数据基础）：_______________

### 2.2 最希望先解决哪 3 件事？

- [ ] **自动出经营质量简报**：跨事业部/单事业部的早报、周报、月度经营分析会质量页自动汇总，少做手工拼表和 PPT
- [ ] **提前拦住批量报废与客诉**：在抽检超规或关键工序流转前及时提醒，减少事后返工报废
- [ ] **加快异常排因与 8D 闭环**：自动拉同款对比、一键出 8D 初稿，紧盯超期未关闭项
- [ ] **跨事业部 / 产线 / 机型 / 客户横向对标**：一眼看清哪条线、哪款大客户机型、哪批来料损失最集中
- [ ] **领导和专员随时打字查数**：想看什么直接提问拿带数据的结论，不用等层层汇总
- [ ] **把各事业部规范与老师傅经验留下来**：SOP、历史复盘、换件磨合经验沉淀进系统，新人按高标准干活
- [ ] **其他运营最头疼、最耗人工的事**：_______________________________________________

### 2.3 优先补接哪些数据？

| 序号 | 拟补充接入的数据 | 接上后能多干什么 | 优先级 (P0/P1/P2) | 归属事业部 / 系统 / 接口人 |
| :---: | :--- | :--- | :---: | :--- |
| 1 | **各事业部工序/成品良率与一次合格率** | 拉通全公司/事业部总良率走势，掉良率自动往下查原因 | | |
| 2 | **专项检验 / 分光色温等过程实测数据** | 串起上下游工序结果，辅助定位整批偏移原因 | | |
| 3 | **其他重点事业部核心工序质检数据** | 将通用底座按需复制到运营指定的优先事业部 | | |
| 4 | **来料检验与物料批次** | 异常时辅助判断是否某批来料或供应商共性问题 | | |
| 5 | **质量损失 / 报废返工成本汇总** | 把技术异常折算成金额损失，对齐运营经营考核 | | |
| 6 | **客户投诉 / 退货台账** | 对照客户端流出问题与厂内早期波动，验证提前拦截价值 | | |
| 7 | **设备保养 / 换耗材记录** | 自动识别保养或换件后的正常磨合期，进一步降误报 | | |

### 2.4 使用岗位、推送方式与报告样式

1. **各岗位使用关注点**：运营管理层、运营分析专员、各事业部品质与车间主管分别多久看一次、最关注哪 1–2 个指标？
2. **工作群推送偏好**：企业微信 / 钉钉 / 飞书 / 仅网页看？推送时间（如早 8:00 / 周一 9:00）？什么红线升级推到运营管理中心负责人？
3. **考核指标与把关红线**：运营最常看的 3–5 个核心质量指标及红线？偏好哪种简报风格（一页摘要 / 红黑榜 / 正式 8D / 可贴周报图文）？哪些正式文件必须人工复核后才能对外或跨部门流转？

---

## 三、使用规模与资源预估

> 按大概量级填写即可，用于评估内网服务器配置与日常运行成本。

### 3.1 规模调研表

| 维度 | 估算项 | 2 周小试点 | 半年内推广 | 五大事业部全覆盖 |
| :--- | :--- | :--- | :--- | :--- |
| **覆盖范围** | 打算覆盖几个事业部 / 几个重点车间？ | | | |
| **监控体量** | 重点关注多少条产线 / 机台？（白光样板 125 台次） | | | |
| **使用人数** | 大约开通多少个账号？（运营/各事业部品质/车间） | | | |
| **活跃与高峰** | 每天约多少人用？早会前最多几人同时提问？ | | | |
| **查询与报告** | 每天主动提问约几次？每周出几份 8D？ | | | |
| **自动巡检** | 需配几个定时推群任务？每天/每周跑几次？ | | | |
| **文档体量** | 准备导入多少份规范/案例？扫描件多不多？ | | | |
| **历史跨度** | 通常回查多久的历史数据？（1 月 / 半年 / 1 年） | | | |

### 3.2 三档规模与资源参考

| 规模档位 | 适用场景 | 大致人数与频率 | 内网服务器与日常成本感觉 |
| :--- | :--- | :--- | :--- |
| **档位 A：小规模试点** | 先选 1 个事业部/车间试跑 2 周 | **5–15 人**，同时 1–2 人<br>日均提问 10–30 次，巡检 2–4 次 | **1 台普通内网虚机（4 核 8G）**即可流畅跑，**无需买硬件**；每天几十次调用，费用极低 |
| **档位 B：重点推广** | 运营管理中心 + 1–2 个主力事业部 | **30–80 人**，日活 15–30 人<br>高峰同时 5–8 人，日均 80–200 次 | **1 台标准内网服务器（8 核 16–32G）**；自带排队与缓存保护不拖慢生产库；日常调用属轻量办公消耗级 |
| **档位 C：全公司推广** | 运营管理中心 + **五大事业部全覆盖** | **100–300+ 人**<br>高峰同时 15–30 人，日均 300+ 次 | 建议多机分担压力，按五大事业部做数据权限隔离，并提前规划统一账号登录与年度大模型算力配额 |

---

## 四、落地核对项（6 项）

1. **【安全、脱敏与事业部隔离红线】**  
   - *要定什么*：五大事业部之间是否严格隔离、运营管理中心可统筹看哪些维度？客户名、料号、供应商、报废金额、条码哪些需隐藏？大模型纯内网本地跑，还是允许走“只传汇总数、不传明细”的企业加密通道？  
   - *为什么现在定*：这是 IT 与信息安全的一票否决项，提前拍板避免上线前返工。
2. **【五大事业部系统现状与单号对齐】**  
   - *要定什么*：五大事业部是共用同一套生产/质检系统，还是各自独立系统？运营想看的良率、分光、客诉、报废成本在系统里还是在 Excel？只读权限找谁批、多久能开？工单/批次号能否跨系统对齐？  
   - *为什么现在定*：直接决定跨事业部复制的速度和接口工作量。
3. **【2 周试点范围与验收标准】**  
   - *要定什么*：会上圈定 **1 个痛点集中且数据现成的优先事业部/车间 + 2–3 位种子用户**并行试跑 2 周，并约定合格线（有效率 ≥ __%、写报告省时 ≥ __%、群提醒跟进率）。  
   - *说明*：先小范围验证实际效果，再决定是否扩面。
4. **【首批资料分工】**  
   - *运营直接提供*：各事业部质量 KPI 红线表、现行早/周/月报样本（2–3 份脱敏）、近 3–6 个月报废损失汇总、重点大客户/机型清单。  
   - *运营拉试点事业部品质/工艺提供*：现行 SOP 与检验标准（3–5 份）、正式 8D 模板及结案样例、近半年典型客诉复盘、换耗材正常磨合规律。
5. **【上线后轻维护责任人】**  
   - *要定什么*：明确谁每日随手点「真异常/误报」（试点一线品质）、谁在 SOP/周报改版时传新版（文控/运营）、谁管入离职与事业部权限（IT/项目组）。  
   - *说明*：明确日常维护角色，确保反馈闭环与规范更新持续运转。
6. **【预算归口与推进节奏】**  
   - *要定什么*：内网服务器、大模型费用与接口配合由公司统一统筹还是按事业部分摊？  
   - *推荐节奏*：**第 1 周**收资料对齐模板 → **第 2–3 周**选定 1 个事业部并行试跑 → **第 4 周**复盘效果，再向其余事业部逐批复制。

---

*版本：精修交流版 v3.3（国星光电五大事业部适用 · 2026-12-10）｜离线图文交互版：`运营管理中心调研资料.html`*
"""
    OUT_MD.write_text(md, encoding="utf-8")
    return OUT_MD


def build_html() -> Path:
    u_wb = img_data_uri("01_workbench.png")
    u_rep = img_data_uri("02_report.png")
    u_sch = img_data_uri("03_schedules.png")
    u_rsk = img_data_uri("04_risks.png")
    u_kb = img_data_uri("05_knowledge.png")
    u_mem = img_data_uri("06_memories.png")
    u_skl = img_data_uri("07_skills.png")
    u_modal = img_data_uri("08_feedback_modal.png")
    u_8d = img_data_uri("09_8d_report.png")

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>质量 AI 助手 · 运营管理中心交流调研资料</title>
  <style>
    :root {{
      --navy: #0f2942;
      --navy-2: #1b3b5c;
      --blue: #2563eb;
      --blue-soft: #eff6ff;
      --blue-line: #dbeafe;
      --green: #047857;
      --green-soft: #ecfdf5;
      --amber: #b45309;
      --amber-soft: #fffbeb;
      --red: #b91c1c;
      --red-soft: #fef2f2;
      --ink: #0f172a;
      --text: #334155;
      --muted: #64748b;
      --line: #cbd5e1;
      --line-soft: #e2e8f0;
      --bg: #f1f5f9;
      --card: #ffffff;
    }}
    * {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0; padding: 0; background: var(--bg); color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
      font-size: 14px; line-height: 1.75;
      -webkit-font-smoothing: antialiased;
    }}

    /* Sticky Top Toolbar */
    .topbar {{
      position: sticky; top: 0; z-index: 50;
      background: rgba(255, 255, 255, 0.94); backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--line-soft);
    }}
    .topbar-in {{
      max-width: 1120px; margin: 0 auto; padding: 10px 24px;
      display: flex; justify-content: space-between; align-items: center; gap: 14px;
    }}
    .brand {{
      font-weight: 800; font-size: 14.5px; color: var(--navy); white-space: nowrap;
      display: flex; align-items: center; gap: 9px; letter-spacing: -0.01em;
    }}
    .brand-mark {{
      width: 26px; height: 26px; border-radius: 7px;
      background: linear-gradient(135deg, var(--navy), var(--blue)); color: #fff;
      display: inline-flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 800;
    }}
    .nav {{ display: flex; gap: 3px; overflow-x: auto; }}
    .nav a {{
      font-size: 12.5px; font-weight: 600; color: var(--muted); text-decoration: none;
      padding: 5px 11px; border-radius: 999px; white-space: nowrap; transition: all 0.16s;
    }}
    .nav a:hover, .nav a.active {{ background: var(--blue-soft); color: var(--blue); }}
    .top-actions {{ display: flex; gap: 8px; align-items: center; }}
    .btn {{
      border: 1px solid var(--line); background: #fff; color: var(--ink);
      border-radius: 7px; padding: 6px 12px; font-size: 12.5px; font-weight: 600;
      cursor: pointer; white-space: nowrap; transition: all 0.15s;
    }}
    .btn:hover {{ background: #f8fafc; border-color: #94a3b8; }}
    .btn.primary {{ background: var(--navy); border-color: var(--navy); color: #fff; }}
    .btn.primary:hover {{ background: var(--navy-2); }}
    .btn.soft {{ background: var(--blue-soft); border-color: #bfdbfe; color: var(--blue); }}
    .btn.soft:hover {{ background: #dbeafe; }}

    /* Document Sheet */
    .doc {{ max-width: 1048px; margin: 26px auto 72px; padding: 0 20px; }}
    .paper {{
      background: var(--card); border: 1px solid var(--line-soft); border-radius: 14px;
      padding: 44px 48px 52px;
      box-shadow: 0 10px 36px rgba(15, 23, 42, 0.05);
    }}

    /* Cover Header */
    .doc-head {{
      border-bottom: 2px solid var(--navy); padding-bottom: 22px; margin-bottom: 24px;
    }}
    .doc-kicker {{
      display: inline-block; font-size: 11.5px; font-weight: 700; letter-spacing: 0.04em;
      color: var(--blue); background: var(--blue-soft); border: 1px solid #bfdbfe;
      padding: 3px 11px; border-radius: 999px; margin-bottom: 12px;
    }}
    .doc-head h1 {{
      margin: 0 0 10px; font-size: 28px; font-weight: 800; color: var(--navy);
      line-height: 1.25; letter-spacing: -0.015em;
    }}
    .doc-sub {{
      margin: 0 0 18px; font-size: 14.5px; color: var(--text); max-width: 860px;
    }}

    /* 30-second Executive Summary Strip */
    .exec-strip {{
      display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 18px;
    }}
    .exec-item {{
      background: linear-gradient(180deg, #f8fafc 0%, #f1f5f9 100%);
      border: 1px solid var(--line-soft); border-radius: 10px; padding: 13px 15px;
    }}
    .exec-label {{
      font-size: 11px; font-weight: 800; color: var(--blue); letter-spacing: 0.04em;
      display: block; margin-bottom: 4px;
    }}
    .exec-item p {{ margin: 0; font-size: 12.8px; color: var(--text); line-height: 1.55; }}
    .exec-item strong {{ color: var(--navy); }}

    .meta-bar {{
      display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px;
      background: #f8fafc; border: 1px solid var(--line-soft); border-radius: 8px;
      padding: 10px 14px; font-size: 12.5px; color: var(--muted);
    }}
    .meta-bar strong {{ color: var(--ink); font-weight: 600; }}
    .meta-edit {{
      display: inline-block; min-width: 78px; border-bottom: 1px dashed #94a3b8;
      color: var(--ink); font-weight: 600; outline: none; padding: 0 2px;
    }}
    .meta-edit:focus {{ border-bottom-color: var(--blue); background: var(--blue-soft); }}

    /* 4-card TOC */
    .toc-grid {{
      display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 32px;
    }}
    .toc-card {{
      display: block; text-decoration: none; color: inherit;
      border: 1px solid var(--line-soft); border-radius: 10px; padding: 13px 15px;
      background: #fff; transition: all 0.16s;
    }}
    .toc-card:hover {{ border-color: var(--blue); background: var(--blue-soft); transform: translateY(-2px); }}
    .toc-n {{ font-size: 11px; font-weight: 800; color: var(--blue); display: block; margin-bottom: 3px; }}
    .toc-card strong {{ display: block; font-size: 14px; color: var(--navy); margin-bottom: 4px; }}
    .toc-card span {{ display: block; font-size: 12px; color: var(--muted); line-height: 1.48; }}

    /* Section Headings */
    section.chapter {{
      margin-top: 42px; padding-top: 28px; border-top: 1px solid var(--line-soft);
      scroll-margin-top: 66px;
    }}
    section.chapter:first-of-type {{ margin-top: 8px; padding-top: 0; border-top: none; }}
    .ch-head {{ display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }}
    .ch-num {{
      flex-shrink: 0; font-size: 13px; font-weight: 800; color: #fff;
      background: linear-gradient(135deg, var(--navy), var(--navy-2));
      padding: 4px 12px; border-radius: 7px;
    }}
    .ch-head h2 {{ margin: 0; font-size: 20.5px; font-weight: 800; color: var(--navy); letter-spacing: -0.01em; }}
    h3.sub-h {{
      margin: 26px 0 11px; font-size: 15.5px; font-weight: 700; color: var(--navy);
      padding-left: 11px; border-left: 3.5px solid var(--blue);
      scroll-margin-top: 72px;
    }}
    p.lead {{ margin: 0 0 14px; color: var(--text); font-size: 14px; }}

    /* 5 Pillars */
    .pillar-grid {{
      display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin: 14px 0 20px;
    }}
    .pillar {{
      background: #f8fafc; border: 1px solid var(--line-soft); border-radius: 10px;
      padding: 14px 13px; transition: border-color 0.15s;
    }}
    .pillar:hover {{ border-color: #93c5fd; }}
    .p-idx {{
      display: inline-block; font-size: 10.5px; font-weight: 800; color: var(--blue);
      background: var(--blue-soft); padding: 1px 7px; border-radius: 999px; margin-bottom: 7px;
    }}
    .pillar strong {{ display: block; font-size: 13.3px; color: var(--navy); margin-bottom: 5px; line-height: 1.35; }}
    .pillar span {{ display: block; font-size: 12px; color: var(--muted); line-height: 1.52; }}

    /* Flow Diagram */
    .flow-box {{
      background: linear-gradient(135deg, #f8fafc 0%, #eff6ff 100%);
      border: 1px solid var(--blue-line); border-radius: 12px; padding: 18px 20px; margin: 14px 0 22px;
    }}
    .flow-title {{ font-size: 13px; font-weight: 700; color: var(--navy); margin-bottom: 12px; }}
    .flow-row {{
      display: grid; grid-template-columns: 1fr auto 1fr auto 1fr auto 1fr;
      align-items: center; gap: 8px;
    }}
    .f-node {{
      background: #fff; border: 1px solid #cbd5e1; border-radius: 10px;
      padding: 12px 12px; text-align: center;
      box-shadow: 0 2px 6px rgba(15, 41, 66, 0.04);
    }}
    .f-badge {{
      display: inline-flex; width: 22px; height: 22px; border-radius: 50%;
      background: var(--blue); color: #fff; font-size: 11.5px; font-weight: 800;
      align-items: center; justify-content: center; margin-bottom: 5px;
    }}
    .f-node strong {{ display: block; font-size: 13.5px; color: var(--navy); }}
    .f-node span {{ display: block; font-size: 11.8px; color: var(--muted); margin-top: 3px; line-height: 1.42; }}
    .f-arr {{ text-align: center; font-size: 11px; font-weight: 700; color: var(--blue); white-space: nowrap; }}
    .f-arr i {{ display: block; font-style: normal; font-size: 15px; line-height: 1.1; }}
    .flow-branches {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 12px; }}
    .fb {{
      border-radius: 8px; padding: 9px 13px; font-size: 12.5px; display: flex; align-items: center; gap: 8px;
    }}
    .fb.ok {{ background: var(--green-soft); border: 1px solid #a7f3d0; color: #065f46; }}
    .fb.warn {{ background: var(--red-soft); border: 1px solid #fecaca; color: #991b1b; }}
    .fb b {{
      font-size: 11.5px; background: rgba(255,255,255,0.92); padding: 2px 8px;
      border-radius: 5px; white-space: nowrap;
    }}

    /* 5-Division Panorama */
    .div-grid {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin: 12px 0 14px; }}
    .div-card {{
      border: 1px solid var(--line-soft); border-radius: 10px; padding: 13px 12px;
      background: #fff; page-break-inside: avoid; break-inside: avoid;
    }}
    .div-card.done {{
      border-color: #a7f3d0; background: linear-gradient(180deg, #ffffff 0%, #f0fdf9 100%);
    }}
    .div-pill {{
      display: inline-block; font-size: 10.5px; font-weight: 700; padding: 1px 7px;
      border-radius: 999px; margin-bottom: 6px;
    }}
    .div-pill.now {{ background: var(--green-soft); color: var(--green); border: 1px solid #a7f3d0; }}
    .div-pill.next {{ background: var(--blue-soft); color: var(--blue); border: 1px solid #bfdbfe; }}
    .div-card h4 {{ margin: 0 0 5px; font-size: 14px; font-weight: 800; color: var(--navy); }}
    .div-card p {{ margin: 0; font-size: 12px; color: var(--text); line-height: 1.52; }}

    .ops-hub {{
      border: 1px solid var(--blue-line);
      background: linear-gradient(135deg, #eff6ff 0%, #f8fbff 100%);
      border-radius: 11px; padding: 15px 18px; margin-bottom: 20px;
      page-break-inside: avoid; break-inside: avoid;
    }}
    .ops-hub-top {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 6px; }}
    .ops-hub h4 {{ margin: 0; font-size: 14.5px; font-weight: 800; color: var(--navy); }}
    .ops-hub-gain {{ font-size: 11.8px; font-weight: 700; color: var(--green); }}
    .ops-hub p {{ margin: 0; font-size: 12.9px; color: var(--text); line-height: 1.6; }}

    /* Division Picker in Chapter 2 */
    .bu-grid {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 9px; }}
    .bu-item {{
      display: flex; flex-direction: column; gap: 4px;
      padding: 10px 11px; border-radius: 9px; cursor: pointer;
      border: 1px solid var(--line-soft); background: #fff; transition: all 0.14s;
    }}
    .bu-item:hover {{ border-color: #93c5fd; background: #f8fbff; }}
    .bu-item.checked {{ border-color: var(--blue); background: var(--blue-soft); }}
    .bu-head {{ display: flex; align-items: center; gap: 7px; font-size: 13.5px; font-weight: 800; color: var(--navy); }}
    .bu-head input {{ width: 15px; height: 15px; accent-color: var(--blue); margin: 0; }}
    .bu-sub {{ font-size: 11.5px; color: var(--muted); line-height: 1.45; }}

    /* Tables */
    table {{ width: 100%; border-collapse: collapse; margin: 12px 0 18px; font-size: 13px; }}
    th, td {{ border: 1px solid var(--line); padding: 9px 11px; vertical-align: top; text-align: left; }}
    th {{ background: #f8fafc; color: var(--navy); font-weight: 700; white-space: nowrap; }}
    td.tc, th.tc {{ text-align: center; vertical-align: middle; }}
    tbody tr:nth-child(even) {{ background: #fcfdff; }}

    /* Status Badges */
    .tag {{
      display: inline-block; font-size: 11.5px; font-weight: 700; padding: 2px 9px;
      border-radius: 999px; white-space: nowrap;
    }}
    .tag.real {{ background: var(--green-soft); color: var(--green); border: 1px solid #a7f3d0; }}
    .tag.ready {{ background: var(--blue-soft); color: var(--blue); border: 1px solid #bfdbfe; }}
    .tag.gap {{ background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }}

    /* Module Cards */
    .mod-card {{
      border: 1px solid var(--line-soft); border-radius: 12px; padding: 20px 22px;
      margin-bottom: 18px; background: #fff;
      page-break-inside: avoid; break-inside: avoid;
    }}
    .mod-top {{
      display: flex; justify-content: space-between; align-items: center;
      flex-wrap: wrap; gap: 8px; margin-bottom: 11px;
    }}
    .mod-title {{ display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }}
    .mod-id {{
      font-size: 11.5px; font-weight: 800; color: #fff; background: var(--navy);
      padding: 2px 9px; border-radius: 999px;
    }}
    .mod-title h4 {{ margin: 0; font-size: 15.5px; font-weight: 800; color: var(--navy); }}
    .mod-entry {{
      font-size: 11.8px; color: var(--muted); background: #f1f5f9;
      padding: 2px 9px; border-radius: 999px;
    }}
    .steps-bar {{
      display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px;
      background: #f8fafc; border: 1px solid var(--line-soft); border-radius: 9px;
      padding: 10px 13px; margin-bottom: 13px; font-size: 12.6px; color: var(--text);
    }}
    .steps-bar b {{ display: block; font-size: 11.5px; color: var(--blue); margin-bottom: 2px; }}

    .mod-bullets {{
      margin: 0 0 13px; padding: 10px 14px 10px 28px;
      background: #f8fafc; border: 1px solid var(--line-soft); border-radius: 9px;
      font-size: 12.8px; color: var(--text); line-height: 1.62;
    }}
    .mod-bullets li {{ margin-bottom: 5px; }}
    .mod-bullets li:last-child {{ margin-bottom: 0; }}
    .mod-bullets strong {{ color: var(--navy); }}
    .mod-link-bar {{
      margin-top: 11px; padding: 7px 12px; border-radius: 7px;
      background: var(--blue-soft); border: 1px solid var(--blue-line);
      font-size: 12.2px; color: var(--navy);
    }}
    .mod-link-bar b {{ color: var(--blue); }}

    .guard-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 11px; margin: 12px 0 20px; }}
    .guard-card {{
      background: #fff; border: 1px solid var(--line-soft); border-left: 3.5px solid var(--navy);
      border-radius: 0 9px 9px 0; padding: 12px 14px;
      page-break-inside: avoid; break-inside: avoid;
    }}
    .guard-card strong {{ display: block; font-size: 13.5px; color: var(--navy); margin-bottom: 4px; }}
    .guard-card span {{ display: block; font-size: 12.4px; color: var(--text); line-height: 1.55; }}

    .cmp-hl {{ background: #eff6ff !important; font-weight: 600; color: var(--navy); }}

    .shot-grid {{ display: grid; gap: 13px; }}
    .shot-grid.two {{ grid-template-columns: 1fr 1fr; }}
    figure.shot {{
      margin: 0; border: 1px solid #cbd5e1; border-radius: 10px; overflow: hidden;
      background: #fff; transition: transform 0.16s, box-shadow 0.16s;
    }}
    figure.shot:hover {{ transform: translateY(-2px); box-shadow: 0 8px 22px rgba(15, 41, 66, 0.1); }}
    figure.shot img {{ width: 100%; height: auto; display: block; cursor: zoom-in; }}
    figure.shot figcaption {{
      padding: 7px 11px; font-size: 11.8px; color: var(--muted); background: #f8fafc;
      border-top: 1px solid var(--line-soft); display: flex; justify-content: space-between; gap: 8px;
    }}

    .callout {{
      background: #f8fafc; border: 1px solid var(--line-soft); border-left: 4px solid var(--navy);
      border-radius: 0 9px 9px 0; padding: 11px 15px; margin: 12px 0 16px;
      font-size: 13px; color: var(--text);
    }}
    .callout strong {{ color: var(--navy); }}

    .grid-4 {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }}
    .mini-tile {{
      background: #f8fafc; border: 1px solid var(--line-soft); border-radius: 9px; padding: 12px 13px;
    }}
    .mini-tile strong {{ display: block; font-size: 13px; color: var(--navy); margin-bottom: 3px; }}
    .mini-tile span {{ display: block; font-size: 12px; color: var(--muted); line-height: 1.48; }}

    /* Survey Controls */
    .q-box {{
      border: 1px solid var(--line-soft); border-radius: 11px; padding: 16px 19px;
      margin-bottom: 15px; background: #fcfdff;
      page-break-inside: avoid; break-inside: avoid;
    }}
    .q-title {{ font-size: 14.2px; font-weight: 700; color: var(--navy); margin: 0 0 10px; }}
    .chk-list {{ display: grid; grid-template-columns: 1fr 1fr; gap: 9px 14px; }}
    .chk-item {{
      display: flex; align-items: flex-start; gap: 9px; font-size: 13px; color: var(--text);
      cursor: pointer; padding: 8px 10px; border-radius: 8px;
      border: 1px solid var(--line-soft); background: #fff; transition: all 0.14s;
    }}
    .chk-item:hover {{ border-color: #93c5fd; background: #f8fbff; }}
    .chk-item.checked {{ border-color: var(--blue); background: var(--blue-soft); }}
    .chk-item input {{ margin-top: 3px; width: 15px; height: 15px; accent-color: var(--blue); flex-shrink: 0; }}
    .chk-item strong {{ color: var(--navy); }}

    .ops-list {{ margin: 0 0 8px; padding-left: 18px; font-size: 13px; color: var(--text); }}
    .ops-list li {{ margin-bottom: 8px; }}
    .ops-list strong {{ color: var(--navy); }}

    .edit-cell {{ min-height: 22px; outline: none; color: var(--ink); font-size: 12.8px; }}
    .edit-cell:empty:before {{ content: attr(data-ph); color: #94a3b8; font-size: 12px; }}
    .edit-cell:focus {{ background: var(--blue-soft); }}

    .note-area {{
      width: 100%; min-height: 44px; margin-top: 8px; padding: 8px 11px;
      border: 1px dashed #cbd5e1; border-radius: 7px; background: #fff;
      font-family: inherit; font-size: 13px; color: var(--ink); resize: vertical;
    }}
    .note-area:focus {{ outline: none; border-style: solid; border-color: var(--blue); }}

    .inline-fill {{
      display: inline-block; min-width: 110px; border-bottom: 1px solid #94a3b8;
      padding: 0 4px; color: var(--navy); font-weight: 600; outline: none;
    }}
    .inline-fill:focus {{ border-bottom-color: var(--blue); background: var(--blue-soft); }}

    /* Gap Cards */
    .gap-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }}
    .gap-card {{
      border: 1px solid var(--line-soft); border-radius: 11px; padding: 16px 18px;
      background: #fff; page-break-inside: avoid; break-inside: avoid;
    }}
    .gap-head {{ display: flex; align-items: center; gap: 8px; margin-bottom: 9px; }}
    .gap-badge {{
      font-size: 11px; font-weight: 800; color: var(--amber); background: var(--amber-soft);
      border: 1px solid #fde68a; padding: 2px 8px; border-radius: 999px; white-space: nowrap;
    }}
    .gap-card h4 {{ margin: 0; font-size: 14.5px; font-weight: 800; color: var(--navy); }}
    .gap-point {{ margin: 0 0 6px; font-size: 12.8px; color: var(--text); line-height: 1.55; }}
    .gap-point b {{ color: var(--navy); }}
    .gap-why {{
      font-size: 12px; color: var(--muted); background: #f8fafc;
      border-radius: 6px; padding: 5px 9px; margin-bottom: 6px;
    }}

    /* Lightbox */
    .lb {{
      position: fixed; inset: 0; z-index: 100; background: rgba(15, 23, 42, 0.9);
      display: none; flex-direction: column; align-items: center; justify-content: center;
      padding: 24px; cursor: zoom-out;
    }}
    .lb.open {{ display: flex; }}
    .lb img {{ max-width: 94vw; max-height: 84vh; border-radius: 10px; background: #fff; box-shadow: 0 20px 60px rgba(0,0,0,0.45); }}
    .lb-cap {{ margin-top: 12px; color: #e2e8f0; font-size: 13px; font-weight: 500; text-align: center; }}

    /* Toast */
    .toast {{
      position: fixed; right: 24px; bottom: 24px; z-index: 120;
      background: var(--navy); color: #fff; padding: 10px 16px; border-radius: 9px;
      font-size: 13px; font-weight: 600; box-shadow: 0 10px 28px rgba(15, 41, 66, 0.3);
      opacity: 0; transform: translateY(10px); pointer-events: none; transition: all 0.22s;
    }}
    .toast.show {{ opacity: 1; transform: translateY(0); }}

    .foot-note {{
      margin-top: 30px; padding-top: 15px; border-top: 1px solid var(--line-soft);
      font-size: 12px; color: var(--muted); display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px;
    }}

    @media (max-width: 840px) {{
      .topbar-in {{ flex-wrap: wrap; padding: 8px 14px; gap: 8px; }}
      .top-actions {{ width: 100%; justify-content: flex-end; }}
      .paper {{ padding: 24px 18px; }}
      .exec-strip, .meta-bar, .toc-grid, .pillar-grid, .flow-row, .flow-branches, .div-grid, .bu-grid, .steps-bar, .guard-grid, .shot-grid.two, .grid-4, .chk-list, .gap-grid {{
        grid-template-columns: 1fr;
      }}
      .f-arr, .nav {{ display: none; }}
    }}
    @media print {{
      @page {{ size: A4 portrait; margin: 12mm 11mm; }}
      body {{ background: #fff; font-size: 12px; }}
      .topbar, .no-print, .lb, .toast {{ display: none !important; }}
      .doc {{ margin: 0; padding: 0; max-width: none; }}
      .paper {{ border: none; border-radius: 0; box-shadow: none; padding: 0; }}
      .mod-card, .q-box, .gap-card, .flow-box, .div-card, .ops-hub, .exec-strip, .guard-card, table {{ break-inside: avoid; page-break-inside: avoid; }}
      .tag, .ch-num, .mod-id, .f-badge, .fb, .flow-box, th, .callout, .gap-badge, .p-idx, .div-pill, .ops-hub, .exec-item, .chk-item.checked, .bu-item.checked, .cmp-hl, .mod-link-bar {{
        -webkit-print-color-adjust: exact; print-color-adjust: exact;
      }}
      .edit-cell:empty:before {{ content: ""; }}
      .note-area {{ border-style: solid; border-color: #cbd5e1; }}
    }}
  </style>
</head>
<body>
  <header class="topbar no-print">
    <div class="topbar-in">
      <div class="brand"><span class="brand-mark">AI</span> 质量 AI 助手 · 运营调研资料</div>
      <nav class="nav" id="topnav">
        <a href="#ch1">一、能力与现状</a>
        <a href="#ext">五大事业部延展</a>
        <a href="#ch2">二、运营需求调研</a>
        <a href="#ch3">三、规模与资源预估</a>
        <a href="#ch4">四、落地核对项</a>
      </nav>
      <div class="top-actions">
        <button class="btn soft" type="button" onclick="copySummary()">复制会议纪要</button>
        <button class="btn" type="button" onclick="clearSaved()">清空手填</button>
        <button class="btn primary" type="button" onclick="window.print()">打印 / 导出 PDF</button>
      </div>
    </div>
  </header>

  <main class="doc">
    <div class="paper">
      <!-- Cover Header -->
      <div class="doc-head">
        <span class="doc-kicker">国星光电 · 运营管理中心交流与需求调研资料</span>
        <h1>质量 AI 助手 · 运营管理中心交流调研资料</h1>
        <p class="doc-sub">
          就像给运营与质量团队配了一位 <strong>24 小时值班、熟读各事业部规范、懂本厂早报习惯的数字助理</strong>——面向<strong>白光、RGB、组件、车载、光电子五大事业部</strong>打造通用底座，目前先在白光跑通真实样板。
        </p>

        <!-- 30s Executive Summary -->
        <div class="exec-strip">
          <div class="exec-item">
            <span class="exec-label">现在是什么</span>
            <p>一套可复用的内网<strong>「AI 质量工作台」底座</strong>，目前先以<strong>白光事业部</strong>真实数据跑通闭环样板。</p>
          </div>
          <div class="exec-item">
            <span class="exec-label">这次聊什么</span>
            <p>站在运营统筹<strong>五大事业部</strong>视角，听大家说<strong>优先从哪切入、最想先解决哪 3 件事、大概多少人用</strong>。</p>
          </div>
          <div class="exec-item">
            <span class="exec-label">试跑零负担</span>
            <p>对现有系统<strong>只看不改、绝不控机台、不用买硬件</strong>，可先选 1 个重点事业部或车间并行试跑 2 周。</p>
          </div>
        </div>

        <div class="meta-bar">
          <div><strong>调研日期：</strong><span class="meta-edit" contenteditable="true" data-key="m_date">2026-12-</span></div>
          <div><strong>参会部门：</strong><span class="meta-edit" contenteditable="true" data-key="m_dept">运营管理中心 / 品质 / IT</span></div>
          <div><strong>运营对接人：</strong><span class="meta-edit" contenteditable="true" data-key="m_ops"></span></div>
          <div><strong>项目对接人：</strong><span class="meta-edit" contenteditable="true" data-key="m_pm"></span></div>
        </div>
      </div>

      <!-- 4-part Overview -->
      <div class="toc-grid">
        <a class="toc-card" href="#ch1">
          <span class="toc-n">PART 01</span>
          <strong>能力、延展与现状</strong>
          <span>5 块通用能力、五大事业部延展方向、当前边界与实景界面</span>
        </a>
        <a class="toc-card" href="#ch2">
          <span class="toc-n">PART 02</span>
          <strong>运营需求调研</strong>
          <span>优先切入事业部、核心诉求排序、补接数据与推送样式</span>
        </a>
        <a class="toc-card" href="#ch3">
          <span class="toc-n">PART 03</span>
          <strong>使用规模与资源预估</strong>
          <span>规模调研表 + 试点 / 重点推广 / 五大事业部全覆盖参考</span>
        </a>
        <a class="toc-card" href="#ch4">
          <span class="toc-n">PART 04</span>
          <strong>落地核对项（6 项）</strong>
          <span>事业部隔离脱敏、系统对接、2 周验收、资料分工、运维与预算</span>
        </a>
      </div>

      <!-- ==================== CHAPTER 1 ==================== -->
      <section class="chapter" id="ch1">
        <div class="ch-head">
          <span class="ch-num">一</span>
          <h2>系统能力、工作原理与现状</h2>
        </div>

        <p class="lead">
          这不是只服务单个车间的小插件，而是一套<strong>可复用的公司级 AI 质量工作台底座</strong>，由 5 块通用能力拼成——接入不同事业部的数据和规范，即可快速落地对应场景。
        </p>

        <h3 class="sub-h">1.1 框架核心能力与差异化定位</h3>
        <div class="pillar-grid">
          <div class="pillar">
            <span class="p-idx">01</span>
            <strong>随问随答 · 自动出稿</strong>
            <span>不用等拉表，30 秒对比同款机台出排查结论，还能一键生成标准 8D 初稿</span>
          </div>
          <div class="pillar">
            <span class="p-idx">02</span>
            <strong>定时巡检 · 静默防骚扰</strong>
            <span>早班/每周自动体检，生产平稳跳过不刷屏，发现真风险才推企微/钉钉/飞书群</span>
          </div>
          <div class="pillar">
            <span class="p-idx">03</span>
            <strong>风险台账 · 闭环追踪</strong>
            <span>检出的异常自动归集、同类自动合并计数，告别手工登记 Excel 异常表</span>
          </div>
          <div class="pillar">
            <span class="p-idx">04</span>
            <strong>熟读厂规 · 越用越准</strong>
            <span>上传各事业部规范和周报样式即生效；一线标过误报 48 小时内自动免打扰</span>
          </div>
          <div class="pillar">
            <span class="p-idx">05</span>
            <strong>趋势预警 · 提前拦截</strong>
            <span>抽检还没超规前先把下滑/波动变大的隐患置顶标红，并跟踪现场复测闭环</span>
          </div>
        </div>

        <table>
          <thead>
            <tr>
              <th style="width:16%">对比维度</th>
              <th style="width:26%">传统生产系统 / 静态看板</th>
              <th style="width:26%">外部通用 AI 聊天工具</th>
              <th style="width:32%" class="cmp-hl">质量 AI 助手（本系统）</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><strong>数据与安全</strong></td>
              <td>有内网数据，但需人工逐表翻查、导出拼接</td>
              <td>连不上内网，靠人工复制贴表，存在数据外泄风险</td>
              <td class="cmp-hl">内网只读直连生产数据，绝不改写系统、绝不控机台</td>
            </tr>
            <tr>
              <td><strong>发现问题方式</strong></td>
              <td>事后看超规红字，依赖人主动去盯</td>
              <td>只能被动问答，不会定时主动巡查</td>
              <td class="cmp-hl">定时自动巡检 + 趋势提前预警，平稳跳过、高风险才推群</td>
            </tr>
            <tr>
              <td><strong>排查与写报告</strong></td>
              <td>只给原始数，对比、排因、写 8D 全靠人工</td>
              <td>不懂本厂 SOP，问完即忘、容易编造数字</td>
              <td class="cmp-hl">30 秒自动拉同款对照 + 引用本厂规范 + 一键出 8D 初稿</td>
            </tr>
            <tr>
              <td><strong>经验沉淀闭环</strong></td>
              <td>查完即止，换班易断层、同类误报反复出</td>
              <td>无现场核查回流，无法越用越准</td>
              <td class="cmp-hl">现场核查结论自动回流，标误报 48 小时自动免打扰</td>
            </tr>
          </tbody>
        </table>

        <h3 class="sub-h">1.2 系统运转机制与防编造护栏</h3>
        <div class="flow-box">
          <div class="flow-title">日常 4 步串联：从早班发现到闭环归档</div>
          <div class="flow-row">
            <div class="f-node">
              <span class="f-badge">1</span>
              <strong>早 8 点自动巡检</strong>
              <span>自动体检盯波动<br>平稳不打扰，有风险才推群</span>
            </div>
            <div class="f-arr">推工作群<i>→</i></div>
            <div class="f-node">
              <span class="f-badge">2</span>
              <strong>看风险预警榜</strong>
              <span>高风险机台/工单排第一<br>一眼看清先盯哪一台</span>
            </div>
            <div class="f-arr">点「AI 排查」<i>→</i></div>
            <div class="f-node">
              <span class="f-badge">3</span>
              <strong>30 秒出对比报告</strong>
              <span>自动拉同款正常机台对照<br>按厂内规范给排查步骤</span>
            </div>
            <div class="f-arr">复测后点<i>→</i></div>
            <div class="f-node">
              <span class="f-badge">4</span>
              <strong>现场核查闭环</strong>
              <span>一线确认真异常或误报<br>结论沉淀给下一班共享</span>
            </div>
          </div>
          <div class="flow-branches">
            <div class="fb ok"><b>标为误报 / 已处理</b><span>自动记入团队记忆 → <strong>48 小时内自动静默</strong>，不再反复提醒现场</span></div>
            <div class="fb warn"><b>确认真异常</b><span>自动记入团队记忆 → 一键点 <strong>「生成 8D 初稿」</strong> 直接导出流转</span></div>
          </div>
        </div>

        <div class="guard-grid">
          <div class="guard-card">
            <strong>① 实测数据兜底，绝不凭空编数</strong>
            <span>报告里的实测值与对比表均直接来自内网只读查询；数据缺失或未采集时直接标明“暂无数据”，绝不猜测填补。</span>
          </div>
          <div class="guard-card">
            <strong>② 按固定套路查数，过程透明可核验</strong>
            <span>系统按「模板库」固化步骤（趋势 → 同款对比 → 规范核对）逐步拉数，排查依据可随时展开核验，不做黑箱结论。</span>
          </div>
          <div class="guard-card">
            <strong>③ 规范与记忆严守边界</strong>
            <span>厂内 SOP、历史案例与长期记忆仅用于指导排查方向和统一报告样式，严禁替代当前批次的真实实测数据。</span>
          </div>
          <div class="guard-card">
            <strong>④ 关键动作人工把关、全程留痕</strong>
            <span>新建定时巡检等系统变更必须弹出人工确认按钮；所有登录、核查、改配置操作按人全量留痕可追溯。</span>
          </div>
        </div>

        <h3 class="sub-h" id="ext">1.3 五大事业部覆盖与延展方向</h3>
        <p class="lead">国星光电包含<strong>白光、车载、RGB、组件、光电子</strong>五大事业部。目前仅以<strong>白光事业部</strong>作为首批样板接通了真实数据，其余四个事业部尚未对接，具体切入哪道工序与痛点需结合各部实际情况在本次调研中共同明确。</p>

        <div class="div-grid">
          <div class="div-card done">
            <span class="div-pill now">首批样板已跑通</span>
            <h4>白光事业部</h4>
            <p>已接通推拉力与配粉真实只读数据，跑通预警、排查、核查、8D 全闭环。</p>
          </div>
          <div class="div-card">
            <span class="div-pill next">待调研对齐</span>
            <h4>车载事业部</h4>
            <p>底座已预留独立视图与权限隔离，待运营明确业务痛点与可接数据后按需接入。</p>
          </div>
          <div class="div-card">
            <span class="div-pill next">待调研对齐</span>
            <h4>RGB 事业部</h4>
            <p>底座已预留独立视图与权限隔离，待运营明确业务痛点与可接数据后按需接入。</p>
          </div>
          <div class="div-card">
            <span class="div-pill next">待调研对齐</span>
            <h4>组件事业部</h4>
            <p>底座已预留独立视图与权限隔离，待运营明确业务痛点与可接数据后按需接入。</p>
          </div>
          <div class="div-card">
            <span class="div-pill next">待调研对齐</span>
            <h4>光电子事业部</h4>
            <p>底座已预留独立视图与权限隔离，待运营明确业务痛点与可接数据后按需接入。</p>
          </div>
        </div>

        <div class="ops-hub">
          <div class="ops-hub-top">
            <h4>4 个通用延展方向</h4>
            <span class="ops-hub-gain">一套底座 · 按需接入数据与规范即可复用</span>
          </div>
          <p>
            <strong>① 横向复制到更多事业部：</strong>任意事业部接入只读质检数据并上传本部门规范，即可直接复用问答查数、自动巡检、风险台账、8D 初稿、知识库全套能力，且各部数据彼此隔离；<br>
            <strong>② 单事业部纵深串联：</strong>在已有样板基础上补接上下游环节数据（如良率、专项实测等），从看单点抽检升级为多环节联动分析；<br>
            <strong>③ 运营管理中心横向统筹：</strong>接入多事业部关键指标并配好运营现行早/周/月报样式，自动汇总生成公司级或事业部级质量简报，减少人工跨部门拼表；<br>
            <strong>④ 联动来料、客诉与报废成本：</strong>按需补接来料批次、客户投诉和报废损失汇总，把质量波动换算成损失金额，直接对齐运营考核视角。
          </p>
        </div>

        <h3 class="sub-h">1.4 当前进展与边界</h3>
        <table>
          <thead>
            <tr>
              <th style="width:16%">状态分类</th>
              <th style="width:24%">具体事项</th>
              <th style="width:60%">进展与说明</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td class="tc"><span class="tag real">已连真数据</span></td>
              <td><strong>白光事业部 · 推拉力提前预警</strong></td>
              <td>作为首批样板，只读连通白光推拉力检验记录（金线拉力、金球推力、固晶推力），监控 <strong>125 台次</strong>机台；在抽检超规前提前标红下滑/波动放大的机台。历史盲测：金线拉力与固晶推力 10 次约认准 <strong>8–9 次</strong>，金球推力下批估算误差约 <strong>7%</strong>。</td>
            </tr>
            <tr>
              <td class="tc"><span class="tag real">已连真数据</span></td>
              <td><strong>白光事业部 · 配粉核查与参考配比</strong><br><span style="font-size:11.5px;color:var(--blue)">（最新上线）</span></td>
              <td>只读连通配粉看板 <strong>2.6 万多笔</strong>历史工单（覆盖 <strong>3,100 多款</strong>产品）。自动核查粉胶总比、A/B 胶比及单项荧光粉有没有称偏、有无中途反复调粉；并参考历史工单给出新单参考配比与点胶前复核建议。</td>
            </tr>
            <tr>
              <td class="tc"><span class="tag ready">底座已就绪</span></td>
              <td><strong>全套 8 大界面与多事业部分权</strong></td>
              <td>智能问答、一键 8D 初稿、自动巡检推群、风险台账、知识库（支持 PDF 表格与扫描件识字）、模板库、长期记忆（48 小时误报免打扰）、按事业部/车间数据隔离与操作留痕全部就绪，支持多人同时在线且不拖慢生产系统。</td>
            </tr>
            <tr>
              <td class="tc"><span class="tag gap">当前边界</span></td>
              <td><strong>尚未接入的数据与业务域</strong></td>
              <td>
                ① <strong>车载、RGB、组件、光电子</strong>四个事业部的真实业务数据目前尚未接入，需本次调研确定优先切入顺序；<br>
                ② 白光现场未采机台实时设定参数（功率/温度等），也暂未接入分光/色温（配粉模块<strong>不做色温预测</strong>）；<br>
                ③ 公司级总良率、来料、客诉、报废成本暂未接真数据；<br>
                ④ 知识库 SOP、8D 表单与运营周报目前是示例版，导入本厂脱敏样本后即可对齐。
              </td>
            </tr>
          </tbody>
        </table>

        <h3 class="sub-h">1.5 界面实景与功能详解</h3>

        <!-- Module 1 -->
        <div class="mod-card">
          <div class="mod-top">
            <div class="mod-title">
              <span class="mod-id">01</span>
              <h4>智能分析问答 &amp; 一键生成 8D 异常报告初稿</h4>
              <span class="mod-entry">入口：默认首页「智能分析」</span>
            </div>
            <span class="tag ready">各事业部通用核心</span>
          </div>
          <ul class="mod-bullets">
            <li><strong>自由提问 + 多轮追问：</strong>底部直接打字提问（或承接预警榜带入的异常机台），看完结论可继续追问细分型号、时间段或单机差异。</li>
            <li><strong>30 秒证据化对比报告：</strong>自动输出关键数字卡、核心定性（单机退化还是共性波动）、同型号正常机台实测对比表与规范排查步骤，查数依据可展开核验。</li>
            <li><strong>一键生成 8D 初稿（D1–D5）：</strong>自动融合实测对比、现场核查备注与厂内规范条款生成规范初稿，右上角支持一键导出文档、打印 PDF 或沉淀为长期记忆。</li>
          </ul>
          <div class="shot-grid two">
            <figure class="shot">
              <img src="{u_rep}" alt="智能分析排查报告" onclick="openLb(this.src, '图 1-1：30 秒生成单机对比排查报告（关键数字卡 + 同款正常机台对照）')" />
              <figcaption><span>图 1-1：30 秒生成单机对比排查报告</span><span class="no-print">点击放大</span></figcaption>
            </figure>
            <figure class="shot">
              <img src="{u_8d}" alt="一键生成 8D 异常报告初稿" onclick="openLb(this.src, '图 1-2：确认真异常后一键生成标准 8D 异常报告初稿（覆盖 D1–D5）')" />
              <figcaption><span>图 1-2：一键生成标准 8D 初稿（D1–D5）</span><span class="no-print">点击放大</span></figcaption>
            </figure>
          </div>
          <div class="mod-link-bar"><b>模块联动：</b>查出的风险自动归入「风险事件」；结论可一键沉淀到「长期记忆」；自动调用「知识库」与「模板库」。</div>
        </div>

        <!-- Module 2 -->
        <div class="mod-card">
          <div class="mod-top">
            <div class="mod-title">
              <span class="mod-id">02</span>
              <h4>自动巡检推群 + 风险事件台账</h4>
              <span class="mod-entry">入口：左侧菜单「自动巡检」「风险事件」</span>
            </div>
            <span class="tag ready">主动值班 · 闭环跟踪</span>
          </div>
          <ul class="mod-bullets">
            <li><strong>自动巡检与免打扰门槛：</strong>按每天早 8 点、每周一或按小时排班并绑定企微/钉钉/飞书群；生产平稳时自动跳过不刷屏，检出高风险才唤醒深度分析并推告警卡片，历次结果全留档且支持手动补跑。</li>
            <li><strong>风险台账自动合并去重：</strong>巡检和分析查出的异常自动入账，同一机台连续多天偏低不会重复建几十条，自动合并为 1 条并累加“出现次数”，替代手工 Excel 异常表。</li>
            <li><strong>闭环状态流转与接力追查：</strong>支持按状态（待确认 → 跟踪中 → 已关闭）、严重程度、对象筛选；点「深入分析」携带历史证据一键跳回智能分析继续追查。</li>
          </ul>
          <div class="shot-grid two">
            <figure class="shot">
              <img src="{u_sch}" alt="自动质量巡检界面" onclick="openLb(this.src, '图 1-3：自动质量巡检（定时体检、平稳跳过不刷屏、高风险才推群）')" />
              <figcaption><span>图 1-3：自动质量巡检与定时推群</span><span class="no-print">点击放大</span></figcaption>
            </figure>
            <figure class="shot">
              <img src="{u_rsk}" alt="风险事件台账界面" onclick="openLb(this.src, '图 1-4：风险事件统一台账（自动合并去重 + 状态流转闭环）')" />
              <figcaption><span>图 1-4：风险事件台账（自动合并去重）</span><span class="no-print">点击放大</span></figcaption>
            </figure>
          </div>
          <div class="mod-link-bar"><b>模块联动：</b>巡检命中自动写入「风险事件」并计入成效看板；台账内任意风险可一键带回「智能分析」接力深查。</div>
        </div>

        <!-- Module 3 -->
        <div class="mod-card">
          <div class="mod-top">
            <div class="mod-title">
              <span class="mod-id">03</span>
              <h4>知识库 · 模板库 · 长期记忆</h4>
              <span class="mod-entry">入口：左侧菜单「知识库 / 技能库 / 长期记忆」</span>
            </div>
            <span class="tag ready">配一次 · 长期自动生效</span>
          </div>
          <ul class="mod-bullets">
            <li><strong>知识库（厂内规范与案例）：</strong>支持上传 PDF（含表格、插图、扫描件自动识字）、Word 与文本文件，按事业部/场景隔离存放；分析与写 8D 时自动检索引用并标明来源。</li>
            <li><strong>模板库（界面称「技能库」）：</strong>内置 4 套标准分析套路（多机台横向对标、推拉力过程审计、班次交接简报、良率突降五步排查），支持复制改造或用大白话一句话新建运营专属周报模板。</li>
            <li><strong>长期记忆（共享经验 + 48 小时降噪）：</strong>分「团队共享」与「个人私有」两层；自动接收现场核查结论（标误报/已处理 48 小时不再重复提醒），也能记住个人汇报偏好，随时可编辑或停用。</li>
          </ul>
          <div class="shot-grid two" style="margin-bottom:13px">
            <figure class="shot">
              <img src="{u_kb}" alt="知识库界面" onclick="openLb(this.src, '图 1-5：知识库（支持 PDF 表格与扫描件识字，按事业部/场景隔离）')" />
              <figcaption><span>图 1-5：知识库（按事业部隔离 SOP 与案例）</span><span class="no-print">点击放大</span></figcaption>
            </figure>
            <figure class="shot">
              <img src="{u_skl}" alt="模板库界面" onclick="openLb(this.src, '图 1-6：模板库（内置 4 套分析与简报套路，可改造成运营周报模板）')" />
              <figcaption><span>图 1-6：模板库（可改造成运营专属周报）</span><span class="no-print">点击放大</span></figcaption>
            </figure>
          </div>
          <figure class="shot" style="max-width:740px;margin:0 auto">
            <img src="{u_mem}" alt="长期记忆界面" onclick="openLb(this.src, '图 1-7：长期记忆（核查结论自动回流实现 48 小时降噪，团队与个人分开管控）')" />
            <figcaption><span>图 1-7：长期记忆（现场核查回流 + 48 小时误报自动降噪）</span><span class="no-print">点击放大</span></figcaption>
          </figure>
          <div class="mod-link-bar"><b>模块联动：</b>配置一次后，后续所有「智能分析」「自动巡检」「8D 初稿」自动按厂内规范、模板和团队记忆执行。</div>
        </div>

        <!-- Module 4 -->
        <div class="mod-card">
          <div class="mod-top">
            <div class="mod-title">
              <span class="mod-id">04</span>
              <h4>风险预警榜与现场核查（白光样板）</h4>
              <span class="mod-entry">入口：右上角预警页</span>
            </div>
            <span class="tag real">真实数据跑通 · 后续可复制</span>
          </div>
          <ul class="mod-bullets">
            <li><strong>白光推拉力机台风险：</strong>不只盯单次超规，同时监测“剩余安全余量”“均值连续下漂”“波动放大倍数”，高风险机台自动置顶；右侧三键走完闭环（AI 排查 → 现场核查 → 生成 8D 初稿），顶部实时统计近 7/30 天核查有效率与定时更新状态。</li>
            <li><strong>白光配粉比例核查与参考配比（同页切换）：</strong>基于 2.6 万多笔历史配粉工单，自动核对每笔单的粉胶总比、A/B 胶比与单项荧光粉实称偏差，识别中途反复调粉和跨工单漂移；同时给出新单参考配比与最相似 3 笔历史配方，一键排查给出点胶前复核建议。</li>
          </ul>
          <div class="shot-grid two">
            <figure class="shot">
              <img src="{u_wb}" alt="风险预警榜" onclick="openLb(this.src, '图 1-8：首批白光样板风险预警榜（高风险置顶 + 顶部近 30 天闭环成效）')" />
              <figcaption><span>图 1-8：风险预警榜与近 30 天成效看板</span><span class="no-print">点击放大</span></figcaption>
            </figure>
            <figure class="shot">
              <img src="{u_modal}" alt="现场核查弹窗" onclick="openLb(this.src, '图 1-9：现场核查弹窗（标误报 48 小时自动免打扰，确认真异常一键出 8D）')" />
              <figcaption><span>图 1-9：现场核查弹窗（确认真异常 / 误报降噪）</span><span class="no-print">点击放大</span></figcaption>
            </figure>
          </div>
          <div class="mod-link-bar"><b>模块联动：</b>点「AI 排查 / 生成 8D」直接跳转智能分析；点「现场核查」自动回流长期记忆并刷新顶部成效看板。</div>
        </div>

        <!-- Module 5 -->
        <div class="mod-card">
          <div class="mod-top">
            <div class="mod-title">
              <span class="mod-id">05</span>
              <h4>权限隔离与操作留痕</h4>
              <span class="mod-entry">入口：左侧菜单「用户与审计」（仅管理员可见）</span>
            </div>
            <span class="tag ready">内网只读 · 跨部不串看</span>
          </div>
          <div class="grid-4">
            <div class="mini-tile"><strong>4 级岗位分权</strong><span>只读查看 / 一线分析 / 主管 / 管理员，按岗位开放对应按钮</span></div>
            <div class="mini-tile"><strong>事业部数据隔离</strong><span>按人勾选可看事业部与车间，各部互不串看，运营统筹查看</span></div>
            <div class="mini-tile"><strong>账号安全管理</strong><span>新账号首次登录强制改密、输错锁定、离职一键停用下线</span></div>
            <div class="mini-tile"><strong>操作全程留痕</strong><span>登录、核查、改巡检、传规范等关键动作全可按人回查</span></div>
          </div>
        </div>

        <h3 class="sub-h">1.6 各岗位日常分工</h3>
        <table>
          <thead>
            <tr>
              <th style="width:18%">岗位角色</th>
              <th style="width:24%">日常主入口</th>
              <th style="width:58%">每天 / 每周做什么</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><strong>一线品质</strong></td>
              <td>风险预警榜 + 智能分析</td>
              <td>早班看置顶红灯项 → 点「AI 排查」看对比 → 现场复测后点「现场核查」→ 真异常一键出 8D 初稿</td>
            </tr>
            <tr>
              <td><strong>车间 / 事业部主管</strong></td>
              <td>办公群 + 风险事件台账</td>
              <td>早班看群里推送的重点风险卡片 → 在台账跟进处理进度到关闭 → 复杂异常点「深入分析」追查</td>
            </tr>
            <tr>
              <td><strong>运营管理中心</strong></td>
              <td>办公群 + 成效看板 + 智能分析</td>
              <td>每天 2 分钟看群摘要，随时打字查数或产出周报/月报素材；每周看成效看板掌握核查有效率与整体趋势</td>
            </tr>
            <tr>
              <td><strong>系统管理员</strong></td>
              <td>用户与审计 + 知识库/巡检</td>
              <td>开账号分事业部权限、维护定时巡检与数据重训计划，日常几乎零维护</td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- ==================== CHAPTER 2 ==================== -->
      <section class="chapter" id="ch2">
        <div class="ch-head">
          <span class="ch-num">二</span>
          <h2>运营需求调研</h2>
        </div>
        <p class="lead">支持现场勾选与填纪要（自动暂存，右上角可一键「复制会议纪要」）。</p>

        <div class="q-box">
          <div class="q-title">2.1 优先切入哪些事业部？</div>
          <div class="bu-grid">
            <label class="bu-item"><span class="bu-head"><input type="checkbox" data-key="bu_bg" data-label="优先事业部：白光事业部" />白光事业部</span><span class="bu-sub">已有推拉力与配粉真数据样板，可最快启动试跑</span></label>
            <label class="bu-item"><span class="bu-head"><input type="checkbox" data-key="bu_cz" data-label="优先事业部：车载事业部" />车载事业部</span><span class="bu-sub">待结合实际痛点与数据条件评估</span></label>
            <label class="bu-item"><span class="bu-head"><input type="checkbox" data-key="bu_rgb" data-label="优先事业部：RGB事业部" />RGB 事业部</span><span class="bu-sub">待结合实际痛点与数据条件评估</span></label>
            <label class="bu-item"><span class="bu-head"><input type="checkbox" data-key="bu_zj" data-label="优先事业部：组件事业部" />组件事业部</span><span class="bu-sub">待结合实际痛点与数据条件评估</span></label>
            <label class="bu-item"><span class="bu-head"><input type="checkbox" data-key="bu_gdz" data-label="优先事业部：光电子事业部" />光电子事业部</span><span class="bu-sub">待结合实际痛点与数据条件评估</span></label>
          </div>
          <textarea class="note-area" data-key="bu_note" data-title="优先切入事业部及原因" placeholder="请运营补充选定原因与该事业部当前最突出的质量痛点或最耗人工的环节…"></textarea>
        </div>

        <div class="q-box">
          <div class="q-title">2.2 最希望先解决哪 3 件事？</div>
          <div class="chk-list">
            <label class="chk-item"><input type="checkbox" data-key="q21_1" data-label="自动出经营质量简报" /><span><strong>自动出经营质量简报</strong>：跨事业部/单事业部的早报、周报、月度经营分析页自动汇总，少做手工拼表</span></label>
            <label class="chk-item"><input type="checkbox" data-key="q21_2" data-label="提前拦住批量报废与客诉" /><span><strong>提前拦住批量报废与客诉</strong>：在抽检超规或关键工序流转前及时提醒，减少事后返工报废</span></label>
            <label class="chk-item"><input type="checkbox" data-key="q21_3" data-label="加快异常排因与8D闭环" /><span><strong>加快异常排因与 8D 闭环</strong>：自动拉同款对比、一键出 8D 初稿，紧盯超期未关闭项</span></label>
            <label class="chk-item"><input type="checkbox" data-key="q21_4" data-label="跨事业部/机型/客户横向对标" /><span><strong>跨事业部/机型/客户横向对标</strong>：一眼看清哪条线、哪款大客户机型、哪批来料损失最集中</span></label>
            <label class="chk-item"><input type="checkbox" data-key="q21_5" data-label="领导和专员随时打字查数" /><span><strong>领导和专员随时打字查数</strong>：想看什么直接提问拿带数据的结论，不用等层层汇总</span></label>
            <label class="chk-item"><input type="checkbox" data-key="q21_6" data-label="把规范与老师傅经验留下来" /><span><strong>把规范与老师傅经验留下来</strong>：各事业部 SOP、客诉复盘和磨合规律沉淀进系统，新人按高标准干活</span></label>
          </div>
          <textarea class="note-area" data-key="q21_note" data-title="运营最优先的 Top 3 与补充诉求" placeholder="记录运营排出的 Top 3 顺序，或者上面没列到、目前最费人工的其他场景…"></textarea>
        </div>

        <div class="q-box">
          <div class="q-title">2.3 优先补接哪些数据？</div>
          <table style="margin:6px 0 0">
            <thead>
              <tr>
                <th class="tc" style="width:6%">选</th>
                <th style="width:28%">拟补充接入的数据</th>
                <th style="width:32%">接上之后能多干什么</th>
                <th class="tc" style="width:11%">优先级</th>
                <th style="width:23%">归属事业部 / 系统 / 接口人</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td class="tc"><input type="checkbox" data-key="ds_1" data-label="补接：各事业部工序/成品良率" /></td>
                <td><strong>各事业部工序/成品良率与一次合格率</strong></td>
                <td>拉通全公司/事业部总良率走势，掉良率自动往下查原因</td>
                <td class="tc"><div class="edit-cell" contenteditable="true" data-key="dsp_1" data-ph="P0/P1/P2"></div></td>
                <td><div class="edit-cell" contenteditable="true" data-key="dso_1" data-ph="事业部 / 系统 / 接口人"></div></td>
              </tr>
              <tr>
                <td class="tc"><input type="checkbox" data-key="ds_2" data-label="补接：专项检验/分光色温等实测数据" /></td>
                <td><strong>专项检验 / 分光色温等过程实测数据</strong></td>
                <td>串起上下游工序结果，辅助定位整批偏移原因</td>
                <td class="tc"><div class="edit-cell" contenteditable="true" data-key="dsp_2" data-ph="P0/P1/P2"></div></td>
                <td><div class="edit-cell" contenteditable="true" data-key="dso_2" data-ph="事业部 / 系统 / 接口人"></div></td>
              </tr>
              <tr>
                <td class="tc"><input type="checkbox" data-key="ds_3" data-label="补接：其他重点事业部核心质检数据" /></td>
                <td><strong>其他重点事业部核心工序质检数据</strong></td>
                <td>把这套通用底座按需复制到运营指定的优先事业部</td>
                <td class="tc"><div class="edit-cell" contenteditable="true" data-key="dsp_3" data-ph="P0/P1/P2"></div></td>
                <td><div class="edit-cell" contenteditable="true" data-key="dso_3" data-ph="事业部 / 系统 / 接口人"></div></td>
              </tr>
              <tr>
                <td class="tc"><input type="checkbox" data-key="ds_4" data-label="补接：来料检验与物料批次" /></td>
                <td><strong>来料检验与物料批次</strong></td>
                <td>异常时辅助判断是否某批来料或供应商共性问题</td>
                <td class="tc"><div class="edit-cell" contenteditable="true" data-key="dsp_4" data-ph="P0/P1/P2"></div></td>
                <td><div class="edit-cell" contenteditable="true" data-key="dso_4" data-ph="系统名 / 接口人"></div></td>
              </tr>
              <tr>
                <td class="tc"><input type="checkbox" data-key="ds_5" data-label="补接：质量损失/报废返工成本" /></td>
                <td><strong>质量损失 / 报废返工成本汇总</strong></td>
                <td>把过程异常折算成金额损失，对齐运营经营考核</td>
                <td class="tc"><div class="edit-cell" contenteditable="true" data-key="dsp_5" data-ph="P0/P1/P2"></div></td>
                <td><div class="edit-cell" contenteditable="true" data-key="dso_5" data-ph="来源 / 接口人"></div></td>
              </tr>
              <tr>
                <td class="tc"><input type="checkbox" data-key="ds_6" data-label="补接：客户投诉/退货台账" /></td>
                <td><strong>客户投诉 / 退货台账</strong></td>
                <td>对照客户端流出问题与厂内早期波动，验证提前拦截价值</td>
                <td class="tc"><div class="edit-cell" contenteditable="true" data-key="dsp_6" data-ph="P0/P1/P2"></div></td>
                <td><div class="edit-cell" contenteditable="true" data-key="dso_6" data-ph="来源 / 接口人"></div></td>
              </tr>
              <tr>
                <td class="tc"><input type="checkbox" data-key="ds_7" data-label="补接：设备保养/换耗材记录" /></td>
                <td><strong>设备保养 / 换耗材记录</strong></td>
                <td>自动识别保养或换耗材后的正常磨合期，进一步降误报</td>
                <td class="tc"><div class="edit-cell" contenteditable="true" data-key="dsp_7" data-ph="P0/P1/P2"></div></td>
                <td><div class="edit-cell" contenteditable="true" data-key="dso_7" data-ph="系统名 / 接口人"></div></td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="q-box">
          <div class="q-title">2.4 使用岗位、推送方式与报告样式</div>
          <ol class="ops-list">
            <li><strong>不同岗位各看什么</strong>：运营管理层、运营分析专员、各事业部品质与车间主管分别多久看一次、最关注哪 1–2 个数字？<br>
              <textarea class="note-area" data-key="q23_1" data-title="各岗位关注点" placeholder="例：运营管理层每周一看五大事业部良率与损失前 5；事业部品质每天早班看重点机台与 8D 进展…"></textarea>
            </li>
            <li><strong>工作群推送习惯</strong>：
              <label style="margin-right:10px"><input type="checkbox" data-key="ch_wx" data-label="推送渠道：企业微信" /> 企业微信</label>
              <label style="margin-right:10px"><input type="checkbox" data-key="ch_dd" data-label="推送渠道：钉钉" /> 钉钉</label>
              <label style="margin-right:10px"><input type="checkbox" data-key="ch_fs" data-label="推送渠道：飞书" /> 飞书</label>
              <label><input type="checkbox" data-key="ch_web" data-label="推送渠道：仅网页看" /> 仅网页看</label>
              ；推送时间：<span class="inline-fill" contenteditable="true" data-key="ch_time">早 08:00 / 周一 09:00</span>；什么红线升级推运营负责人：<span class="inline-fill" contenteditable="true" data-key="ch_rule" style="min-width:170px"></span>
            </li>
            <li><strong>考核指标与人工把关红线</strong>：运营最常看的 3–5 个质量指标口径、偏好的简报风格（一页摘要 / 红黑榜 / 正式 8D / 可贴周报图文），以及必须人工复核才能发出的红线：
              <textarea class="note-area" data-key="q23_3" data-title="考核口径、报告风格与把关红线" placeholder="记录核心 KPI 口径、报告习惯与人工审批要求…"></textarea>
            </li>
          </ol>
        </div>
      </section>

      <!-- ==================== CHAPTER 3 ==================== -->
      <section class="chapter" id="ch3">
        <div class="ch-head">
          <span class="ch-num">三</span>
          <h2>使用规模与资源预估</h2>
        </div>
        <p class="lead">按大概量级填写即可，用于评估内网服务器配置与日常运行成本。</p>

        <h3 class="sub-h">3.1 规模调研表</h3>
        <table>
          <thead>
            <tr>
              <th style="width:15%">维度</th>
              <th style="width:37%">估算项</th>
              <th style="width:16%">2 周小试点</th>
              <th style="width:16%">半年内推广</th>
              <th style="width:16%">五大事业部全覆盖</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><strong>覆盖范围</strong></td>
              <td>打算覆盖几个事业部 / 几个重点车间？</td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_1a" data-ph="如 1 个事业部"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_1b" data-ph="如 2–3 个"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_1c" data-ph="5 大事业部"></div></td>
            </tr>
            <tr>
              <td><strong>监控体量</strong></td>
              <td>重点监控多少条产线 / 机台？（白光样板 125 台次）</td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_2a" data-ph="如 100–200 台"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_2b" data-ph="填写"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_2c" data-ph="填写"></div></td>
            </tr>
            <tr>
              <td><strong>使用人数</strong></td>
              <td>大约开通多少个账号？（运营/各事业部品质/车间）</td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_3a" data-ph="如 5–15 人"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_3b" data-ph="填写"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_3c" data-ph="填写"></div></td>
            </tr>
            <tr>
              <td><strong>活跃与高峰</strong></td>
              <td>每天约多少人用？早会前最多几人同时提问？</td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_4a" data-ph="如 5人 / 1–2人"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_4b" data-ph="填写"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_4c" data-ph="填写"></div></td>
            </tr>
            <tr>
              <td><strong>查询与报告</strong></td>
              <td>每天主动提问/排查约几次？每周出几份 8D？</td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_5a" data-ph="如 20 次/天"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_5b" data-ph="填写"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_5c" data-ph="填写"></div></td>
            </tr>
            <tr>
              <td><strong>自动巡检</strong></td>
              <td>需配几个定时推群任务？每天/每周跑几次？</td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_6a" data-ph="如 2 任务×1次"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_6b" data-ph="填写"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_6c" data-ph="填写"></div></td>
            </tr>
            <tr>
              <td><strong>文档资料量</strong></td>
              <td>准备导入多少份规范/案例？扫描件多不多？</td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_7a" data-ph="如 10 份"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_7b" data-ph="填写"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_7c" data-ph="填写"></div></td>
            </tr>
            <tr>
              <td><strong>历史跨度</strong></td>
              <td>通常回查多久的历史数据？（1 月 / 半年 / 1 年）</td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_8a" data-ph="近 30 天"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_8b" data-ph="填写"></div></td>
              <td><div class="edit-cell" contenteditable="true" data-key="sc_8c" data-ph="填写"></div></td>
            </tr>
          </tbody>
        </table>

        <h3 class="sub-h">3.2 三档规模与资源参考</h3>
        <div class="callout">
          <strong>对现有系统的保护：</strong>系统自带多人排队与短时数据缓存机制，早会高峰多人同时查数也不会卡死，更不会把厂内现有生产系统拖慢。
        </div>
        <table>
          <thead>
            <tr>
              <th style="width:15%">规模档位</th>
              <th style="width:21%">适用场景</th>
              <th style="width:21%">大致人数与频次</th>
              <th style="width:43%">内网服务器与日常成本感觉</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><strong>档位 A<br>小规模试点</strong></td>
              <td>先选 1 个事业部/车间试跑 2 周</td>
              <td><strong>5–15 人</strong>，同时 1–2 人<br>日均提问 10–30 次<br>自动巡检 2–4 次/天</td>
              <td><strong>1 台普通内网虚机（4 核 8G）</strong>即可流畅跑，<strong>无需买新硬件</strong>；每天几十次调用，费用极低，试错几乎零成本。</td>
            </tr>
            <tr>
              <td><strong>档位 B<br>重点推广</strong></td>
              <td>运营管理中心 + 1–2 个主力事业部</td>
              <td><strong>30–80 人</strong>，日活 15–30 人<br>高峰同时 5–8 人<br>日均提问 80–200 次</td>
              <td><strong>1 台标准内网服务器（8 核 16–32G）</strong>，启用已备好的多用户部署模式；建议开生产只读视图，日常调用属轻量办公消耗级。</td>
            </tr>
            <tr>
              <td><strong>档位 C<br>全公司推广</strong></td>
              <td>运营管理中心 + <strong>五大事业部全覆盖</strong></td>
              <td><strong>100–300+ 人</strong><br>高峰同时 15–30 人<br>日均提问 300+ 次</td>
              <td>建议多机分担压力，按五大事业部做权限隔离，并提前规划企业统一账号登录（企微/钉钉/域账号）与年度大模型算力配额。</td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- ==================== CHAPTER 4 ==================== -->
      <section class="chapter" id="ch4">
        <div class="ch-head">
          <span class="ch-num">四</span>
          <h2>落地核对项（6 项）</h2>
        </div>
        <p class="lead">除上述需求与规模外，建议本次沟通同步确认以下 6 项落地条件：</p>

        <div class="gap-grid">
          <div class="gap-card">
            <div class="gap-head"><span class="gap-badge">核对 01</span><h4>安全、脱敏与事业部隔离红线</h4></div>
            <p class="gap-point"><b>核心要定：</b>五大事业部之间是否严格隔离、运营管理中心可统筹看哪些维度？客户名、料号、报废金额、条码哪些需隐藏？大模型纯内网跑还是允许加密汇总通道？</p>
            <div class="gap-why">为什么现在定：这是 IT 与信息安全的一票否决项，提前拍板避免上线前返工。</div>
            <textarea class="note-area" data-key="g_1" data-title="核对 01｜安全、脱敏与事业部隔离" placeholder="会议确认结论…"></textarea>
          </div>

          <div class="gap-card">
            <div class="gap-head"><span class="gap-badge">核对 02</span><h4>五大事业部系统现状与单号对齐</h4></div>
            <p class="gap-point"><b>核心要定：</b>五大事业部是共用同一套生产/质检系统，还是各自独立系统？想看的良率、分光、客诉、报废成本在系统里还是 Excel？只读权限找谁批、工单/批次号能否对齐？</p>
            <div class="gap-why">为什么现在定：直接决定跨事业部复制的速度和接口配合工作量。</div>
            <textarea class="note-area" data-key="g_2" data-title="核对 02｜各事业部系统现状与对接" placeholder="会议确认结论…"></textarea>
          </div>

          <div class="gap-card">
            <div class="gap-head"><span class="gap-badge">核对 03</span><h4>2 周试点范围与验收标准</h4></div>
            <p class="gap-point"><b>核心要定：</b>会上圈定 <strong>1 个痛点集中且数据现成的优先事业部/车间</strong> + 2–3 位种子用户并行试跑 2 周，并约定合格线（有效率 ≥ __%、写报告省时 ≥ __%）。</p>
            <div class="gap-why">说明：先小范围验证实际效果，再决定是否扩面。</div>
            <textarea class="note-area" data-key="g_3" data-title="核对 03｜试点事业部与2周验收标准" placeholder="拟定试点事业部、种子用户与验收标准…"></textarea>
          </div>

          <div class="gap-card">
            <div class="gap-head"><span class="gap-badge">核对 04</span><h4>首批资料分工</h4></div>
            <p class="gap-point"><b>请运营提供：</b>各事业部质量 KPI 红线表、现行早/周/月报样本（2–3 份脱敏）、报废损失汇总、重点大客户/机型清单。</p>
            <p class="gap-point"><b>拉试点事业部提供：</b>现行 SOP 与检验标准（3–5 份）、正式 8D 模板及样例、典型客诉复盘、换耗材磨合规律。</p>
            <textarea class="note-area" data-key="g_4" data-title="核对 04｜首批资料对接人与日期" placeholder="对接人与预计提供日期…"></textarea>
          </div>

          <div class="gap-card">
            <div class="gap-head"><span class="gap-badge">核对 05</span><h4>上线后轻维护责任人</h4></div>
            <p class="gap-point"><b>核心要定：</b>谁每日随手点「真异常/误报」（试点一线品质）、谁在 SOP/周报改版时同步传新版（文控/运营）、谁管入离职与事业部权限（IT/项目组）？</p>
            <div class="gap-why">说明：明确日常维护角色，确保反馈闭环与规范更新持续运转。</div>
            <textarea class="note-area" data-key="g_5" data-title="核对 05｜上线后轻维护分工" placeholder="确认各角色拟定接口人…"></textarea>
          </div>

          <div class="gap-card">
            <div class="gap-head"><span class="gap-badge">核对 06</span><h4>预算归口与推进时间表</h4></div>
            <p class="gap-point"><b>核心要定：</b>内网服务器、大模型费用与接口配合由公司统一统筹还是按事业部分摊？</p>
            <div class="gap-why">推荐节奏：第 1 周收资料对齐模板 → 第 2–3 周选定 1 个事业部试跑 → 第 4 周复盘后向其余事业部复制。</div>
            <textarea class="note-area" data-key="g_6" data-title="核对 06｜预算归口与推进节奏" placeholder="预算归口与期望上线节奏…"></textarea>
          </div>
        </div>
      </section>

      <div class="foot-note">
        <span>质量 AI 助手 · 运营管理中心交流调研资料（国星光电五大事业部适用 · v3.3 · 2026-12-10）</span>
        <span>内网只读部署 · 零硬件改造 · 随时支持 5 分钟真实数据现场演示</span>
      </div>
    </div>
  </main>

  <div class="lb" id="lb" onclick="this.classList.remove('open')">
    <img id="lb-img" src="" alt="" />
    <div class="lb-cap" id="lb-cap"></div>
  </div>
  <div class="toast" id="toast"></div>

  <script>
    const STORE_KEY = 'qai_ops_research_doc_v31';

    function showToast(msg) {{
      const t = document.getElementById('toast');
      t.textContent = msg;
      t.classList.add('show');
      clearTimeout(window.__tt);
      window.__tt = setTimeout(() => t.classList.remove('show'), 2400);
    }}

    function openLb(src, cap) {{
      document.getElementById('lb-img').src = src;
      document.getElementById('lb-cap').textContent = cap || '';
      document.getElementById('lb').classList.add('open');
    }}
    document.addEventListener('keydown', (e) => {{
      if (e.key === 'Escape') document.getElementById('lb').classList.remove('open');
    }});

    function syncCheckedStyle() {{
      document.querySelectorAll('.chk-item input[type="checkbox"]').forEach((cb) => {{
        cb.closest('.chk-item').classList.toggle('checked', cb.checked);
      }});
      document.querySelectorAll('.bu-item input[type="checkbox"]').forEach((cb) => {{
        cb.closest('.bu-item').classList.toggle('checked', cb.checked);
      }});
    }}

    function loadState() {{
      try {{
        const raw = localStorage.getItem(STORE_KEY);
        if (!raw) return;
        const data = JSON.parse(raw);
        document.querySelectorAll('[data-key]').forEach((el) => {{
          const k = el.dataset.key;
          if (!(k in data)) return;
          if (el.type === 'checkbox') el.checked = !!data[k];
          else if (el.tagName === 'TEXTAREA') el.value = data[k];
          else el.textContent = data[k];
        }});
        syncCheckedStyle();
      }} catch (_) {{}}
    }}

    function saveState() {{
      const data = {{}};
      document.querySelectorAll('[data-key]').forEach((el) => {{
        const k = el.dataset.key;
        if (el.type === 'checkbox') data[k] = el.checked;
        else if (el.tagName === 'TEXTAREA') data[k] = el.value;
        else data[k] = el.textContent;
      }});
      syncCheckedStyle();
      try {{ localStorage.setItem(STORE_KEY, JSON.stringify(data)); }} catch (_) {{}}
    }}

    function clearSaved() {{
      if (!confirm('确认清空本页手填的所有勾选与会议纪要吗？')) return;
      try {{ localStorage.removeItem(STORE_KEY); }} catch (_) {{}}
      location.reload();
    }}

    function copySummary() {{
      const lines = ['【质量 AI 助手 · 运营管理中心调研纪要】'];
      const gv = (k) => {{
        const el = document.querySelector('[data-key="' + k + '"]');
        if (!el) return '';
        return (el.tagName === 'TEXTAREA' ? el.value : el.textContent).trim();
      }};
      lines.push('调研日期：' + (gv('m_date') || '未填') + ' | 参会部门：' + (gv('m_dept') || '未填'));
      if (gv('m_ops') || gv('m_pm')) lines.push('运营对接人：' + (gv('m_ops') || '-') + ' | 项目对接人：' + (gv('m_pm') || '-'));

      const checked = [];
      document.querySelectorAll('input[type="checkbox"][data-label]').forEach((cb) => {{
        if (cb.checked) checked.push('• ' + cb.dataset.label);
      }});
      if (checked.length) {{
        lines.push('', '一、已勾选事业部、诉求与数据项：', ...checked);
      }}
      lines.push('', '二、推送时间与红线：' + (gv('ch_time') || '-') + '；升级红线：' + (gv('ch_rule') || '-'));

      const notes = [];
      document.querySelectorAll('textarea[data-title]').forEach((ta) => {{
        const v = ta.value.trim();
        if (v) notes.push('• ' + ta.dataset.title + '：' + v);
      }});
      if (notes.length) {{
        lines.push('', '三、现场记录纪要：', ...notes);
      }}

      const text = lines.join('\\n');
      if (navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(text).then(() => showToast('已复制会议纪要到剪贴板，可直接粘贴发群')).catch(() => showToast('复制失败，请手动选中复制'));
      }} else {{
        showToast('当前环境不支持自动复制');
      }}
    }}

    const navLinks = Array.from(document.querySelectorAll('#topnav a'));
    const targets = navLinks.map((a) => document.querySelector(a.getAttribute('href'))).filter(Boolean);
    window.addEventListener('scroll', () => {{
      const y = window.scrollY + 110;
      let cur = targets[0];
      for (const el of targets) {{
        if (el.offsetTop <= y) cur = el;
      }}
      navLinks.forEach((a) => a.classList.toggle('active', cur && a.getAttribute('href') === '#' + cur.id));
    }}, {{ passive: true }});

    document.querySelectorAll('[data-key]').forEach((el) => {{
      const evt = el.type === 'checkbox' ? 'change' : 'input';
      el.addEventListener(evt, saveState);
    }});
    loadState();
  </script>
</body>
</html>
"""
    OUT_HTML.write_text(html, encoding="utf-8")
    return OUT_HTML


if __name__ == "__main__":
    p_md = build_markdown()
    p_html = build_html()
    print(f"Generated Markdown: {p_md} ({p_md.stat().st_size:,} bytes)")
    print(f"Generated HTML:     {p_html} ({p_html.stat().st_size:,} bytes)")
