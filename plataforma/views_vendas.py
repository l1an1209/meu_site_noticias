from django.http import Http404
from django.views import View
from django.views.generic import DetailView, TemplateView

from plataforma.models import Plano
from plataforma.resolvers import resolve_portal_from_host
from plataforma.views_analytics import CommercialAnalyticsMixin


class PaginaVendasView(CommercialAnalyticsMixin, TemplateView):
    template_name = 'plataforma/vendas.html'
    analytics_tipo = 'view_plans'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(contexto_vitrine())
        return ctx


def contexto_vitrine():
    """Contexto comercial comum (home e /comece/). Tudo vem do banco."""
    from plataforma.recursos import CATALOGO
    from plataforma.services.vitrine import (
        montar_vitrine, numeros_da_plataforma, oferta_gratuita, planos_pagos_da_vitrine,
    )
    from plataforma.temas import TEMAS

    vitrine = montar_vitrine()
    gratuito = oferta_gratuita()
    return {
        'is_sales_page': True,
        'product_name': 'PortalUP',
        'vitrine': vitrine,
        'oferta_gratuita': gratuito,
        # Nomes antigos mantidos para templates existentes.
        'plano_gratuito': gratuito,
        'planos_venda': planos_pagos_da_vitrine(),
        'planos_vitrine': [item['plano'] for item in vitrine['itens']],
        'catalogo_recursos': CATALOGO,
        'temas': TEMAS,
        'temas_livres': [t.nome for t in TEMAS if not t.premium],
        'temas_premium': [t.nome for t in TEMAS if t.premium],
        'plano_temas_premium': (vitrine['minimos'].get('temas_premium').nome if vitrine['minimos'].get('temas_premium') else ''),
        'numeros': numeros_da_plataforma(),
    }


class PaginaHomeSaaSView(CommercialAnalyticsMixin, TemplateView):
    """Landing comercial da plataforma. Não é o jornal de um tenant."""

    template_name = 'plataforma/home.html'
    analytics_tipo = 'view_home'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(contexto_vitrine())
        ctx['manchetes_rede'] = manchetes_da_rede_em_cache()
        return ctx


def manchetes_da_rede_em_cache():
    """Manchetes reais da rede para a home (cache curto: a página é pública)."""
    from django.core.cache import cache
    from plataforma.services.vitrine import manchetes_da_rede

    chave = 'vitrine:manchetes_da_rede:v1'
    itens = cache.get(chave)
    if itens is None:
        try:
            itens = manchetes_da_rede(limite=4)
        except Exception:  # a vitrine nunca cai por causa desse bloco
            itens = []
        cache.set(chave, itens, 120)
    return itens


def _subdominio_sem_portal(request):
    """URL do domínio principal quando o host é {algo}.TENANT_BASE_DOMAIN sem portal."""
    from django.conf import settings
    from plataforma.resolvers import PLATFORM_LABELS, _host_only, is_local_or_platform_host

    host = _host_only(request.get_host())
    base = (getattr(settings, 'TENANT_BASE_DOMAIN', '') or '').lower()
    if not base or not host.endswith('.' + base) or is_local_or_platform_host(host):
        return ''
    if host.split('.')[0] in PLATFORM_LABELS:
        return ''
    return f'https://{base}/'


class HomePublicaView(View):
    """`/` no host da plataforma = landing SaaS. `/` no host do cliente = portal."""

    def dispatch(self, request, *args, **kwargs):
        if resolve_portal_from_host(request.get_host()) is None:
            destino = _subdominio_sem_portal(request)
            if destino:
                # Subdomínio sem portal não pode servir a landing com 200 (cópia do domínio
                # principal para o Google). 302: o portal pode ser criado depois.
                from django.shortcuts import redirect
                return redirect(destino)
            return PaginaHomeSaaSView.as_view()(request, *args, **kwargs)
        from noticias.views import NoticiaListView
        return NoticiaListView.as_view()(request, *args, **kwargs)


class PaginaCheckoutPlanoView(CommercialAnalyticsMixin, DetailView):
    """Passo de contratação de um plano específico, antes do checkout Kiwify."""

    template_name = 'plataforma/checkout_plano.html'
    analytics_tipo = 'initiate_checkout'
    context_object_name = 'plano'
    slug_field = 'codigo'
    slug_url_kwarg = 'codigo'

    def get_queryset(self):
        # Só planos pagos à venda. Um plano oculto da vitrine não abre contratação.
        return Plano.objects.filter(ativo=True, exibir_na_vitrine=True).exclude(preco_mensal=0)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['is_sales_page'] = True
        ctx['cta_plano'] = f'Assinar o {self.object.nome}'
        from plataforma.services.vitrine import contexto_contratacao
        ctx.update(contexto_contratacao(self.object))
        return ctx


class PaginaInstitucionalView(CommercialAnalyticsMixin, TemplateView):
    """Páginas legais do SaaS no host da plataforma.

    Em host de portal, a mesma URL serve a página institucional do próprio portal
    (noticias.views_institucional), nunca a da plataforma."""
    slug_portal = ''

    def dispatch(self, request, *args, **kwargs):
        if resolve_portal_from_host(request.get_host()) is not None:
            from noticias.views_institucional import portal_institucional
            if not self.slug_portal:
                raise Http404()
            return portal_institucional(request, self.slug_portal)
        return super().dispatch(request, *args, **kwargs)


class PaginaPrivacidadeView(PaginaInstitucionalView):
    template_name = 'plataforma/privacidade.html'
    slug_portal = 'privacidade'


class PaginaTermosView(PaginaInstitucionalView):
    template_name = 'plataforma/termos.html'
    slug_portal = 'termos'


class PaginaContatoView(PaginaInstitucionalView):
    template_name = 'plataforma/contato.html'
    slug_portal = 'contato'
