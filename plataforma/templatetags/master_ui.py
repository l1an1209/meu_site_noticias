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
def paginas_elididas(page_obj):
    """Números de página com reticências: 1 … 4 5 [6] 7 8 … 20."""
    try:
        return list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=2, on_ends=1))
    except Exception:
        return []


@register.filter
def iniciais(nome):
    """'Portal Mato Grosso' -> 'MG' (ignora palavras genéricas)."""
    ignorar = {'portal', 'noticias', 'notícias', 'de', 'do', 'da', 'dos', 'das', 'e', 'jornal'}
    palavras = [p for p in str(nome or '').replace('-', ' ').split() if p.lower() not in ignorar]
    if not palavras:
        palavras = str(nome or '?').split() or ['?']
    if len(palavras) == 1:
        return palavras[0][:2].upper()
    return (palavras[0][0] + palavras[1][0]).upper()


@register.filter
def tom(valor, n=8):
    """Índice de cor estável (0..n-1) para avatares."""
    try:
        return int(valor) % int(n)
    except (TypeError, ValueError):
        return sum(map(ord, str(valor))) % int(n)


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
