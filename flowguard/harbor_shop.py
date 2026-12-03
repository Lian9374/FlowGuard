"""Independent second demo: table-based inventory UI, distinct routes and SQL schema."""
import html
import secrets
import sqlite3
from contextlib import closing
from urllib.parse import quote
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse

def initialize(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE catalog_items(code TEXT PRIMARY KEY,title TEXT NOT NULL,unit_cents INTEGER NOT NULL CHECK(unit_cents>=0),on_hand INTEGER NOT NULL CHECK(on_hand>=0))')
        db.execute('INSERT INTO catalog_items VALUES (?,?,?,?)',('SAMPLE','示例商品',1990,5))
        db.execute('CREATE TABLE mutations(seq INTEGER PRIMARY KEY,verb TEXT,code TEXT,request_run TEXT)')
        db.execute('CREATE TABLE harness_events(event TEXT PRIMARY KEY)')

def create_app(path, scenario):
    app=FastAPI(title='Harbor Catalog')
    sessions=set()
    esc=lambda value:html.escape(str(value),quote=True)
    def rows(sql,args=()):
        with closing(sqlite3.connect(path)) as db:
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute(sql,args)]
    def allowed(request):return request.cookies.get('harbor_session') in sessions
    def page(content):return HTMLResponse('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Harbor Catalog</title><style>body{font:16px system-ui;max-width:1100px;margin:40px auto;color:#183244}header{padding:18px;background:#eef5f8}label{display:block;margin:18px 0}input,button{font:inherit;padding:9px}th,td{padding:16px;border-bottom:1px solid #ddd;text-align:left}a{margin-right:20px}fieldset{border:1px solid #ccd8dd}</style><header>HARBOR / 商品工作台</header>'+content+'</html>')
    @app.get('/staff/sign-in')
    def signin():return page('<h1>操作员入口</h1><form id="access"><label>操作员<input name="operator"></label><label>访问口令<input name="passcode" type="password"></label><button>进入工作台</button></form><p role="status"></p><script>access.onsubmit=async e=>{e.preventDefault();let r=await fetch("/session/access",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(new FormData(access)))});if(r.ok)location="/staff/items";else document.querySelector("[role=status]").textContent="访问失败"}</script>')
    @app.post('/session/access')
    async def access(request:Request):
        if await request.json()!={'operator':'operator','passcode':'harbor-demo'}:return HTMLResponse('Access denied',401)
        token=secrets.token_urlsafe(32);sessions.add(token);response=HTMLResponse('Accepted');response.set_cookie('harbor_session',token,httponly=True,secure=True,samesite='strict');return response
    @app.get('/staff/items')
    def inventory(request:Request,code:str=''):
        if not allowed(request):return RedirectResponse('/staff/sign-in')
        records=rows('SELECT * FROM catalog_items WHERE code=?',(code,)) if code else rows('SELECT * FROM catalog_items ORDER BY code')
        content='<h1>商品台账</h1><nav><a href="/staff/items/add">上架新品</a></nav><form><label>货号查询<input name="code" value="'+esc(code)+'"></label><button>检索货号</button></form><table><thead><tr><th>货号</th><th>商品</th><th>单价</th><th>可售</th><th>操作</th></tr></thead><tbody>'
        for item in records:
            key=quote(item['code'],safe='');content+=f'<tr data-code="{esc(item["code"])}"><td>{esc(item["code"])}</td><td>{esc(item["title"])}</td><td class="unit-price">{item["unit_cents"]/100:.2f}</td><td class="on-hand">{item["on_hand"]}</td><td><a href="/staff/items/revise/{key}">维护</a><a href="/goods/{key}">预览商品</a></td></tr>'
        return page(content+'</tbody></table>')
    @app.get('/staff/items/add')
    @app.get('/staff/items/revise/{code}')
    def editor(request:Request,code:str=''):
        if not allowed(request):return RedirectResponse('/staff/sign-in')
        found=rows('SELECT * FROM catalog_items WHERE code=?',(code,))
        if code and not found:return HTMLResponse('Missing item',404)
        item=found[0] if found else dict(code='',title='',unit_cents=0,on_hand=0)
        fields=''.join(f'<label>{label}<input name="{name}" value="{esc(value)}" {"readonly" if name=="code" and code else ""}></label>' for name,label,value in [('code','货号',item['code']),('title','商品标题',item['title']),('unit_price','单价（元）',f'{item["unit_cents"]/100:.2f}'),('quantity','可售数量',item['on_hand'])])
        return page('<h1>'+('维护商品' if code else '新品登记')+'</h1><form id="item-sheet"><fieldset><legend>商品资料</legend>'+fields+'</fieldset><button>'+('提交调整' if code else '确认上架')+'</button></form><output role="status"></output><script>const sheet=document.querySelector("#item-sheet");sheet.onsubmit=async e=>{e.preventDefault();let r=await fetch("/inventory/items",{method:"'+('PATCH' if code else 'POST')+'",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(new FormData(sheet)))});document.querySelector("output").textContent=r.ok?"变更已登记":"登记失败"}</script>')
    @app.api_route('/inventory/items',methods=['POST','PATCH'])
    async def save(request:Request):
        if not allowed(request):return HTMLResponse('Unauthorized',401)
        from decimal import Decimal,InvalidOperation
        try:
            data=await request.json()
            with closing(sqlite3.connect(path)) as db,db:db.execute('INSERT INTO mutations(verb,code,request_run) VALUES (?,?,?)',(request.method,data.get('code'),request.headers.get('x-flowguard-run','legacy')))
            amount=Decimal(data['unit_price'])*100;quantity=Decimal(data['quantity'])
            if not amount.is_finite() or amount!=amount.to_integral_value() or amount<0 or not quantity.is_finite() or quantity!=quantity.to_integral_value() or quantity<0 or not data['code'].strip() or not data['title'].strip():raise ValueError()
            with closing(sqlite3.connect(path)) as db,db:
                if request.method=='POST':db.execute('INSERT INTO catalog_items VALUES (?,?,?,?)',(data['code'],data['title'],int(amount),int(quantity)))
                elif db.execute('UPDATE catalog_items SET title=?,unit_cents=?,on_hand=? WHERE code=?',(data['title'],int(amount),int(quantity),data['code'])).rowcount!=1:return HTMLResponse('Missing item',404)
        except (KeyError,ValueError,InvalidOperation,sqlite3.IntegrityError):return HTMLResponse('Invalid item',400)
        if scenario=='create-response-timeout' and request.method=='POST':
            with closing(sqlite3.connect(path)) as db,db:first=db.execute('INSERT OR IGNORE INTO harness_events VALUES (?)',('committed-delay',)).rowcount==1
            if first:
                import asyncio
                await asyncio.sleep(7)
        return {'accepted':data['code']}
    @app.get('/goods/{code}')
    def detail(code:str):
        records=rows('SELECT * FROM catalog_items WHERE code=?',(code,))
        if not records:return HTMLResponse('Missing item',404)
        item=records[0];available=item['on_hand']>0 or scenario=='wrong-stock-display'
        return page(f'<article data-item="{esc(code)}"><h1>{esc(item["title"])}</h1><dl><dt>商品货号</dt><dd class="item-code">{esc(code)}</dd><dt>零售价</dt><dd class="retail-price">¥ {item["unit_cents"]/100:.2f}</dd></dl><p class="fulfillment">{"可立即发货" if available else "暂不可订购"}</p><button class="order-action" {"" if available else "disabled"}>加入采购单</button></article>')
    return app
