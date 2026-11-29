"""Central de comando do Master: indicadores e séries a partir do banco real.

Somente leitura. Nada aqui grava, estima ou completa dados: quando não há
registro, a série volta vazia e a tela mostra o estado vazio.
"""
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.core.cache import cache
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone

from noticias.models import Noticia
from plataforma.models import (
    AnalyticsEvent, Assinatura, AuditLog, Cliente, EmailLog, Portal, WebhookEvent,
)

PERIODOS = {
    '7d': ('Últimos 7 dias', 7),
    '30d': ('Últimos 30 dias', 30),
    '90d': ('Últimos 90 dias', 90),
    '12m': ('Últimos 12 meses', 365),
}
PERIODO_PADRAO = '30d'

MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

ROTULOS_ACAO = {
    'plano_alterar': ('Plano editado', 'tags'),
    'monetizacao_alterar': ('Monetização alterada', 'badge-dollar-sign'),
    'portal_recursos': ('Recursos de portal alterados', 'sliders-horizontal'),
    'portal_dominio': ('Domínio de portal alterado', 'globe'),
}


def periodo_de(valor):
    return valor if valor in PERIODOS else PERIODO_PADRAO


def _variacao(atual, anterior):
    """Variação percentual honesta: sem base anterior, não inventa percentual."""
    if not anterior:
        return None
    return round(((atual - anterior) / anterior) * 100)


def _janela(qs, campo, inicio, fim):
    return qs.filter(**{f'{campo}__gte': inicio, f'{campo}__lt': fim}).count()


def _comparativo(qs, campo, dias, agora):
    inicio = agora - timedelta(days=dias)
    anterior = inicio - timedelta(days=dias)
    atual_n = _janela(qs, campo, inicio, agora)
    anterior_n = _janela(qs, campo, anterior, inicio)
    return {'atual': atual_n, 'anterior': anterior_n, 'variacao': _variacao(atual_n, anterior_n)}


def _serie(qs, campo, dias, agora):
    """Série diária (até 90 dias) ou mensal (12 meses), com zeros nos buracos."""
    inicio = agora - timedelta(days=dias)
    tz = timezone.get_current_timezone()
    if dias > 90:
        trunc = TruncMonth(campo, tzinfo=tz)
        dados = dict(
            qs.filter(**{f'{campo}__gte': inicio}).annotate(p=trunc)
            .values('p').annotate(n=Count('id')).values_list('p', 'n')
        )
        dados = {(k.year, k.month): v for k, v in dados.items() if k}
        labels, valores = [], []
        ano, mes = timezone.localtime(agora, tz).year, timezone.localtime(agora, tz).month
        meses = []
        for _ in range(12):
            meses.append((ano, mes))
            mes -= 1
            if mes == 0:
                mes, ano = 12, ano - 1
        for ano, mes in reversed(meses):
            labels.append(f'{MESES[mes - 1]}/{str(ano)[2:]}')
            valores.append(dados.get((ano, mes), 0))
        return labels, valores
    trunc = TruncDate(campo, tzinfo=tz)
    dados = dict(
        qs.filter(**{f'{campo}__gte': inicio}).annotate(p=trunc)
        .values('p').annotate(n=Count('id')).values_list('p', 'n')
    )
    hoje = timezone.localtime(agora, tz).date()
    labels, valores = [], []
    for i in range(dias - 1, -1, -1):
        d = hoje - timedelta(days=i)
        labels.append(d.strftime('%d/%m'))
        valores.append(dados.get(d, 0))
    return labels, valores


def _acumulado(qs, campo, dias, agora):
    """Total acumulado ao fim de cada ponto da série (base real antes do período)."""
    labels, novos = _serie(qs, campo, dias, agora)
    base = qs.filter(**{f'{campo}__lt': agora - timedelta(days=dias)}).count()
    total, acumulado = base, []
    for n in novos:
        total += n
        acumulado.append(total)
    return labels, acumulado


def _receita_registrada(desde=None):
    """Soma dos valores das compras aprovadas registradas (eventos 'purchase')."""
    qs = AnalyticsEvent.objects.filter(tipo='purchase')
    if desde is not None:
        qs = qs.filter(criado_em__gte=desde)
    total = Decimal('0')
    n = 0
    for extra in qs.values_list('extra', flat=True):
        try:
            total += Decimal(str((extra or {}).get('valor') or '0'))
            n += 1
        except (InvalidOperation, TypeError, ValueError):
            continue
    return total, n


def _storage_em_cache(portal):
    """Só lê o valor já calculado; nunca consulta o armazenamento a partir daqui."""
    valor = cache.get(f'tenant:{portal.pk}:storage_bytes')
    if valor is None:
        return None
    return round(valor / (1024 * 1024), 2)


def _atividade_recente(limite=12):
    itens = []
    for r in AuditLog.objects.select_related('usuario', 'portal')[:limite]:
        rotulo, icone = ROTULOS_ACAO.get(r.acao, (r.acao.replace('_', ' ').capitalize(), 'activity'))
        itens.append({
            'quando': r.criado_em,
            'titulo': rotulo,
            'icone': icone,
            'quem': r.usuario.get_username() if r.usuario else 'sistema',
            'portal': r.portal,
            'objeto': f'{r.objeto} #{r.objeto_id}' if r.objeto_id else r.objeto,
        })
    for p in Portal.objects.order_by('-criado_em')[:5]:
        itens.append({
            'quando': p.criado_em, 'titulo': 'Portal criado', 'icone': 'newspaper',
            'quem': p.cliente_nome or 'plataforma', 'portal': p, 'objeto': p.slug,
        })
    for c in Cliente.objects.order_by('-criado_em')[:5]:
        itens.append({
            'quando': c.criado_em, 'titulo': 'Cliente cadastrado', 'icone': 'user-plus',
            'quem': c.nome, 'portal': None, 'objeto': '', 'cliente': c,
        })
    itens.sort(key=lambda i: i['quando'], reverse=True)
    return itens[:limite]


def dados_dashboard(periodo=PERIODO_PADRAO):
    periodo = periodo_de(periodo)
    rotulo, dias = PERIODOS[periodo]
    agora = timezone.now()

    portais = Portal.objects.all()
    status_portais = dict(portais.values_list('status').annotate(n=Count('id')).values_list('status', 'n'))
    total_portais = sum(status_portais.values())
    assin = dict(Assinatura.objects.values_list('status').annotate(n=Count('id')).values_list('status', 'n'))
    ativas = Assinatura.objects.filter(status=Assinatura.STATUS_ATIVA)
    mrr = ativas.aggregate(total=Sum('plano__preco_mensal'))['total'] or Decimal('0')
    pagas = ativas.filter(plano__preco_mensal__gt=0).count()
    receita_total, n_compras = _receita_registrada()
    receita_periodo, n_compras_periodo = _receita_registrada(agora - timedelta(days=dias))
    noticias = Noticia.all_objects.all()

    kpis = {
        'total_portais': total_portais,
        'portais_ativos': status_portais.get(Portal.STATUS_ATIVO, 0),
        'portais_inativos': status_portais.get(Portal.STATUS_INATIVO, 0),
        'portais_bloqueados': status_portais.get(Portal.STATUS_BLOQUEADO, 0),
        'total_clientes': Cliente.objects.count(),
        'clientes_ativos': Cliente.objects.filter(status=Cliente.STATUS_ATIVO).count(),
        'clientes_bloqueados': Cliente.objects.filter(status=Cliente.STATUS_INATIVO).count(),
        'assinaturas_ativas': assin.get(Assinatura.STATUS_ATIVA, 0),
        'assinaturas_pagas': pagas,
        'pagamentos_pendentes': assin.get(Assinatura.STATUS_PENDENTE, 0) + assin.get(Assinatura.STATUS_AGUARDANDO, 0),
        'assinaturas_atrasadas': assin.get(Assinatura.STATUS_ATRASADA, 0),
        'mrr': mrr,
        'receita_total': receita_total,
        'compras_total': n_compras,
        'receita_periodo': receita_periodo,
        'compras_periodo': n_compras_periodo,
        'emails_falha': EmailLog.objects.filter(status__in=[EmailLog.STATUS_FALHOU, EmailLog.STATUS_NAO_CONFIGURADO]).count(),
        'webhooks_erro': WebhookEvent.objects.filter(status=WebhookEvent.STATUS_ERRO).count(),
        'noticias_publicadas': noticias.filter(publicada=True).count(),
        'noticias_total': noticias.count(),
    }

    comparativos = {
        'portais': _comparativo(portais, 'criado_em', dias, agora),
        'clientes': _comparativo(Cliente.objects.all(), 'criado_em', dias, agora),
        'noticias': _comparativo(noticias.filter(publicada=True), 'data_publicacao', dias, agora),
        'assinaturas': _comparativo(Assinatura.objects.all(), 'criado_em', dias, agora),
    }

    lbl_portais, serie_portais = _acumulado(portais, 'criado_em', dias, agora)
    _, serie_clientes = _acumulado(Cliente.objects.all(), 'criado_em', dias, agora)
    lbl_noticias, serie_noticias = _serie(noticias.filter(publicada=True), 'data_publicacao', dias, agora)

    por_estado = list(
        portais.exclude(estado='').values('estado').annotate(n=Count('id')).order_by('-n', 'estado')
    )
    por_portal = list(
        Portal.objects.annotate(
            n=Count('noticias', filter=Q(noticias__publicada=True), distinct=True),
        ).filter(n__gt=0).order_by('-n', 'nome').values('id', 'nome', 'slug', 'n')[:10]
    )
    status_assin = [
        {'label': nome, 'codigo': cod, 'n': assin.get(cod, 0)}
        for cod, nome in Assinatura.STATUS_CHOICES
    ]
    webhooks = dict(WebhookEvent.objects.values_list('status').annotate(n=Count('id')).values_list('status', 'n'))
    emails = dict(EmailLog.objects.values_list('status').annotate(n=Count('id')).values_list('status', 'n'))

    graficos = {
        'crescimento': {
            'labels': lbl_portais,
            'series': [
                {'label': 'Portais', 'data': serie_portais},
                {'label': 'Clientes', 'data': serie_clientes},
            ],
        },
        'noticias': {
            'labels': lbl_noticias,
            'series': [{'label': 'Notícias publicadas', 'data': serie_noticias}],
        },
        'estados': {
            'labels': [e['estado'] for e in por_estado],
            'series': [{'label': 'Portais', 'data': [e['n'] for e in por_estado]}],
        },
        'assinaturas': {
            'labels': [s['label'] for s in status_assin if s['n']],
            'series': [{
                'label': 'Assinaturas',
                'data': [s['n'] for s in status_assin if s['n']],
                'colors': [
                    {'ativa': '#0f766e', 'pagamento_pendente': '#f59e0b', 'aguardando_pagamento': '#fbbf24',
                     'atrasada': '#f97316', 'cancelada': '#94a3b8', 'bloqueada': '#ef4444'}.get(s['codigo'], '#64748b')
                    for s in status_assin if s['n']
                ],
            }],
        },
    }

    integracoes = [
        {
            'nome': 'Webhooks (Kiwify)', 'icone': 'webhook', 'url_nome': 'master_webhooks',
            'total': sum(webhooks.values()), 'erro': webhooks.get(WebhookEvent.STATUS_ERRO, 0),
            'ok': webhooks.get(WebhookEvent.STATUS_PROCESSADO, 0),
        },
        {
            'nome': 'E-mail transacional', 'icone': 'mail', 'url_nome': 'master_configuracoes',
            'total': sum(emails.values()),
            'erro': emails.get(EmailLog.STATUS_FALHOU, 0) + emails.get(EmailLog.STATUS_NAO_CONFIGURADO, 0),
            'ok': emails.get(EmailLog.STATUS_ENVIADO, 0),
        },
    ]
    for item in integracoes:
        item['taxa_ok'] = round(item['ok'] / item['total'] * 100) if item['total'] else None

    return {
        'periodo': periodo,
        'periodo_rotulo': rotulo,
        'periodos': [(k, v[0]) for k, v in PERIODOS.items()],
        'kpis': kpis,
        'comparativos': comparativos,
        'graficos': graficos,
        'tem_crescimento': total_portais > 0 or kpis['total_clientes'] > 0,
        'tem_noticias_periodo': any(serie_noticias),
        'por_estado': por_estado,
        'por_portal': por_portal,
        'por_portal_max': max([p['n'] for p in por_portal], default=0),
        'status_assinaturas': status_assin,
        'integracoes': integracoes,
        'atividade': _atividade_recente(),
        'gerado_em': agora,
    }


def portais_recentes(limite=8):
    itens = list(
        Portal.objects.select_related('plano', 'cliente')
        .annotate(noticias_n=Count('noticias', distinct=True))
        .order_by('-criado_em')[:limite]
    )
    for p in itens:
        p.storage_mb = _storage_em_cache(p)
    return itens
