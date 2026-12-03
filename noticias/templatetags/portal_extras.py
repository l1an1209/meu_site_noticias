from django import template
from django.core.cache import cache
from django.conf import settings
from ..models import Anuncio
from ..utils import cache_key_portal
from plataforma.html_seguro import sanitizar_codigo_anuncio

register = template.Library()


@register.filter
def anuncio_seguro(valor):
    """HTML de anúncio sanitizado na saída (o original continua no banco)."""
    return sanitizar_codigo_anuncio(valor)


@register.simple_tag(takes_context=True)
def query_string(context, page=None, **kwargs):
    request = context['request']
    params = request.GET.copy()
    if page is not None:
        if page == 1:
            params.pop('page', None)
        else:
            params['page'] = page
    for key, value in kwargs.items():
        if value in (None, '', 0, '0'):
            params.pop(key, None)
        else:
            params[key] = value
    encoded = params.urlencode()
    return f'?{encoded}' if encoded else '?'


@register.inclusion_tag('noticias/partials/ad_slot.html', takes_context=True)
def ad_slot(context, slot):
    request = context.get('request')
    portal = getattr(request, 'portal', None) if request else None
    from plataforma.services.campanha import campanha_ativa, registrar_impressao, slot_liberado
    if portal is not None and not slot_liberado(portal, slot):
        return {'anuncio': None, 'slot': slot, 'rede': None, 'campanha': None}
    # Anúncio e campanha do próprio portal são recurso de plano. A rede segue o Master.
    from plataforma.recursos import tem_recurso
    propria = portal is not None and tem_recurso(portal, 'publicidade_propria')
    campanha = campanha_ativa(portal, slot) if propria else None
    if campanha is not None:
        registrar_impressao(request, campanha)
        return {'anuncio': None, 'slot': slot, 'rede': None, 'campanha': campanha}
    anuncio = None
    if propria:
        cache_key = cache_key_portal(f'anuncio_{slot}', portal)
        anuncio = cache.get(cache_key)
        if anuncio is None:
            try:
                anuncio = Anuncio.objects.get(slot=slot)
            except Anuncio.DoesNotExist:
                anuncio = None
            cache.set(cache_key, anuncio, 120)
    rede = context.get('rede_publicidade') or {}
    posicoes = rede.get('posicoes') or []
    if rede.get('exibir') and slot in posicoes:
        return {
            'anuncio': None,
            'slot': slot,
            'rede': rede,
            'campanha': None,
        }
    return {'anuncio': anuncio, 'slot': slot, 'rede': None, 'campanha': None}


@register.inclusion_tag('noticias/partials/faixa_noticias.html', takes_context=True)
def faixa_noticias(context):
    from noticias.faixa import itens_faixa
    request = context.get('request')
    portal = getattr(request, 'portal', None) if request else None
    if portal is None or getattr(request, 'portal_from_compat_fallback', False):
        return {'itens': []}
    return {'itens': itens_faixa(portal)}


@register.filter
def cor_ed(slug):
    """Índice 1-8 estável por editoria (mesma editoria, mesma cor em todo o portal)."""
    return (sum(ord(c) for c in str(slug or '')) % 8) + 1


@register.filter
def ha_quanto(data):
    """'há 5 minutos', 'há 2 horas', 'há 3 dias'. Uma unidade só, como nos portais."""
    from django.utils import timezone
    from django.utils.timesince import timesince

    if not data:
        return ''
    if (timezone.now() - data).total_seconds() < 60:
        return 'agora'
    return f'há {timesince(data, depth=1)}'


@register.simple_tag
def noticia_capa(noticia):
    """URL da capa: foto real, galeria ou imagem editorial de fallback."""
    if noticia.imagem:
        return noticia.imagem.url
    fotos = getattr(noticia, '_prefetched_objects_cache', {}).get('fotos')
    if fotos:
        primeira = next((f for f in fotos if f.imagem), None)
        if primeira:
            return primeira.imagem.url
    else:
        primeira = noticia.fotos.first()
        if primeira and primeira.imagem:
            return primeira.imagem.url
    slug = ''
    if noticia.categoria and noticia.categoria.slug:
        slug = noticia.categoria.slug.lower()
    for key, url in _placeholder_map().items():
        if key in slug:
            return url
    return _placeholder_map()['default']


@register.filter
def blocos_pequenos(blocos):
    """Editorias com menos de 3 notícias: viram uma grade única na capa."""
    return [b for b in (blocos or []) if 0 < len(b.get('noticias') or []) < 3]


@register.simple_tag
def capa_real(noticia):
    """URL da foto da própria notícia (capa ou galeria); '' quando não há foto.

    O layout de jornal mostra um bloco com a marca do portal no lugar de foto
    de banco de imagens, que costumava não ter relação com o fato noticiado.
    """
    if noticia.imagem:
        return noticia.imagem.url
    fotos = getattr(noticia, '_prefetched_objects_cache', {}).get('fotos')
    if fotos is None:
        fotos = noticia.fotos.all()[:1]
    primeira = next((f for f in fotos if f.imagem), None)
    return primeira.imagem.url if primeira else ''


def _placeholder_map():
    return {
        'default': getattr(
            settings, 'PLACEHOLDER_DEFAULT',
            'https://images.unsplash.com/photo-1504711434969-e33886168f5c?w=900&q=80',
        ),
        'polic': 'https://images.unsplash.com/photo-1558618666-fcd25c85cd64?w=900&q=80',
        # As fotos antigas de 'polit' e 'ajuda' saíram do ar (404): usam a padrão.
        'polit': 'https://images.unsplash.com/photo-1504711434969-e33886168f5c?w=900&q=80',
        'tecno': 'https://images.unsplash.com/photo-1519389950473-47ba0277781c?w=900&q=80',
        'social': 'https://images.unsplash.com/photo-1529156069898-49953e39b3ac?w=900&q=80',
        'ajuda': 'https://images.unsplash.com/photo-1504711434969-e33886168f5c?w=900&q=80',
        'esport': 'https://images.unsplash.com/photo-1461896836934-ffe607ba8211?w=900&q=80',
        'cidade': 'https://images.unsplash.com/photo-1449824913935-59a10b8d2000?w=900&q=80',
    }
