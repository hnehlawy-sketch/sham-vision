from django.conf import settings
from django.db import models
from django.db.models import Q

class Account(models.Model):
    class Kind(models.TextChoices):
        ASSET='asset','أصول'
        LIABILITY='liability','التزامات'
        EQUITY='equity','حقوق ملكية'
        INCOME='income','إيرادات'
        EXPENSE='expense','مصروفات'
    code=models.CharField(max_length=36,unique=True)
    name=models.CharField(max_length=120)
    kind=models.CharField(max_length=10,choices=Kind.choices)
    active=models.BooleanField(default=True)
    posting_enabled=models.BooleanField(default=True)

class Period(models.Model):
    year=models.PositiveSmallIntegerField()
    month=models.PositiveSmallIntegerField()
    closed=models.BooleanField(default=False)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['year','month'],name='ledger_unique_period'),models.CheckConstraint(condition=Q(month__gte=1,month__lte=12),name='ledger_month_range')]

class Journal(models.Model):
    period=models.ForeignKey(Period,on_delete=models.PROTECT)
    business_date=models.DateField(db_index=True)
    reference=models.CharField(max_length=80,unique=True)
    summary=models.CharField(max_length=240)
    posted_at=models.DateTimeField(auto_now_add=True)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    reversal_of=models.OneToOneField('self',null=True,blank=True,related_name='reversal',on_delete=models.PROTECT)
    class Meta:
        permissions=[('post_manual_journal','Can post manual accounting journals')]

class Posting(models.Model):
    class Side(models.TextChoices):
        DEBIT='D','مدين'
        CREDIT='C','دائن'
    journal=models.ForeignKey(Journal,on_delete=models.PROTECT,related_name='lines')
    account=models.ForeignKey(Account,on_delete=models.PROTECT)
    side=models.CharField(max_length=1,choices=Side.choices)
    amount=models.DecimalField(max_digits=16,decimal_places=2)
    currency=models.CharField(max_length=3)
    class Meta:
        constraints=[models.CheckConstraint(condition=Q(amount__gt=0,side__in=['D','C']),name='ledger_valid_posting_side_amount')]
        indexes=[models.Index(fields=['currency','account'])]
