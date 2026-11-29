"""Números e recomendações do painel PortalUP Intelligence — Audiência e SEO.

Fontes, sempre identificadas na tela:
- Banco do PortalUP: notícias publicadas, leituras registradas (LeituraDiaria, sem robôs).
- Search Console: impressões, cliques, consultas, posição (só depois de sincronizar).
- URL Inspection API: indexação confirmada pelo Google (só depois de sincronizar).
- GA4: visitantes e sessões orgânicas (só depois de sincronizar).
Sem dado do Google, o painel mostra "sem dados" — nunca zero inventado nem estimativa.
"""
import re
from collections import Counter, defaultdict
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count, Q, Sum
from django.utils import timezone

from plataforma.seo import auditoria
from plataforma.seo.geo import NOME_DA_UF, REGIAO_DA_UF, normalizar
from plataforma.services.geografia import normalizar_uf

CACHE_SEGUNDOS = 600
STOP = {
    'de', 'da', 'do', 'das', 'dos', 'e', 'em', 'no', 'na', 'nos', 'nas', 'o', 'a', 'os', 'as', 'para',
    'por', 'com', 'um', 'uma', 'que', 'hoje', 'noticias', 'noticia', 'ultimas', 'agora', 'portal',
}


def _soma(qs, campo):
    return {linha['portal']: linha['v'] or 0 for linha in qs.values('portal').annotate(v=Sum(campo))}


def _variacao(atual, anterior):
    if not anterior:
        return None
    return round((atual - anterior) * 100 / anterior, 1)


def _termos(texto):
    return {t for t in re.findall(r'[a-z0-9]{3,}', normalizar(texto)) if t not in STOP}


def painel(dias=28, usar_cache=True):
    chave = f'portalup_intelligence:{dias}'
    if usar_cache:
        pronto = cache.get(chave)
        if pronto is not None:
            return pronto
    dados = _montar(dias)
    cache.set(chave, dados, CACHE_SEGUNDOS)
    return dados


def _montar(dias):
    from noticias.models import Noticia
    from plataforma.models import Portal
    from plataforma.models_leitura import LeituraDiaria
    from plataforma.models_rede import NoticiaCentral
    from plataforma.models_seo import BuscaDiaria, InspecaoIndexacao, SincronizacaoGoogle, VisitaGA4Diaria
    from plataforma.rede_estadual import MARCA
    from plataforma.seo.google import diagnostico
    from plataforma.urls_portal import url_publica_portal

    agora = timezone.now()
    hoje = timezone.localdate()
    inicio = hoje - timedelta(days=dias)
    inicio_ant = inicio - timedelta(days=dias)

    rede = list(Portal.objects.filter(cliente_nome=MARCA).order_by('nome'))
    portal_da_uf = {}
    for portal in rede:
        uf = normalizar_uf(portal.estado)
        if uf and uf not in portal_da_uf:
            portal_da_uf[uf] = portal
    ids = [p.pk for p in rede]

    noticias = Noticia.all_objects.filter(portal_id__in=ids, publicada=True)
    total_pub = {r['portal']: r['n'] for r in noticias.values('portal').annotate(n=Count('pk'))}
    periodo_pub = {r['portal']: r['n'] for r in noticias.filter(data_publicacao__date__gte=inicio).values('portal').annotate(n=Count('pk'))}
    ult48 = {r['portal']: r['n'] for r in noticias.filter(data_publicacao__gte=agora - timedelta(hours=48)).values('portal').annotate(n=Count('pk'))}

    leit = LeituraDiaria.objects.filter(portal_id__in=ids)
    views = _soma(leit.filter(dia__gte=inicio), 'visualizacoes')
    views_ant = _soma(leit.filter(dia__gte=inicio_ant, dia__lt=inicio), 'visualizacoes')
    visitas = _soma(leit.filter(dia__gte=inicio), 'visitas')
    views_busca = _soma(leit.filter(dia__gte=inicio, origem=LeituraDiaria.ORIGEM_BUSCA), 'visualizacoes')

    buscas = BuscaDiaria.objects.filter(portal_id__in=ids, dia__gte=inicio)
    tem_gsc = buscas.exists()
    paginas = buscas.filter(tipo=BuscaDiaria.TIPO_PAGINA)
    impressoes = _soma(paginas, 'impressoes')
    cliques = _soma(paginas, 'cliques')
    paginas_ant = BuscaDiaria.objects.filter(portal_id__in=ids, tipo=BuscaDiaria.TIPO_PAGINA, dia__gte=inicio_ant, dia__lt=inicio)
    cliques_ant = _soma(paginas_ant, 'cliques')

    ga4 = VisitaGA4Diaria.objects.filter(portal_id__in=ids, dia__gte=inicio)
    tem_ga4 = ga4.exists()
    usuarios = _soma(ga4, 'usuarios')
    organicas = _soma(ga4, 'sessoes_organicas')

    insp = InspecaoIndexacao.objects.filter(noticia__portal_id__in=ids)
    tem_insp = insp.exists()
    indexadas = {r['noticia__portal']: r['n'] for r in insp.filter(veredito='PASS').values('noticia__portal').annotate(n=Count('pk'))}
    inspecionadas = {r['noticia__portal']: r['n'] for r in insp.values('noticia__portal').annotate(n=Count('pk'))}

    problemas_por_portal = {}
    todos_problemas = []
    for portal in rede:
        lista = auditoria.auditar_portal(portal, dias=dias)
        problemas_por_portal[portal.pk] = lista
        todos_problemas.extend(lista)

    estados = []
    for uf in sorted(NOME_DA_UF):
        portal = portal_da_uf.get(uf)
        linha = {
            'uf': uf, 'estado': NOME_DA_UF[uf], 'regiao': REGIAO_DA_UF[uf], 'portal': portal,
            'url': url_publica_portal(portal) if portal else '',
            'ativo': bool(portal and portal.status == Portal.STATUS_ATIVO and portal.setup_concluido),
        }
        if portal:
            pk = portal.pk
            lista = problemas_por_portal.get(pk, [])
            linha.update({
                'publicadas': total_pub.get(pk, 0),
                'publicadas_periodo': periodo_pub.get(pk, 0),
                'publicadas_48h': ult48.get(pk, 0),
                'leituras': views.get(pk, 0),
                'visitas': visitas.get(pk, 0),
                'leituras_busca': views_busca.get(pk, 0),
                'crescimento': _variacao(views.get(pk, 0), views_ant.get(pk, 0)),
                'impressoes': impressoes.get(pk, 0) if tem_gsc else None,
                'cliques': cliques.get(pk, 0) if tem_gsc else None,
                'crescimento_cliques': _variacao(cliques.get(pk, 0), cliques_ant.get(pk, 0)) if tem_gsc else None,
                'usuarios_ga4': usuarios.get(pk, 0) if tem_ga4 else None,
                'sessoes_organicas': organicas.get(pk, 0) if tem_ga4 else None,
                'indexadas': indexadas.get(pk, 0) if tem_insp else None,
                'inspecionadas': inspecionadas.get(pk, 0) if tem_insp else None,
                'graves': sum(1 for x in lista if x['nivel'] == auditoria.GRAVE),
                'atencao': sum(1 for x in lista if x['nivel'] == auditoria.ATENCAO),
            })
        estados.append(linha)

    com_portal = [e for e in estados if e['portal']]
    totais = {
        'portais': len(com_portal),
        'portais_ativos': sum(1 for e in com_portal if e['ativo']),
        'sem_portal': [e for e in estados if not e['portal']],
        'publicadas': sum(e['publicadas'] for e in com_portal),
        'publicadas_periodo': sum(e['publicadas_periodo'] for e in com_portal),
        'publicadas_48h': sum(e['publicadas_48h'] for e in com_portal),
        'leituras': sum(e['leituras'] for e in com_portal),
        'visitas': sum(e['visitas'] for e in com_portal),
        'leituras_busca': sum(e['leituras_busca'] for e in com_portal),
        'impressoes': sum(e['impressoes'] or 0 for e in com_portal) if tem_gsc else None,
        'cliques': sum(e['cliques'] or 0 for e in com_portal) if tem_gsc else None,
        'usuarios_ga4': sum(e['usuarios_ga4'] or 0 for e in com_portal) if tem_ga4 else None,
        'indexadas': sum(e['indexadas'] or 0 for e in com_portal) if tem_insp else None,
        'inspecionadas': sum(e['inspecionadas'] or 0 for e in com_portal) if tem_insp else None,
        'crescimento': _variacao(sum(views.values()), sum(views_ant.values())),
    }

    top_noticias = list(
        leit.filter(dia__gte=inicio, noticia__isnull=False)
        .values('noticia', 'noticia__titulo', 'portal__nome', 'portal__estado')
        .annotate(v=Sum('visualizacoes'), busca=Sum('visualizacoes', filter=Q(origem=LeituraDiaria.ORIGEM_BUSCA)))
        .order_by('-v')[:10]
    )
    top_consultas = list(
        buscas.filter(tipo=BuscaDiaria.TIPO_CONSULTA)
        .values('chave', 'portal__nome', 'portal__estado')
        .annotate(imp=Sum('impressoes'), cli=Sum('cliques'))
        .order_by('-imp')[:20]
    )
    oportunidades = _oportunidades(buscas)
    pautas = _pautas(buscas, noticias, inicio, portal_da_uf)
    categorias_por_uf = _categorias_por_estado(leit.filter(dia__gte=inicio), portal_da_uf)

    ultimas_sync = {}
    for fonte, _rotulo in SincronizacaoGoogle.FONTE_CHOICES:
        ultimas_sync[fonte] = SincronizacaoGoogle.objects.filter(fonte=fonte).first()

    diag = diagnostico()
    centrais_auto = NoticiaCentral.objects.filter(modo_destino=NoticiaCentral.MODO_AUTOMATICO).count()
    dados = {
        'dias': dias,
        'inicio': inicio,
        'gerado_em': agora,
        'estados': estados,
        'totais': totais,
        'tem_gsc': tem_gsc,
        'tem_ga4': tem_ga4,
        'tem_inspecao': tem_insp,
        'top_noticias': top_noticias,
        'top_consultas': top_consultas,
        'oportunidades': oportunidades,
        'pautas': pautas,
        'categorias_por_uf': categorias_por_uf,
        'problemas': auditoria.resumo_problemas(todos_problemas),
        'google': diag,
        'sincronizacoes': ultimas_sync,
    }
    dados['recomendacoes'] = _recomendacoes(dados, centrais_auto)
    return dados


def _oportunidades(buscas):
    """Consultas reais com impressões, mas fora do topo ou com CTR baixo."""
    from plataforma.models_seo import BuscaDiaria

    linhas = (
        buscas.filter(tipo=BuscaDiaria.TIPO_CONSULTA)
        .values('chave', 'portal__nome')
        .annotate(imp=Sum('impressoes'), cli=Sum('cliques'))
        .filter(imp__gte=30)
        .order_by('-imp')[:300]
    )
    posicoes = defaultdict(lambda: [0.0, 0])
    for b in buscas.filter(tipo=BuscaDiaria.TIPO_CONSULTA).values('chave', 'portal__nome', 'posicao', 'impressoes'):
        acc = posicoes[(b['chave'], b['portal__nome'])]
        acc[0] += b['posicao'] * b['impressoes']
        acc[1] += b['impressoes']
    saida = []
    for linha in linhas:
        soma, peso = posicoes[(linha['chave'], linha['portal__nome'])]
        pos = round(soma / peso, 1) if peso else 0
        ctr = linha['cli'] / linha['imp'] if linha['imp'] else 0
        if 4 <= pos <= 20 or ctr < 0.02:
            motivo = 'quase na 1ª página: reforce o tema com conteúdo original' if pos > 10 else \
                'aparece, mas pouca gente clica: título mais claro e específico' if ctr < 0.02 else \
                'perto do topo: atualize a matéria e ligue notícias relacionadas'
            saida.append({**linha, 'posicao': pos, 'ctr': round(ctr * 100, 1), 'motivo': motivo})
    return saida[:15]


def _pautas(buscas, noticias, inicio, portal_da_uf):
    """Buscas reais por estado sem notícia recente que trate do tema (sugestão de apuração)."""
    from plataforma.models_seo import BuscaDiaria

    titulos = defaultdict(set)
    for portal_id, titulo in noticias.filter(data_publicacao__date__gte=inicio).values_list('portal_id', 'titulo'):
        titulos[portal_id] |= _termos(titulo)
    saida = []
    consultas = (
        buscas.filter(tipo=BuscaDiaria.TIPO_CONSULTA)
        .values('portal', 'portal__nome', 'portal__estado', 'chave')
        .annotate(imp=Sum('impressoes'))
        .filter(imp__gte=20)
        .order_by('-imp')[:500]
    )
    por_portal = Counter()
    for c in consultas:
        termos = _termos(c['chave'])
        if not termos or termos <= titulos.get(c['portal'], set()):
            continue
        if por_portal[c['portal']] >= 5:
            continue
        por_portal[c['portal']] += 1
        saida.append({
            'portal': c['portal__nome'], 'uf': c['portal__estado'], 'consulta': c['chave'], 'impressoes': c['imp'],
        })
    return saida[:30]


def _categorias_por_estado(leituras, portal_da_uf):
    linhas = (
        leituras.filter(noticia__categoria__isnull=False)
        .values('portal__estado', 'noticia__categoria__nome')
        .annotate(v=Sum('visualizacoes'))
        .order_by('portal__estado', '-v')
    )
    saida = defaultdict(list)
    for linha in linhas:
        uf = normalizar_uf(linha['portal__estado'])
        if len(saida[uf]) < 3:
            saida[uf].append({'categoria': linha['noticia__categoria__nome'], 'leituras': linha['v']})
    return dict(saida)


def _recomendacoes(d, centrais_auto):
    rec = []
    t = d['totais']
    faltam = [g['nome'] for g in d['google']['itens'] if not g['ok']]
    if faltam:
        rec.append({'prioridade': 1, 'area': 'Google', 'texto':
                    'Ligue a medição real: falta configurar ' + ', '.join(faltam) +
                    '. Sem isso não há impressões, cliques, consultas nem indexação confirmada.'})
    if t['sem_portal']:
        nomes = ', '.join(e['uf'] for e in t['sem_portal'])
        rec.append({'prioridade': 1, 'area': 'Cobertura', 'texto':
                    f'{len(t["sem_portal"])} estados ainda sem portal ({nomes}). Cada estado novo precisa de notícias reais e atuais com fonte.'})
    parados = [e for e in d['estados'] if e['portal'] and e['publicadas_48h'] == 0]
    if parados:
        rec.append({'prioridade': 1, 'area': 'Frequência', 'texto':
                    'Sem publicação nas últimas 48 h: ' + ', '.join(e['uf'] for e in parados) +
                    '. Google Notícias favorece portais com cobertura contínua — meta mínima: 2 notícias próprias por dia por estado.'})
    for p in d['problemas']:
        if p['nivel'] == auditoria.GRAVE and p['quantidade']:
            locais = ', '.join(sorted({e['uf'] for e in p['exemplos']}))
            rec.append({'prioridade': 2, 'area': 'SEO', 'texto': f'{p["quantidade"]}× {p["texto"]}' + (f' Ex.: {locais}.' if locais else '')})
    for o in d['oportunidades'][:5]:
        rec.append({'prioridade': 2, 'area': 'Palavra-chave', 'texto':
                    f'"{o["chave"]}" ({o["portal__nome"]}): {o["imp"]} impressões, posição {o["posicao"]}, CTR {o["ctr"]}% — {o["motivo"]}.'})
    quedas = [e for e in d['estados'] if e['portal'] and e.get('crescimento') is not None and e['crescimento'] <= -30]
    if quedas:
        rec.append({'prioridade': 2, 'area': 'Audiência', 'texto':
                    'Queda de leituras acima de 30% vs. período anterior: ' + ', '.join(f'{e["uf"]} ({e["crescimento"]}%)' for e in quedas) + '.'})
    if t['leituras'] and t['leituras_busca'] * 100 / t['leituras'] < 15:
        pct = round(t['leituras_busca'] * 100 / t['leituras'], 1)
        rec.append({'prioridade': 3, 'area': 'Orgânico', 'texto':
                    f'Só {pct}% das leituras vêm de buscadores. Envie os sitemaps no Search Console e mantenha títulos descritivos com o nome da cidade.'})
    if not centrais_auto:
        rec.append({'prioridade': 3, 'area': 'Distribuição', 'texto':
                    'Nenhuma notícia da rede usou o destino "Automático pela geografia". Use-o para que cada notícia vá só aos estados certos.'})
    for p in d['pautas'][:5]:
        rec.append({'prioridade': 3, 'area': 'Pauta', 'texto':
                    f'{p["portal"]}: pessoas buscam "{p["consulta"]}" ({p["impressoes"]} impressões) e não há matéria recente sobre isso. Avalie apurar.'})
    return sorted(rec, key=lambda r: r['prioridade'])
