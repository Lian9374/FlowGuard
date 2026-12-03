import io
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from flowguard.adapters import get_adapter
from flowguard.checker import evaluate
from flowguard.providers import ScriptedProvider, task_for
from flowguard.resilient import Runtime


class AdapterTests(unittest.TestCase):
    def test_second_site_routes_schema_and_write_contract(self):
        from fastapi.testclient import TestClient
        with tempfile.TemporaryDirectory() as folder:
            adapter=get_adapter('harbor');path=Path(folder)/'shop.sqlite3';adapter.initialize(path)
            with TestClient(adapter.app(path,'healthy'),base_url='https://testserver') as client:
                self.assertEqual(client.post(adapter.login_api,json=dict(operator='operator',passcode='harbor-demo')).status_code,200)
                form=client.get(adapter.create)
                self.assertEqual(form.status_code,200);self.assertIn('item-sheet',form.text);self.assertIn('确认上架',form.text)
                payload=dict(code='FG-ONE',title='Item',unit_price='0.01',quantity='10')
                self.assertEqual(client.post(adapter.api_path,json=payload).status_code,200)
                self.assertEqual(client.get(adapter.edit('FG-ONE')).status_code,200)
                self.assertEqual(client.patch(adapter.api_path,json={**payload,'quantity':'0'}).status_code,200)
                self.assertEqual(adapter.read_product(path,'FG-ONE'),dict(sku='FG-ONE',price=1,stock=0))
                detail=client.get(adapter.front('FG-ONE'));self.assertIn('暂不可订购',detail.text);self.assertIn('disabled',detail.text)
                self.assertEqual(adapter.integrity(Path(folder),'FG-ONE')['create_requests'],1)

    def test_independent_schema_and_readonly_normalization(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ['classic','harbor']:
                adapter=get_adapter(name);path=Path(folder)/(name+'.sqlite3');adapter.initialize(path)
                before=path.read_bytes()
                self.assertEqual(adapter.read_business(path,'SAMPLE'),[dict(sku='SAMPLE',name='示例商品',price=1990,stock=5)])
                self.assertEqual(adapter.read_product(path,'SAMPLE'),dict(sku='SAMPLE',price=1990,stock=5))
                self.assertEqual(adapter.read_business(path,"' OR 1=1 --"),[])
                self.assertEqual(path.read_bytes(),before)
                with closing(sqlite3.connect(path)) as db:
                    table='products' if name=='classic' else 'catalog_items'
                    self.assertIsNotNone(db.execute('SELECT name FROM sqlite_master WHERE name=?',(table,)).fetchone())

    def test_search_accepts_additional_query_parameters(self):
        for name in ['classic','harbor']:
            adapter=get_adapter(name)
            self.assertTrue(adapter.searched('http://localhost'+adapter.search('FG-X')+'&view=table','FG-X'))
            self.assertFalse(adapter.searched('http://localhost'+adapter.search('OTHER'),'FG-X'))
            self.assertFalse(adapter.searched('http://localhost'+adapter.search('FG-X')+'&'+adapter.search_key+'=OTHER','FG-X'))

    def test_payload_units_are_exact_and_site_specific(self):
        adapter=get_adapter('harbor')
        self.assertEqual(adapter.decode_write(dict(code='FG-X',title='Item',unit_price='0.01',quantity='0')),dict(sku='FG-X',name='Item',price=1,stock=0))
        for price,stock in [('0.001','0'),('NaN','0'),('1','1.5')]:
            with self.assertRaises(ValueError):adapter.decode_write(dict(code='FG-X',title='Item',unit_price=price,quantity=stock))
        with self.assertRaises(KeyError):adapter.decode_write(dict(sku='FG-X',name='Item',price='99',stock='0'))

    def test_shared_provider_uses_current_ids_and_masked_password(self):
        for name in ['classic','harbor']:
            adapter=get_adapter(name);task=task_for('login','FG-X','http://localhost',dict(name='Item',price=9900,stock=10),dict(name='Item',price=9900,stock=0),site=adapter)
            summary=dict(url='http://localhost'+adapter.login,text='',elements=[dict(id='user',tag='input',label=adapter.labels['user'],value=adapter.username),dict(id='pass',tag='input',label=adapter.labels['password'],value='[filled]'),dict(id='enter',tag='button',label=adapter.labels['login'],value='')])
            self.assertEqual(ScriptedProvider().choose(task,summary,[],1),dict(type='click',element_id='enter'))
            self.assertNotIn('scenario',task);self.assertNotIn('expected_judgment',task)

    def test_uncertain_harbor_write_pauses_without_browser_action(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);get_adapter('harbor').initialize(directory/'shop.sqlite3');page=MagicMock()
            runtime=Runtime(dict(run_id='test',shop='harbor',scenario='healthy',timeout=10,max_retries=2),directory,'http://localhost',page,MagicMock(),io.StringIO(),'test')
            runtime.journal.prepare('create','FG-X',dict(sku='FG-X',name='Item',price=9900,stock=10));runtime.journal.mark('create','sent')
            self.assertEqual(runtime.reconcile({'sku':'FG-X'})['route'],'human');page.goto.assert_not_called()

    def test_duplicate_and_wrong_target_browser_writes_are_blocked(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime=Runtime(dict(run_id='test',shop='harbor',scenario='healthy',timeout=10,max_retries=2),Path(folder),'http://localhost',MagicMock(),MagicMock(),io.StringIO(),'test')
            desired=dict(sku='FG-X',name='Item',price=9900,stock=10)
            runtime.journal.prepare('create','FG-X',desired);runtime.active='create'
            request=MagicMock();request.url='http://localhost/inventory/items';request.method='POST';request.post_data_json=dict(code='OTHER',title='Item',unit_price='99',quantity='10')
            route=MagicMock();route.request=request;runtime.route_request(route);route.abort.assert_called_once();route.continue_.assert_not_called()
            runtime.blocked=False;runtime.active='create';request.post_data_json['code']='FG-X';route.reset_mock();runtime.route_request(route);route.continue_.assert_called_once();self.assertIsNone(runtime.active)
            route.reset_mock();runtime.route_request(route);route.abort.assert_called_once();route.continue_.assert_not_called()

    def test_same_checker_requires_identity_and_preserves_business_fail(self):
        product=dict(sku='FG-X',price=9900,stock=0)
        observation=dict(http_status=200,loaded=True,sku='FG-X',label_sku='FG-X',price='99.00',availability='有货',purchase_enabled=True)
        self.assertEqual(evaluate('FG-X',observation,product)['status'],'FAIL')
        self.assertEqual(evaluate('FG-X',{**observation,'label_sku':'OTHER'},product)['status'],'INCONCLUSIVE')

    def test_unknown_adapter_rejected(self):
        with self.assertRaises(ValueError):get_adapter('external-url')
