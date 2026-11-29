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


sitemaps = {
    'noticias': NoticiaSitemap,
    'categorias': CategoriaSitemap,
    'paginas': PaginasSitemap,
}
