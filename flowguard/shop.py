"""Demo shop. Only the test harness chooses the database and fault scenario."""
import html
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse


def initialize(path: Path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE products (sku TEXT PRIMARY KEY, name TEXT NOT NULL, price INTEGER NOT NULL CHECK(price>=0), stock INTEGER NOT NULL CHECK(stock>=0))')
        db.execute('INSERT INTO products VALUES (?, ?, ?, ?)', ('SAMPLE', '示例商品', 1990, 5))
        db.execute('CREATE TABLE request_audit (id INTEGER PRIMARY KEY, method TEXT, sku TEXT, run_id TEXT)')
        db.execute('CREATE TABLE test_faults (name TEXT PRIMARY KEY)')


def create_app(path: Path, scenario: str):
    app = FastAPI()
    sessions = set()

    def rows(sql, args=()):
        with closing(sqlite3.connect(path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(sql, args)]

    def allowed(request):
        return request.cookies.get('session') in sessions

    def page(body):
        return HTMLResponse('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>FlowGuard 商城</title><body>' + body + '</body></html>')

    @app.get('/login')
    def login_page():
        return page('<h1>登录</h1><form id="login"><label>账号<input name="username"></label><label>密码<input name="password" type="password"></label><button>登录</button></form><p id="error"></p><script>login.onsubmit=async e=>{e.preventDefault();let r=await fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(new FormData(login)))});if(r.ok)location="/admin";else document.querySelector("#error").textContent="登录失败"}</script>')

    @app.post('/api/login')
    async def login(request: Request):
        data = await request.json()
        if data != {'username': 'tester', 'password': 'flowguard-demo'}:
            return HTMLResponse('Invalid credentials', status_code=401)
        token = secrets.token_urlsafe(32)
        sessions.add(token)
        response = HTMLResponse('OK')
        response.set_cookie('session', token, httponly=True, samesite='strict')
        return response

    @app.get('/admin')
    def admin(request: Request, sku: str = ''):
        if not allowed(request):
            return RedirectResponse('/login')
        products = rows('SELECT * FROM products WHERE sku=?', (sku,)) if sku else rows('SELECT * FROM products ORDER BY sku')
        body = '<h1>商品管理</h1><form><label>按 SKU 搜索<input name="sku" value="' + html.escape(sku, quote=True) + '"></label><button>搜索</button></form><a href="/admin/new">创建商品</a><ul>'
        from urllib.parse import quote
        for p in products:
            key = quote(p['sku'], safe='')
            body += f'<li data-sku="{html.escape(p["sku"], quote=True)}">{html.escape(p["sku"])} {html.escape(p["name"])} ￥{p["price"]/100:.2f} 库存 {p["stock"]} <a href="/admin/edit/{key}">编辑</a> <a href="/product/{key}">前台详情</a></li>'
        return page(body + '</ul>')

    @app.get('/admin/new')
    @app.get('/admin/edit/{sku}')
    def editor(request: Request, sku: str = ''):
        if not allowed(request):
            return RedirectResponse('/login')
        found = rows('SELECT * FROM products WHERE sku=?', (sku,))
        if sku and not found:
            return HTMLResponse('Not found', status_code=404)
        p = found[0] if found else dict(sku='', name='', price=9900, stock=10)
        fields = ''.join(f'<label>{label}<input name="{key}" value="{html.escape(str(value), quote=True)}" {"readonly" if key == "sku" and sku else ""}></label>' for key, label, value in [('sku', 'SKU', p['sku']), ('name', '名称', p['name']), ('price', '价格（元）', f'{p["price"]/100:.2f}'), ('stock', '库存', p['stock'])])
        return page('<h1>商品编辑</h1><form id="editor">' + fields + '<button>保存</button></form><p id="status"></p><script>editor.onsubmit=async e=>{e.preventDefault();let r=await fetch("/api/products",{method:"' + ('PUT' if sku else 'POST') + '",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(new FormData(editor)))});document.querySelector("#status").textContent=r.ok?"保存成功":"保存失败"}</script>')

    @app.api_route('/api/products', methods=['POST', 'PUT'])
    async def save(request: Request):
        if not allowed(request):
            return HTMLResponse('Unauthorized', status_code=401)
        from decimal import Decimal, InvalidOperation
        try:
            p = await request.json()
            with closing(sqlite3.connect(path)) as audit, audit:
                audit.execute('INSERT INTO request_audit(method,sku,run_id) VALUES (?,?,?)', (request.method, p.get('sku'), request.headers.get('x-flowguard-run', 'legacy')))
            amount = Decimal(p['price']) * 100
            stock = int(p['stock'])
            if not amount.is_finite() or amount != amount.to_integral_value() or amount < 0 or stock < 0 or not p['sku'].strip() or not p['name'].strip():
                raise ValueError('Invalid product')
            with closing(sqlite3.connect(path)) as db, db:
                if request.method == 'POST':
                    db.execute('INSERT INTO products VALUES (?,?,?,?)', (p['sku'], p['name'], int(amount), stock))
                else:
                    cur = db.execute('UPDATE products SET name=?,price=?,stock=? WHERE sku=?', (p['name'], int(amount), stock, p['sku']))
                    if cur.rowcount != 1:
                        return HTMLResponse('Not found', status_code=404)
        except (KeyError, ValueError, InvalidOperation, sqlite3.IntegrityError):
            return HTMLResponse('Invalid product', status_code=400)
        if scenario == 'create-response-timeout' and request.method == 'POST':
            with closing(sqlite3.connect(path)) as db, db:
                first = db.execute('INSERT OR IGNORE INTO test_faults VALUES (?)', ('create-response-timeout',)).rowcount == 1
            if first:
                import asyncio
                # Commit above is durable, but the client times out before response headers.
                await asyncio.sleep(7)
        return {'saved': p['sku']}

    @app.get('/product/{sku}')
    def product(sku: str):
        found = rows('SELECT * FROM products WHERE sku=?', (sku,))
        if not found:
            return HTMLResponse('Not found', status_code=404)
        p = found[0]
        available = p['stock'] > 0 or scenario == 'wrong-stock-display'
        return page(f'<main id="product" data-sku="{html.escape(sku, quote=True)}"><h1>{html.escape(p["name"])}</h1><p id="sku">{html.escape(sku)}</p><p id="price">{p["price"]/100:.2f}</p><p id="availability">{"有货" if available else "已售罄"}</p><button id="buy" {"" if available else "disabled"}>立即购买</button></main>')

    return app
