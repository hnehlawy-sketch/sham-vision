from datetime import datetime, timezone
from decimal import Decimal
import re

TYPES = {'raw': 'مادة خام', 'finished': 'منتج جاهز', 'asset': 'أصول'}
SCALE = 10_000
MAX_Q = 10**13

class Rejected(Exception): pass

def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')

def amount(value, signed=False, optional=False):
    if optional and (value is None or value==''): return None
    if not isinstance(value,str) or not re.fullmatch(r'-?[0-9]{1,10}(\.[0-9]{1,4})?',value):
        raise Rejected('أدخل رقماً بما لا يزيد عن أربع خانات عشرية.')
    n = int(Decimal(value)*SCALE)
    if (n < 0 and not signed) or abs(n)>MAX_Q: raise Rejected('الكمية خارج النطاق المسموح.')
    return n

def display(value):
    if value is None: return None
    s = format(Decimal(value)/SCALE, 'f')
    return s.rstrip('0').rstrip('.') if '.' in s else s

def text(data,key,cap,required=True):
    v = data.get(key,'')
    if not isinstance(v,str): raise Rejected('قيمة نصية غير صالحة.')
    v = v.strip()
    if len(v)>cap or (required and not v) or any(ord(c)<32 for c in v): raise Rejected('راجع الحقول المطلوبة وطول النص.')
    return v
