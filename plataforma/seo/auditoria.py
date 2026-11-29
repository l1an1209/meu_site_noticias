"""Auditoria de SEO editorial e técnico, por notícia e por portal. Só lê o banco."""
from datetime import timedelta
from difflib import SequenceMatcher

from django.utils import timezone

from plataforma.seo.geo import classificar_noticia, normalizar
from plataforma.services.geografia import mesmo_uf

GRAVE = 'grave'
ATENCAO = 'atencao'
DICA = 'dica'

TITULO_MIN = 30
TITULO_MAX = 110
PALAVRAS_MIN = 150
HORAS_PORTAL_PARADO = 48


def _problema(nivel, codigo, texto, portal=None, noticia=None):
    return {
        'nivel': nivel,
        'codigo': codigo,
        'texto': texto,
        'portal': portal,
        'noticia': noticia,
    }


def auditar_noticia(noticia, titulos_vizinhos=None, checar_regiao=True):
    """Lista de problemas de uma notícia publicada."""
    p = []
    titulo = (noticia.titulo or '').strip()
    if not noticia.imagem:
        p.append(_problema(GRAVE, 'sem_imagem', 'Sem imagem de capa: fica fora do Google Discover e perde destaque no Google Notícias.', noticia.portal, noticia))
    if len(titulo) < TITULO_MIN:
        p.append(_problema(ATENCAO, 'titulo_curto', f'Título curto ({len(titulo)} caracteres): diga o fato, o lugar e quem.', noticia.portal, noticia))
    elif len(titulo) > TITULO_MAX:
        p.append(_problema(ATENCAO, 'titulo_longo', f'Título com {len(titulo)} caracteres: o Google corta acima de ~110.', noticia.portal, noticia))
    if not (noticia.resumo or '').strip():
        p.append(_problema(DICA, 'sem_resumo', 'Sem resumo: a descrição no Google sai do primeiro parágrafo.', noticia.portal, noticia))
    if not (noticia.fonte_nome or noticia.fonte_url or noticia.origem_central_id):
        p.append(_problema(ATENCAO, 'sem_fonte', 'Sem fonte identificada: informe de onde veio a apuração (critério de confiança do Google).', noticia.portal, noticia))
    palavras = len((noticia.conteudo or '').split())
    if palavras < PALAVRAS_MIN:
        p.append(_problema(ATENCAO, 'texto_curto', f'Texto com {palavras} palavras: conteúdo raso tende a não ranquear.', noticia.portal, noticia))
    if not noticia.categoria_id:
        p.append(_problema(DICA, 'sem_categoria', 'Sem categoria: a notícia não entra nas páginas de seção nem nos links internos.', noticia.portal, noticia))
    if titulos_vizinhos:
        alvo = normalizar(titulo)
        for outro_pk, outro_titulo in titulos_vizinhos:
            if outro_pk != noticia.pk and SequenceMatcher(None, alvo, normalizar(outro_titulo)).ratio() >= 0.9:
                p.append(_problema(GRAVE, 'duplicada', f'Título praticamente igual ao da notícia {outro_pk} no mesmo portal (conteúdo duplicado).', noticia.portal, noticia))
                break
    if checar_regiao and not noticia.origem_central_id:
        classe = classificar_noticia(noticia)
        if classe.confiavel and classe.uf and classe.abrangencia in ('estadual', 'municipal') \
                and noticia.portal.estado and not mesmo_uf(noticia.portal.estado, classe.uf):
            p.append(_problema(
                ATENCAO, 'fora_da_regiao',
                f'Parece ser de {classe.estado} ({int(classe.confianca * 100)}% de confiança), mas está no portal de {noticia.portal.estado}.',
                noticia.portal, noticia,
            ))
    return p


def auditar_portal(portal, dias=30):
    """Problemas do portal e das notícias publicadas no período."""
    from noticias.models import Noticia

    problemas = []
    agora = timezone.now()
    if not portal.logo:
        problemas.append(_problema(ATENCAO, 'sem_logo', 'Portal sem logo: o Google usa o logo do publisher nos resultados de notícia.', portal))
    if not (portal.seo_description or portal.descricao):
        problemas.append(_problema(DICA, 'sem_descricao', 'Portal sem descrição SEO própria.', portal))
    ultima = Noticia.all_objects.filter(portal=portal, publicada=True).order_by('-data_publicacao').values_list('data_publicacao', flat=True).first()
    if ultima is None:
        problemas.append(_problema(GRAVE, 'sem_noticias', 'Portal sem nenhuma notícia publicada.', portal))
    elif ultima < agora - timedelta(hours=HORAS_PORTAL_PARADO):
        horas = int((agora - ultima).total_seconds() // 3600)
        problemas.append(_problema(GRAVE, 'parado', f'Sem notícia nova há {horas} horas: portais de notícia precisam de publicação frequente.', portal))
    recentes = list(
        Noticia.all_objects.filter(portal=portal, publicada=True, data_publicacao__gte=agora - timedelta(days=dias))
        .select_related('portal', 'categoria').order_by('-data_publicacao')[:200]
    )
    vizinhos = [(n.pk, n.titulo) for n in recentes]
    for noticia in recentes:
        problemas.extend(auditar_noticia(noticia, vizinhos))
    return problemas


DESCRICOES = {
    'sem_imagem': 'Notícias sem imagem de capa (ficam fora do Google Discover).',
    'titulo_curto': f'Títulos com menos de {TITULO_MIN} caracteres.',
    'titulo_longo': f'Títulos com mais de {TITULO_MAX} caracteres (o Google corta).',
    'sem_resumo': 'Notícias sem resumo (meta descrição automática).',
    'sem_fonte': 'Notícias sem fonte identificada.',
    'texto_curto': f'Textos com menos de {PALAVRAS_MIN} palavras (conteúdo raso).',
    'sem_categoria': 'Notícias sem categoria.',
    'duplicada': 'Títulos praticamente iguais no mesmo portal (duplicado).',
    'fora_da_regiao': 'Notícias que parecem ser de outro estado.',
    'sem_logo': 'Portais sem logo.',
    'sem_descricao': 'Portais sem descrição SEO.',
    'sem_noticias': 'Portais sem nenhuma notícia publicada.',
    'parado': f'Portais sem notícia nova há mais de {HORAS_PORTAL_PARADO} horas.',
}


def resumo_problemas(problemas):
    por_codigo = {}
    for item in problemas:
        chave = item['codigo']
        if chave not in por_codigo:
            por_codigo[chave] = {'codigo': chave, 'nivel': item['nivel'],
                                 'texto': DESCRICOES.get(chave, item['texto']), 'quantidade': 0, 'exemplos': []}
        por_codigo[chave]['quantidade'] += 1
        exemplo = item['noticia'] if item['noticia'] is not None else None
        if len(por_codigo[chave]['exemplos']) < 3:
            if exemplo is not None:
                por_codigo[chave]['exemplos'].append({'uf': exemplo.portal.estado, 'texto': exemplo.titulo})
            elif item['portal'] is not None:
                por_codigo[chave]['exemplos'].append({'uf': item['portal'].estado, 'texto': item['portal'].nome})
    ordem = {GRAVE: 0, ATENCAO: 1, DICA: 2}
    return sorted(por_codigo.values(), key=lambda x: (ordem[x['nivel']], -x['quantidade']))
