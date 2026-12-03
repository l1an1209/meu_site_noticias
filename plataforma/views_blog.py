"""Blog editorial do domínio principal. Nunca é servido dentro de um portal cliente."""
import json

from django.http import Http404
from django.utils.safestring import mark_safe
from django.views.generic import TemplateView

from plataforma import blog
from plataforma.views_vendas import PaginaInstitucionalView


def _json_ld(dados):
    # `</` escapado: o JSON vai dentro de <script>.
    return mark_safe(json.dumps(dados, ensure_ascii=False).replace('</', '<\\/'))


def _organizacao(base):
    return {
        '@type': 'Organization',
        'name': 'PortalUP',
        'url': base + '/',
    }


class BlogIndexView(PaginaInstitucionalView):
    template_name = 'plataforma/blog/index.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        slug_tema = self.kwargs.get('tema')
        tema = None
        if slug_tema:
            tema = blog.TEMAS_POR_SLUG.get(slug_tema)
            if tema is None:
                raise Http404()
        artigos = blog.artigos_publicados(tema.slug if tema else None)
        base = self.request.build_absolute_uri('/').rstrip('/')
        ctx.update({
            'na_blog': True,
            'tema_atual': tema,
            'temas': blog.temas_com_contagem(),
            'artigos': artigos,
            'destaques': [] if tema else [a for a in artigos if a.destaque][:3],
            'total_artigos': len(blog.ARTIGOS),
            'canonical': base + (f'/blog/tema/{tema.slug}/' if tema else '/blog/'),
            'json_ld': _json_ld({
                '@context': 'https://schema.org',
                '@type': 'Blog',
                'name': 'Blog PortalUP' + (f' — {tema.nome}' if tema else ''),
                'url': base + (f'/blog/tema/{tema.slug}/' if tema else '/blog/'),
                'publisher': _organizacao(base),
                'inLanguage': 'pt-BR',
            }),
        })
        return ctx


class BlogArtigoView(PaginaInstitucionalView):
    template_name = 'plataforma/blog/artigo.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        art = blog.artigo(self.kwargs['slug'])
        if art is None:
            raise Http404()
        corpo = blog.corpo_do_artigo(art.slug)
        base = self.request.build_absolute_uri('/').rstrip('/')
        url = base + art.url
        ctx.update({
            'na_blog': True,
            'artigo': art,
            'tema': art.tema_obj,
            'corpo_html': mark_safe(corpo['html']),
            'sumario': corpo['sumario'],
            'relacionados': blog.relacionados(art),
            'canonical': url,
            'json_ld': _json_ld({
                '@context': 'https://schema.org',
                '@graph': [
                    {
                        '@type': 'BlogPosting',
                        'headline': art.titulo,
                        'description': art.resumo,
                        'mainEntityOfPage': url,
                        'url': url,
                        'datePublished': art.publicado.isoformat(),
                        'dateModified': art.data_modificacao.isoformat(),
                        'inLanguage': 'pt-BR',
                        'wordCount': corpo['palavras'],
                        'articleSection': art.tema_obj.nome,
                        'author': {'@type': 'Organization', 'name': art.autoria, 'url': base + '/sobre/'},
                        'publisher': _organizacao(base),
                    },
                    {
                        '@type': 'BreadcrumbList',
                        'itemListElement': [
                            {'@type': 'ListItem', 'position': 1, 'name': 'Início', 'item': base + '/'},
                            {'@type': 'ListItem', 'position': 2, 'name': 'Blog', 'item': base + '/blog/'},
                            {'@type': 'ListItem', 'position': 3, 'name': art.tema_obj.nome,
                             'item': base + f'/blog/tema/{art.tema}/'},
                            {'@type': 'ListItem', 'position': 4, 'name': art.titulo, 'item': url},
                        ],
                    },
                ],
            }),
        })
        return ctx


class PaginaSobreView(PaginaInstitucionalView):
    template_name = 'plataforma/sobre.html'
    slug_portal = 'sobre'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['artigos_recentes'] = blog.artigos_publicados()[:3]
        return ctx
