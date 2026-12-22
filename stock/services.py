import re
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, IntegrityError
from django.utils import timezone
from .models import Item, OpeningCount, Movement, PeriodicCount, Change, AlternateUnit
from .quantities import amount as from_pilot, SCALE, Rejected

from .unit_rules import COUNTED_UNITS, MEASURED_UNITS, unit_key, validate_step, whole_only

COLUMNS=('code','name','kind','unit','allow_decimal','minimum')
MAX_BALANCE=Decimal('999999999.9999')
DIGITS=str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫−','01234567890123456789.-')

def quantity(text,signed=False):
    try: return Decimal(from_pilot(text.translate(DIGITS).strip(),signed=signed))/SCALE
    except (AttributeError,Rejected) as e: raise ValidationError('الكمية غير صالحة. استخدم حتى أربع خانات عشرية.') from e

def authorize(actor):
    if not actor.has_perm('stock.operate_stock'): raise PermissionDenied

def clean_name(value,limit):
    if not isinstance(value,str) or not 1<=len(value.strip())<=limit or any(ord(x)<32 for x in value): raise ValidationError('تحقق من الحقول النصية.')
    return value.strip()

def validate_date(day):
    if day>timezone.localdate(): raise ValidationError('لا يمكن تسجيل يوم مستقبلي.')

@transaction.atomic
def create_item(actor,data):
    authorize(actor); code=clean_name(data['code'],48).upper()
    if not re.fullmatch('[A-Z0-9][A-Z0-9_.-]*',code): raise ValidationError('كود الصنف يحتاج حروفاً لاتينية أو أرقاماً ورموزاً بسيطة.')
    return edit_or_create(actor,data,code=code)

@transaction.atomic
def edit_or_create(actor,data,code=None,item_id=None):
    authorize(actor)
    row=Item.objects.select_for_update().get(pk=item_id) if item_id else Item(code=code)
    if row.archived_at: raise ValidationError('استرجع الصنف قبل تعديله.')
    if item_id and data.get('version')!=row.version: raise ValidationError('تغيّر الصنف. راجع المعلومات الجديدة قبل الحفظ.')
    before={c:str(getattr(row,c)) for c in COLUMNS} if item_id else None
    kind=data['kind'];unit=clean_name(data['unit'],30)
    if kind not in Item.Kind.values: raise ValidationError('نوع الصنف غير صالح.')
    if item_id and row.balance is not None and row.unit!=unit: raise ValidationError('لا تتغير الوحدة الأساسية بعد الجرد.')
    allow_decimal=data.get('allow_decimal', unit_key(unit) in MEASURED_UNITS)
    if allow_decimal and whole_only(kind,unit): raise ValidationError('الأصول والوحدات المعدودة تقبل أعداداً صحيحة فقط.')
    if item_id and row.balance is not None and row.allow_decimal!=allow_decimal: raise ValidationError('لا تتغير دقة الوحدة الأساسية بعد الجرد.')
    if item_id and unit_key(unit)!=unit_key(row.unit) and row.alternate_units.exists(): raise ValidationError('لا تتغير وحدة الأساس بعد تعريف تحويلات لها.')
    row.name=clean_name(data['name'],120);row.kind=kind;row.unit=unit;row.allow_decimal=allow_decimal
    row.minimum=quantity(data['minimum']) if data.get('minimum') else None
    if row.minimum is not None: validate_step(row.minimum,row.allow_decimal)
    row.version+=1
    try:
        with transaction.atomic(): row.save()
    except IntegrityError as e: raise ValidationError('كود الصنف موجود مسبقاً.') from e
    Change.objects.create(item=row,actor=actor,event='edit' if before else 'create',detail={'before':before,'after':{c:str(getattr(row,c)) for c in COLUMNS}})
    return row

@transaction.atomic
def save_unit(actor,item_id,data,unit_id=None):
    authorize(actor)
    item=Item.objects.select_for_update().get(pk=item_id)
    if item.archived_at: raise ValidationError('استرجع الصنف قبل تعديل وحداته.')
    if item.version!=data['version']: raise ValidationError('تغيّر الصنف. راجع المعلومات الجديدة قبل الحفظ.')
    if unit_id:
        unit=AlternateUnit.objects.filter(pk=unit_id,item=item).first()
        if unit is None: raise ValidationError('الوحدة لا تخص هذا الصنف.')
    else: unit=AlternateUnit(item=item)
    def snapshot():
        return {'label':unit.label,'factor':str(unit.factor),'active':unit.active,'allow_decimal':unit.allow_decimal}
    before=snapshot() if unit_id else None
    unit.label=clean_name(data['label'],30); unit.normalized_label=unit_key(unit.label)
    if unit.normalized_label==unit_key(item.unit): raise ValidationError('استخدم اسماً مختلفاً عن الوحدة الأساسية.')
    unit.factor=quantity(data['factor']);unit.allow_decimal=data['allow_decimal'];unit.active=data['active']
    if unit.factor<=0 or unit.factor>MAX_BALANCE: raise ValidationError('معامل التحويل يجب أن يكون أكبر من صفر وضمن النطاق المسموح.')
    if unit.allow_decimal and unit.normalized_label in COUNTED_UNITS: raise ValidationError('الوحدات المعدودة تقبل أعداداً صحيحة فقط.')
    validate_step(unit.factor,item.allow_decimal)
    try:
        with transaction.atomic(): unit.save()
    except IntegrityError as e: raise ValidationError('اسم الوحدة معرف لهذا الصنف.') from e
    item.version+=1;item.save(update_fields=['version'])
    Change.objects.create(item=item,actor=actor,event='unit_edit' if unit_id else 'unit_create',detail={'unit_id':unit.pk,'before':before,'after':snapshot()})
    return unit


def to_base(row,data,signed=False):
    entered=quantity(data['qty'],signed=signed)
    if data.get('unit_id'):
        unit=row.alternate_units.filter(pk=data['unit_id'],active=True).first()
        if not unit: raise ValidationError('الوحدة المختارة غير مفعّلة لهذا الصنف.')
        factor=unit.factor; label=unit.label
        validate_step(entered,unit.allow_decimal,base=False)
    else: factor=Decimal(1);label=row.unit
    base=entered*factor
    if abs(base)>MAX_BALANCE: raise ValidationError('الكمية بعد التحويل خارج النطاق المسموح.')
    validate_step(base,row.allow_decimal)
    return base,{'qty':str(entered),'unit':label,'factor':str(factor),'base_unit':row.unit}


def replace_balance(row,value):
    validate_step(value,row.allow_decimal)
    if value<0 or value>MAX_BALANCE: raise ValidationError('العملية تجعل الرصيد خارج النطاق المسموح.')
    row.balance=value;row.version+=1;row.save(update_fields=['balance','version'])

def add_move(row,actor,kind,delta,day,note,reversal=None,input_quantity=None):
    if row.balance is None: raise ValidationError('سجّل الجرد الأولي قبل الحركة.')
    if not delta: raise ValidationError('كمية الحركة لا يمكن أن تكون صفراً.')
    if kind==Movement.Kind.ADJUST and not note: raise ValidationError('اكتب سبب التسوية.')
    validate_step(delta,row.allow_decimal)
    replace_balance(row,row.balance+delta)
    m=Movement.objects.create(item=row,kind=kind,delta=delta,business_date=day,note=note,actor=actor,revision_of=reversal,input_quantity=input_quantity or {})
    Change.objects.create(item=row,actor=actor,event='reversal' if reversal else kind,detail={'delta':str(delta),'movement':m.pk})
    return m

@transaction.atomic
def record(actor,item_id,op,data):
    authorize(actor)
    row=Item.objects.select_for_update().get(pk=item_id)
    if row.archived_at: raise ValidationError('استرجع الصنف قبل تسجيل عملية.')
    if data.get('version')!=row.version: raise ValidationError('تغيّر الرصيد أو الصنف. راجع الرصيد الحالي قبل إعادة التسجيل.')
    day=data['business_date'];validate_date(day);note=data.get('note','').strip()
    if op=='opening':
        if row.balance is not None: raise ValidationError('الجرد الأولي مسجّل. استخدم جرداً دورياً لتصحيح الرصيد.')
        n,snapshot=to_base(row,data);replace_balance(row,n)
        OpeningCount.objects.create(item=row,qty=n,business_date=day,note=note,actor=actor,input_quantity=snapshot)
        Change.objects.create(item=row,actor=actor,event='opening',detail={'qty':str(n)})
    elif op=='periodic':
        if row.balance is None: raise ValidationError('سجّل الجرد الأولي قبل العد الدوري.')
        n,snapshot=to_base(row,data);prior=row.balance;diff=n-prior
        if not note: raise ValidationError('اكتب ملاحظة عن الجرد الدوري.')
        m=add_move(row,actor,Movement.Kind.ADJUST,diff,day,note) if diff else None
        if not diff: replace_balance(row,prior)
        PeriodicCount.objects.create(item=row,expected=prior,actual=n,movement=m,business_date=day,note=note,actor=actor,input_quantity=snapshot)
        Change.objects.create(item=row,actor=actor,event='periodic',detail={'before':str(prior),'actual':str(n)})
    elif op=='movement':
        kind=data['kind'];n,snapshot=to_base(row,data,signed=kind=='adjust')
        if kind not in Movement.Kind.values: raise ValidationError('نوع الحركة غير صالح.')
        add_move(row,actor,kind,-n if kind=='out' else n,day,note,input_quantity=snapshot)
    elif op=='reverse':
        old=Movement.objects.filter(pk=data['movement_id'],item=row).first()
        if not old or old.revision_of_id or hasattr(old,'reversal') or hasattr(old,'periodic_count'): raise ValidationError('لا يمكن عكس هذه الحركة. صحّح الجرد بتسجيل جرد جديد.')
        add_move(row,actor,Movement.Kind.ADJUST,-old.delta,day,note,reversal=old)
    else: raise ValidationError('العملية غير معروفة.')
    return row

@transaction.atomic
def archive(actor,item_id,restore,note,version):
    authorize(actor);row=Item.objects.select_for_update().get(pk=item_id)
    if row.version!=version: raise ValidationError('تغيّر الصنف. راجع حالته الجديدة.')
    if bool(row.archived_at)!=restore: raise ValidationError('حالة الأرشفة لم تتغيّر.')
    if not restore and row.balance not in (None,0): raise ValidationError('لا يمكن أرشفة صنف يحتفظ برصيد.')
    row.archived_at=None if restore else timezone.now();row.version+=1;row.save(update_fields=['archived_at','version'])
    Change.objects.create(item=row,actor=actor,event='restore' if restore else 'archive',detail={'note':clean_name(note,240)})
    return row
