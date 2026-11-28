"""Séries e listas para os dashboards (Master e cliente).

Tudo vem do banco: contagens por mês, receita das assinaturas ativas,
leituras agregadas e registros de auditoria. Nada é estimado ou inventado.
"""
from datetime import timedelta

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone

MESES_PT = ('jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez')

ROTULOS_AUDITORIA = {
    'login': 'entrou no painel',
    'logout': 'saiu do painel',
    'noticia_criada': 'publicou uma notícia',
    'noticia_editada': 'editou uma notícia',
    'noticia_excluida': 'excluiu uma notícia',
    'portal_bloqueado': 'bloqueou um portal',
    'portal_ativado': 'reativou um portal',
    'plano_alterado': 'alterou um plano',
}


def _inicio_dos_meses(meses):
    agora = timezone.localtime()
    ano, mes = agora.year, agora.month
    inicios = []
    for _ in range(meses):
        inicios.append((ano, mes))
        mes -= 1
        if mes == 0:
            mes, ano = 12, ano - 1
    inicios.reverse()
    return inicios


def serie_mensal(queryset, campo='criado_em', meses=12):
    """Contagem de registros por mês nos últimos `meses` meses (inclui o atual)."""
    inicios = _inicio_dos_meses(meses)
    ano0, mes0 = inicios[0]
    tz = timezone.get_current_timezone()
    desde = timezone.make_aware(timezone.datetime(ano0, mes0, 1), tz)
    linhas = (
        queryset.filter(**{f'{campo}__gte': desde})
        .annotate(m=TruncMonth(campo, tzinfo=tz))
        .values('m')
        .annotate(n=Count('pk'))
    )
    por_mes = {(l['m'].year, l['m'].month): l['n'] for l in linhas if l['m']}
    labels = [f'{MESES_PT[m - 1]}/{str(a)[2:]}' for a, m in inicios]
    valores = [por_mes.get(chave, 0) for chave in inicios]
    return labels, valores


def receita_por_plano():
    """Receita mensal das assinaturas ativas agrupada por plano (valores de tabela)."""
    from plataforma.models import Assinatura

    linhas = (
        Assinatura.objects.filter(status=Assinatura.STATUS_ATIVA, plano__isnull=False)
        .values('plano__nome')
        .annotate(total=Sum('plano__preco_mensal'), qtd=Count('pk'))
        .order_by('-total')
    )
    return [
        {'plano': l['plano__nome'], 'total': float(l['total'] or 0), 'qtd': l['qtd']}
        for l in linhas
    ]


def assinaturas_por_status():
    from plataforma.models import Assinatura

    nomes = dict(Assinatura.STATUS_CHOICES)
    linhas = Assinatura.objects.values('status').annotate(n=Count('pk')).order_by('-n')
    return [{'status': l['status'], 'rotulo': str(nomes.get(l['status'], l['status'])), 'n': l['n']} for l in linhas]


def graficos_master():
    from plataforma.models import Cliente, Portal

    labels, portais = serie_mensal(Portal.objects.all())
    _, clientes = serie_mensal(Cliente.objects.all())
    status = assinaturas_por_status()
    receita = receita_por_plano()
    cores_status = {
        'ativa': '#10b981', 'aguardando_pagamento': '#f59e0b', 'pagamento_pendente': '#fbbf24',
        'atrasada': '#f97316', 'cancelada': '#94a3b8', 'bloqueada': '#ef4444',
    }
    return {
        'crescimento': {
            'labels': labels,
            'series': [
                {'label': 'Novos portais', 'data': portais},
                {'label': 'Novos clientes', 'data': clientes, 'color': '#0ea5e9'},
            ],
            'total_portais_12m': sum(portais),
            'total_clientes_12m': sum(clientes),
        },
        'status': {
            'labels': [s['rotulo'] for s in status],
            'series': [{
                'label': 'Assinaturas',
                'data': [s['n'] for s in status],
                'colors': [cores_status.get(s['status'], '#64748b') for s in status],
            }],
            'itens': status,
        },
        'receita': {
            'labels': [r['plano'] for r in receita],
            'series': [{'label': 'Receita mensal', 'data': [r['total'] for r in receita]}],
            'itens': receita,
        },
    }


def atividade_recente(limite=8, portal=None):
    from plataforma.models import AuditLog

    qs = AuditLog.objects.select_related('usuario', 'portal')
    if portal is not None:
        qs = qs.filter(portal=portal)
    itens = []
    for log in qs[:limite]:
        acao = log.acao or ''
        itens.append({
            'quem': log.usuario.get_username() if log.usuario_id and log.usuario else 'Sistema',
            'texto': ROTULOS_AUDITORIA.get(acao, acao.replace('_', ' ')),
            'objeto': log.objeto,
            'portal': log.portal.nome if log.portal_id and log.portal else '',
            'quando': log.criado_em,
            'icone': _icone_acao(acao),
        })
    return itens


def _icone_acao(acao):
    if 'login' in acao or 'logout' in acao:
        return 'log-in'
    if 'noticia' in acao:
        return 'newspaper'
    if 'portal' in acao:
        return 'building-2'
    if 'plano' in acao or 'assinatura' in acao or 'pagamento' in acao:
        return 'credit-card'
    if 'rede' in acao:
        return 'share-2'
    if 'usuario' in acao or 'membro' in acao:
        return 'user'
    return 'activity'


def leituras_do_portal(portal, dias=30):
    """Visualizações por dia (últimos `dias` dias) a partir das leituras agregadas."""
    from plataforma.models_leitura import LeituraDiaria

    hoje = timezone.localdate()
    inicio = hoje - timedelta(days=dias - 1)
    linhas = (
        LeituraDiaria.objects.filter(portal=portal, dia__gte=inicio)
        .values('dia')
        .annotate(v=Sum('visualizacoes'))
    )
    por_dia = {l['dia']: l['v'] or 0 for l in linhas}
    dias_lista = [inicio + timedelta(days=i) for i in range(dias)]
    valores = [por_dia.get(d, 0) for d in dias_lista]
    return {
        'labels': [d.strftime('%d/%m') for d in dias_lista],
        'series': [{'label': 'Leituras', 'data': valores}],
        'total': sum(valores),
    }


def origem_das_leituras(portal, dias=30):
    from plataforma.models_leitura import LeituraDiaria

    rotulos = {
        'direto': 'Direto', 'busca': 'Buscadores', 'social': 'Redes sociais',
        'interno': 'Navegação interna', 'outro': 'Outros sites',
    }
    inicio = timezone.localdate() - timedelta(days=dias - 1)
    linhas = (
        LeituraDiaria.objects.filter(portal=portal, dia__gte=inicio)
        .values('origem')
        .annotate(v=Sum('visualizacoes'))
        .order_by('-v')
    )
    total = sum(l['v'] or 0 for l in linhas) or 0
    return [
        {
            'rotulo': rotulos.get(l['origem'], l['origem']),
            'v': l['v'] or 0,
            'pct': round(100 * (l['v'] or 0) / total) if total else 0,
        }
        for l in linhas if l['v']
    ]


def mais_lidas_do_portal(portal, dias=30, limite=5):
    from plataforma.models_leitura import LeituraDiaria

    inicio = timezone.localdate() - timedelta(days=dias - 1)
    return list(
        LeituraDiaria.objects.filter(portal=portal, dia__gte=inicio, noticia__isnull=False)
        .values('noticia_id', 'noticia__titulo')
        .annotate(v=Sum('visualizacoes'))
        .order_by('-v')[:limite]
    )


def publicacoes_por_dia(noticias_qs, dias=30):
    hoje = timezone.localdate()
    inicio = hoje - timedelta(days=dias - 1)
    tz = timezone.get_current_timezone()
    desde = timezone.make_aware(timezone.datetime(inicio.year, inicio.month, inicio.day), tz)
    linhas = (
        noticias_qs.filter(data_publicacao__gte=desde)
        .annotate(d=TruncDate('data_publicacao', tzinfo=tz))
        .values('d')
        .annotate(n=Count('pk'))
    )
    por_dia = {l['d']: l['n'] for l in linhas}
    return sum(por_dia.values())
