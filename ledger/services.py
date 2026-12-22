from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
import re
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone
from .models import Account, Journal, Period, Posting

POST_PERMISSION='ledger.post_manual_journal'
CURRENCIES={'SYP','USD','EUR'}  # Demo only; not a configured company policy.

def assert_permission(actor):
    if not actor.has_perm(POST_PERMISSION): raise PermissionDenied

def checked_amount(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{1,14}(\.[0-9]{1,2})?',value): raise ValidationError('Invalid posted amount.')
    try: qty=Decimal(value)
    except InvalidOperation as ex: raise ValidationError('Invalid posted amount.') from ex
    if qty<=0: raise ValidationError('Posted amounts must be positive.')
    return qty

@transaction.atomic
def post_journal(actor,day,reference,summary,lines,*,reversal_of=None):
    assert_permission(actor)
    if type(day) is not date or day>timezone.localdate(): raise ValidationError('Invalid accounting date.')
    if not isinstance(reference,str) or not re.fullmatch('[A-Z0-9][A-Z0-9_./-]{0,79}',reference): raise ValidationError('Invalid journal reference.')
    if not isinstance(summary,str) or not 1<=len(summary.strip())<=240: raise ValidationError('A journal description is required.')
    if not 2<=len(lines)<=100: raise ValidationError('A journal needs between 2 and 100 lines.')
    period=Period.objects.select_for_update().filter(year=day.year,month=day.month).first()
    if not period or period.closed: raise ValidationError('This period is not open for posting.')
    codes={line[0] for line in lines}
    if len(codes)<2: raise ValidationError('Use at least two distinct accounts.')
    accounts={a.code:a for a in Account.objects.select_for_update().filter(code__in=codes).order_by('pk')}
    balance=defaultdict(Decimal); entries=[]
    for account,side,value,currency in lines:
        resolved=accounts.get(account)
        if not resolved or (not reversal_of and (not resolved.active or not resolved.posting_enabled)): raise ValidationError('One of the accounts cannot receive postings.')
        if side not in Posting.Side.values or currency not in CURRENCIES: raise ValidationError('Invalid posting side or demo currency.')
        qty=checked_amount(value)
        balance[currency]+=qty if side=='D' else -qty
        entries.append(Posting(account=resolved,side=side,amount=qty,currency=currency))
    if any(balance.values()): raise ValidationError('Debits and credits must balance separately in each currency.')
    try:
        with transaction.atomic():
            journal=Journal.objects.create(period=period,business_date=day,reference=reference,summary=summary.strip(),actor=actor,reversal_of=reversal_of)
    except IntegrityError as e: raise ValidationError('This journal reference or reversal already exists.') from e
    for line in entries: line.journal=journal
    Posting.objects.bulk_create(entries)
    return journal

@transaction.atomic
def reverse_journal(actor,journal_id,day,reference,reason):
    assert_permission(actor)
    previous=Journal.objects.select_for_update().get(pk=journal_id)
    if previous.reversal_of_id or hasattr(previous,'reversal') or day<previous.business_date:
        raise ValidationError('This journal cannot be reversed for that date.')
    lines=[(p.account.code,'C' if p.side=='D' else 'D',format(p.amount,'f'),p.currency) for p in previous.lines.select_related('account')]
    return post_journal(actor,day,reference,reason,lines,reversal_of=previous)

def trial_balance(actor,through):
    if not actor.has_perm('ledger.view_journal'): raise PermissionDenied
    return Posting.objects.filter(journal__business_date__lte=through).values('account__code','account__name','currency','side').annotate(total=Sum('amount')).order_by('currency','account__code','side')
