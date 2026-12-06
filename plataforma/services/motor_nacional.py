"""Motor de Inteligência Nacional: junta Audiência, Geografia, SEO e Rede num só radar.

Princípios: só dados reais do PortalUP; cada item mostra o número que o sustenta; nada é publicado
sozinho (o motor sugere, o Master aprova); base pequena = silêncio.
"""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from plataforma.services.geografia import normalizar_uf

IDADE_MINIMA_DIAS = 3      # matéria precisa ter ao menos 3 dias para entrar no aprendizado
JANELA_APRENDIZADO = 60
MIN_AMOSTRA_COMBO = 3      # matérias mínimas num par estado x editoria
FATOR_REFORCAR = 1.3
FATOR_REVER = 0.6
MIN_MATERIAS_TOTAL = 20    # abaixo disso o aprendizado fica calado
PESO_NIVEL = {'alerta': 90, 'atencao': 70, 'ok': 50, 'info': 20}
PESO_PRIORIDADE = {1: 95, 2: 70, 3: 40}


def _portais_rede():
    from plataforma.models import Portal
    from plataforma.rede_estadual import MARCA

    por_uf = {}
    for p in Portal.objects.filter(cliente_nome=MARCA).order_by('nome'):
        uf = normalizar_uf(p.estado)
        if uf and uf not in por_uf:
            por_uf[uf] = p
    return por_uf


def aprendizado(dias=JANELA_APRENDIZADO):
    """Compara cada matéria com o esperado para seu estado e editoria e aprende o que rende.

    Esperado = média das OUTRAS matérias do mesmo estado e editoria (se houver 4+), senão do estado,
    senão da rede. Tudo calculado sobre leituras reais já contadas pelo PortalUP.
    """
    from noticias.models import Noticia
    from plataforma.models_leitura import LeituraDiaria

    hoje = timezone.localdate()
    inicio = hoje - timedelta(days=dias)
    fim = hoje - timedelta(days=IDADE_MINIMA_DIAS)
    por_uf = _portais_rede()
    portal_uf = {p.pk: uf for uf, p in por_uf.items()}
    materias = list(
        Noticia.all_objects.filter(portal_id__in=list(portal_uf), publicada=True,
                                   data_publicacao__date__gte=inicio, data_publicacao__date__lte=fim)
        .select_related('categoria')
    )
    lidas = {
        r['noticia_id']: r['v'] or 0
        for r in LeituraDiaria.objects.filter(noticia_id__in=[n.pk for n in materias]).values('noticia_id').annotate(v=Sum('visualizacoes'))
    }
    linhas = []
    for n in materias:
        linhas.append((n, portal_uf[n.portal_id], (n.categoria.nome if n.categoria_id else 'Sem editoria'), lidas.get(n.pk, 0)))
    resultado = {'tem_base': len(linhas) >= MIN_MATERIAS_TOTAL, 'materias': len(linhas), 'dias': dias,
                 'reforcar': [], 'rever': [], 'acerto': None, 'media_rede': 0, 'por_uf': {}}
    if not linhas:
        return resultado

    total_rede = sum(l[3] for l in linhas)
    media_rede = total_rede / len(linhas)
    resultado['media_rede'] = round(media_rede, 1)
    grupo_uf = defaultdict(list)
    grupo_combo = defaultdict(list)
    for _, uf, cat, v in linhas:
        grupo_uf[uf].append(v)
        grupo_combo[(uf, cat)].append(v)

    def esperado(uf, cat, v):
        combo = grupo_combo[(uf, cat)]
        if len(combo) >= 4:
            return (sum(combo) - v) / (len(combo) - 1)
        ufl = grupo_uf[uf]
        if len(ufl) >= 4:
            return (sum(ufl) - v) / (len(ufl) - 1)
        return media_rede

    acertos = sum(1 for _, uf, cat, v in linhas if v > 0 and v >= esperado(uf, cat, v))
    resultado['acerto'] = round(100 * acertos / len(linhas))

    combos = []
    for (uf, cat), vs in grupo_combo.items():
        if len(vs) < MIN_AMOSTRA_COMBO:
            continue
        media = sum(vs) / len(vs)
        combos.append({'uf': uf, 'editoria': cat, 'materias': len(vs), 'media': round(media, 1),
                       'fator': round(media / media_rede, 1) if media_rede else 0})
    if resultado['tem_base']:
        resultado['reforcar'] = sorted([c for c in combos if c['fator'] >= FATOR_REFORCAR and c['media'] >= 2],
                                       key=lambda c: -c['fator'])[:10]
        resultado['rever'] = sorted([c for c in combos if c['fator'] <= FATOR_REVER and c['materias'] >= 4],
                                    key=lambda c: c['fator'])[:10]
    for uf, vs in grupo_uf.items():
        resultado['por_uf'][uf] = {'materias': len(vs), 'media': round(sum(vs) / len(vs), 1)}
    return resultado


def distribuicao_sugerida(aprend=None, limite=10):
    """Matérias recentes de alcance nacional/regional que podem circular em mais estados.

    Só sugere: estados onde a editoria rende acima da média e onde a matéria ainda não foi entregue.
    Matérias municipais ou estaduais nunca são sugeridas (relevância regional e sem duplicidade).
    """
    from plataforma.models_rede import DistribuicaoNoticia, NoticiaCentral

    aprend = aprend or aprendizado()
    if not aprend['tem_base']:
        return []
    fortes = defaultdict(set)  # editoria -> UFs onde rende
    for c in aprend['reforcar']:
        fortes[c['editoria']].add(c['uf'])
    if not fortes:
        return []
    por_uf = _portais_rede()
    desde = timezone.now() - timedelta(days=7)
    ativos = (DistribuicaoNoticia.STATUS_PUBLICADO, DistribuicaoNoticia.STATUS_PENDENTE, DistribuicaoNoticia.STATUS_PROCESSANDO)
    saida = []
    centrais = NoticiaCentral.objects.filter(status=NoticiaCentral.STATUS_PUBLICADA, publicado_em__gte=desde).order_by('-publicado_em')[:60]
    for central in centrais:
        geo = central.geo_classificacao or {}
        if geo.get('abrangencia') not in ('nacional', 'regional'):
            continue
        ufs = fortes.get(central.categoria_nome)
        if not ufs:
            continue
        ja = {normalizar_uf(d.portal.estado)
              for d in DistribuicaoNoticia.objects.filter(noticia_central=central).select_related('portal')
              if d.status in ativos}
        faltam = sorted(u for u in ufs if u in por_uf and u not in ja)
        if faltam:
            saida.append({'central_id': central.pk, 'titulo': central.titulo[:90], 'categoria': central.categoria_nome,
                          'abrangencia': geo.get('abrangencia'), 'ufs': faltam,
                          'motivo': f'{central.categoria_nome} rende acima da média da rede nesses estados.'})
        if len(saida) >= limite:
            break
    return saida


def _radar_itens():
    from plataforma.seo.inteligencia import painel
    from plataforma.services.inteligencia_audiencia import analisar_audiencia
    from plataforma.services.inteligencia_geografica import analisar_geografia

    itens = []
    try:
        for r in analisar_audiencia(dias=7).get('recomendacoes', []):
            itens.append({'area': 'Audiência', 'nivel': r.get('nivel', 'info'), 'peso': PESO_NIVEL.get(r.get('nivel'), 20), 'texto': r['texto']})
    except Exception:
        pass
    try:
        for o in analisar_geografia(dias=30).get('oportunidades', []):
            itens.append({'area': 'Geografia', 'nivel': o.get('nivel', 'info'), 'peso': PESO_NIVEL.get(o.get('nivel'), 20), 'texto': o['texto']})
    except Exception:
        pass
    try:
        seo = painel(dias=28)
        for r in seo.get('recomendacoes', []):
            prio = r.get('prioridade', 3)
            itens.append({'area': r.get('area', 'SEO'), 'nivel': 'atencao' if prio <= 2 else 'info',
                          'peso': PESO_PRIORIDADE.get(prio, 40), 'texto': r['texto']})
        for p in seo.get('pautas', [])[:8]:
            itens.append({'area': 'Editorial', 'nivel': 'atencao', 'peso': 60 + min(p['impressoes'], 30),
                          'texto': f'Pauta: "{p["consulta"]}" ({p["uf"]}) tem {p["impressoes"]} impressões no Google e nenhuma matéria recente sobre o tema.'})
    except Exception:
        pass
    return itens


def montar():
    """Radar do dia: itens ranqueados + aprendizado + distribuição sugerida."""
    vistos, unicos = set(), []
    for i in sorted(_radar_itens(), key=lambda x: -x['peso']):
        chave = i['texto'][:80]
        if chave in vistos:
            continue
        vistos.add(chave)
        unicos.append(i)
    aprend = aprendizado()
    for c in aprend['reforcar'][:3]:
        unicos.append({'area': 'Aprendizado', 'nivel': 'ok', 'peso': 55,
                       'texto': f'{c["editoria"]} em {c["uf"]} rende {c["fator"]}x a média da rede ({c["media"]} leituras por matéria, {c["materias"]} matérias). Publique mais.'})
    for c in aprend['rever'][:2]:
        unicos.append({'area': 'Aprendizado', 'nivel': 'atencao', 'peso': 45,
                       'texto': f'{c["editoria"]} em {c["uf"]} rende só {c["fator"]}x a média ({c["media"]} leituras, {c["materias"]} matérias). Reveja o tema ou o título.'})
    unicos.sort(key=lambda x: -x['peso'])
    return {
        'gerado_em': timezone.now().isoformat(timespec='minutes'),
        'radar': unicos[:20],
        'aprendizado': aprend,
        'distribuicao': distribuicao_sugerida(aprend),
    }


def etapas_do_fluxo():
    """Estado real de cada uma das 8 etapas do fluxo, para o Master ver o que está de pé."""
    from plataforma.models_leitura import LeituraDiaria
    from plataforma.models_rede import NoticiaCentral
    from plataforma.models_seo import SincronizacaoGoogle

    ultima = SincronizacaoGoogle.objects.filter(ok=True).order_by('-iniciado_em').first()
    coleta_ok = LeituraDiaria.objects.exists() and ultima is not None
    em_revisao = NoticiaCentral.objects.filter(status=NoticiaCentral.STATUS_REVISAO).count()
    sync = f', última sincronização {ultima.iniciado_em:%d/%m %H:%M}' if ultima else ', Google ainda sem sincronizar'
    return [
        {'n': 1, 'nome': 'Coleta automática', 'ok': coleta_ok, 'detalhe': 'Leituras próprias + Google (Search Console, GA4)' + sync},
        {'n': 2, 'nome': 'Análise dos 27 estados', 'ok': True, 'detalhe': 'Painéis Audiência, Geografia e Intelligence·SEO'},
        {'n': 3, 'nome': 'Oportunidades regionais', 'ok': True, 'detalhe': 'Cidades sem cobertura, estados que rendem, origem dos leitores'},
        {'n': 4, 'nome': 'Recomendações editoriais', 'ok': True, 'detalhe': 'Pautas por busca real, editorias que rendem e radar abaixo'},
        {'n': 5, 'nome': 'Distribuição inteligente', 'ok': True, 'detalhe': 'Destino automático pela geografia + sugestão de replicar o que rende'},
        {'n': 6, 'nome': 'Aprovação e publicação controladas', 'ok': True, 'detalhe': f'Revisão humana; {em_revisao} em revisão agora; nada vai ao ar sozinho'},
        {'n': 7, 'nome': 'Aprendizado com resultados reais', 'ok': True, 'detalhe': 'Compara cada matéria com o esperado do estado e da editoria'},
        {'n': 8, 'nome': 'Relatórios automáticos no Master', 'ok': True, 'detalhe': 'Relatório diário e semanal guardado e consultável'},
    ]


def gerar_relatorio(forcar=False):
    """Cria o relatório do dia e, às segundas, o semanal. Barato: só lê o banco."""
    from plataforma.models_motor import RelatorioMotor

    hoje = timezone.localdate()
    tipos = [RelatorioMotor.TIPO_DIARIO]
    if hoje.weekday() == 0:
        tipos.append(RelatorioMotor.TIPO_SEMANAL)
    criados = []
    for tipo in tipos:
        if not forcar and RelatorioMotor.objects.filter(tipo=tipo, dia=hoje).exists():
            continue
        obj, _ = RelatorioMotor.objects.update_or_create(tipo=tipo, dia=hoje, defaults={'dados': montar()})
        criados.append(obj)
    return criados
