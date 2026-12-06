"""Inteligência Geográfica: onde publicamos, onde se lê, o que se busca e onde estão os leitores.

Cruza quatro fontes reais, sempre separadas e identificadas na tela:
- OFERTA: notícias publicadas, com o lugar de cada uma (classificador do IBGE, sem IA).
- INTERESSE: leituras e tempo de leitura dessas notícias (contagem própria, sem robôs).
- DEMANDA: consultas do Google (Search Console) localizadas por município ou estado.
- ORIGEM: cidade e estado dos leitores informados pelo GA4 (quando sincronizado).

Só leitura; nada é gravado. Onde a base é pequena, as regras ficam em silêncio em vez de adivinhar.
Cada oportunidade traz o número que a justifica.
"""
from collections import defaultdict
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone

from plataforma.seo.geo import (
    ABRANGENCIA_ESTADUAL, ABRANGENCIA_MUNICIPAL, MUNICIPIOS_AMBIGUOS, NOME_DA_UF, REGIAO_DA_UF,
    _municipios, classificar_central, classificar_noticia, normalizar,
)
from plataforma.services.geografia import UFS, normalizar_uf

CACHE_SEGUNDOS = 600
MIN_LEITURAS = 30          # abaixo disso, o painel não recomenda
MIN_MATERIAS_UF = 3        # amostra mínima de matérias por estado para comparar rendimento
MIN_LEITURAS_RENDE = 10    # leituras mínimas para afirmar que um lugar "rende" acima da média
MIN_IMPRESSOES_CIDADE = 5 # busca mínima para apontar uma cidade sem cobertura
MIN_LEITORES_CIDADE = 3    # leitores GA4 mínimos para apontar uma cidade sem cobertura
FATOR_ALTO = 1.5           # rendimento 50% acima da média = interesse alto
FATOR_BAIXO = 0.5

# Grade aproximada do Brasil (coluna, linha) para o mapa de blocos.
GRADE = {
    'RR': (3, 0), 'AP': (5, 0),
    'AM': (2, 1), 'PA': (4, 1), 'MA': (5, 1), 'PI': (6, 1), 'CE': (7, 1), 'RN': (8, 1),
    'AC': (1, 2), 'RO': (2, 2), 'MT': (3, 2), 'TO': (4, 2), 'BA': (5, 2), 'PE': (7, 2), 'PB': (8, 2),
    'MS': (3, 3), 'GO': (4, 3), 'DF': (5, 3), 'SE': (7, 3), 'AL': (8, 3),
    'PR': (3, 4), 'SP': (4, 4), 'MG': (5, 4), 'ES': (6, 4),
    'SC': (3, 5), 'RJ': (5, 5),
    'RS': (3, 6),
}

METRICAS = {
    'por_materia': 'Leituras por matéria',
    'leituras': 'Leituras',
    'materias': 'Matérias publicadas',
    'busca': 'Impressões no Google',
    'leitores': 'Leitores (GA4)',
}


def _pct(parte, todo):
    return round(100 * parte / todo) if todo else None


# --------------------------------------------------------------------------- lugar

def lugar_da_materia(noticia, uf_portal):
    """Onde a matéria acontece. O texto manda quando a classificação é confiável;
    senão vale o estado do portal (marcado como tal). Resultado em cache por 12 horas."""
    chave = f'geo:v1:{noticia.pk}:{len(noticia.conteudo or "")}:{noticia.origem_central_id or 0}'
    pronto = cache.get(chave)
    if pronto is not None:
        return pronto
    c = classificar_central(noticia.origem_central) if noticia.origem_central_id else classificar_noticia(noticia)
    estadual = c.confiavel and c.uf and c.abrangencia in (ABRANGENCIA_ESTADUAL, ABRANGENCIA_MUNICIPAL)
    lugar = {
        'uf': c.uf if estadual else uf_portal,
        'cidade': c.cidade if estadual and c.abrangencia in (ABRANGENCIA_ESTADUAL, ABRANGENCIA_MUNICIPAL) else '',
        'origem': 'texto' if estadual else 'portal',
        'abrangencia': c.abrangencia,
        'confiavel': bool(c.confiavel),
        'fora_do_estado': bool(estadual and uf_portal and c.uf != uf_portal),
    }
    cache.set(chave, lugar, 60 * 60 * 12)
    return lugar


def lugar_da_consulta(consulta, uf_portal):
    """Município ou estado de uma busca do Google. Nomes que também são palavras comuns
    ("natal", "vitória", "feliz natal") nunca viram município por conta própria."""
    q = ' ' + normalizar(consulta) + ' '
    melhor = None
    for nome_norm, itens in _municipios().items():
        if nome_norm in MUNICIPIOS_AMBIGUOS or len(nome_norm) < 4 or f' {nome_norm} ' not in q:
            continue
        escolhidos = [i for i in itens if i[1] == uf_portal]
        # Fora do estado do portal só entram nomes longos ou compostos: nomes curtos
        # ("Feliz", "Bom", "Novo") são palavras comuns e gerariam cidade falsa.
        if not escolhidos and len(itens) == 1 and (len(nome_norm) >= 8 or ' ' in nome_norm):
            escolhidos = itens
        if len(escolhidos) != 1:
            continue
        if melhor is None or len(nome_norm) > len(melhor[0]):
            melhor = (nome_norm, escolhidos[0])
    if melhor:
        nome, uf, _regiao = melhor[1]
        return {'uf': uf, 'cidade': nome, 'origem': 'texto'}
    # Nome de estado por extenso (o mais longo primeiro: "mato grosso do sul" antes de "mato grosso").
    # "Pará" só vale com acento, porque "para" é a preposição.
    bruto = ' ' + (consulta or '').casefold() + ' '
    for uf, nome in sorted(NOME_DA_UF.items(), key=lambda x: -len(x[1])):
        if uf == 'PA':
            achou = ' pará ' in bruto
        else:
            achou = f' {normalizar(nome)} ' in q
        if achou:
            return {'uf': uf, 'cidade': '', 'origem': 'texto'}
    return {'uf': uf_portal, 'cidade': '', 'origem': 'portal'}


def cidade_ibge(nome, uf):
    """Nome oficial do município a partir de um nome qualquer (acento e caixa não importam)."""
    for n, u, _r in _municipios().get(normalizar(nome), []):
        if u == uf:
            return n
    return ''


# --------------------------------------------------------------------------- análise

def analisar_geografia(*, dias=30, uf='', usar_cache=True):
    dias = dias if dias in (7, 30, 90) else 30
    uf = uf if uf in UFS else ''
    chave = f'portalup_geo:{dias}:{uf}'
    if usar_cache:
        pronto = cache.get(chave)
        if pronto is not None:
            return pronto
    dados = _montar(dias, uf)
    cache.set(chave, dados, CACHE_SEGUNDOS)
    return dados


def _portais_rede():
    from plataforma.models import Portal
    from plataforma.rede_estadual import MARCA

    portais = list(Portal.objects.filter(cliente_nome=MARCA).order_by('nome'))
    por_uf = {}
    for p in portais:
        u = normalizar_uf(p.estado)
        if u and u not in por_uf:
            por_uf[u] = p
    return portais, por_uf


def _montar(dias, uf_foco):
    from noticias.models import Noticia
    from plataforma.models_leitura import ComportamentoLeitura, LeituraDiaria
    from plataforma.models_seo import BuscaDiaria

    hoje = timezone.localdate()
    inicio = hoje - timedelta(days=dias - 1)
    portais, portal_da_uf = _portais_rede()
    ids = [p.pk for p in portais]
    uf_do_portal = {p.pk: normalizar_uf(p.estado) for p in portais}

    # OFERTA: matérias do período e matérias com leitura no período.
    leit = LeituraDiaria.objects.filter(portal_id__in=ids, dia__gte=inicio, noticia__isnull=False)
    leituras_noticia = {r['noticia_id']: r['v'] or 0 for r in leit.values('noticia_id').annotate(v=Sum('visualizacoes'))}
    audiencia_portal = {
        r['portal_id']: r['v'] or 0
        for r in LeituraDiaria.objects.filter(portal_id__in=ids, dia__gte=inicio).values('portal_id').annotate(v=Sum('visualizacoes'))
    }
    comp = {
        r['noticia_id']: r
        for r in ComportamentoLeitura.objects.filter(portal_id__in=ids, dia__gte=inicio)
        .values('noticia_id').annotate(m=Sum('medidas'), s=Sum('segundos'), f=Sum('ate_fim'))
    }
    materias = list(
        Noticia.all_objects.filter(portal_id__in=ids, publicada=True)
        .filter(data_publicacao__date__gte=inicio)
        .select_related('categoria', 'origem_central', 'portal')
    )
    ja = {n.pk for n in materias}
    extras = [i for i in leituras_noticia if i not in ja]
    if extras:
        materias += list(
            Noticia.all_objects.filter(pk__in=extras, publicada=True)
            .select_related('categoria', 'origem_central', 'portal')
        )

    ufs = {u: _linha_uf(u, portal_da_uf.get(u)) for u in sorted(NOME_DA_UF)}
    cidades = defaultdict(lambda: {'materias': 0, 'novas': 0, 'leituras': 0, 'leituras_novas': 0, 'busca': 0, 'cliques': 0, 'leitores': 0})
    categorias = defaultdict(lambda: {'materias': 0, 'leituras': 0})
    qualidade = {'sem_lugar': [], 'fora_do_estado': [], 'total': 0, 'por_texto': 0}
    novas_ids = set()

    for n in materias:
        uf_p = uf_do_portal.get(n.portal_id, '')
        lugar = lugar_da_materia(n, uf_p)
        alvo = ufs.get(lugar['uf'] or uf_p)
        if alvo is None:
            continue
        nova = timezone.localtime(n.data_publicacao).date() >= inicio
        lv = leituras_noticia.get(n.pk, 0)
        alvo['leituras'] += lv
        if nova:
            alvo['materias'] += 1
            alvo['leituras_novas'] += lv
            novas_ids.add(n.pk)
            qualidade['total'] += 1
            if lugar['origem'] == 'texto':
                qualidade['por_texto'] += 1
            if not lugar['confiavel']:
                qualidade['sem_lugar'].append({'id': n.pk, 'titulo': n.titulo, 'portal': n.portal.nome})
            if lugar['fora_do_estado']:
                qualidade['fora_do_estado'].append({'id': n.pk, 'titulo': n.titulo, 'portal': n.portal.nome, 'uf': lugar['uf']})
        c = comp.get(n.pk)
        if c:
            alvo['_medidas'] += c['m'] or 0
            alvo['_segundos'] += c['s'] or 0
            alvo['_fim'] += c['f'] or 0
        if lugar['cidade']:
            nome_cid = cidade_ibge(lugar['cidade'], lugar['uf']) or lugar['cidade']
            reg = cidades[(lugar['uf'], nome_cid)]
            reg['leituras'] += lv
            if nova:
                reg['materias'] += 1
                reg['leituras_novas'] += lv
        cat = (n.categoria.nome if n.categoria_id else 'Sem editoria')
        reg_c = categorias[(lugar['uf'] or uf_p, cat)]
        if nova:
            reg_c['materias'] += 1
        reg_c['leituras'] += lv

    # DEMANDA: consultas do Google, localizadas.
    consultas = list(
        BuscaDiaria.objects.filter(portal_id__in=ids, dia__gte=inicio, tipo=BuscaDiaria.TIPO_CONSULTA)
        .values('portal_id', 'chave').annotate(i=Sum('impressoes'), c=Sum('cliques'))
    )
    tem_busca = bool(consultas)
    for q in consultas:
        lugar = lugar_da_consulta(q['chave'], uf_do_portal.get(q['portal_id'], ''))
        alvo = ufs.get(lugar['uf'])
        if alvo is None:
            continue
        alvo['busca'] += q['i'] or 0
        alvo['cliques'] += q['c'] or 0
        if lugar['cidade']:
            nome_cid = cidade_ibge(lugar['cidade'], lugar['uf']) or lugar['cidade']
            reg = cidades[(lugar['uf'], nome_cid)]
            reg['busca'] += q['i'] or 0
            reg['cliques'] += q['c'] or 0

    # ORIGEM: leitores por estado e cidade (GA4), se já sincronizado.
    tem_origem, origem_por_portal = _origem_leitores(ids, inicio, ufs, cidades)

    for linha in ufs.values():
        m = linha.pop('_medidas'), linha.pop('_segundos'), linha.pop('_fim')
        linha['tempo_medio'] = round(m[1] / m[0]) if m[0] >= 3 else None
        linha['pct_fim'] = _pct(m[2], m[0]) if m[0] >= 3 else None
        linha['por_materia'] = round(linha['leituras_novas'] / linha['materias'], 1) if linha['materias'] else None
        linha['audiencia'] = audiencia_portal.get(linha['portal'].pk, 0) if linha['portal'] else 0

    total_leit = sum(l['leituras'] for l in ufs.values())
    total_mat = sum(l['materias'] for l in ufs.values())
    leit_novas = sum(l['leituras_novas'] for l in ufs.values())
    media_rend = round(leit_novas / total_mat, 1) if total_mat else None

    regioes = _regioes(ufs)
    lista_cidades = _lista_cidades(cidades)
    oportunidades = _oportunidades(
        ufs=ufs, cidades=lista_cidades, media=media_rend, total_leit=total_leit,
        qualidade=qualidade, origem_por_portal=origem_por_portal, tem_busca=tem_busca, tem_origem=tem_origem,
    )
    detalhe = _detalhe_uf(uf_foco, ufs, lista_cidades, categorias, origem_por_portal) if uf_foco else None

    maxima = {k: max((l.get(k) or 0 for l in ufs.values()), default=0) for k in ('por_materia', 'leituras', 'materias', 'busca', 'leitores')}
    for linha in ufs.values():
        linha['mapa'] = {k: (round(100 * (linha.get(k) or 0) / maxima[k]) if maxima[k] else 0) for k in maxima}
        linha['grade'] = GRADE.get(linha['uf'])

    return {
        'dias': dias,
        'inicio': inicio,
        'uf_foco': uf_foco,
        'ufs': list(ufs.values()),
        'regioes': regioes,
        'cidades': lista_cidades[:25],
        'cidades_sem_cobertura': [c for c in lista_cidades if c['materias'] == 0 and (c['busca'] or c['leitores'])][:12],
        'oportunidades': oportunidades,
        'qualidade': {
            'total': qualidade['total'],
            'sem_lugar': qualidade['sem_lugar'][:10], 'n_sem_lugar': len(qualidade['sem_lugar']),
            'fora_do_estado': qualidade['fora_do_estado'][:10], 'n_fora': len(qualidade['fora_do_estado']),
            'pct_por_texto': _pct(qualidade['por_texto'], qualidade['total']),
        },
        'detalhe': detalhe,
        'totais': {
            'leituras': total_leit, 'materias': total_mat, 'media_rendimento': media_rend,
            'ufs_com_materia': sum(1 for l in ufs.values() if l['materias']),
            'cidades_cobertas': sum(1 for c in lista_cidades if c['materias']),
            'impressoes': sum(l['busca'] for l in ufs.values()) if tem_busca else None,
            'leitores': sum(l['leitores'] for l in ufs.values()) if tem_origem else None,
        },
        'tem_busca': tem_busca,
        'tem_origem': tem_origem,
        'poucos_dados': total_leit < MIN_LEITURAS,
        'metricas': METRICAS,
        'gerado_em': timezone.now(),
    }


def _linha_uf(uf, portal):
    return {
        'uf': uf, 'estado': NOME_DA_UF[uf], 'regiao': REGIAO_DA_UF[uf], 'portal': portal,
        'materias': 0, 'leituras': 0, 'leituras_novas': 0, 'busca': 0, 'cliques': 0, 'leitores': 0,
        'leitores_fora': 0, '_medidas': 0, '_segundos': 0, '_fim': 0,
    }


def _origem_leitores(ids, inicio, ufs, cidades):
    """Leitores por estado/cidade (tabela do GA4). Sem a tabela ou sem linhas: 'sem dados'."""
    try:
        from plataforma.models_seo import VisitaGA4Local
    except ImportError:
        return False, {}
    linhas = list(
        VisitaGA4Local.objects.filter(portal_id__in=ids, dia__gte=inicio)
        .values('portal_id', 'uf', 'cidade').annotate(u=Sum('usuarios'))
    )
    if not linhas:
        return False, {}
    por_portal = defaultdict(lambda: {'total': 0, 'proprio': 0, 'ufs': defaultdict(int)})
    from plataforma.models import Portal
    uf_portal = {p.pk: normalizar_uf(p.estado) for p in Portal.objects.filter(pk__in=ids)}
    for r in linhas:
        u = r['u'] or 0
        if r['uf'] in ufs:
            ufs[r['uf']]['leitores'] += u
        if r['uf'] in ufs and r['cidade']:
            nome = cidade_ibge(r['cidade'], r['uf'])
            if nome:
                cidades[(r['uf'], nome)]['leitores'] += u
        p = por_portal[r['portal_id']]
        p['total'] += u
        p['ufs'][r['uf']] += u
        if r['uf'] == uf_portal.get(r['portal_id']):
            p['proprio'] += u
    for pid, p in por_portal.items():
        p['fora'] = p['total'] - p['proprio']
        p['pct_fora'] = _pct(p['fora'], p['total'])
        u = uf_portal.get(pid)
        if u in ufs:
            ufs[u]['leitores_fora'] = p['fora']
    return True, dict(por_portal)


def _regioes(ufs):
    regioes = {}
    for l in ufs.values():
        r = regioes.setdefault(l['regiao'], {'regiao': l['regiao'], 'materias': 0, 'leituras': 0, 'leituras_novas': 0, 'busca': 0, 'ufs': 0})
        r['materias'] += l['materias']
        r['leituras'] += l['leituras']
        r['leituras_novas'] += l['leituras_novas']
        r['busca'] += l['busca']
        r['ufs'] += 1 if l['materias'] else 0
    for r in regioes.values():
        r['por_materia'] = round(r['leituras_novas'] / r['materias'], 1) if r['materias'] else None
    return sorted(regioes.values(), key=lambda r: -r['leituras'])


def _lista_cidades(cidades):
    lista = []
    for (u, nome), v in cidades.items():
        lista.append({
            'uf': u, 'cidade': nome, **v,
            'por_materia': round(v['leituras_novas'] / v['materias'], 1) if v['materias'] else None,
        })
    return sorted(lista, key=lambda c: (-(c['leituras'] + c['busca'] + c['leitores']), c['cidade']))


def _detalhe_uf(uf, ufs, lista_cidades, categorias, origem_por_portal):
    linha = ufs.get(uf)
    if not linha:
        return None
    cats = [
        {'categoria': cat, **v, 'por_materia': round(v['leituras'] / v['materias'], 1) if v['materias'] else None}
        for (u, cat), v in categorias.items() if u == uf
    ]
    cats.sort(key=lambda c: (-(c['por_materia'] or 0), -c['leituras']))
    origem = None
    if linha['portal'] and linha['portal'].pk in origem_por_portal:
        p = origem_por_portal[linha['portal'].pk]
        origem = {
            'total': p['total'], 'pct_fora': p['pct_fora'],
            'ufs': sorted(({'uf': k, 'leitores': v} for k, v in p['ufs'].items() if k), key=lambda x: -x['leitores'])[:8],
        }
    return {
        'linha': linha,
        'cidades': [c for c in lista_cidades if c['uf'] == uf][:20],
        'categorias': cats[:8],
        'origem': origem,
    }


def _oportunidades(*, ufs, cidades, media, total_leit, qualidade, origem_por_portal, tem_busca, tem_origem):
    lista = []
    if total_leit < MIN_LEITURAS or not media:
        lista.append({'nivel': 'info', 'tipo': 'base', 'texto': f'Base ainda pequena ({total_leit} leituras no período). As oportunidades aparecem a partir de {MIN_LEITURAS}.'})
        return lista

    # Estado rende acima da média com poucas matérias: demanda não atendida.
    media_mat = sum(l['materias'] for l in ufs.values()) / max(sum(1 for l in ufs.values() if l['materias']), 1)
    for l in sorted(ufs.values(), key=lambda x: -(x['por_materia'] or 0)):
        if (l['materias'] >= MIN_MATERIAS_UF and l['leituras_novas'] >= MIN_LEITURAS_RENDE
                and l['por_materia'] and l['por_materia'] >= FATOR_ALTO * media):
            msg = f'{l["estado"]}: cada matéria rende {l["por_materia"]} leituras, {round(l["por_materia"] / media, 1)}x a média da rede ({media}). '
            msg += ('Há espaço para publicar mais.' if l['materias'] < media_mat else 'Já recebe volume; mantenha o ritmo e repita as pautas que funcionaram.')
            lista.append({'nivel': 'ok', 'tipo': 'rende', 'uf': l['uf'], 'peso': l['por_materia'], 'texto': msg})
    # Estado com muita oferta e retorno baixo.
    for l in ufs.values():
        if l['materias'] >= max(MIN_MATERIAS_UF, media_mat) and l['por_materia'] is not None and l['por_materia'] <= FATOR_BAIXO * media:
            lista.append({'nivel': 'atencao', 'tipo': 'oferta', 'uf': l['uf'], 'peso': l['materias'],
                          'texto': f'{l["estado"]}: {l["materias"]} matérias novas, mas só {l["por_materia"]} leituras por matéria (média {media}). Revise as pautas ou a capa do portal.'})
    # Cidades com demanda e sem matéria.
    for c in cidades:
        if c['materias']:
            continue
        sinais = []
        if tem_busca and c['busca'] >= MIN_IMPRESSOES_CIDADE:
            sinais.append(f'{c["busca"]} impressões no Google')
        if tem_origem and c['leitores'] >= MIN_LEITORES_CIDADE:
            sinais.append(f'{c["leitores"]} leitores vindos de lá')
        if sinais:
            lista.append({'nivel': 'ok', 'tipo': 'cidade', 'uf': c['uf'], 'peso': c['busca'] + 5 * c['leitores'],
                          'texto': f'{c["cidade"]} ({c["uf"]}) sem matéria no período, com {" e ".join(sinais)}. Vale uma pauta local.'})
    # Cidades que rendem muito.
    for c in cidades:
        if (c['materias'] >= 2 and c['leituras_novas'] >= MIN_LEITURAS_RENDE
                and c['por_materia'] and c['por_materia'] >= FATOR_ALTO * media):
            lista.append({'nivel': 'ok', 'tipo': 'cidade', 'uf': c['uf'], 'peso': c['por_materia'],
                          'texto': f'{c["cidade"]} ({c["uf"]}): {c["materias"]} matérias com {c["por_materia"]} leituras cada ({round(c["por_materia"] / media, 1)}x a média). Publique mais daqui.'})
    # Leitores de outro estado.
    for l in ufs.values():
        p = origem_por_portal.get(l['portal'].pk) if l['portal'] else None
        if p and p['total'] >= 20 and (p['pct_fora'] or 0) >= 50:
            maior = max((k for k in p['ufs'] if k and k != l['uf']), key=lambda k: p['ufs'][k], default='')
            extra = f' O maior grupo vem de {NOME_DA_UF[maior]} ({p["ufs"][maior]}).' if maior in NOME_DA_UF else ''
            lista.append({'nivel': 'info', 'tipo': 'origem', 'uf': l['uf'], 'peso': p['fora'],
                          'texto': f'{l["portal"].nome}: {p["pct_fora"]}% dos leitores estão fora de {l["estado"]}.{extra} Considere pautas para quem mora fora ou distribuir a outros portais.'})
    # Qualidade geográfica.
    if qualidade['sem_lugar']:
        lista.append({'nivel': 'atencao', 'tipo': 'qualidade', 'peso': len(qualidade['sem_lugar']),
                      'texto': f'{len(qualidade["sem_lugar"])} de {qualidade["total"]} matérias novas sem lugar identificado com segurança. Informe a cidade e a UF ao publicar.'})
    if qualidade['fora_do_estado']:
        lista.append({'nivel': 'atencao', 'tipo': 'qualidade', 'peso': len(qualidade['fora_do_estado']),
                      'texto': f'{len(qualidade["fora_do_estado"])} matérias parecem tratar de outro estado que não o do portal onde estão. Confira o destino.'})
    ordem = {'alerta': 0, 'atencao': 1, 'ok': 2, 'info': 3}
    lista.sort(key=lambda o: (ordem.get(o['nivel'], 9), -(o.get('peso') or 0)))
    return lista[:20]
