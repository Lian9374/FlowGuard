# 参与 FlowGuard

这是一个学习与展示浏览器测试Agent的个人Demo，使用MIT许可证。欢迎通过Issue说明问题，或通过PR提交小范围改进。

先读 README 和 docs/ARCHITECTURE.md。使用 Python3.12、Node22 或 Docker Desktop Linux containers。安装依赖、构建前端与启动方式见 README。

提交前执行：

```powershell
python -m unittest discover -s tests -v
npm.cmd --prefix web ci
npm.cmd --prefix web run format:check
npm.cmd --prefix web test
npm.cmd --prefix web run build
python -m flowguard eval --suite dev --cases d01,d07,d08 --executors A B C --provider scripted --stage smoke
```

eval命令验证正常、提交超时、业务缺陷；执行器出现INCONCLUSIVE也是需要保留的对照结果，不应删除失败记录。CI/离线贡献不需要付费API调用。Linux/macOS将npm.cmd替换为npm。

前端修改后运行`npm.cmd --prefix web run format`。组件在web/src/components，状态流在App与hooks中；颜色、字号和间距优先使用style.css的根变量。新增文件须被公开打包脚本包含。提交前用format:check检查格式，CI不会自动改文件。

首次用户请按docs/TRYOUT.md提交试用反馈；涉及异常选择Bug表单。维护者收到真实反馈后再关联复现、修复PR与试用者复核，不把自动化验收填成用户反馈。

涉及业务判定或写入恢复时，请覆盖对象不明确、提交结果不确定、重复写入等边界。修改提示或预算后应生成新冻结配置，不覆盖旧评测。PR说明改变的行为、验证方式和限制。

涉及商城适配器时再运行 `python scripts/validate_adapters.py`，覆盖两个商城及真实进程重启。CI 使用 `requirements.ci.txt`，只安装带 SHA-256 校验的 wheel。更新依赖时，先审核 `requirements.lock.txt` 的版本，再执行 `python scripts/update_ci_lock.py` 从 PyPI 生成对应 wheel 哈希，并一起提交这两个文件；不要直接去掉 CI 的哈希校验。

不要提交.env、真实密钥、数据库、截图/trace中的账号信息、个人运行日志或本机路径配置。公开问题只需最小复现、脱敏报错、系统版本和预期/实际结果。
