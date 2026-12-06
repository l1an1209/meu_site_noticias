"""Blog editorial do PortalUP (domínio principal, /blog/).

Conteúdo em arquivo, versionado no git: nenhum modelo, nenhuma migração.
Cada artigo = uma entrada em ARTIGOS + o corpo em
`plataforma/templates/plataforma/blog/artigos/<slug>.html` (HTML simples:
h2, h3, p, ul, ol, blockquote). Para publicar um artigo novo basta criar o
arquivo do corpo e acrescentar a entrada aqui.
"""
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.utils.text import slugify

from plataforma.blog_imagens import IMAGENS

AUTORIA = 'Redação PortalUP'
PALAVRAS_POR_MINUTO = 200


@dataclass(frozen=True)
class Tema:
    slug: str
    nome: str
    descricao: str
    icone: str  # nome do ícone Lucide
    cor: str    # acento da capa tipográfica


TEMAS = (
    Tema('guias', 'Guias', 'Passo a passo para criar, organizar e fazer crescer um portal de notícias.', 'compass', '#0f766e'),
    Tema('seo', 'SEO para notícias', 'Como portais de notícias são encontrados no Google, no Google Notícias e no Discover.', 'search', '#1d4ed8'),
    Tema('jornalismo', 'Jornalismo digital', 'Apuração, ética, linguagem e tendências do jornalismo feito para a internet.', 'newspaper', '#b45309'),
    Tema('monetizacao', 'Monetização', 'Publicidade, AdSense, anunciantes locais e outras formas de sustentar uma redação.', 'wallet', '#7c3aed'),
    Tema('gestao', 'Gestão de redação', 'Rotina, métricas, legislação e organização de equipes pequenas.', 'layout-list', '#be123c'),
    Tema('bastidores', 'Bastidores', 'Como o PortalUP é construído e o que aprendemos no caminho.', 'wrench', '#0f172a'),
)
TEMAS_POR_SLUG = {t.slug: t for t in TEMAS}


@dataclass(frozen=True)
class Artigo:
    slug: str
    titulo: str
    resumo: str
    tema: str
    publicado: date
    atualizado: date | None = None
    destaque: bool = False

    @property
    def imagem(self):
        return IMAGENS.get(self.slug)

    @property
    def tema_obj(self):
        return TEMAS_POR_SLUG[self.tema]

    @property
    def template_corpo(self):
        return f'plataforma/blog/artigos/{self.slug}.html'

    @property
    def url(self):
        return f'/blog/{self.slug}/'

    @property
    def autoria(self):
        return AUTORIA

    @property
    def data_modificacao(self):
        return self.atualizado or self.publicado

    @property
    def minutos_leitura(self):
        return corpo_do_artigo(self.slug)['minutos']

    @property
    def palavras(self):
        return corpo_do_artigo(self.slug)['palavras']


D = date(2026, 11, 30)

ARTIGOS = (
    Artigo('como-criar-um-portal-de-noticias', 'Como criar um portal de notícias do zero: o guia completo',
           'Do propósito ao primeiro mês no ar: as decisões que definem se um portal de notícias vai durar — público, linha editorial, estrutura, rotina e sustentabilidade.',
           'guias', D, destaque=True),
    Artigo('linha-editorial-portal-regional', 'Linha editorial: como definir o que o seu portal cobre (e o que não cobre)',
           'Um portal sem linha editorial vira um agregador de qualquer coisa. Veja como escrever uma linha editorial simples, aplicável e que o leitor percebe.',
           'jornalismo', D),
    Artigo('seo-para-portais-de-noticias', 'SEO para portais de notícias: os fundamentos que realmente importam',
           'Rastreamento, indexação, títulos, URLs, dados estruturados e confiança: o essencial de SEO aplicado à rotina de quem publica notícias todos os dias.',
           'seo', D, destaque=True),
    Artigo('titulos-jornalisticos-para-web', 'Títulos jornalísticos para a web sem cair no caça-clique',
           'O título é a primeira — e muitas vezes a única — coisa que o leitor vê. Técnicas para escrever títulos claros, precisos e atraentes sem enganar ninguém.',
           'jornalismo', D),
    Artigo('google-noticias-e-discover', 'Google Notícias e Discover: como os portais aparecem nessas vitrines',
           'O que se sabe sobre como o Google escolhe conteúdo para o Google Notícias, para a área "Principais notícias" e para o Discover — e o que está ao alcance do editor.',
           'seo', D),
    Artigo('sitemap-de-noticias-e-dados-estruturados', 'Sitemap de notícias e dados estruturados: o lado técnico da indexação',
           'Como funcionam o sitemap XML, o sitemap específico de notícias e a marcação NewsArticle — e por que eles ajudam o Google a entender o seu portal.',
           'seo', D),
    Artigo('como-monetizar-um-portal-de-noticias', 'Como monetizar um portal de notícias: um panorama honesto',
           'Publicidade programática, anunciantes locais, conteúdo patrocinado, assinaturas e serviços: vantagens, limites e a ordem que costuma fazer sentido.',
           'monetizacao', D, destaque=True),
    Artigo('o-que-o-adsense-exige-de-um-site', 'O que o Google AdSense exige de um site de notícias',
           'Conteúdo original, navegação clara, páginas institucionais, política de privacidade e ads.txt: um checklist para preparar o portal antes de pedir a aprovação.',
           'monetizacao', D),
    Artigo('publicidade-local-para-portais', 'Publicidade local: como vender anúncios para o comércio da sua cidade',
           'O anunciante local compra resultado e confiança. Como montar uma oferta simples, precificar, apresentar e manter clientes de publicidade em um portal regional.',
           'monetizacao', D),
    Artigo('checagem-de-informacoes-redacao-pequena', 'Checagem de informações em redações pequenas: um método possível',
           'Errar custa a credibilidade que levou anos para construir. Um processo enxuto de verificação para quem publica com pouca gente e pouco tempo.',
           'jornalismo', D),
    Artigo('imagens-direitos-autorais-e-creditos', 'Imagens em portais de notícias: direitos autorais, licenças e créditos',
           'Nem toda imagem da internet pode ser usada. Entenda o básico de direito autoral, licenças Creative Commons, bancos livres e como creditar corretamente.',
           'jornalismo', D),
    Artigo('lgpd-para-portais-de-noticias', 'LGPD para portais de notícias: o básico que todo editor precisa saber',
           'Cookies, formulários, comentários, newsletters e ferramentas de medição: onde a Lei Geral de Proteção de Dados toca a rotina de um portal.',
           'gestao', D),
    Artigo('rotina-de-publicacao-redacao-enxuta', 'Rotina de publicação para uma redação de uma ou duas pessoas',
           'Constância vale mais que volume. Um modelo de rotina diária e semanal para manter o portal vivo sem esgotar quem escreve.',
           'gestao', D),
    Artigo('distribuicao-redes-sociais-whatsapp-newsletter', 'Distribuição de notícias: redes sociais, WhatsApp e newsletter',
           'Publicar é metade do trabalho. Como levar o conteúdo até o leitor sem depender de um único canal — e sem transformar o portal em refém de algoritmo.',
           'guias', D),
    Artigo('metricas-search-console-e-ga4', 'Métricas que importam: Search Console e Google Analytics 4 para portais',
           'Impressões, cliques, posição, usuários e engajamento: quais números olhar, com que frequência, e como transformá-los em decisões editoriais.',
           'gestao', D),
    Artigo('velocidade-e-core-web-vitals', 'Velocidade e Core Web Vitals: por que um portal lento perde leitores',
           'LCP, INP e CLS explicados sem jargão, com os erros mais comuns em sites de notícias — imagens pesadas, anúncios que empurram o texto e scripts demais.',
           'seo', D),
    Artigo('tendencias-do-jornalismo-local-digital', 'Tendências do jornalismo local digital',
           'Desertos de notícias, busca por conteúdo verificado, vídeo curto, inteligência artificial e novos modelos de receita: o que muda para quem faz jornalismo local.',
           'jornalismo', D),
    Artigo('bastidores-rede-estadual-portalup', 'Bastidores: como montamos uma rede de portais nos 27 estados',
           'O que aprendemos ao colocar no ar um portal para cada unidade da federação: texto próprio com fonte, imagens com licença livre e um classificador geográfico.',
           'bastidores', D),
)
ARTIGOS_POR_SLUG = {a.slug: a for a in ARTIGOS}


def artigos_publicados(tema=None):
    """Mais recentes primeiro. `tema` filtra pelo slug do tema."""
    itens = [a for a in ARTIGOS if tema is None or a.tema == tema]
    # Estável: na mesma data, mantém a ordem editorial definida em ARTIGOS.
    return sorted(itens, key=lambda a: a.publicado, reverse=True)


def artigo(slug):
    return ARTIGOS_POR_SLUG.get(slug)


def relacionados(art, limite=3):
    """Primeiro os do mesmo tema, depois os demais (sem repetir o próprio)."""
    mesmo = [a for a in artigos_publicados(art.tema) if a.slug != art.slug]
    outros = [a for a in artigos_publicados() if a.tema != art.tema]
    return (mesmo + outros)[:limite]


def temas_com_contagem():
    return [(t, sum(1 for a in ARTIGOS if a.tema == t.slug)) for t in TEMAS]


_H2 = re.compile(r'<h2>(.*?)</h2>', re.S)


@lru_cache(maxsize=None)
def corpo_do_artigo(slug):
    """HTML do corpo com âncoras nos h2, sumário e contagem de palavras (cacheado)."""
    art = ARTIGOS_POR_SLUG[slug]
    html = render_to_string(art.template_corpo)
    sumario = []
    usados = set()

    def ancora(m):
        texto = strip_tags(m.group(1)).strip()
        base = slugify(texto)[:60] or 'secao'
        ident, n = base, 2
        while ident in usados:
            ident, n = f'{base}-{n}', n + 1
        usados.add(ident)
        sumario.append({'id': ident, 'titulo': texto})
        return f'<h2 id="{ident}">{m.group(1)}</h2>'

    html = _H2.sub(ancora, html)
    palavras = len(strip_tags(html).split())
    return {
        'html': html,
        'sumario': sumario,
        'palavras': palavras,
        'minutos': max(1, round(palavras / PALAVRAS_POR_MINUTO)),
    }
