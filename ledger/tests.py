from decimal import Decimal
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.utils import timezone
from .models import Account, Period, Journal, Posting
from .services import post_journal, reverse_journal, trial_balance

class LedgerRulesTests(TestCase):
    def setUp(self):
        users=get_user_model().objects;self.actor=users.create_user(username='demo-accountant');self.reader=users.create_user(username='demo-stock-viewer')
        self.actor.user_permissions.add(*Permission.objects.filter(content_type__app_label='ledger',codename__in=['post_manual_journal','view_journal']))
        self.day=timezone.localdate();self.period=Period.objects.create(year=self.day.year,month=self.day.month)
        Account.objects.create(code='TEST-CASH',name='صندوق تجريبي',kind='asset');Account.objects.create(code='TEST-SALES',name='إيراد تجريبي',kind='income')
        self.lines=[('TEST-CASH','D','300.25','SYP'),('TEST-SALES','C','300.25','SYP')]

    def test_balance_each_currency_and_reverse_once(self):
        with self.assertRaises(ValidationError):
            post_journal(self.actor,self.day,'TEST-01','غير متوازن',[self.lines[0],('TEST-SALES','C','300.25','USD')])
        self.assertEqual(Journal.objects.count(),0); self.assertEqual(Posting.objects.count(),0)
        j=post_journal(self.actor,self.day,'TEST-01','قيد تجريبي',self.lines)
        self.assertEqual(list(trial_balance(self.actor,self.day).values_list('total',flat=True)),[Decimal('300.25'),Decimal('300.25')])
        with self.assertRaises(ValidationError): post_journal(self.actor,self.day,'TEST-01','مرجع مكرر',self.lines)
        rev=reverse_journal(self.actor,j.pk,self.day,'REV-01','سبب العكس'); self.assertEqual(rev.reversal_of,j)
        with self.assertRaises(ValidationError): reverse_journal(self.actor,j.pk,self.day,'REV-02','محاولة مكررة')
        self.assertEqual(Journal.objects.count(),2);self.assertEqual(Posting.objects.count(),4)
        with self.assertRaises(PermissionDenied): list(trial_balance(self.reader,self.day))
        with self.assertRaises(PermissionDenied): post_journal(self.reader,self.day,'TEST-02','محاولة غير مصرح بها',self.lines)

    def test_closed_period(self):
        self.period.closed=True; self.period.save(update_fields=['closed'])
        with self.assertRaises(ValidationError): post_journal(self.actor,self.day,'TEST-03','فترة مغلقة',self.lines)
        self.assertEqual(Posting.objects.count(),0)
