from django.contrib.sitemaps import Sitemap
from django.db.models import Count, Q
from django.urls import reverse

from .models import Categoria, Noticia


def noticias_indexaveis():
    """Publicadas, abertas e canônicas: cópias secundárias da rede ficam fora."""
    from plataforma.seo.meta import ids_nao_principais

    qs = Noticia.objects.filter(exclusivo_assinantes=False, publicada=True)
    fora = ids_nao_principais(qs)
    if fora:
        qs = qs.exclude(pk__in=fora)
    return qs


class NoticiaSitemap(Sitemap):
    changefreq = 'hourly'
    priority = 0.8
    limit = 5000

    def items(self):
        return noticias_indexaveis().order_by('-data_publicacao')[:5000]

    def lastmod(self, obj):
        return obj.atualizado_em or obj.data_publicacao

    def location(self, obj):
        return obj.get_absolute_url()


class CategoriaSitemap(Sitemap):
    changefreq = 'daily'
    priority = 0.6

    def items(self):
        # Categoria vazia é página fina: não vai para o Google.
        return (
            Categoria.objects.annotate(n=Count('noticias', filter=Q(noticias__publicada=True)))
            .filter(n__gt=0)
            .order_by('nome')
        )

    def location(self, obj):
        return f'/categoria/{obj.slug}/'


class PaginasSitemap(Sitemap):
    changefreq = 'daily'
    priority = 0.5

    def items(self):
        return ['index', 'contribuir', 'videos', 'parceria', 'experiencia']

    def location(self, item):
        return reverse(item)


class _SoDominioPrincipal(Sitemap):
    """Entradas que só existem no domínio principal: em portal cliente, lista vazia."""

    def get_urls(self, page=1, site=None, protocol=None):
        from plataforma.resolvers import resolve_portal_from_host

        if site is not None and resolve_portal_from_host(getattr(site, 'domain', '')) is not None:
            return []
        return super().get_urls(page=page, site=site, protocol=protocol)


class InstitucionalPortalSitemap(Sitemap):
    """Páginas institucionais de portal (sobre, contato, expediente...). Só em portal."""
    changefreq = 'monthly'
    priority = 0.4

    def get_urls(self, page=1, site=None, protocol=None):
        from plataforma.resolvers import resolve_portal_from_host

        if site is None or resolve_portal_from_host(getattr(site, 'domain', '')) is None:
            return []
        return super().get_urls(page=page, site=site, protocol=protocol)

    def items(self):
        return ['pagina_sobre', 'pagina_contato', 'portal_expediente',
                'portal_politica_editorial', 'pagina_privacidade', 'pagina_termos']

    def location(self, item):
        return reverse(item)


class BlogSitemap(_SoDominioPrincipal):
    changefreq = 'weekly'
    priority = 0.7

    def items(self):
        from plataforma.blog import artigos_publicados
        return artigos_publicados()

    def lastmod(self, obj):
        return obj.data_modificacao

    def location(self, obj):
        return obj.url


class InstitucionalSitemap(_SoDominioPrincipal):
    changefreq = 'weekly'
    priority = 0.5

    def items(self):
        from plataforma.blog import TEMAS
        return ['blog_index', 'pagina_sobre', 'pagina_vendas', 'pagina_contato',
                'pagina_privacidade', 'pagina_termos'] + [('blog_tema', t.slug) for t in TEMAS]

    def location(self, item):
        if isinstance(item, tuple):
            return reverse(item[0], args=[item[1]])
        return reverse(item)


sitemaps = {
    'noticias': NoticiaSitemap,
    'categorias': CategoriaSitemap,
    'paginas': PaginasSitemap,
    'blog': BlogSitemap,
    'institucional': InstitucionalSitemap,
    'institucional_portal': InstitucionalPortalSitemap,
}
