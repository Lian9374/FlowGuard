# FlowGuard

新增 [第二个独立商城 Harbor](docs/SECOND_SHOP.md)：不同页面、按钮、接口和数据库表，通过站点适配器复用三种引擎、恢复机制和独立检查器。网页可选择测试商城，CLI可加`--shop harbor`。正常、业务缺陷、提交超时及硬中断恢复均有独立验收证据；真实模型迁移效果尚未验证。

一个使用 **MIT许可证** 的浏览器测试Agent个人Demo。给它一条商城测试指令，确认计划后，它会操作浏览器、检查结果，留下报告和可回放证据。

> 创建一个99元、库存10件的商品，把库存改成0，检查顾客是否还能购买。

![FlowGuard验证工作区](docs/images/workspace.png)

[观看实际演示录屏](docs/images/demo.mp4) · [v0.1.0发布验收](docs/RELEASE_CHECK.md) · [版本记录](CHANGELOG.md)

<details>
<summary>查看超时恢复后的报告</summary>

![超时恢复报告](docs/images/create-response-timeout.png)

</details>

重点展示：模型动作校验、独立业务检查、提交结果不确定时的只读核对与恢复。默认scripted演示无需API密钥。当前仅支持自带商城，不是适配任意网站的通用测试平台。

## Docker快速体验（PowerShell）

下载源码，在项目根目录打开PowerShell。需要已启动的Docker Desktop，使用Linux containers。

```powershell
Copy-Item .env.example .env
docker compose -p flowguard-demo up -d --build --wait
Start-Process http://localhost:8080
```

首次构建需联网下载依赖和Chromium。选择scripted，输入上面的指令，生成计划后确认入队。推荐三个场景：正常商城应PASS；零库存仍可购买应FAIL（正确发现缺陷）；创建成功但响应超时应恢复为PASS，报告中sku_rows和create_requests均为1。

独立示例商城：http://localhost:8081/login，公开测试账号tester / flowguard-demo。Worker任务各自使用独立商城实例，不共享该示例商城数据。

```powershell
docker compose -p flowguard-demo ps
New-Item -ItemType Directory -Force artifacts\compose-export
docker compose -p flowguard-demo cp api:/data/. artifacts\compose-export
docker compose -p flowguard-demo down
```

先导出证据再停止。再次使用相同项目名up可保留历史，不要用down -v删除需要的卷。端口占用时在.env修改CONSOLE_PORT/SHOP_PORT。默认只绑定本机，不提供生产鉴权。

## 不用Docker：先跑CLI

建议Python3.12，在项目目录执行。CLI演示不需要PostgreSQL。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m playwright install chromium --only-shell
.\.venv\Scripts\python.exe -m flowguard demo --engine script --scenario healthy
.\.venv\Scripts\python.exe -m flowguard demo --engine agent --provider scripted --scenario healthy
.\.venv\Scripts\python.exe -m flowguard demo --engine resilient --provider scripted --scenario create-response-timeout
```

每次运行在artifacts中新建目录，保存report.json、SQLite业务库、日志与trace；FAIL/INCONCLUSIVE保存截图。退出码0为PASS、1为业务FAIL、2为无法确认。浏览器启动之前失败时可能没有trace或截图。

## 架构

```mermaid
flowchart LR
  UI[React / Nginx] --> API[FastAPI / SSE]
  API --> PG[(PostgreSQL:任务/计划/事件)]
  W[独立Worker / LangGraph] --> PG
  W --> CP[(PostgreSQL检查点)]
  W --> B[Playwright独立上下文]
  B --> S[演示商城 / 每任务SQLite]
  W --> E[(写入意图 / 报告 / trace)]
  API --> E
```

- script：固定Playwright流程；agent：观察、单动作、校验、执行；resilient：增加持久化、有限重试和恢复。
- scripted/openai是provider，决定动作来自本地规则还是真实模型，与引擎不同。
- 独立检查器确认页面及SKU后检查价格、库存、购买入口和文案，模型不负责最终PASS/FAIL。
- 写入前落盘意图；超时先查同SKU是否已生效，不能确认时暂停，不盲目重复创建。
- PostgreSQL管理网页任务及检查点，SQLite保存商城及意图，文件卷保存截图/trace。

网页固定使用resilient引擎，目前一个Worker。源码目录、模块职责及阅读顺序见 [架构说明](docs/ARCHITECTURE.md)。

## 可选：真实模型

scripted不需要这些配置。使用openai时，在本机PowerShell设置：

```powershell
$secureKey = Read-Host 'API key' -AsSecureString
$env:OPENAI_API_KEY = (New-Object System.Net.NetworkCredential('', $secureKey)).Password
$env:OPENAI_MODEL = Read-Host '模型名称'
$env:OPENAI_BASE_URL = 'https://api.openai.com/v1'
.\.venv\Scripts\python.exe -m flowguard probe-model
```

支持兼容的Chat Completions端点。容器使用模型时将变量填入本地.env并重新up，让API和Worker读取配置；调用会消耗端点额度。不要提交真实凭据。

## 测试与实际验证

首次使用可按 [试用清单](docs/TRYOUT.md) 体验，然后通过 [试用反馈表单](https://github.com/Lian9374/FlowGuard/issues/new?template=trial-feedback.yml) 提交问题。当前尚无外部用户反馈记录，欢迎帮助验证首次安装和报告是否易懂。

GitHub Actions会在push、PR和手动触发时运行Windows/Linux Python单测、前端格式/单测/构建，以及无需API密钥的浏览器smoke。smoke保留九条A/B/C结果并检查已知预期，失败时也上传证据（保留7天）。工作流不使用真实模型或生产凭据。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
npm.cmd --prefix web ci
npm.cmd --prefix web run format:check
npm.cmd --prefix web test
npm.cmd --prefix web run build
.\.venv\Scripts\python.exe -m flowguard eval --suite dev --cases d01,d07,d08 --executors A B C --provider scripted --stage smoke
```

评测比较固定脚本A、基础Agent B、resilient Agent C，使用独立初始状态，导出CSV/Markdown，保留超时和运行错误。历史验证：28项测试通过；正式离线60条；真实pilot9条；金额修复后原例正确检出故障、三个金额边界通过。**固定20题全量真实模型正式评测尚未运行。**scripted表现不是GPT成绩，定向回归不并入正式评测。详细范围见 [评测说明](docs/EVALUATION.md)。

实际验收环境：Windows PowerShell、Docker Desktop/WSL2 Linux、Engine29.1.3、Compose2.40.3，已验证空卷启动及重建后保留数据。其他环境尚未实际验收。公开源码不附带个人数据库、历史trace或含本机配置的旧冻结；可运行命令生成自己的证据。

## 导航与范围

- [五分钟演示](DEMO.md) · [源码架构](docs/ARCHITECTURE.md) · [评测记录](docs/EVALUATION.md)
- [贡献指南](CONTRIBUTING.md) · [安全说明](SECURITY.md) · [MIT许可证](LICENSE)
- flowguard/为核心Python，web/为React，deploy/为容器配置，tests/为测试。

这是学习与作品展示Demo。暂不支持生产账号体系、多租户、多Worker或任意外部站点；取消不会回滚已提交数据，恢复也不是任意网站的通用exactly-once保证。欢迎最小复现和小范围改进。

## 准备公开源码包

```powershell
python scripts/prepare_public_release.py
```

生成artifacts/releases/flowguard-demo-source.zip，使用明确文件白名单，包含源码、必要配置、CI/Issue模板、公开文档和已检查的演示截图/视频，附SHA-256清单。不包含.env、个人数据库、历史验收、旧冻结、原始trace或编辑器配置。本地历史说明仍保留，不随发布包分发。此命令不会自动创建或发布远程仓库。
