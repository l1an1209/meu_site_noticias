"""Faixa de manchetes em movimento do site público.

Sempre do próprio portal (manager com tenant), sem conteúdo exclusivo.
Urgentes das últimas HORAS_URGENTE horas vêm primeiro, com selo.
Cache curto por portal; limpar_cache_portal() invalida ao publicar.
"""
from datetime import timedelta

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from .models import Noticia
from .utils import cache_key_portal

LIMITE = 12
HORAS_URGENTE = 12
CACHE_SEGUNDOS = 60
CHAVE = 'faixa_noticias'


def _quando(data, agora):
    from django.utils.timesince import timesince
    if not data:
        return ''
    if (agora - data).total_seconds() < 60:
        return 'agora'
    return f'há {timesince(data, agora, depth=1)}'


def _montar(portal):
    agora = timezone.now()
    limite_urgente = agora - timedelta(hours=HORAS_URGENTE)
    base = (
        Noticia.all_objects.filter(portal=portal, exclusivo_assinantes=False, publicada=True)
        .select_related('categoria')
        .only('id', 'titulo', 'data_publicacao', 'urgente', 'categoria__nome')
    )
    urgentes = list(base.filter(urgente=True, data_publicacao__gte=limite_urgente).order_by('-data_publicacao')[:LIMITE])
    ids = {n.pk for n in urgentes}
    recentes = [n for n in base.order_by('-data_publicacao')[:LIMITE + len(ids)] if n.pk not in ids]
    itens = []
    for noticia in (urgentes + recentes)[:LIMITE]:
        itens.append({
            'id': noticia.pk,
            'titulo': noticia.titulo,
            'url': reverse('detalhe', args=[noticia.pk]),
            'urgente': noticia.pk in ids,
            'categoria': noticia.categoria.nome if noticia.categoria_id else '',
            'publicado': noticia.data_publicacao.isoformat() if noticia.data_publicacao else '',
            'quando': _quando(noticia.data_publicacao, agora),
        })
    return itens


def itens_faixa(portal):
    if portal is None or not getattr(portal, 'faixa_noticias', True):
        return []
    chave = cache_key_portal(CHAVE, portal)
    itens = cache.get(chave)
    if itens is None:
        itens = _montar(portal)
        cache.set(chave, itens, CACHE_SEGUNDOS)
    return itens
