import base64
import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest

import app
from n26_import import parse_statement, plan, handle_n26, MAX_BYTES, MAX_ROWS

HEADER=['Booking Date','Value Date','Partner Name','Partner Iban','Type','Payment Reference','Account Name','Amount (EUR)','Original Amount','Original Currency','Exchange Rate']

def encode(rows, header=HEADER, delimiter=','):
    stream=io.StringIO(newline='')
    writer=csv.writer(stream,delimiter=delimiter)
    writer.writerow(header);writer.writerows(rows)
    return base64.b64encode(stream.getvalue().encode('utf-8-sig')).decode()

def row(amount='-12.50', date='2026-12-01', partner='Synthetic shop', reference='Example', name='Household'):
    return [date,date,partner,'DE00000000000000000000','Card Payment',reference,name,amount,'999','USD','2.3']

class Request:
    def __init__(self,body):self.payload=body
    def body(self):return self.payload
    def out(self,data,status=200):return status,data

class N26ImportTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.path=Path(tmp.name)/'synthetic.sqlite'
        self.ctx=app.financial_database(self.path);self.ctx.__enter__();self.addCleanup(self.ctx.__exit__,None,None,None)
        app.init()
        with app.db() as c:
            c.execute("INSERT INTO account_type(name,kind) VALUES('cash','cash'),('investment','investment')")
            c.execute("INSERT INTO rule(pattern,category,tags) VALUES('Synthetic shop','Food','shopping')")
    def preview(self,data,account='cash'):
        return handle_n26(Request({'account':account,'data':data}),'/api/n26/preview')
    def commit(self,data,review,selected=None,account='cash'):
        if selected is None:selected=[{'key':r['key'],'category':r['category'],'allow_possible':False} for r in review['rows'] if r['status']=='new']
        return handle_n26(Request({'account':account,'data':data,'review_id':review['review_id'],'selected':selected}),'/api/n26/commit')
    def tx(self):
        with app.db() as c:return [dict(r) for r in c.execute('SELECT * FROM tx ORDER BY id')]
    def test_exact_user_header_uses_booking_date_eur_and_omits_iban_and_fx(self):
        source=row('-12,50',partner='Müller, Shop',reference='a\nb');source[1]='2026-12-02'
        for delimiter in [',',';','\t']:
            rows,name=parse_statement(encode([source],delimiter=delimiter))
            self.assertEqual(name,'Household');self.assertEqual(rows[0]['date'],'2026-12-01');self.assertEqual(rows[0]['cents'],-1250)
            self.assertEqual(rows[0]['concept'],'Müller, Shop · a b');self.assertNotIn('DE000',str(rows));self.assertNotIn('USD',str(rows))
    def test_invalid_uploads_fail_without_writes(self):
        values=['!!!',base64.b64encode(b'\xff').decode(),base64.b64encode(b'X'*(MAX_BYTES+1)).decode(),encode([]),encode([row('1,234.50')]),encode([row('NaN')]),encode([row('0')]),encode([row(date='2026-02-31')]),encode([row(),row(name='Other')]),encode([row()[:-1]]),encode([row()]* (MAX_ROWS+1)),encode([row()],header=HEADER[:-1]+['Booking Date'])]
        for data in values:
            with self.subTest(length=len(data)):
                self.assertEqual(self.preview(data)[0],400);self.assertEqual(self.tx(),[])
        self.assertEqual(self.preview(encode([row()]),'investment')[0],400)
        self.assertEqual(self.preview(encode([row()]),'unknown')[0],400)
    def test_read_only_preview_rules_and_atomic_import_with_overlap(self):
        data=encode([row(),row(),row('100',partner='Deposit')]);status,review=self.preview(data)
        self.assertEqual(status,200);self.assertEqual(self.tx(),[]);self.assertEqual(review['rows'][0]['category'],'Food');self.assertEqual(review['rows'][0]['tags'],'shopping')
        self.assertNotEqual(review['rows'][0]['key'],review['rows'][1]['key'])
        status,result=self.commit(data,review);self.assertEqual(status,200);self.assertEqual(result['imported'],3)
        self.assertEqual([x['amount'] for x in self.tx()],[12.5,12.5,100]);self.assertEqual([x['kind'] for x in self.tx()],['gasto','gasto','ingreso'])
        overlap=encode([row(),row('100',partner='Deposit'),row('-9',date='2026-12-02')]);status,again=self.preview(overlap)
        self.assertEqual([x['status'] for x in again['rows']],['duplicate','duplicate','new'])
        self.assertEqual(self.commit(overlap,again)[1]['imported'],1);self.assertEqual(len(self.tx()),4)
        self.assertEqual(self.commit(data,review)[0],409);self.assertEqual(len(self.tx()),4)
    def test_manual_possible_duplicate_requires_explicit_review_and_preserves_existing(self):
        with app.db() as c:
            c.execute("INSERT INTO tx(date,kind,category,concept,amount,account) VALUES('2026-12-01','gasto','Other','existing',12.5,'cash')")
        data=encode([row()]);_,review=self.preview(data);r=review['rows'][0]
        self.assertEqual(r['status'],'possible');self.assertEqual(r['candidates'][0]['concept'],'existing')
        choice={'key':r['key'],'category':'Groceries','allow_possible':False};self.assertEqual(self.commit(data,review,[choice])[0],400);self.assertEqual(len(self.tx()),1)
        choice['allow_possible']=True;self.assertEqual(self.commit(data,review,[choice])[0],200)
        self.assertEqual(self.tx()[0]['concept'],'existing');self.assertEqual(self.tx()[1]['category'],'Groceries')
    def test_same_date_snapshot_and_aggregate_warning_preserve_balance(self):
        with app.db() as c:
            c.execute("INSERT INTO balance(date,account,amount,created) VALUES('2026-12-01','cash',500,'2026-12-01T22:00:00')")
            c.execute("INSERT INTO tx(date,kind,category,concept,amount,source) VALUES('2026-12-01','gasto','Old','Total',20,'resumen:2026')")
        data=encode([row()]);_,review=self.preview(data);self.assertEqual(review['same_day_snapshots'],['2026-12-01']);self.assertTrue(review['aggregate_overlap'])
        self.assertEqual(self.commit(data,review)[0],200)
        with app.db() as c:
            self.assertEqual(app.networth(c)['accounts']['cash'][-1],500)
            self.assertEqual(c.execute("SELECT amount FROM balance").fetchone()[0],500)
    def test_stale_preview_and_other_account_rejected(self):
        data=encode([row()]);_,review=self.preview(data)
        with app.db() as c:
            c.execute("INSERT INTO tx(date,kind,category,concept,amount,account) VALUES('2026-12-01','gasto','Other','existing',12.5,'cash')")
            c.execute("INSERT INTO account_type(name,kind) VALUES('other','cash')")
        self.assertEqual(self.commit(data,review)[0],409)
        _,new_review=self.preview(data);choice={'key':new_review['rows'][0]['key'],'category':'Food','allow_possible':True};self.assertEqual(self.commit(data,new_review,[choice])[0],200)
        self.assertEqual(self.preview(data,'other')[0],400)
    def test_remember_exact_merchant_only_after_confirm_and_rename(self):
        data=encode([row(partner="Rewe"),row('-5',partner="Other shop")]);_,review=self.preview(data)
        with app.db() as c:self.assertEqual(c.execute("SELECT count(*) FROM rule WHERE pattern LIKE 'n26-merchant:%'").fetchone()[0],0)
        choice=[{'key':r['key'],'category':'Supermarkt','allow_possible':False,'remember':r['merchant']=='rewe'} for r in review['rows']]
        status,result=self.commit(data,review,choice);self.assertEqual(status,200);self.assertEqual(result['remembered'],1)
        next_data=encode([row('-7',date='2026-12-03',partner=' REWE '),row('-8',date='2026-12-03',partner='REWE City'),row('-9',date='2026-12-03',partner='Other shop')])
        _,next_review=self.preview(next_data)
        self.assertEqual([x['category'] for x in next_review['rows']],['Supermarkt','Sin categoría','Sin categoría'])
        self.assertTrue(next_review['rows'][0]['remembered'])
        with app.db() as c:
            self.assertEqual(app.apply_rules(c,'REWE market','','')[0],'Sin categoría')
            self.assertEqual(app.apply_rules(c,'n26-merchant:rewe','','')[0],'Sin categoría')
        class RenameRequest(app.RequestHandlers):
            path='/api/rename'
            def body(self):return {'old':'Supermarkt','new':'Groceries'}
            def out(self,data,status=200):self.result=(status,data)
        request=RenameRequest();request.do_POST();self.assertEqual(request.result[0],200)
        self.assertEqual(self.preview(next_data)[1]['rows'][0]['category'],'Groceries')
    def test_partial_old_import_suggests_unclassified_rows_on_reupload(self):
        data=encode([row(partner='REWE'),row('-10',date='2026-12-03',partner='rewe'),row('-4',partner='Different')]);_,review=self.preview(data)
        # An already open page uses the old protocol/hash and has no remember field.
        old=review['legacy_review_id'];selection=[{'key':review['rows'][0]['key'],'category':'Supermarkt','allow_possible':False}]
        result=handle_n26(Request({'account':'cash','data':data,'review_id':old,'selected':selection}),'/api/n26/commit');self.assertEqual(result[0],200)
        _,again=self.preview(data);self.assertEqual([r['status'] for r in again['rows']],['duplicate','new','new'])
        self.assertEqual([r['category'] for r in again['rows']],['Supermarkt','Supermarkt','Sin categoría']);self.assertTrue(again['rows'][1]['inferred'])
        second=again['rows'][1];self.assertEqual(self.commit(data,again,[{'key':second['key'],'category':second['category'],'allow_possible':False,'remember':True}])[1]['remembered'],1)
        self.assertEqual(len(self.tx()),2)
    def test_conflicting_explicit_categories_do_not_overwrite_learned_rule(self):
        with app.db() as c:c.execute("INSERT INTO rule(pattern,category,tags) VALUES('n26-merchant:rewe','Old category','')")
        data=encode([row(partner='REWE'),row('-10',partner='REWE')]);_,review=self.preview(data)
        selected=[{'key':r['key'],'category':category,'allow_possible':False,'remember':True} for r,category in zip(review['rows'],['Food','Household'])]
        status,result=self.commit(data,review,selected);self.assertEqual(status,200);self.assertEqual(result['suggestion_conflicts'],1);self.assertEqual(result['remembered'],0)
        with app.db() as c:self.assertEqual(c.execute("SELECT category FROM rule WHERE pattern='n26-merchant:rewe'").fetchone()[0],'Old category')

    def test_two_simultaneous_confirmations_only_import_once(self):
        data=encode([row()]);_,review=self.preview(data);barrier=Barrier(2)
        def worker(_):
            with app.financial_database(self.path):
                barrier.wait(timeout=5);return self.commit(data,review)[0]
        with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(worker,range(2)))
        self.assertEqual(sorted(statuses),[200,409]);self.assertEqual(len(self.tx()),1)

if __name__=='__main__':unittest.main()
