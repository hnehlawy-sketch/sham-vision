from django.contrib.auth.models import Permission, Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from config.settings import MODE
from stock.models import Item
from stock import services

class Command(BaseCommand):
    help='Create local demo items and the Warehouse Editor/Viewer permission groups. Accounts must be created separately.'
    def add_arguments(self,p): p.add_argument('editor_username')
    @transaction.atomic
    def handle(self,*args,**o):
        from django.contrib.auth import get_user_model
        if MODE!='local' or Item.objects.exists(): raise CommandError('Seed only an empty local demo.')
        user=get_user_model().objects.filter(username=o['editor_username']).first()
        if not user: raise CommandError('Create the local demo login first.')
        view=Permission.objects.get(content_type__app_label='stock',codename='view_item'); operate=Permission.objects.get(content_type__app_label='stock',codename='operate_stock')
        editor,_=Group.objects.get_or_create(name='Warehouse Editor'); editor.permissions.set([view,operate]);user.groups.add(editor)
        reader,_=Group.objects.get_or_create(name='Warehouse Viewer');reader.permissions.set([view])
        for code,name,kind,unit,minimo,opening in [
          ('DEMO-A01','مثقاب ورشة','asset','قطعة','','2'),('DEMO-A02','دفاية ورشة','asset','قطعة','',''),('DEMO-A03','آلة قص تجريبية','asset','قطعة','','0'),
          ('DEMO-F01','لوحة عرض جاهزة','finished','قطعة','3','14'),('DEMO-R01','رول فينيل أبيض','raw','متر','12','42.5'),('DEMO-R02','لوح أكريليك شفاف','raw','لوح','5','3'),('DEMO-R03','لاصق تغليف','raw','متر','10','')]:
            row=services.create_item(user,dict(code=code,name=name,kind=kind,unit=unit,minimum=minimo))
            if opening!='': services.record(user,row.pk,'opening',dict(version=row.version,qty=opening,business_date=timezone.localdate(),note='جرد تجريبي'))
        self.stdout.write(self.style.SUCCESS('Demo inventory created.'))
