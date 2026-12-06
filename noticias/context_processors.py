from django.core.cache import cache
from django.db.models import Count, Q

from plataforma.identity import identidade_do_portal, identidade_vazia
from plataforma.resolvers import resolve_portal_from_host

from .models import Categoria, Contribuicao, Noticia
from .utils import cache_key_portal


def _conta_adsense():
    """'ca-pub-…' da rede para a meta google-adsense-account (verificação do site pelo AdSense)."""
    try:
        from plataforma.services.publicidade import configuracao_monetizacao, publisher_ads_txt
        pub = publisher_ads_txt(configuracao_monetizacao().publisher_id)
    except Exception:
        return ''
    return 'ca-' + pub if pub else ''


def site_context(request):
    portal = getattr(request, 'portal', None)
    pwa_disponivel = resolve_portal_from_host(request.get_host()) is not None
    from django.conf import settings
    extra = {
        'envios_pendentes': 0,
        'user_is_assinante': False,
        'is_platform_master': getattr(request, 'is_platform_master', False),
        'nav_categorias': [],
        'pwa_disponivel': pwa_disponivel,
        # Ativados só por variável de ambiente (nada é simulado).
        'seo_ga4_id': getattr(settings, 'GA4_MEASUREMENT_ID', ''),
        'seo_google_verificacao': getattr(settings, 'GOOGLE_SITE_VERIFICATION', ''),
        'seo_base_canonica': '',
        'seo_adsense_conta': _conta_adsense(),
    }
    if portal is None:
        data = identidade_vazia()
        data.update(extra)
        return data

    data = identidade_do_portal(portal, request)
    data.update({k: extra[k] for k in ('seo_ga4_id', 'seo_google_verificacao', 'seo_adsense_conta')})
    if not getattr(request, 'portal_from_compat_fallback', False):
        from plataforma.urls_portal import url_publica_portal_para_request
        data['seo_base_canonica'] = url_publica_portal_para_request(request, portal).rstrip('/')
    nav_key = cache_key_portal('nav_categorias', portal)
    categorias = cache.get(nav_key)
    if categorias is None:
        # Editoria sem notícia publicada não entra no menu (página vazia pesa contra o portal).
        categorias = list(
            Categoria.objects.annotate(num_noticias=Count('noticias', filter=Q(noticias__publicada=True)))
            .filter(num_noticias__gt=0).order_by('nome')[:12]
        )
        cache.set(nav_key, categorias, 300)

    video_key = cache_key_portal('tem_video', portal)
    tem_video = cache.get(video_key)
    if tem_video is None:
        # Mesmo critério da página /videos/.
        tem_video = Noticia.objects.filter(publicada=True).exclude(video='').exclude(video__isnull=True).exists()
        cache.set(video_key, tem_video, 300)

    pendentes = 0
    is_assinante = False
    if request.user.is_authenticated:
        perfil = getattr(request.user, 'perfil', None)
        is_assinante = bool(perfil and perfil.is_assinante)
        if request.is_platform_master or getattr(request, 'membership', None):
            is_assinante = True
    if request.is_platform_master or (
        getattr(request, 'membership', None)
        and request.membership.papel in ('admin', 'moderador')
    ):
        pendentes = Contribuicao.objects.filter(status='pendente').count()

    data.update({
        'nav_categorias': categorias,
        'portal_tem_video': tem_video,
        'envios_pendentes': pendentes,
        'user_is_assinante': is_assinante,
        'is_platform_master': getattr(request, 'is_platform_master', False),
        'pwa_disponivel': pwa_disponivel,
    })
    return data
