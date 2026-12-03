# 架构与源码导航

## 控制台视觉与交互

前端维护入口已拆分：web/src.jsx仅挂载App和加载CSS；web/src/App.jsx管理页面选择、表单及动作回调；hooks/useTaskFeed.js负责轮询/SSE及清理；api.js封装HTTP；constants.js保存场景和状态名称；utils.js集中处理筛选及显示。components中Sidebar、TaskList、TaskComposer、PlanEditor、TaskStatus、EvidencePanel、ReportPanel、WorkspaceProperties、Primitives各有独立文件。原业务API和三种引擎不随此拆分修改。

style.css已展开格式，根节点集中定义颜色、字号和间距变量，兼容旧line/muted/accent别名；组件继续使用现有连续分栏样式。web/tests使用Node内置测试核对筛选语义、金额边界、报告显示和缺失样式变量；npm run format:check、npm test、npm run build在CI执行。Windows用npm.cmd，本机无额外前端运行时依赖。

控制台参考 [Linear](https://linear.app/) 的紧凑侧栏、深色中性层级、细边框和任务状态表达，保留FlowGuard自己的名称与流程。实现集中在web/src.jsx和web/style.css，不增加第三方UI依赖或远程字体。

侧栏支持全部、进行中、待人工确认、已完成筛选以及任务文本搜索；任务状态使用图形、颜色和文字共同表达。任务已完成为紫色，业务PASS为绿色、FAIL为红色，人工确认/无法确认为黄色，任务状态与业务结论继续独立展示。支持键盘焦点及减少动态效果设置。

第二轮布局按用户截图反馈调整为连续分栏：中央为目标编辑、按状态分组的任务行，以及选中任务的执行/报告区；右侧为计划及属性栏。去掉大卡片、空状态宣传内容和圆角面板，正文使用14–16px，通过水平分组条和细分隔线组织内容。新增中央任务行导航，保留侧栏搜索筛选。完整浏览器流程验收见本地产物artifacts/ui-refresh-bbc69ca1，2544宽度截图与额外布局检查见artifacts/ui-layout-v2。

2026-12-03实际验证：Vite生产构建通过，网页生成计划→确认→执行→PASS报告完整流程通过，刷新、筛选与搜索通过，无页面JavaScript错误；1440/1024/390宽度无横向溢出，手机可访问任务历史。原API、Worker及检查器未修改。本机验收产物在artifacts/ui-refresh-96e10e38，最终截图在artifacts/ui-refresh-final；个人运行证据不进入公开源码包。

## 代码目录与阅读顺序

```text
FlowGuard/
├─ README.md / DEMO.md / VALIDATION.md    说明、演示、实际验收
├─ pyproject.toml / requirements.lock.txt Python项目与锁定依赖
├─ Dockerfile / compose.yaml             镜像构建和服务编排
├─ .env.example / .dockerignore          配置示例与构建排除项
├─ flowguard/
│  ├─ __main__.py                        CLI入口
│  ├─ console_api.py / console_store.py  网页API、任务/计划/事件存储
│  ├─ plans.py                          自然语言生成及规范化计划
│  ├─ worker.py                         独立Worker，接入持久化检查点
│  ├─ resilient.py                      LangGraph状态图与恢复执行
│  ├─ durable.py                        写入意图日志、只读核对、运行锁
│  ├─ agent.py                          页面摘要、动作校验与基础Agent
│  ├─ providers.py                      scripted/openai适配器与公共任务
│  ├─ browser.py                        固定脚本与商品页面观测
│  ├─ checker.py                        独立业务断言和三态判定
│  ├─ shop.py                           FastAPI + HTML + SQLite商城
│  └─ evaluation/                       评测CLI、隔离运行、扰动、案例、评分
├─ web/
│  ├─ src.jsx / style.css               React控制台及样式
│  ├─ package.json / package-lock.json   前端构建依赖
│  └─ dist/                             构建产物，不是主要编辑入口
├─ deploy/                              Nginx代理、独立商城、Worker健康检查
├─ tests/                               动作、检查器、意图、计划、评测测试
├─ scripts/                             PowerShell启停与各阶段验收/证据核对
├─ evaluations/                         可读案例、分析和历史冻结版本
├─ artifacts/                           历史报告、截图、trace及导出的业务库
├─ .local/                              原本机PostgreSQL等运行数据
└─ .venv/                               本机Python环境
```

推荐按以下顺序阅读源码：

1. [shop.py](../flowguard/shop.py) + [checker.py](../flowguard/checker.py)：理解被测对象、数据字段和“怎样才算通过”。
2. [browser.py](../flowguard/browser.py) + [__main__.py](../flowguard/__main__.py)：理解固定流程及CLI如何创建独立实例、输出报告。
3. [agent.py](../flowguard/agent.py) + [providers.py](../flowguard/providers.py)：理解页面摘要、模型JSON动作、执行前校验和预算。
4. [durable.py](../flowguard/durable.py) + [resilient.py](../flowguard/resilient.py)：理解不确定写入、LangGraph路由、重试、人工暂停和重启恢复。
5. [plans.py](../flowguard/plans.py) → [console_api.py](../flowguard/console_api.py) → [worker.py](../flowguard/worker.py) → [src.jsx](../web/src.jsx)：理解从自然语言到网页报告的完整链路。
6. [evaluation/cli.py](../flowguard/evaluation/cli.py) + [runner.py](../flowguard/evaluation/runner.py)：理解如何独立初始化、执行、计量和评分。

## 分层职责与任务执行

**交互层**：React负责输入指令、展示及编辑结构化计划、确认版本、取消或人工恢复、查看时间线和报告。前端使用HTTP API操作任务，用SSE订阅执行事件。生产构建在Docker的Node阶段生成，API提供静态资源，Nginx代理同源页面及API；不需要另开Vite开发服务器。

**控制层**：FastAPI的 console_api.py 调用 plans.py 生成计划，将任务、计划版本及事件写入PostgreSQL。生成计划只得到DRAFT任务；用户明确确认后才变成QUEUED。保存后的执行清单会绑定 confirmed_version，Worker再次校验版本一致，避免页面编辑影响已确认的执行。

**执行层**：worker.py 从PostgreSQL队列取任务，以数据库 advisory lock 限制单 Worker，以 run_lock 避免同一run并发恢复。每个任务维护自己的商城库、随机本地端口、浏览器上下文和写入意图，复用 resilient.Runtime。网页执行固定使用 resilient 引擎；CLI另外提供script和agent模式，并非三个常驻Worker。

**判定层**：checker.py 接收实际页面观测和允许读取的商品字段，逐项比较期望、实际和证据。模型负责选择动作，最终业务判定由独立检查器产生。执行器失败、页面打不开或SKU不明时不能据此宣称网站存在业务故障。

一次网页任务的链路是：

1. 输入自然语言，选择provider和演示场景，API生成结构化计划及v1。
2. 用户检查操作、SKU、初始价格/库存、目标价格/库存和检查项；修改时保存新版本，再确认该版本入队。
3. Worker取到任务，创建或重开原run_id的业务库、浏览器和LangGraph检查点。
4. 引擎按登录、创建、搜索确认、修改目标值、打开同SKU前台的阶段执行。
5. 写入前先保存意图；有超时或恢复需要时先只读核对业务数据，确认后再继续。
6. 独立检查器形成PASS/FAIL/INCONCLUSIVE，报告保存检查明细、请求计数、截图及trace。
7. Worker更新任务状态；已保存事件通过SSE展示，刷新后可从数据库重放。

### 三种引擎与两种provider

- **script**：已知商城的固定Playwright流程，不需要模型。CLI使用browser.py；对照评测A另有evaluation/fixed.py，使用结构化任务和合理的语义定位/等待。
- **agent**：重复“观察→调用provider→校验单动作→执行”。页面摘要最多3000字符、60个控件，元素ID只在当前观察有效；基础循环在执行异常时结束为无法确认。
- **resilient**：LangGraph把观察、决策、动作校验、意图持久化、执行、恢复核对、人工暂停和报告拆成节点，允许有限重试与重启恢复。
- **scripted provider**：本地确定性规则选择动作，无API调用，适合离线演示与管线验收。
- **openai provider**：读取OPENAI_API_KEY、OPENAI_MODEL、可选OPENAI_BASE_URL，经兼容的Chat Completions端点返回一个动作JSON。仅支持允许的fill/click/goto/wait/finish，并校验当前元素和站点范围。模型API不会直接取得数据库或执行Python代码。

engine决定流程和恢复能力，provider决定Agent动作来源；两者是不同维度。scripted Agent的成绩只说明离线策略和工程管线表现，不能代替真实GPT成绩。金额存储为整数分、页面输入为元，公共任务额外明确两种单位及精确输入值。

### LangGraph如何处理提交超时

实际节点包括 bootstrap、reconcile、human、observe、decide、validate、intent、execute、check、report；节点按运行状态的route选择下一步，并非遇到异常就从头重跑。

点击创建或修改前，durable.Journal 将run_id、操作、SKU与期望字段保存到intent.sqlite3。假如商城已提交事务、客户端却没收到响应，reconcile按SKU只读查询；只有记录唯一、字段吻合时才确认原写入并继续，结果不明确则进入人工确认。元素失效先重新观察页面；真实业务缺陷仍由检查器判FAIL，不通过重试隐藏它。

进程重启后浏览器会话重新建立，检查点与写入意图继续使用原run_id。人工恢复用于澄清目标，不等于授权无条件重发创建。演示中的“一条商品、一次创建请求”通过报告integrity与商城request_audit核对；它是当前流程的验收证据，不代表任意网站都具备通用的exactly-once保证。

## 数据、状态和接口

PostgreSQL保存控制面：fg_tasks为任务/当前状态/已确认版本，fg_plans为计划版本，fg_events为可重放事件，LangGraph的PostgresSaver另保存检查点表。SQLite保存每个演示商城的products、request_audit和场景初始化信息，另一个intent.sqlite3保存写入意图。CLI resilient使用本地checkpoints.sqlite3，网页Worker则使用PostgreSQL检查点。

因此两种数据库各有职责：PostgreSQL不存演示商城商品；SQLite不承担网页任务队列。截图与trace保存在文件系统，报告保存路径/引用。Compose用postgres卷保存数据库，用artifacts卷保存/data；原本机.local及历史artifacts不挂载进新容器。

任务状态与业务判定独立：DRAFT→QUEUED→RUNNING，之后可能COMPLETED、ERROR、WAITING_HUMAN或取消流程。COMPLETED可以是PASS，也可以是正确检出缺陷的FAIL。WAITING_HUMAN和CANCELLED的网页最终判定留空；CLI证据不足通常输出INCONCLUSIVE。检查器先确认页面加载与SKU身份，再检查实际价格、实际库存、显示价格、购买入口和库存文案。

主要HTTP接口如下，路径均相对控制台域名：

- POST /api/tasks：生成草稿；GET /api/tasks、GET /api/tasks/{id}：列表与详情。
- GET /api/tasks/{id}/plans、PUT /api/tasks/{id}/plan：版本历史与计划修订。
- POST /api/tasks/{id}/confirm：确认指定版本入队。
- GET /api/tasks/{id}/progress：进度；GET /api/tasks/{id}/events：SSE；GET /api/tasks/{id}/timeline：已存事件。
- POST /api/tasks/{id}/cancel、POST /api/tasks/{id}/resume：取消与人工恢复。
- GET /api/tasks/{id}/report、GET /api/tasks/{id}/artifacts/{name}：报告与截图/trace文件。

## 评测与历史文件怎么读

flowguard/evaluation/dev.json和eval.json分别是10题开发集与20题固定集；site.py持有评测侧扰动，runner.py为每条试验创建独立实例，cli.py负责预算、计量、冻结校验、CSV和Markdown汇总。执行器的公开输入不含标准答案或故障开关。

evaluations/里的freeze.json保存案例、评分、配置和源码指纹；artifacts/evals/里的results.csv是逐题结果，summary.md/summary.json是汇总，各试验子目录有report.json、公开输入、日志、商城库和trace。第六阶段金额回归位于artifacts/stage6-money-*，应与第五阶段正式结果分开阅读。

查看代码时优先编辑flowguard/、web/src.jsx、web/style.css、deploy/和配置文件。web/dist、.venv、.local和artifacts都是构建或运行相关目录；浏览它们有助于查证，但不要把清理历史数据当作普通源码修改。完整原始运行证据保留在维护者本地，公开发布包不包含个人运行数据。

```mermaid
flowchart LR
  UI[React / Nginx] --> API[FastAPI / SSE]
  API --> PG[(PostgreSQL 任务/事件/检查点)]
  W[独立 Worker / LangGraph] --> PG
  W --> B[每任务独立 Playwright 上下文]
  B --> S[每任务演示商城 / SQLite]
  W --> D[(持久化截图 / trace / 写入意图)]
  API --> D
```

