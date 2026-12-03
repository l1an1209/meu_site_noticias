"""Páginas institucionais de cada portal (Sobre, Contato, Expediente, Política editorial,
Privacidade e Termos). Sinais de confiança que o Google News, o Discover e o AdSense
esperam de um veículo de notícias; o texto usa só dados reais do portal."""
from django.http import Http404
from django.shortcuts import render
from django.views import View

PAGINAS = {
    'sobre': ('Sobre', 'Quem somos, o que cobrimos e como trabalhamos.'),
    'contato': ('Contato', 'Fale com a redação: sugestões de pauta, correções e anúncios.'),
    'expediente': ('Expediente', 'Identificação do veículo e da redação.'),
    'politica-editorial': ('Política editorial', 'Princípios de apuração, fontes, correções e publicidade.'),
    'privacidade': ('Política de privacidade', 'Como tratamos dados, cookies e anúncios neste portal.'),
    'termos': ('Termos de uso', 'Regras de uso do portal, dos comentários e do conteúdo.'),
}


def portal_institucional(request, slug):
    """Renderiza a página institucional do portal que está sendo acessado."""
    if slug not in PAGINAS or getattr(request, 'portal', None) is None:
        raise Http404()
    titulo, resumo = PAGINAS[slug]
    nome = request.portal.nome
    return render(request, 'noticias/institucional.html', {
        'pagina': slug,
        'pagina_titulo': titulo,
        'pagina_resumo': resumo,
        'pagina_seo_titulo': f'{titulo} — {nome}',
        'paginas_institucionais': [(s, PAGINAS[s][0]) for s in PAGINAS],
    })


class InstitucionalPortalView(View):
    slug = ''

    def get(self, request, *args, **kwargs):
        return portal_institucional(request, self.slug)
