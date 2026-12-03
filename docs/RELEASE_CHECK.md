# v0.1.0 发布验收

日期：2026-12-03。面向个人作品展示的首个公开版本；不作为生产系统承诺。

## 从源码包独立启动

维护者先生成白名单源码ZIP，再解压到一个新的目录。该目录没有原项目的.env、虚拟环境、node_modules、商城库或历史产物。按README复制.env.example，使用独立端口18090/18091和新Compose项目、新PostgreSQL/产物卷，执行：

```powershell
docker compose -p flowguard-release-check up -d --build --wait
docker compose -p flowguard-release-check ps
```

实际结果：镜像从解压源码构建成功；init正常退出，API、Worker、PostgreSQL、控制台、独立商城五个服务均healthy。没有挂载原本机数据库或历史证据。

## 已执行的验证

- 包内28项测试在新镜像的Linux/Python3.12环境全部通过。
- 固定script CLI healthy：PASS。
- 基础agent/scripted CLI healthy：PASS。
- 独立控制台经网页生成计划、确认后执行正常商城：COMPLETED / PASS。
- 零库存仍可购买：COMPLETED / FAIL，正确检出预置业务差异。
- 创建成功但响应超时：COMPLETED / PASS；事件同时包含浏览器超时及只读核对。
- 网页三例同一SKU均为一条商品、一次创建POST，刷新后报告仍在，无页面JavaScript异常。

演示录屏和README截图来自上述独立实例的真实scripted运行，不使用模型密钥；视频无配音。录屏浏览器为本机Edge，Worker使用镜像内Playwright Chromium。原始JSON、请求审计和构建日志保留维护者本地，不进入公开包。

最终公开包在此运行验证后补充文档、截图和视频；核心Python、React、Docker与运行配置逐文件核对，与独立验收版本一致。发布包附PUBLIC-MANIFEST.json，SHA256SUMS用于核对下载文件。

## 演示和环境

[实际演示视频](images/demo.mp4) · [正常报告](images/healthy.png) · [业务故障报告](images/wrong-stock-display.png) · [超时恢复报告](images/create-response-timeout.png)

实际启动环境：Windows PowerShell、Docker Desktop Linux containers / WSL2、Docker Engine29.1.3、Compose2.40.3。首次安装需联网，其后scripted不调用模型服务。其他环境尚未逐一验收。

## 发布边界

MIT许可证、贡献指南和安全说明已补齐。公开示例没有真实凭据，个人.env和历史数据库保留本地。源码包仅选择白名单文件，并在打包和Git暂存前核对凭据及排除项。

历史正式离线60条、真实pilot9条、金额修复回归分别记录，见EVALUATION.md。固定20题全量真实模型正式评测仍未运行。本次独立交付验收不是新增的全量模型评测。
