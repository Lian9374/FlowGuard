# 第二个独立商城：Harbor

两个站点为classic（原商城，默认）和harbor（Harbor商品台账）。业务任务相同：创建99元/库存10的商品、确认创建、改库存为0、检查同一SKU前台。离线演示无需模型密钥。

## CLI和恢复（PowerShell）

```powershell
python -m flowguard demo --shop harbor --engine script --scenario healthy
python -m flowguard demo --shop harbor --engine agent --provider scripted --scenario healthy
python -m flowguard demo --shop harbor --engine resilient --provider scripted --scenario healthy
python -m flowguard demo --shop harbor --engine resilient --provider scripted --scenario wrong-stock-display
python -m flowguard demo --shop harbor --engine resilient --provider scripted --scenario create-response-timeout

$demoRun = 'harbor-' + [guid]::NewGuid().ToString('N')
python -m flowguard demo --shop harbor --engine resilient --provider scripted --scenario crash-after-create --run-id $demoRun --output artifacts\harbor-recovery
# 上一命令预期退出86：事务已提交，意图尚未确认。
python -m flowguard resume --run-id $demoRun --output artifacts\harbor-recovery
```

正常及恢复PASS/退出0；预置缺陷FAIL/退出1；无法确认退出2。省略--shop兼容原商城。resume沿用原商城、run_id和检查点；检查报告integrity.sku_rows/create_requests均为1，日志包含只读确认，不能重发创建。

## 网页和Compose

重新构建：`docker compose -p flowguard-demo up -d --build --wait`。新建任务选择“测试商城→Harbor商品台账”再生成、确认计划。站点绑定到已确认版本，不能通过修订将同一任务切换到别的站点；需要切换时新建任务。

默认控制台8080、原独立商城8081、新独立商城8082；第三个端口可用HARBOR_PORT调整。Harbor登录页为 http://localhost:8082/staff/sign-in，公开演示账号operator / harbor-demo。独立商城使用不同SQLite文件，Worker每个任务仍创建自己的独立商城数据。

## 站点差异与复用边界

原商城是/login、/admin、/product，li商品列表、#editor表单，按钮“创建商品/保存”；POST/PUT写入/api/products，数据库products/request_audit。

Harbor由harbor_shop.py独立实现：/staff/sign-in登录、/staff/items表格台账、/staff/items/add新增、/staff/items/revise/{sku}维护、/goods/{sku}前台。使用fieldset表单#item-sheet，按钮“上架新品/确认上架/提交调整”，前台文案“可立即发货/暂不可订购”。POST/PATCH写入/inventory/items，字段code/title/unit_price/quantity，数据库catalog_items/mutations。它没有代理原商城页面或沿用原数据库表。

adapters.py集中路由、登录标签、行定位、表单/请求规范化、实际页面观测、只读商品查询及测试审计映射。前台原文保存在raw_display，映射成统一观测值后交给原evaluate检查器。业务查询只读指定SKU的商品字段，不读取故障配置或审计。

共用同一固定执行器、基础Agent、页面摘要/临时ID、动作校验、scripted/openai适配器、LangGraph图、Journal和reconcile_intent。provider上下文只有公开站点信息，没有场景/标准判定。写入请求先按站点解码，再与持久化意图逐字段比较；未授权、错SKU和重复请求均被阻止。适配器不产生PASS/FAIL。

## 本次实际验收（2026-12-03）

- 37项Python测试通过：覆盖只读数据映射、金额单位、正常URL附加参数、临时ID、对象不明确、错SKU及重复请求。
- 两站点各6条CLI，共12条：三引擎正常均PASS；resilient缺陷均FAIL；提交超时和硬中断后恢复均PASS。每例一条商品、一次POST，trace ZIP完整。
- 超时日志确实包含浏览器超时及只读确认；硬中断由os._exit(86)真正终止，再新进程resume。
- 独立新卷网页：Harbor正常PASS、缺陷FAIL、超时恢复PASS；classic正常PASS。四例刷新后报告保留，一条商品/一次创建；修订跨商城被422拒绝。

本机证据在artifacts/adapter-check-87e3e211/summary.json、artifacts/shop-console-7e2c0720/summary.json和artifacts/adapter-preview-build.log。接入调试中的标签变量、路由冲突失败报告也保留在旧目录；最终验收使用上述独立批次。没有覆盖历史数据库、冻结或Release。

安全修复后再次完整运行：CLI 12条结果一致，证据为artifacts/adapter-security-regression/adapter-check-eee737f7/summary.json；重建容器后网页4条结果一致，证据为artifacts/shop-console-481f4a3c/summary.json。Harbor安全cookie在本机回环HTTP浏览器环境下登录通过。CI依赖固定版本且验证wheel哈希，Windows/Linux单测、前端、浏览器smoke、双商城重启验收和SonarCloud均已通过；见 [PR #2](https://github.com/Lian9374/FlowGuard/pull/2)。Compose为Nginx增加API依赖重启，防止API重建换地址后控制台仍连接旧地址。

```powershell
python scripts/validate_adapters.py
python scripts/validate_shop_console.py --url http://localhost:8080
```

CI的Two shops and restart运行12条CLI及进程重启并上传证据。此轮仅scripted，没有验证第二站点真实模型效果。现有eval套件仍针对classic；迁移验收不混入原60条，20题全量真实模型仍未运行。新冻结包含adapters.py和harbor_shop.py的源码指纹。

第三站点应新增站点实现与映射，输出同样规范化字段，不在图节点中添加站点特判。当前接口为自带商城设计，仍不是任意外部网站自动适配器。
