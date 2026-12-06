"""Inteligência de Audiência: lê as contagens já gravadas e responde "o que está acontecendo e o que fazer".

Só leitura. Não grava nada, não chama serviços externos e usa apenas totais agregados.
Regras simples e explicáveis; cada recomendação diz de onde veio o número.
"""
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from plataforma.models_leitura import ComportamentoLeitura, LeituraDiaria, LeituraHoraria

MIN_DADOS = 30           # abaixo disso (visualizações no período) não há recomendação confiável
MIN_AMOSTRAS = 3         # leituras medidas para falar de tempo médio de uma notícia


def _variacao(atual, anterior):
    """Variação percentual; None quando não há período anterior para comparar."""
    if not anterior:
        return None
    return round(100 * (atual - anterior) / anterior)


def _ids_portais(portal_id, cidade):
    if portal_id:
        return [portal_id]
    if cidade:
        from plataforma.models import Portal
        from plataforma.services.geografia import mesmo_lugar
        return [p.pk for p in Portal.objects.all().only('id', 'cidade') if mesmo_lugar(p.cidade, cidade)]
    return None


def _titulo(texto, limite=60):
    texto = (texto or '').strip()
    return texto if len(texto) <= limite else texto[: limite - 1].rstrip() + '…'


def analisar_audiencia(*, dias=30, portal_id=None, cidade=''):
    dias = dias if dias in (7, 30, 90) else 30
    hoje = timezone.localdate()
    inicio = hoje - timedelta(days=dias - 1)
    inicio_ant = inicio - timedelta(days=dias)
    fim_ant = inicio - timedelta(days=1)
    ids = _ids_portais(portal_id, cidade)

    def filtrar(qs):
        return qs if ids is None else qs.filter(portal_id__in=ids)

    atual = filtrar(LeituraDiaria.objects.filter(dia__gte=inicio))
    anterior = filtrar(LeituraDiaria.objects.filter(dia__gte=inicio_ant, dia__lte=fim_ant))
    tot = atual.aggregate(v=Sum('visualizacoes'), s=Sum('visitas'))
    tot_ant = anterior.aggregate(v=Sum('visualizacoes'), s=Sum('visitas'))
    views, visitas = tot['v'] or 0, tot['s'] or 0
    views_ant, visitas_ant = tot_ant['v'] or 0, tot_ant['s'] or 0

    # Portais: atual x anterior.
    cur_p = {r['portal_id']: r for r in atual.values('portal_id', 'portal__nome', 'portal__estado').annotate(v=Sum('visualizacoes'))}
    ant_p = {r['portal_id']: r['v'] or 0 for r in anterior.values('portal_id').annotate(v=Sum('visualizacoes'))}
    portais = []
    for pid, r in cur_p.items():
        v, a = r['v'] or 0, ant_p.get(pid, 0)
        portais.append({'id': pid, 'nome': r['portal__nome'], 'uf': r['portal__estado'], 'atual': v, 'anterior': a, 'variacao': _variacao(v, a)})
    portais.sort(key=lambda x: -x['atual'])

    # Horas do dia (hora local).
    qs_h = LeituraHoraria.objects.filter(dia__gte=inicio)
    if ids is not None:
        qs_h = qs_h.filter(portal_id__in=ids)
    por_hora = {r['hora']: r['v'] or 0 for r in qs_h.values('hora').annotate(v=Sum('visualizacoes'))}
    total_h = sum(por_hora.values())
    maior_h = max(por_hora.values(), default=0)
    horas = [{'hora': h, 'v': por_hora.get(h, 0), 'largura': round(100 * por_hora.get(h, 0) / maior_h) if maior_h else 0} for h in range(24)]
    melhores_horas = sorted((h for h in horas if h['v']), key=lambda h: -h['v'])[:3]

    # Comportamento de leitura (tempo ativo e fim do texto).
    comp = ComportamentoLeitura.objects.filter(dia__gte=inicio)
    if ids is not None:
        comp = comp.filter(portal_id__in=ids)
    c = comp.aggregate(m=Sum('medidas'), s=Sum('segundos'), e=Sum('engajadas'), f=Sum('ate_fim'))
    medidas = c['m'] or 0
    leituras_noticia = atual.filter(tipo=LeituraDiaria.TIPO_NOTICIA).aggregate(v=Sum('visualizacoes'))['v'] or 0
    comportamento = {
        'medidas': medidas,
        'tempo_medio': round((c['s'] or 0) / medidas) if medidas else None,
        'pct_engajadas': round(100 * (c['e'] or 0) / medidas) if medidas else None,
        'pct_fim': round(100 * (c['f'] or 0) / medidas) if medidas else None,
        'cobertura': round(100 * medidas / leituras_noticia) if leituras_noticia else None,
    }
    por_noticia_comp = {
        r['noticia_id']: r for r in comp.values('noticia_id').annotate(m=Sum('medidas'), s=Sum('segundos'), f=Sum('ate_fim'))
    }

    # Notícias: mais lidas (com tempo e fim) e em alta (últimos 2 dias contra o ritmo anterior).
    base_n = atual.filter(tipo=LeituraDiaria.TIPO_NOTICIA).exclude(noticia_id=None)
    top = list(
        base_n.values('noticia_id', 'noticia__titulo', 'portal__nome')
        .annotate(v=Sum('visualizacoes')).order_by('-v', 'noticia__titulo')[:10]
    )
    for item in top:
        r = por_noticia_comp.get(item['noticia_id'])
        ok = bool(r and (r['m'] or 0) >= MIN_AMOSTRAS)
        item['tempo'] = round(r['s'] / r['m']) if ok else None
        item['pct_fim'] = round(100 * (r['f'] or 0) / r['m']) if ok else None
    recente_ini = hoje - timedelta(days=1)
    rec = {r['noticia_id']: r for r in base_n.filter(dia__gte=recente_ini).values('noticia_id', 'noticia__titulo', 'portal__nome').annotate(v=Sum('visualizacoes'))}
    ant = {r['noticia_id']: r['v'] or 0 for r in base_n.filter(dia__lt=recente_ini).values('noticia_id').annotate(v=Sum('visualizacoes'))}
    dias_base = max((recente_ini - inicio).days, 1)
    em_alta = []
    for nid, r in rec.items():
        v = r['v'] or 0
        ritmo = ant.get(nid, 0) / dias_base
        score = (v / 2) / max(ritmo, 0.5)
        if v >= 3 and score >= 2:
            em_alta.append({'noticia_id': nid, 'titulo': r['noticia__titulo'], 'portal': r['portal__nome'], 'recente': v, 'ritmo': round(ritmo, 1), 'score': round(score, 1)})
    em_alta.sort(key=lambda x: (-x['score'], -x['recente']))
    em_alta = em_alta[:5]

    origens = {r['origem']: r['v'] or 0 for r in atual.values('origem').annotate(v=Sum('visualizacoes'))}

    recs = _recomendacoes(
        views=views, portais=portais, melhores_horas=melhores_horas, total_h=total_h,
        top=top, origens=origens, em_alta=em_alta, comportamento=comportamento,
        ids=ids, dias=dias,
    )
    return {
        'dias': dias,
        'comparacao': {
            'views': views_ant, 'visitas': visitas_ant,
            'var_views': _variacao(views, views_ant), 'var_visitas': _variacao(visitas, visitas_ant),
            'inicio_ant': inicio_ant, 'fim_ant': fim_ant, 'tem': views_ant > 0,
        },
        'portais_var': portais[:12],
        'horas': horas,
        'melhores_horas': melhores_horas,
        'comportamento': comportamento,
        'top_leitura': top,
        'em_alta': em_alta,
        'recomendacoes': recs,
        'poucos_dados': views < MIN_DADOS,
    }


def _recomendacoes(*, views, portais, melhores_horas, total_h, top, origens, em_alta, comportamento, ids, dias):
    lista = []
    if views < MIN_DADOS:
        lista.append({'nivel': 'info', 'texto': f'Ainda há poucos dados ({views} visualizações em {dias} dias). As recomendações aparecem a partir de {MIN_DADOS}.'})
        return lista

    for p in portais:
        if p['anterior'] >= 20 and p['atual'] < 0.7 * p['anterior']:
            lista.append({'nivel': 'alerta', 'texto': f'{p["nome"]} perdeu {abs(p["variacao"])}% das leituras ({p["anterior"]} → {p["atual"]}). Veja se parou de publicar ou se a capa está sem foto.'})
        elif p['anterior'] >= 10 and p['atual'] >= 1.5 * p['anterior']:
            lista.append({'nivel': 'ok', 'texto': f'{p["nome"]} cresceu {p["variacao"]}% ({p["anterior"]} → {p["atual"]}). Vale reforçar as pautas desse portal.'})

    for n in em_alta[:2]:
        lista.append({'nivel': 'ok', 'texto': f'"{_titulo(n["titulo"])}" ({n["portal"]}) está em alta: {n["recente"]} leituras em 2 dias, {n["score"]}x o ritmo anterior. Publique uma continuação ou replique em portais vizinhos.'})

    for n in top:
        if n['tempo'] is None:
            continue
        if n['tempo'] >= 60:
            lista.append({'nivel': 'ok', 'texto': f'"{_titulo(n["noticia__titulo"])}" prende o leitor: {n["tempo"]}s em média e {n["pct_fim"]}% chegam ao fim. Bom modelo de pauta.'})
            break
    for n in top:
        if n['tempo'] is not None and n['v'] >= 10 and n['tempo'] < 10:
            lista.append({'nivel': 'atencao', 'texto': f'"{_titulo(n["noticia__titulo"])}" tem {n["v"]} leituras, mas só {n["tempo"]}s de leitura em média: o título atrai e o texto não segura. Revise a abertura.'})
            break

    if melhores_horas and total_h >= MIN_DADOS:
        ordenadas = sorted(h['hora'] for h in melhores_horas)
        faixa = ', '.join(f'{h}h' for h in ordenadas)
        pct = round(100 * sum(h['v'] for h in melhores_horas) / total_h)
        lista.append({'nivel': 'info', 'texto': f'{pct}% das leituras se concentram em {faixa}. Publique pouco antes desses horários.'})

    total_o = sum(origens.values())
    if total_o >= MIN_DADOS:
        direto = round(100 * origens.get('direto', 0) / total_o)
        busca = round(100 * origens.get('busca', 0) / total_o)
        if direto >= 80 and busca < 5:
            lista.append({'nivel': 'atencao', 'texto': f'{direto}% das leituras chegam sem origem identificada (links diretos, WhatsApp) e só {busca}% da busca do Google. O crescimento depende do SEO e dos títulos.'})

    if ids is None:
        from plataforma.models import Portal
        ativos = Portal.objects.filter(status=Portal.STATUS_ATIVO).count()
        sem = max(ativos - len(portais), 0)
        if sem:
            lista.append({'nivel': 'atencao', 'texto': f'{sem} portal(is) ativo(s) sem nenhuma leitura no período.'})
    return lista
