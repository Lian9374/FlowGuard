# 参与 FlowGuard

这是一个学习与展示浏览器测试Agent的个人Demo，使用MIT许可证。欢迎通过Issue说明问题，或通过PR提交小范围改进。

先读 README 和 docs/ARCHITECTURE.md。使用 Python3.12、Node22 或 Docker Desktop Linux containers。安装依赖、构建前端与启动方式见 README。

提交前执行：

```powershell
python -m unittest discover -s tests -v
python -m flowguard eval --suite dev --cases d01,d07,d08 --executors A B C --provider scripted --stage smoke
```

第二条命令验证正常、提交超时、业务缺陷；执行器出现INCONCLUSIVE也是需要保留的对照结果，不应删除失败记录。CI/离线贡献不需要付费API调用。

涉及业务判定或写入恢复时，请覆盖对象不明确、提交结果不确定、重复写入等边界。修改提示或预算后应生成新冻结配置，不覆盖旧评测。PR说明改变的行为、验证方式和限制。

不要提交.env、真实密钥、数据库、截图/trace中的账号信息、个人运行日志或本机路径配置。公开问题只需最小复现、脱敏报错、系统版本和预期/实际结果。
