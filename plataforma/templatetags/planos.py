from django import template

from plataforma.recursos import recursos_do_plano
from plataforma.services.meu_plano import formatar_armazenamento

register = template.Library()


@register.filter
def armazenamento(mb):
    """1024 -> '1 GB'; 500 -> '500 MB'."""
    try:
        return formatar_armazenamento(int(mb))
    except (TypeError, ValueError):
        return '—'


@register.simple_tag
def tem_no_plano(plano, codigo):
    return codigo in recursos_do_plano(plano)
