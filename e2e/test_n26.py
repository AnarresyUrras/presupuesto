"""Mobile CSV workflow in real HTTPS WSGI with disposable synthetic data."""
import os
import ssl
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from wsgiref.simple_server import make_server

import trustme
from playwright.sync_api import sync_playwright, expect
from invitations import InvitationStore
from wsgi import application

CSV = ('"Booking Date","Value Date","Partner Name","Partner Iban",Type,"Payment Reference","Account Name","Amount (EUR)","Original Amount","Original Currency","Exchange Rate"\n'
       '2026-12-01,2026-12-01,Synthetic shop,,Card Payment,Fixture,Joint,-12.50,,,\n'
       '2026-12-02,2026-12-02,SYNTHETIC SHOP,,Card Payment,Fixture,Joint,-8.25,,,\n'
       '2026-12-03,2026-12-03,Another shop,,Card Payment,Fixture,Joint,-4.00,,,\n')


class N26Mobile(unittest.TestCase):
    def test_mobile_review_and_duplicate_import(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / 'synthetic.sqlite'
            store = InvitationStore(db.with_name(db.name + '.auth.sqlite'))
            user=store.register('n26-owner@example.test','synthetic-password')
            with store.connection() as conn:conn.execute('UPDATE users SET verified=1 WHERE id=?',(user,))
            personal=store.personal_space(user);shared=store.create_shared_space(user,'Household')
            def adapter(environ,start_response):
                environ['wsgi.url_scheme']='https'
                if environ.get('HTTP_ORIGIN')==origin:environ['HTTP_ORIGIN']='https://example.test'
                return application(environ,start_response)
            with make_server('127.0.0.1',0,adapter) as server:
                tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);trustme.CA().issue_cert('127.0.0.1').configure_cert(tls)
                server.socket=tls.wrap_socket(server.socket,server_side=True);origin=f'https://127.0.0.1:{server.server_port}'
                with patch.dict(os.environ,{'PRESUPUESTO_CLOUD_DB':str(db),'PRESUPUESTO_ORIGIN':'https://example.test','PRESUPUESTO_FINANCIAL_ENABLED':'true','PRESUPUESTO_UI_ENABLED':'true'}):
                    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                    try:
                        with sync_playwright() as pw:
                            browser=pw.chromium.launch()
                            try:
                                context=browser.new_context(ignore_https_errors=True,service_workers='block',viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
                                page=context.new_page();page.goto(origin+'/login');page.locator('#email').fill('n26-owner@example.test');page.locator('#password').fill('synthetic-password');page.locator('#submit').click();page.wait_for_url(origin+'/')
                                expect(page.locator('#cloudSpaceSelect')).to_have_value(str(personal))
                                page.get_by_role('button',name='Movimientos',exact=True).click();expect(page.locator('#n26Open')).to_be_hidden()
                                page.wait_for_load_state('networkidle')
                                with page.expect_navigation():page.locator('#cloudSpaceSelect').select_option(str(shared))
                                expect(page.locator('#cloudSpaceSelect')).to_have_value(str(shared))
                                page.get_by_role('button',name='Patrimonio',exact=True).click();page.get_by_role('button',name='Nueva cuenta').click();page.locator('#ba').fill('joint');page.get_by_role('button',name='Guardar cuenta').click();expect(page.locator('#wealthForm')).to_be_hidden()
                                page.get_by_role('button',name='Movimientos',exact=True).click();page.get_by_role('button',name='Importar N26').click();expect(page.locator('#n26Account')).to_have_value('joint')
                                page.locator('#n26File').set_input_files({'name':'test.csv','mimeType':'text/csv','buffer':CSV.encode()});page.get_by_role('button',name='Revisar movimientos').click()
                                expect(page.locator('#n26Summary')).to_contain_text('3 movimientos · 0 ya importados');expect(page.locator('#n26Selection')).to_contain_text('3 seleccionados');expect(page.locator('.n26-row')).to_have_count(3)
                                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                                first=page.locator('.n26-row').first;second=page.locator('.n26-row').nth(1)
                                first.get_by_label('Categoría',exact=True).fill('Groceries');first.get_by_label('Categoría',exact=True).press('Tab')
                                expect(first.get_by_role('checkbox',name='Recordar categoría para synthetic shop')).to_be_checked()
                                expect(second.get_by_label('Categoría',exact=True)).to_have_value('Groceries')
                                third=page.locator('.n26-row').nth(2);expect(third.get_by_label('Categoría',exact=True)).to_have_value('Sin categoría')
                                picker=third.get_by_role('combobox',name='Elegir categoría existente');expect(picker.locator('option[value=Groceries]')).to_have_count(1)
                                picker.select_option('Groceries');expect(third.get_by_label('Categoría',exact=True)).to_have_value('Groceries')
                                third.get_by_role('checkbox',name='Recordar categoría para another shop').uncheck()
                                # Only one draft category (case-insensitive), no write before confirm.
                                first.get_by_label('Categoría',exact=True).fill('groceries');first.get_by_label('Categoría',exact=True).press('Tab');expect(first.get_by_label('Categoría',exact=True)).to_have_value('Groceries');expect(picker.locator('option[value=Groceries]')).to_have_count(1)
                                page.get_by_role('button',name='Importar seleccionados').click();expect(page.locator('#n26Success')).to_contain_text('3 movimientos de N26 importados');expect(page.locator('#n26Dialog')).to_be_hidden();expect(page.locator('#tb')).to_contain_text('Synthetic shop');expect(page.locator('#tb')).to_contain_text('Groceries')
                                page.get_by_role('button',name='Importar N26').click();page.locator('#n26File').set_input_files({'name':'repeat.csv','mimeType':'text/csv','buffer':CSV.encode()});page.get_by_role('button',name='Revisar movimientos').click();expect(page.locator('#n26Summary')).to_contain_text('3 ya importados');expect(page.get_by_role('button',name='Importar seleccionados')).to_be_disabled();expect(page.locator('.n26-category-picker').first).to_be_disabled();page.get_by_role('button',name='Cerrar importación').click()
                                # A later statement starts with the learned exact merchant, not unrelated choices.
                                future=CSV.replace('2026-12-01','2026-12-04').replace('2026-12-02','2026-12-05').replace('2026-12-03','2026-12-06')
                                page.get_by_role('button',name='Importar N26').click();page.locator('#n26File').set_input_files({'name':'later.csv','mimeType':'text/csv','buffer':future.encode()});page.get_by_role('button',name='Revisar movimientos').click()
                                expect(page.locator('.n26-row').first.get_by_label('Categoría',exact=True)).to_have_value('Groceries');expect(page.locator('.n26-row').nth(2).get_by_label('Categoría',exact=True)).to_have_value('Sin categoría');page.get_by_role('button',name='Cerrar importación').click()
                                page.wait_for_load_state('networkidle')
                                with page.expect_navigation():page.locator('#cloudSpaceSelect').select_option(str(personal))
                                expect(page.locator('#cloudSpaceSelect')).to_have_value(str(personal));page.get_by_role('button',name='Movimientos',exact=True).click();expect(page.locator('#n26Open')).to_be_hidden();expect(page.locator('#tb')).not_to_contain_text('Synthetic shop')
                            finally:browser.close()
                    finally:server.shutdown();thread.join(timeout=5)
