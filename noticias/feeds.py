"""Feed RSS 2.0 de cada portal (/feed/): últimas notícias abertas e canônicas.

Alimenta leitores de feed, agregadores e o Google News/Discover via descoberta
automática (<link rel="alternate">)."""
from django.contrib.syndication.views import Feed
from django.utils.feedgenerator import Rss201rev2Feed

from .sitemaps import noticias_indexaveis


class _FeedComImagem(Rss201rev2Feed):
    def add_item_elements(self, handler, item):
        super().add_item_elements(handler, item)
        imagem = item.get('imagem')
        if imagem:
            handler.addQuickElement('enclosure', '', {'url': imagem, 'type': 'image/jpeg', 'length': '0'})


class UltimasNoticiasFeed(Feed):
    feed_type = _FeedComImagem
    limite = 30

    def get_object(self, request, *args, **kwargs):
        return getattr(request, 'portal', None)

    def title(self, portal):
        return portal.nome if portal else 'Notícias'

    def link(self, portal):
        return '/'

    def description(self, portal):
        return (portal.seo_description_efetivo if portal else '') or 'Últimas notícias.'

    def feed_url(self, portal):
        return '/feed/'

    def items(self, portal):
        return (
            noticias_indexaveis()
            .select_related('categoria')
            .order_by('-data_publicacao')[:self.limite]
        )

    def item_title(self, item):
        return item.titulo

    def item_description(self, item):
        return getattr(item, 'resumo_curto', '') or ''

    def item_link(self, item):
        return item.get_absolute_url()

    def item_pubdate(self, item):
        return item.data_publicacao

    def item_updateddate(self, item):
        return item.atualizado_em or item.data_publicacao

    def item_categories(self, item):
        return [item.categoria.nome] if item.categoria_id else []

    def item_guid(self, item):
        return item.get_absolute_url()

    def item_extra_kwargs(self, item):
        try:
            imagem = item.imagem.url if item.imagem else ''
        except Exception:
            imagem = ''
        if imagem.startswith('/'):
            imagem = ''
        return {'imagem': imagem}
