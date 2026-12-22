from django import forms
from django.utils import timezone
from .models import Item, Movement

class ItemForm(forms.Form):
    code=forms.CharField(label='كود الصنف',max_length=48)
    name=forms.CharField(label='اسم الصنف',max_length=120)
    kind=forms.ChoiceField(label='النوع',choices=Item.Kind.choices)
    unit=forms.CharField(label='الوحدة الأساسية',max_length=30)
    allow_decimal=forms.BooleanField(label='السماح بكمية عشرية للوحدة الأساسية',required=False,help_text='للوحدات المقاسة فقط، مثل المتر والليتر. لا ينطبق على الأصول أو القطع.')
    minimum=forms.CharField(label='حد التنبيه',max_length=24,required=False,widget=forms.TextInput(attrs={'inputmode':'decimal','dir':'ltr'}))
    version=forms.IntegerField(widget=forms.HiddenInput,required=False)
    def __init__(self,*args,item=None,**kwargs):
        super().__init__(*args,**kwargs)
        if item: self.fields.pop('code')
        else:
            self.fields.pop('version')
            self.fields['code'].widget.attrs['dir']='ltr'

class EntryForm(forms.Form):
    version=forms.IntegerField(widget=forms.HiddenInput,min_value=0)
    kind=forms.ChoiceField(label='نوع الحركة',choices=Movement.Kind.choices)
    unit_id=forms.TypedChoiceField(label='وحدة الإدخال',coerce=int,empty_value=None,required=False)
    qty=forms.CharField(label='الكمية المعدودة',max_length=24,widget=forms.TextInput(attrs={'inputmode':'decimal','dir':'ltr','autocomplete':'off'}))
    business_date=forms.DateField(label='التاريخ',widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date','dir':'ltr'}),input_formats=['%Y-%m-%d'])
    movement_id=forms.IntegerField(widget=forms.HiddenInput,min_value=1)
    note=forms.CharField(label='ملاحظة',required=False,max_length=240,widget=forms.TextInput(attrs={'dir':'auto'}))
    def __init__(self,*args,operation,item,**kwargs):
        super().__init__(*args,**kwargs)
        if operation!='movement': self.fields.pop('kind')
        if operation!='reverse': self.fields.pop('movement_id')
        if operation=='movement': self.fields['qty'].label='كمية الحركة'
        if operation in ('reverse','archive','restore'):
            self.fields.pop('qty');self.fields.pop('unit_id')
        else:
            self.fields['unit_id'].choices=[('',f'{item.unit} (الوحدة الأساسية)')]+[(u.pk,f'{u.label} (× {u.factor.normalize():f} {item.unit})') for u in item.alternate_units.filter(active=True)]
            if not item.allow_decimal and len(self.fields['unit_id'].choices)==1:
                self.fields['qty'].widget.attrs['inputmode']='numeric'
        if operation in ('archive','restore'): self.fields.pop('business_date')
        if operation in ('reverse','archive','restore','periodic'):
            self.fields['note'].label='السبب أو الملاحظة';self.fields['note'].required=True
        if 'business_date' in self.fields: self.fields['business_date'].widget.attrs['max']=timezone.localdate().isoformat()


class UnitForm(forms.Form):
    label=forms.CharField(label='اسم الوحدة البديلة',max_length=30)
    factor=forms.CharField(label='ما تعادله من الوحدة الأساسية',max_length=24,widget=forms.TextInput(attrs={'inputmode':'decimal','dir':'ltr'}))
    allow_decimal=forms.BooleanField(label='السماح بإدخال جزء من هذه الوحدة',required=False)
    active=forms.BooleanField(label='إتاحة الوحدة في الجرد والحركات',required=False)
    version=forms.IntegerField(widget=forms.HiddenInput,min_value=0)
