from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import F,Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from .models import Item, Movement
from .forms import ItemForm,EntryForm,UnitForm
from . import services

TITLES={'opening':'الجرد الأولي','periodic':'الجرد الدوري','movement':'حركة مستودع','reverse':'عكس حركة','edit':'تعديل الصنف','archive':'أرشفة الصنف','restore':'استرجاع الصنف'}

@login_required
@permission_required('stock.view_item',raise_exception=True)
def directory(request):
    keyword=request.GET.get('q','').strip()[:120]; term=keyword.translate(services.DIGITS)
    kind=request.GET.get('kind',''); status=request.GET.get('status','');raw=Item.objects.all()
    rows=raw.filter(archived_at__isnull=status!='archived')
    if keyword: rows=rows.filter(Q(code__icontains=term)|Q(name__icontains=keyword))
    if kind in Item.Kind.values: rows=rows.filter(kind=kind)
    if status=='pending': rows=rows.filter(balance__isnull=True)
    if status=='low': rows=rows.filter(balance__lte=F('minimum'))
    page=Paginator(rows.select_related('opening_record').order_by('code'),40).get_page(request.GET.get('page'))
    return render(request,'stock/directory.html',{'page':page,'keyword':keyword,'kind':kind,'status':status,'kinds':Item.Kind.choices})

@login_required
@permission_required('stock.view_item',raise_exception=True)
def item_view(request,item_id):
    item=get_object_or_404(Item.objects.select_related('opening_record'),pk=item_id)
    moves=item.movements.select_related('actor','reversal','periodic_count').order_by('-id')[:80]
    counts=item.periodic_records.select_related('actor').order_by('-id')[:40]
    units=item.alternate_units.all() if request.user.has_perm('stock.operate_stock') else item.alternate_units.filter(active=True)
    return render(request,'stock/item.html',{'item':item,'moves':moves,'counts':counts,'units':units})

@login_required
@permission_required('stock.operate_stock',raise_exception=True)
@require_http_methods(['GET','POST'])
def new_item(request):
    form=ItemForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try: row=services.create_item(request.user,form.cleaned_data)
        except ValidationError as e: form.add_error(None,e)
        else:
            messages.success(request,'تمت إضافة الصنف.');return redirect('item',item_id=row.pk)
    return render(request,'stock/entry.html',{'form':form,'title':'صنف جديد','operation':'new'})

@login_required
@permission_required('stock.operate_stock',raise_exception=True)
@require_http_methods(['GET','POST'])
def entry(request,item_id,operation):
    if operation not in TITLES: raise Http404
    item=get_object_or_404(Item,pk=item_id)
    defaults={'version':item.version,'business_date':timezone.localdate()}
    original=None
    if operation=='reverse':
        mid=request.POST.get('movement_id') if request.method=='POST' else request.GET.get('movement_id')
        if not (mid and mid.isascii() and mid.isdecimal() and len(mid)<18): raise Http404
        original=get_object_or_404(Movement,item=item,pk=int(mid));defaults['movement_id']=original.pk
    post=request.POST if request.method=='POST' else None
    if operation=='edit':
        defaults.update(name=item.name,kind=item.kind,unit=item.unit,minimum=item.minimum,allow_decimal=item.allow_decimal)
        form=ItemForm(post,initial=defaults,item=item)
    else: form=EntryForm(post,initial=defaults,operation=operation,item=item)
    if request.method=='POST' and form.is_valid():
        try:
            data=form.cleaned_data
            if operation=='edit': services.edit_or_create(request.user,data,item_id=item.pk)
            elif operation in ('archive','restore'): services.archive(request.user,item.pk,operation=='restore',data['note'],data['version'])
            else: services.record(request.user,item.pk,operation,data)
        except ValidationError as e: form.add_error(None,e)
        else:
            messages.success(request,'تم تسجيل العملية.');return redirect('item',item_id=item.pk)
    return render(request,'stock/entry.html',{'form':form,'item':item,'title':TITLES[operation],'operation':operation,'original':original})


@login_required
@permission_required('stock.operate_stock',raise_exception=True)
@require_http_methods(['GET','POST'])
def unit_entry(request,item_id,unit_id=None):
    item=get_object_or_404(Item,pk=item_id,archived_at__isnull=True)
    unit=get_object_or_404(item.alternate_units,pk=unit_id) if unit_id else None
    defaults={'version':item.version,'active':True}
    if unit: defaults.update(label=unit.label,factor=f'{unit.factor.normalize():f}',allow_decimal=unit.allow_decimal,active=unit.active)
    form=UnitForm(request.POST if request.method=='POST' else None,initial=defaults)
    if request.method=='POST' and form.is_valid():
        try: services.save_unit(request.user,item.pk,form.cleaned_data,unit_id)
        except ValidationError as e: form.add_error(None,e)
        else:
            messages.success(request,'تم حفظ الوحدة البديلة.');return redirect('item',item_id=item.pk)
    return render(request,'stock/entry.html',{'form':form,'title':'تعديل الوحدة البديلة' if unit else 'وحدة بديلة جديدة','operation':'unit','item':item})
