"""Utilitários de apresentação do painel Master (só formatação, sem regra de negócio)."""
from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def brl(valor):
    """1234.5 -> 'R$ 1.234,50'. Valor ausente vira 'R$ 0,00'."""
    try:
        v = Decimal(str(valor if valor not in (None, '') else 0))
    except (InvalidOperation, TypeError, ValueError):
        return '—'
    sinal = '-' if v < 0 else ''
    inteiro, _, centavos = f'{abs(v):.2f}'.partition('.')
    grupos = []
    while len(inteiro) > 3:
        grupos.insert(0, inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.insert(0, inteiro)
    return f'{sinal}R$ {".".join(grupos)},{centavos}'


@register.filter
def milhar(valor):
    try:
        return f'{int(valor):,}'.replace(',', '.')
    except (TypeError, ValueError):
        return valor


@register.filter
def pct_de(parte, total):
    try:
        return round(int(parte) / int(total) * 100) if int(total) else 0
    except (TypeError, ValueError, ZeroDivisionError):
        return 0


@register.inclusion_tag('plataforma/master/_delta.html')
def delta(comp, sufixo=''):
    """Selo de variação vs período anterior a partir de {'atual','anterior','variacao'}."""
    comp = comp or {}
    return {'v': comp.get('variacao'), 'atual': comp.get('atual', 0), 'anterior': comp.get('anterior', 0), 'sufixo': sufixo}
