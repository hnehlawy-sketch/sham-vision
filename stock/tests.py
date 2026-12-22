from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, close_old_connections, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone
from .models import Item,OpeningCount,Movement,PeriodicCount,Change,AlternateUnit
from . import services


def account(name,writer=False):
    user=get_user_model().objects.create_user(username=name)
    perms=['view_item']+(['operate_stock'] if writer else [])
    user.user_permissions.add(*Permission.objects.filter(content_type__app_label='stock',codename__in=perms))
    return user


def example(actor,kind='asset'):
    return services.create_item(actor,dict(code='DEMO-ASSET',name='دفاية تجريبية',kind=kind,unit='قطعة',minimum='1'))

class WarehouseFlowTests(TestCase):
    def setUp(self):
        self.editor=account('editor',True); self.viewer=account('viewer'); self.item=example(self.editor)
        self.url=f'/item/{self.item.pk}/'
        self.day=timezone.localdate().isoformat()

    def save(self,op,**d):
        return self.client.post(self.url+op+'/',{'version':self.item.version,'business_date':self.day,'note':'تجربة',**d},follow=False)

    def test_edit_and_counts_and_history(self):
        self.client.force_login(self.editor)
        self.assertContains(self.client.get('/?kind=asset&status=pending'),'لم يُجرد')
        self.assertNotContains(self.client.get('/?kind=raw'),'دفاية تجريبية')
        self.assertEqual(self.save('opening',qty='٠').status_code,302)
        self.item.refresh_from_db(); self.assertEqual(self.item.balance,0)
        self.assertEqual(OpeningCount.objects.count(),1)
        self.assertNotContains(self.client.get('/?kind=asset&status=pending'),'دفاية تجريبية')
        response=self.save('opening',qty='٤');self.assertContains(response,'الجرد الأولي مسجّل')
        self.assertContains(self.save('movement',kind='in',qty='١٫٥'),'عدداً صحيحاً')
        self.assertEqual(self.save('movement',kind='in',qty='3').status_code,302)
        self.item.refresh_from_db(); self.assertEqual(self.item.balance,3)
        self.assertContains(self.save('periodic',qty='1.5'),'عدداً صحيحاً')
        self.assertFalse(PeriodicCount.objects.exists())
        self.assertEqual(Movement.objects.count(),1)
        self.item=services.create_item(self.editor,dict(code='DEMO-M',name='فينيل تجريبي',kind='raw',unit='متر',minimum='1.5'))
        self.url=f'/item/{self.item.pk}/'
        self.assertEqual(self.save('opening',qty='0').status_code,302)
        self.item.refresh_from_db()
        stale=self.item.version
        self.assertEqual(self.save('movement',kind='in',qty='٣٫١٢٣٤').status_code,302)
        self.item.refresh_from_db();self.assertEqual(self.item.balance,Decimal('3.1234'))
        response=self.save('periodic',qty='1',version=stale);self.assertContains(response,'تغيّر الرصيد')
        self.assertEqual(self.save('periodic',qty='2.25').status_code,302)
        self.item.refresh_from_db();self.assertEqual(self.item.balance,Decimal('2.25'))
        self.assertEqual(self.save('periodic',qty='2.2500').status_code,302)
        self.assertEqual(PeriodicCount.objects.count(),2);self.assertEqual(self.item.movements.count(),2)
        self.assertEqual(Change.objects.filter(item=self.item,event='periodic',actor=self.editor).count(),2)
        self.item.refresh_from_db()
        response=self.save('edit',name='فينيل معدّل',kind='finished',unit='متر',minimum='3',allow_decimal='on');self.assertEqual(response.status_code,302)
        self.item.refresh_from_db();self.assertEqual(self.item.kind,'finished');self.assertEqual(self.item.balance,Decimal('2.25'))
        response=self.save('edit',name='فينيل معدّل',kind='finished',unit='صندوق',minimum='3',allow_decimal='on');self.assertContains(response,'لا تتغير الوحدة الأساسية')
        self.assertContains(self.client.get(self.url),'الجرد الدوري')

    def test_whole_unit_database_and_browser_rules(self):
        self.client.force_login(self.editor)
        self.assertContains(self.save('opening',qty='١٫٥'),'عدداً صحيحاً')
        self.item.refresh_from_db()
        self.assertIsNone(self.item.balance)
        self.assertFalse(OpeningCount.objects.exists())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Item.objects.filter(pk=self.item.pk).update(balance=Decimal('1.5'))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Item.objects.filter(pk=self.item.pk).update(allow_decimal=True)
        self.assertContains(self.client.post('/new/', {'code':'DEMO-CT','name':'وحدة عدد','kind':'raw','unit':'عدد','allow_decimal':'on'}),'أعداداً صحيحة')
        self.assertEqual(self.save('opening',qty='٠').status_code,302)

    def test_alt_unit_snapshot_no_rounding_and_stale_conversion(self):
        self.client.force_login(self.editor)
        original=self.item
        self.item=services.create_item(self.editor,dict(code='DEMO-M',name='شريط تجريبي',kind='raw',unit='متر',minimum=''))
        self.url=f'/item/{self.item.pk}/'
        self.assertEqual(self.save('units',label='لفة',factor='٢٫٥',active='on').status_code,302)
        unit=AlternateUnit.objects.get();self.item.refresh_from_db()
        self.assertEqual(self.save('opening',qty='2',unit_id=unit.pk).status_code,302)
        self.item.refresh_from_db();self.assertEqual(self.item.balance,5)
        self.assertContains(self.save('movement',qty='0.5',unit_id=unit.pk,kind='in'),'الوحدة المختارة تقبل')
        self.assertContains(self.client.get(self.url),'وقت التسجيل')
        stale=self.item.version
        self.assertEqual(self.save(f'units/{unit.pk}',label='لفة جديدة',factor='0.3333',allow_decimal='on',active='on').status_code,302)
        self.item.refresh_from_db()
        self.assertContains(self.save('movement',version=stale,qty='1',unit_id=unit.pk,kind='in'),'تغيّر الرصيد')
        self.assertContains(self.save('movement',qty='0.5',unit_id=unit.pk,kind='in'),'لم تُقرّب')
        self.assertEqual(self.save('movement',qty='1',unit_id=unit.pk,kind='out').status_code,302)
        self.item.refresh_from_db();self.assertEqual(self.item.balance,Decimal('4.6667'))
        self.assertEqual(self.item.opening_record.input_quantity['unit'],'لفة')
        self.assertEqual(Decimal(self.item.opening_record.input_quantity['factor']),Decimal('2.5'))
        self.assertEqual(self.save(f'units/{unit.pk}',label='لفة جديدة',factor='0.3333').status_code,302)
        self.item.refresh_from_db()
        self.assertEqual(self.save('periodic',qty='3',unit_id=unit.pk).status_code,200)
        self.assertFalse(PeriodicCount.objects.exists())
        self.item=original;self.url=f'/item/{original.pk}/'
        self.assertContains(self.save('units',label='عبوة',factor='1.5',active='on'),'عدداً صحيحاً')
        self.client.force_login(self.viewer)
        self.assertEqual(self.save('units',label='عبوة',factor='4',active='on').status_code,403)

    def test_reverse_and_archive_restore(self):
        self.client.force_login(self.editor)
        self.assertEqual(self.save('opening',qty='0').status_code,302);self.item.refresh_from_db()
        self.assertContains(self.save('movement',kind='out',qty='1'),'خارج النطاق')
        self.assertEqual(self.save('movement',kind='in',qty='1').status_code,302);self.item.refresh_from_db()
        self.assertContains(self.save('archive'),'يحتفظ برصيد')
        m=Movement.objects.get()
        self.assertEqual(self.save('reverse',movement_id=m.pk).status_code,302);self.item.refresh_from_db()
        self.assertContains(self.save('reverse',movement_id=m.pk),'لا يمكن عكس هذه الحركة')
        self.assertEqual(Movement.objects.count(),2); self.assertEqual(self.item.balance,0)
        self.assertEqual(self.save('archive').status_code,302);self.item.refresh_from_db()
        self.assertNotContains(self.client.get('/'),'دفاية تجريبية')
        self.assertContains(self.client.get('/?status=archived'),'دفاية تجريبية')
        self.assertEqual(self.save('restore').status_code,302);self.item.refresh_from_db()
        self.assertEqual(self.item.balance,0);self.assertEqual(Movement.objects.count(),2)

    def test_viewer_cannot_write_and_csrf_is_required(self):
        self.assertEqual(self.client.get('/').status_code,302)
        self.client.force_login(self.viewer);self.assertContains(self.client.get('/'),'دفاية تجريبية')
        self.assertEqual(self.save('opening',qty='1').status_code,403)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.editor)
        self.assertEqual(csrf.post(self.url+'opening/',{'qty':'1'}).status_code,403)
        self.assertEqual(self.client.get('/logout/').status_code,405)
        self.assertEqual(self.client.post('/logout/').status_code,302)
        self.assertEqual(self.client.get('/').status_code,302)
        self.assertEqual(OpeningCount.objects.count(),0)

class PostgreSQLConcurrencyTests(TransactionTestCase):
    def test_two_concurrent_updates_cannot_overdraw_or_double_post(self):
        if connection.vendor!='postgresql': self.skipTest('Row locking requires PostgreSQL')
        editor=account('editor',True); item=example(editor); when=timezone.localdate()
        services.record(editor,item.pk,'opening',dict(version=item.version,qty='5',business_date=when)); item.refresh_from_db()
        version=item.version; start=Barrier(2,timeout=5)
        def attempt():
            close_old_connections()
            try:
                who=get_user_model().objects.get(pk=editor.pk);start.wait();services.record(who,item.pk,'movement',dict(version=version,qty='4',kind='out',business_date=when));return 'posted'
            except ValidationError: return 'blocked'
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=[pool.submit(attempt),pool.submit(attempt)]
            self.assertCountEqual([f.result(timeout=10) for f in outcomes],['posted','blocked'])
        item.refresh_from_db(); self.assertEqual(item.balance,1);self.assertEqual(Movement.objects.count(),1)
