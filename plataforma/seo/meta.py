"""Metadados SEO de cada notícia, iguais em todos os portais da rede.

- URL amigável: /noticia/<id>/<slug>/ (o endereço antigo /noticia/<id>/ redireciona com 301).
- Canonical sempre no host público do portal (subdomínio ou domínio próprio), nunca no host
  que por acaso atendeu a requisição.
- Conteúdo duplicado: cópias da mesma notícia da rede (mesma `origem_central`) apontam o
  canonical para a cópia principal — a do portal do estado da notícia ou, sem estado, a
  primeira publicada. Só a principal entra nos sitemaps.
"""
import json
import re

from django.utils.text import slugify

from plataforma.urls_portal import url_publica_portal_para_request

LIMITE_TITULO = 65
LIMITE_DESCRICAO = 158
ROBOTS_PADRAO = 'index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1'
ROBOTS_FECHADO = 'noindex, follow'
MARCA_CREDITOS = '— Créditos —'


SLUGS_RESERVADOS = {'curtir', 'comentar'}


def slug_noticia(noticia):
    slug = slugify(noticia.titulo or '')
    if len(slug) > 80:
        # Corta numa fronteira de palavra, nunca no meio.
        slug = slug[:81].rsplit('-', 1)[0]
    slug = slug.strip('-') or 'noticia'
    return f'{slug}-noticia' if slug in SLUGS_RESERVADOS else slug


def caminho_noticia(noticia):
    return f'/noticia/{noticia.pk}/{slug_noticia(noticia)}/'


def url_absoluta(valor, request=None, portal=None):
    """Torna absoluta uma URL de mídia (Cloudinary já vem absoluta; disco local vem com /)."""
    if not valor:
        return ''
    if valor.startswith(('http://', 'https://')):
        return valor
    if valor.startswith('//'):
        return 'https:' + valor
    base = ''
    if portal is not None:
        base = url_publica_portal_para_request(request, portal).rstrip('/')
    if not base and request is not None:
        base = request.build_absolute_uri('/').rstrip('/')
    return base + valor if base else valor


def url_noticia(noticia, request=None):
    base = url_publica_portal_para_request(request, noticia.portal)
    caminho = caminho_noticia(noticia)
    if base:
        return base.rstrip('/') + caminho
    if request is not None:
        return request.build_absolute_uri(caminho)
    return caminho


def copia_principal(noticia):
    """A cópia que representa a notícia da rede para o Google (ou a própria notícia)."""
    central_id = getattr(noticia, 'origem_central_id', None)
    if not central_id or noticia.editada_localmente:
        return noticia
    from noticias.models import Noticia
    from plataforma.services.geografia import mesmo_uf

    copias = list(
        Noticia.all_objects.filter(
            origem_central_id=central_id, publicada=True, editada_localmente=False,
        ).select_related('portal', 'origem_central').order_by('data_publicacao', 'pk')
    )
    if not copias:
        return noticia
    uf = getattr(noticia.origem_central, 'estado', '') if noticia.origem_central_id else ''
    if uf:
        for copia in copias:
            if mesmo_uf(copia.portal.estado, uf):
                return copia
    return copias[0]


def eh_principal(noticia):
    return copia_principal(noticia).pk == noticia.pk


def ids_nao_principais(queryset):
    """IDs de cópias da rede que NÃO são a principal (ficam fora dos sitemaps). Duas consultas."""
    from noticias.models import Noticia
    from plataforma.services.geografia import mesmo_uf

    candidatas = list(
        queryset.filter(origem_central__isnull=False, editada_localmente=False)
        .values_list('pk', 'origem_central_id')
    )
    if not candidatas:
        return []
    centrais = {c for _pk, c in candidatas}
    grupos = {}
    for copia in (
        Noticia.all_objects.filter(origem_central_id__in=centrais, publicada=True, editada_localmente=False)
        .select_related('portal', 'origem_central').order_by('data_publicacao', 'pk')
    ):
        grupos.setdefault(copia.origem_central_id, []).append(copia)
    principal = {}
    for central_id, copias in grupos.items():
        uf = getattr(copias[0].origem_central, 'estado', '')
        escolhida = next((c for c in copias if uf and mesmo_uf(c.portal.estado, uf)), copias[0])
        principal[central_id] = escolhida.pk
    return [pk for pk, central_id in candidatas if principal.get(central_id, pk) != pk]


def _limpo(texto):
    texto = (texto or '').split(MARCA_CREDITOS)[0]
    texto = re.sub(r'<[^>]+>', ' ', texto)
    return ' '.join(texto.split())


def _cortar(texto, limite):
    if len(texto) <= limite:
        return texto
    corte = texto[:limite - 1].rsplit(' ', 1)[0].rstrip(' ,;:.-—')
    return corte + '…'


def titulo_seo(noticia, site_name=''):
    titulo = ' '.join((noticia.titulo or '').split())
    if site_name and len(titulo) + len(site_name) + 3 <= LIMITE_TITULO:
        return f'{titulo} | {site_name}'
    return titulo


def descricao_seo(noticia):
    base = _limpo(noticia.resumo) or _limpo(noticia.conteudo)
    return _cortar(base, LIMITE_DESCRICAO)


def imagem_noticia(noticia, request=None):
    url = ''
    if noticia.imagem:
        url = noticia.imagem.url
    else:
        primeira = noticia.fotos.first() if noticia.pk else None
        if primeira and primeira.imagem:
            url = primeira.imagem.url
    return url_absoluta(url, request, noticia.portal)


def texto_alt_imagem(noticia):
    central = noticia.origem_central if noticia.origem_central_id else None
    return (getattr(central, 'imagem_alt', '') or noticia.titulo or '')[:180]


def _json_seguro(dados):
    return json.dumps(dados, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


def contexto_seo_noticia(noticia, request=None):
    """Tudo que o template de detalhe precisa para SEO, já calculado e escapado."""
    portal = noticia.portal
    principal = copia_principal(noticia)
    canonical = url_noticia(principal, request)
    propria = url_noticia(noticia, request)
    imagem = imagem_noticia(noticia, request)
    logo = url_absoluta(getattr(portal, 'logo_url', '') or '', request, portal)
    home = url_publica_portal_para_request(request, portal) or (request.build_absolute_uri('/') if request else '/')
    publicado = noticia.data_publicacao
    modificado = noticia.atualizado_em or publicado
    autor_nome = (noticia.autor or '').strip()
    if not autor_nome or autor_nome.lower() in ('redação', 'redacao'):
        autor = {'@type': 'Organization', 'name': f'Redação {portal.nome}', 'url': home}
    else:
        autor = {'@type': 'Person', 'name': autor_nome}
    artigo = {
        '@context': 'https://schema.org',
        '@type': 'NewsArticle',
        'headline': (noticia.titulo or '')[:110],
        'description': descricao_seo(noticia),
        'url': canonical,
        'mainEntityOfPage': {'@type': 'WebPage', '@id': canonical},
        'datePublished': publicado.isoformat() if publicado else None,
        'dateModified': modificado.isoformat() if modificado else None,
        'inLanguage': 'pt-BR',
        'author': [autor],
        'publisher': {
            '@type': 'NewsMediaOrganization',
            'name': portal.nome,
            'url': home,
        },
        'isAccessibleForFree': not noticia.exclusivo_assinantes,
    }
    if logo:
        artigo['publisher']['logo'] = {'@type': 'ImageObject', 'url': logo}
    if imagem:
        artigo['image'] = [imagem]
    if noticia.categoria_id:
        artigo['articleSection'] = noticia.categoria.nome
    if noticia.fonte_url:
        artigo['isBasedOn'] = noticia.fonte_url
    central = noticia.origem_central if noticia.origem_central_id else None
    cidade = getattr(central, 'cidade', '') or ''
    uf = getattr(central, 'estado', '') or portal.estado or ''
    if cidade or uf:
        artigo['contentLocation'] = {
            '@type': 'Place',
            'name': ', '.join(p for p in (cidade, uf) if p),
            'address': {'@type': 'PostalAddress', 'addressLocality': cidade or None,
                        'addressRegion': uf or None, 'addressCountry': 'BR'},
        }
    artigo = _sem_vazios(artigo)

    trilha = [{'@type': 'ListItem', 'position': 1, 'name': portal.nome, 'item': home}]
    if noticia.categoria_id:
        trilha.append({
            '@type': 'ListItem', 'position': 2, 'name': noticia.categoria.nome,
            'item': home.rstrip('/') + f'/categoria/{noticia.categoria.slug}/',
        })
    trilha.append({'@type': 'ListItem', 'position': len(trilha) + 1, 'name': noticia.titulo, 'item': canonical})
    breadcrumb = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': trilha}

    fechado = (not noticia.publicada) or noticia.exclusivo_assinantes
    return {
        'seo_titulo': titulo_seo(noticia, portal.nome),
        'seo_descricao': descricao_seo(noticia),
        'seo_canonical': canonical,
        'seo_url_propria': propria,
        'seo_eh_principal': principal.pk == noticia.pk,
        'seo_imagem': imagem,
        'seo_imagem_alt': texto_alt_imagem(noticia),
        'seo_publicado': publicado.isoformat() if publicado else '',
        'seo_modificado': modificado.isoformat() if modificado else '',
        'seo_robots': ROBOTS_FECHADO if fechado else ROBOTS_PADRAO,
        'seo_json_ld_artigo': _json_seguro(artigo),
        'seo_json_ld_trilha': _json_seguro(breadcrumb),
    }


def _sem_vazios(obj):
    if isinstance(obj, dict):
        return {k: _sem_vazios(v) for k, v in obj.items() if v not in (None, '', [], {})}
    if isinstance(obj, list):
        return [_sem_vazios(v) for v in obj]
    return obj
