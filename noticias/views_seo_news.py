"""News Sitemap (Google News) de cada portal: notícias das últimas 48 horas.

Segue o formato oficial (xmlns:news). Só entram notícias publicadas, abertas e canônicas.
Atualiza sozinho: é gerado na hora a partir do banco, com cache curto.
"""
from datetime import timedelta
from xml.sax.saxutils import escape

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from django.views import View
from django.views.decorators.cache import cache_control

from plataforma.urls_portal import url_publica_portal_para_request

JANELA_HORAS = 48
LIMITE_NEWS = 1000


class NewsSitemapView(View):
    @classmethod
    def as_view(cls, **kw):
        return cache_control(max_age=300, public=True)(super().as_view(**kw))

    def get(self, request):
        from .sitemaps import noticias_indexaveis

        portal = getattr(request, 'portal', None)
        linhas = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">',
        ]
        if portal is not None and not getattr(request, 'portal_from_compat_fallback', False):
            base = (url_publica_portal_para_request(request, portal) or request.build_absolute_uri('/')).rstrip('/')
            nome = getattr(settings, 'SEO_NOME_PUBLICACAO', '') or portal.nome
            limite = timezone.now() - timedelta(hours=JANELA_HORAS)
            itens = (
                noticias_indexaveis()
                .filter(data_publicacao__gte=limite)
                .order_by('-data_publicacao')[:LIMITE_NEWS]
            )
            for n in itens:
                linhas.append(
                    '<url><loc>{loc}</loc><news:news><news:publication>'
                    '<news:name>{nome}</news:name><news:language>pt</news:language>'
                    '</news:publication><news:publication_date>{data}</news:publication_date>'
                    '<news:title>{titulo}</news:title></news:news><lastmod>{mod}</lastmod></url>'.format(
                        loc=escape(base + n.get_absolute_url()),
                        nome=escape(nome),
                        data=timezone.localtime(n.data_publicacao).isoformat(timespec='seconds'),
                        titulo=escape(n.titulo),
                        mod=timezone.localtime(n.atualizado_em or n.data_publicacao).isoformat(timespec='seconds'),
                    )
                )
        linhas.append('</urlset>')
        return HttpResponse('\n'.join(linhas), content_type='application/xml; charset=utf-8')
