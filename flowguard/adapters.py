"""Site-specific UI and read-only data mappings; no scenario or verdict access."""
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import quote, urlsplit, parse_qs


@dataclass(frozen=True)
class ShopAdapter:
    name: str
    login: str
    catalog: str
    create: str
    edit_prefix: str
    front_prefix: str
    search_key: str
    row_selector: str
    identity_attr: str
    form_selector: str
    api_path: str
    update_method: str
    labels: dict
    fields: dict
    username: str
    password: str
    saved: str

    @property
    def login_api(self): return '/api/login' if self.name == 'classic' else '/session/access'

    def edit(self, sku): return self.edit_prefix + quote(sku, safe='')
    def front(self, sku): return self.front_prefix + quote(sku, safe='')
    def search(self, sku): return self.catalog + '?' + self.search_key + '=' + quote(sku, safe='')
    def is_catalog(self, url): return urlsplit(url).path == self.catalog
    def searched(self, url, sku): return self.is_catalog(url) and parse_qs(urlsplit(url).query).get(self.search_key) == [sku]
    def row(self, page, sku): return page.locator(f'{self.row_selector}[{self.identity_attr}="{sku}"]')

    def row_matches(self, row, fields):
        if row.count() != 1: return False
        if self.name == 'classic':
            text = row.inner_text()
            return f'{fields["price"]/100:.2f}' in text and f'库存 {fields["stock"]}' in text
        return row.locator('.unit-price').inner_text() == f'{fields["price"]/100:.2f}' and row.locator('.on-hand').inner_text() == str(fields['stock'])

    def decode_write(self, data):
        value = {key: data[field] for key, field in self.fields.items()}
        amount = Decimal(str(value['price'])) * 100
        quantity = Decimal(str(value['stock']))
        if not amount.is_finite() or amount != amount.to_integral_value() or not quantity.is_finite() or quantity != quantity.to_integral_value():
            raise ValueError('Non-integral cents or stock')
        return {**value, 'price': int(amount), 'stock': int(quantity)}

    def form_operation(self, path, handle, sku):
        if path not in (self.create, self.edit(sku)) or not handle.evaluate("e => e.tagName === 'BUTTON' && !!e.form"): return None
        return 'create' if path == self.create else 'update'

    def read_business(self, database, sku):
        with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            db.row_factory = sqlite3.Row
            sql = 'SELECT sku,name,price,stock FROM products WHERE sku=?' if self.name == 'classic' else 'SELECT code AS sku,title AS name,unit_cents AS price,on_hand AS stock FROM catalog_items WHERE code=?'
            return [dict(row) for row in db.execute(sql, (sku,))]

    def read_product(self, database, sku):
        rows = self.read_business(database, sku)
        return {k: rows[0][k] for k in ('sku', 'price', 'stock')} if len(rows) == 1 else None

    def integrity(self, directory, sku):
        with closing(sqlite3.connect((directory/'shop.sqlite3').resolve().as_uri()+'?mode=ro', uri=True)) as db:
            table, key, audit, audit_key = ('products','sku','request_audit','sku') if self.name == 'classic' else ('catalog_items','code','mutations','code')
            count = db.execute(f'SELECT count(*) FROM {table} WHERE {key}=?',(sku,)).fetchone()[0]
            requests = [dict(id=r[0],method=r[1],sku=r[2],run_id=r[3]) for r in db.execute(f'SELECT * FROM {audit} WHERE {audit_key}=? ORDER BY 1',(sku,))]
        return dict(sku_rows=count,create_requests=sum(r['method']=='POST' for r in requests),requests=requests)

    def observe(self, page, url):
        result = {'url': url}
        try:
            response = page.goto(url, wait_until='networkidle')
            result['http_status'] = response.status if response else None
            root, attr, code, price, availability, buy = ('#product','data-sku','#sku','#price','#availability','#buy') if self.name == 'classic' else ('article[data-item]','data-item','.item-code','.retail-price','.fulfillment','.order-action')
            result['loaded'] = page.locator(root).is_visible()
            if result['loaded']:
                raw_price = page.locator(price).inner_text()
                raw_status = page.locator(availability).inner_text()
                shown_price = raw_price if self.name == 'classic' else raw_price.removeprefix('¥ ').strip()
                shown_status = raw_status if self.name == 'classic' else {'可立即发货':'有货','暂不可订购':'已售罄'}.get(raw_status)
                button = page.locator(buy)
                result.update(sku=page.locator(root).get_attribute(attr),label_sku=page.locator(code).inner_text(),price=shown_price,availability=shown_status,purchase_enabled=button.is_visible() and button.is_enabled() if button.count()==1 else None,raw_display={'price':raw_price,'availability':raw_status})
        except Exception as exc: result['error'] = str(exc)
        return result

    def public_context(self):
        return dict(name=self.name,login=self.login,catalog=self.catalog,create=self.create,edit_prefix=self.edit_prefix,front_prefix=self.front_prefix,search_key=self.search_key,labels=self.labels,username=self.username,password=self.password,saved=self.saved)

    def initialize(self, path):
        if self.name == 'classic':
            from .shop import initialize
        else:
            from .harbor_shop import initialize
        initialize(path)

    def app(self, path, scenario):
        if self.name == 'classic':
            from .shop import create_app
        else:
            from .harbor_shop import create_app
        return create_app(path, scenario)


CLASSIC = ShopAdapter('classic','/login','/admin','/admin/new','/admin/edit/','/product/','sku','li','data-sku','#editor','/api/products','PUT',dict(user='账号',password='密码',login='登录',sku='SKU',name='名称',price='价格（元）',stock='库存',search='按 SKU 搜索',find='搜索',create='创建商品',save_create='保存',save_update='保存',edit='编辑',front='前台详情'),dict(sku='sku',name='name',price='price',stock='stock'),'tester','flowguard-demo','保存成功')
HARBOR = ShopAdapter('harbor','/staff/sign-in','/staff/items','/staff/items/add','/staff/items/revise/','/goods/','code','tr','data-code','#item-sheet','/inventory/items','PATCH',dict(user='操作员',password='访问口令',login='进入工作台',sku='货号',name='商品标题',price='单价（元）',stock='可售数量',search='货号查询',find='检索货号',create='上架新品',save_create='确认上架',save_update='提交调整',edit='维护',front='预览商品'),dict(sku='code',name='title',price='unit_price',stock='quantity'),'operator','harbor-demo','变更已登记')

def get_adapter(name='classic'):
    try: return {'classic':CLASSIC,'harbor':HARBOR}[name]
    except KeyError: raise ValueError('Unknown shop adapter: '+str(name)) from None
