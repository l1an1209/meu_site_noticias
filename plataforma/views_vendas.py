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
        ctx['planos_venda'] = Plano.objects.filter(ativo=True).exclude(preco_mensal=0)
        ctx['plano_gratuito'] = Plano.objects.filter(ativo=True, codigo='gratuito').first()
        ctx['is_sales_page'] = True
        from plataforma.recursos import CATALOGO
        from plataforma.services.vitrine import montar_vitrine
        from plataforma.temas import TEMAS
        ctx['catalogo_recursos'] = CATALOGO
        ctx['vitrine'] = montar_vitrine()
        ctx['temas_livres'] = [t.nome for t in TEMAS if not t.premium]
        ctx['temas_premium'] = [t.nome for t in TEMAS if t.premium]
        return ctx


class PaginaHomeSaaSView(CommercialAnalyticsMixin, TemplateView):
    """Landing comercial da plataforma. Não é o jornal de um tenant."""

    template_name = 'plataforma/home.html'
    analytics_tipo = 'view_home'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['is_sales_page'] = True
        ctx['product_name'] = 'PortalUP'
        ctx['planos_venda'] = Plano.objects.filter(ativo=True).exclude(preco_mensal=0)
        ctx['plano_gratuito'] = Plano.objects.filter(ativo=True, codigo='gratuito').first()
        from plataforma.recursos import CATALOGO, plano_minimo_com
        from plataforma.temas import TEMAS
        ctx['catalogo_recursos'] = CATALOGO
        ctx['temas'] = TEMAS
        plano_temas = plano_minimo_com('temas_premium')
        ctx['plano_temas_premium'] = plano_temas.nome if plano_temas else ''
        ctx['planos_vitrine'] = ([ctx['plano_gratuito']] if ctx['plano_gratuito'] else []) + list(ctx['planos_venda'])
        recursos = []
        for recurso in CATALOGO:
            if recurso.codigo == 'suporte_prioritario':
                continue
            minimo = plano_minimo_com(recurso.codigo)
            recursos.append({'recurso': recurso, 'plano': minimo.nome if minimo else ''})
        ctx['recursos_vitrine'] = recursos
        return ctx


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
        return Plano.objects.filter(ativo=True).exclude(preco_mensal=0)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['is_sales_page'] = True
        ctx['cta_plano'] = f'Começar com o {self.object.nome}'
        from plataforma.services.vitrine import contexto_contratacao
        ctx.update(contexto_contratacao(self.object))
        return ctx


class PaginaInstitucionalView(CommercialAnalyticsMixin, TemplateView):
    """Páginas legais do SaaS. Somente no host da plataforma."""

    def dispatch(self, request, *args, **kwargs):
        if resolve_portal_from_host(request.get_host()) is not None:
            raise Http404()
        return super().dispatch(request, *args, **kwargs)


class PaginaPrivacidadeView(PaginaInstitucionalView):
    template_name = 'plataforma/privacidade.html'


class PaginaTermosView(PaginaInstitucionalView):
    template_name = 'plataforma/termos.html'


class PaginaContatoView(PaginaInstitucionalView):
    template_name = 'plataforma/contato.html'
