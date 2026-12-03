# Changelog

## Unreleased

- 新增Harbor独立演示商城和classic/harbor站点适配器，复用三引擎、写入围栏、检查点恢复与业务检查器。
- CLI新增--shop，网页站点绑定计划版本；Compose新增Harbor服务和HARBOR_PORT。
- 新增37项总单测及12条双站点/中断恢复验收，CI自动保留迁移证据；历史评测不改写。

- 首次试用清单、匿名跟踪计划、试用与Bug Issue表单、PR检查清单；尚未收集外部反馈。
- GitHub Actions运行Windows/Linux单元测试、前端格式/测试/构建与九条scripted smoke；保留预期超时并核验无重复创建。
- 前端拆为App、任务数据hook、API/工具及九个组件；统一样式变量与格式检查。
- 新增前端工具/样式变量测试，公开源码打包包含新目录及贡献模板。

## v0.1.0 — 2026-12-03

首个个人Demo公开版本。

- 自带商城及script、agent、LangGraph resilient三种执行模式。
- scripted无密钥演示与可选OpenAI兼容provider。
- 独立业务判定、持久化写入意图、提交超时核对、检查点与人工恢复。
- React控制台、任务版本确认、SSE时间线、报告及截图/trace。
- Docker Compose独立Worker、PostgreSQL初始化、健康检查与持久化卷。
- 开发/固定评测案例、冻结配置、CSV和Markdown导出。
- 连续分栏界面、任务状态分组、搜索筛选及金额单位明确化。

历史覆盖与限制见docs/EVALUATION.md。固定20题全量真实模型正式评测尚未运行。
