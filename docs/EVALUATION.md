# 验证范围与限制

原始证据保留在维护者本机，公开包不附带数据库、trace或含本机路径的旧冻结。可自行运行评测CLI生成独立证据。

- 第五阶段正式离线：20题×A/B/C共60条，scripted。正常通过12/15、9/15、15/15；故障检出均4/4；恢复4/7、1/7、7/7。仅验证离线管线。
- 真实pilot：正常、提交超时、业务故障各1题×三组，共9条。C恢复超时成功，但故障题把2500分填成2500元，被校验拦截，INCONCLUSIVE，不计检出成功。
- 第六阶段定向修复：公共任务明确分/元和精确输入值。旧例属于已见调试案例，修复后正确FAIL：109.875秒、21调用、21,680 token。0.01/10.01/9999.99元新边界均PASS：88.407/97.703/82.734秒，21/22/22调用，21,667/22,878/22,884 token。每题一次，不并入正式成绩。
- 28项测试通过。Compose新卷启动、网页三场景PASS/FAIL/PASS、重建保留历史均已验证。
- 固定20题全量真实模型正式评测尚未运行，不能据此声称C总体更强。

真实请求模型名gpt-6.1-sol，使用用户当时的兼容端点，未独立认证响应模型身份。token为响应usage，耗时受网络和机器负载影响。定向回归预算180秒、50步/调用、单调用30秒、动作5秒、重试2次。

```powershell
python -m flowguard eval --suite dev --executors A B C --provider scripted --stage smoke
$freezeDir = '.\evaluations\public-' + [guid]::NewGuid().ToString('N')
python -m flowguard eval --suite eval --executors A B C --provider scripted --stage formal --freeze-only $freezeDir
python -m flowguard eval --suite eval --executors A B C --provider scripted --stage formal --frozen-config "$freezeDir\freeze.json"
```

冻结绑定当前源码、案例、规则和环境；修改后生成新冻结。结果包含分子分母，未知usage不估算，超时和错误保留。退出0仅说明评测命令完成，不是所有执行器都通过。
