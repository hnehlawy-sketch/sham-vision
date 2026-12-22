from django.conf import settings
from django.db import models
from django.db.models import Q, F, Value
from django.db.models.functions import Lower, Mod, Trim
from django.db.models.lookups import In, Exact
from decimal import Decimal
from .unit_rules import COUNTED_UNITS

def whole_or_null(field):
    return Q(**{f'{field}__isnull':True}) | Q(Exact(Mod(F(field),Value(Decimal(1))),Value(Decimal(0))))

class Item(models.Model):
    class Kind(models.TextChoices):
        RAW='raw','مادة خام'
        FINISHED='finished','منتج جاهز'
        ASSET='asset','أصول'
    code=models.CharField(max_length=48,unique=True)
    name=models.CharField(max_length=120)
    kind=models.CharField(max_length=8,choices=Kind.choices,db_index=True)
    unit=models.CharField(max_length=30)
    allow_decimal=models.BooleanField(default=False)
    minimum=models.DecimalField(max_digits=14,decimal_places=4,null=True,blank=True,default=None)
    balance=models.DecimalField(max_digits=14,decimal_places=4,null=True,blank=True,default=None)
    version=models.PositiveIntegerField(default=0)
    archived_at=models.DateTimeField(null=True,blank=True,default=None)
    class Meta:
        indexes=[models.Index(fields=['archived_at','kind','code'])]
        constraints=[models.CheckConstraint(condition=Q(balance__gte=0)|Q(balance__isnull=True),name='stock_balance_nonnegative'),models.CheckConstraint(condition=Q(minimum__gte=0)|Q(minimum__isnull=True),name='stock_minimum_nonnegative'),
                     models.CheckConstraint(condition=~Q(allow_decimal=True) | (~Q(kind='asset') & ~Q(In(Lower(Trim('unit')), tuple(sorted(COUNTED_UNITS))))),name='stock_decimal_rule'),
                     models.CheckConstraint(condition=Q(allow_decimal=True) | (whole_or_null('balance') & whole_or_null('minimum')),name='stock_whole_balance_and_minimum')]
        permissions=[('operate_stock','Can record stock'),('view_inventory_cost','Can view inventory cost')]

class AlternateUnit(models.Model):
    item=models.ForeignKey(Item,on_delete=models.PROTECT,related_name='alternate_units')
    label=models.CharField(max_length=30)
    normalized_label=models.CharField(max_length=60,editable=False)
    factor=models.DecimalField(max_digits=14,decimal_places=4)
    allow_decimal=models.BooleanField(default=False)
    active=models.BooleanField(default=True)
    class Meta:
        ordering=['label','pk']
        constraints=[models.UniqueConstraint(fields=['item','normalized_label'],name='stock_alt_unit_label_unique'),
                     models.CheckConstraint(condition=Q(factor__gt=0),name='stock_alt_unit_factor_positive')]

class OpeningCount(models.Model):
    item=models.OneToOneField(Item,on_delete=models.PROTECT,related_name='opening_record')
    qty=models.DecimalField(max_digits=14,decimal_places=4)
    input_quantity=models.JSONField(default=dict,blank=True)
    business_date=models.DateField()
    note=models.CharField(max_length=240,blank=True)
    recorded=models.DateTimeField(auto_now_add=True)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    class Meta:
        constraints=[models.CheckConstraint(condition=Q(qty__gte=0),name='stock_initial_nonnegative')]

class Movement(models.Model):
    class Kind(models.TextChoices):
        IN='in','دخول'
        OUT='out','خروج'
        ADJUST='adjust','تسوية'
    item=models.ForeignKey(Item,on_delete=models.PROTECT,related_name='movements')
    kind=models.CharField(max_length=8,choices=Kind.choices)
    delta=models.DecimalField(max_digits=14,decimal_places=4)
    input_quantity=models.JSONField(default=dict,blank=True)
    business_date=models.DateField(db_index=True)
    recorded=models.DateTimeField(auto_now_add=True)
    note=models.CharField(max_length=240,blank=True)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    revision_of=models.OneToOneField('self',on_delete=models.PROTECT,null=True,blank=True,related_name='reversal')
    class Meta:
        constraints=[models.CheckConstraint(condition=Q(kind='in',delta__gt=0)|Q(kind='out',delta__lt=0)|Q(kind='adjust') & ~Q(delta=0),name='stock_movement_direction')]
        indexes=[models.Index(fields=['item','-id'])]

class PeriodicCount(models.Model):
    item=models.ForeignKey(Item,on_delete=models.PROTECT,related_name='periodic_records')
    expected=models.DecimalField(max_digits=14,decimal_places=4)
    actual=models.DecimalField(max_digits=14,decimal_places=4)
    movement=models.OneToOneField(Movement,on_delete=models.PROTECT,null=True,blank=True,related_name='periodic_count')
    input_quantity=models.JSONField(default=dict,blank=True)
    business_date=models.DateField()
    recorded=models.DateTimeField(auto_now_add=True)
    note=models.CharField(max_length=240)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    class Meta:
        constraints=[models.CheckConstraint(condition=Q(expected__gte=0,actual__gte=0),name='stock_count_nonnegative')]
        indexes=[models.Index(fields=['item','-id'])]

class Change(models.Model):
    item=models.ForeignKey(Item,on_delete=models.PROTECT,related_name='changes')
    event=models.CharField(max_length=24)
    detail=models.JSONField()
    recorded=models.DateTimeField(auto_now_add=True)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
