"""Natural-language drafts are inert until the exact version is confirmed."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .providers import OpenAIProvider


class Fields(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    name: str = Field(min_length=1, max_length=80)
    price: int | None = Field(ge=0, le=100000000)
    stock: int | None = Field(ge=0, le=1000000)


class Plan(BaseModel):
    shop: Literal['classic','harbor'] = 'classic'
    model_config = ConfigDict(extra='forbid', strict=True)
    operation: Literal['create', 'update', 'inspect']
    sku: str | None
    initial: Fields
    target: Fields
    checks: list[str] = Field(default_factory=lambda: ['页面正常加载', 'SKU 对象一致', '实际价格', '实际库存', '显示价格', '购买入口', '库存文案'])
    questions: list[str] = Field(default_factory=list)
    candidates: list[str] = Field(default_factory=list)
    pause_at_runtime: bool = False


def normalize(body, scenario='healthy'):
    plan = Plan.model_validate(body)
    if plan.operation in ('update', 'inspect'):
        plan.initial = Fields(name='示例商品', price=1990, stock=5)
        if plan.operation == 'inspect':
            plan.target = plan.initial.model_copy()
        elif plan.target.price is None:
            plan.target.price = plan.initial.price
    questions = []
    if plan.sku and not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', plan.sku):
        raise ValueError('SKU 只能使用字母、数字、下划线和短横线')
    if not plan.sku and not (scenario == 'target-ambiguous' and plan.pause_at_runtime):
        questions.append('请选择一个明确的目标 SKU')
    if plan.operation in ('update', 'inspect') and plan.sku != 'SAMPLE':
        questions.append('当前独立演示实例的已有商品为 SAMPLE，请选择该目标')
    for label, fields in [('初始', plan.initial), ('目标', plan.target)]:
        if fields.price is None or fields.stock is None:
            questions.append(f'请补充{label}价格与库存')
    if plan.initial.name != plan.target.name:
        raise ValueError('当前计划支持修改价格与库存，请保持商品名称一致')
    plan.questions = questions
    plan.checks = Plan.model_fields['checks'].default_factory()
    return plan.model_dump()


def draft(text, provider, sku, scenario):
    if re.search('支付|下单|删除|批量|https?://', text):
        raise ValueError('当前仅支持本地演示商城的登录、搜索、创建、修改价格/库存与前台检查')
    if provider == 'openai':
        schema = Plan.model_json_schema()
        system = 'Convert the Chinese request into one JSON test plan using this schema: ' + str(schema) + '''.
Prices are integer cents. Only demo shop operations create new product, update existing SAMPLE (name 示例商品, price 1990, stock 5), or inspect SAMPLE are supported.
Never invent missing quantities: use null and questions. New product name defaults to FlowGuard 测试商品; use assigned SKU for create, SAMPLE only if explicitly identified for update/inspect, otherwise sku null and candidates ["SAMPLE"].
Use initial and target fields; when target price omitted keep initial price. Target stock must follow user request. No task execution or business verdict. Return JSON only.'''
        body = OpenAIProvider().request_json({'request': text, 'assigned_sku': sku}, {}, [], 30, system=system, action=False)
    else:
        operation = 'create' if re.search('创建|新建|新增', text) else ('update' if re.search('修改|调整|改为|改成|归零', text) else 'inspect')
        price = re.search(r'(\d+(?:\.\d{1,2})?)\s*元', text)
        stock = re.search(r'(?:初始库存|库存)\s*(?:为|是|为：|：)?\s*(\d+)', text)
        target_stock = re.search(r'(?:库存|存量)\s*(?:改为|改成|调整为|设为|设置为|变为)\s*(\d+)', text)
        target_price = re.search(r'(?:价格|售价)\s*(?:改为|改成|调整为|设为)\s*(\d+(?:\.\d{1,2})?)', text)
        from decimal import Decimal
        cents = int(Decimal(price[1]) * 100) if price else None
        qty = int(stock[1]) if stock else None
        if operation != 'create':
            cents, qty = 1990, 5
        new_stock = int(target_stock[1]) if target_stock else (0 if re.search('归零|售罄', text) else qty)
        new_price = int(Decimal(target_price[1]) * 100) if target_price else cents
        name = 'FlowGuard 测试商品' if operation == 'create' else '示例商品'
        named = re.search(r'(?:名为|名称为)[“\"\']?([^，,。\s”\"\']+)', text)
        if named and operation == 'create':
            name = named[1][:80]
        body = dict(operation=operation, sku=sku if operation == 'create' else ('SAMPLE' if 'SAMPLE' in text.upper() else None),
                    initial=dict(name=name, price=cents, stock=qty), target=dict(name=name, price=new_price, stock=new_stock),
                    candidates=[] if operation == 'create' else ['SAMPLE'])
    if scenario == 'target-ambiguous':
        body.update(sku=None, candidates=[sku, sku + '-B'], pause_at_runtime=True)
    return normalize(body, scenario)
