"""Dados da página Meu plano: vitrine comparativa e uso do portal.

Só leitura. Não altera Plano, Assinatura nem Portal, e não muda a regra de
quem pode contratar pelo checkout (mesma do template anterior: só quem está
sem plano ou no gratuito vai ao checkout; os demais falam com o suporte).
"""
from django.db.models import Q
from django.utils import timezone

from noticias.models import Noticia
from plataforma.metrics import format_mb, storage_bytes_portal
from plataforma.models import Membership, Plano

CODIGO_RECOMENDADO = 'profissional'

ACAO_ATUAL = 'atual'
ACAO_CHECKOUT = 'checkout'
ACAO_SUPORTE = 'suporte'


def formatar_armazenamento(mb):
    if mb is None:
        return '—'
    if mb >= 1024:
        gb = mb / 1024
        return f'{gb:.0f} GB' if gb == int(gb) else f'{gb:.1f} GB'.replace('.', ',')
    return f'{mb} MB'


def planos_da_vitrine(atual=None):
    """Mesmo critério da landing (só o que está à venda), mais o plano atual do
    portal, que sempre aparece mesmo fora da vitrine (ex.: portais gratuitos)."""
    gratuito = Plano.objects.filter(ativo=True, codigo='gratuito').first()
    if gratuito and not gratuito.exibir_na_vitrine and (atual is None or atual.pk != gratuito.pk):
        gratuito = None
    pagos = list(
        Plano.objects.filter(ativo=True, preco_mensal__gt=0)
        .filter(Q(exibir_na_vitrine=True) | Q(pk=getattr(atual, 'pk', None)))
        .order_by('ordem', 'preco_mensal')
    )
    return ([gratuito] if gratuito else []) + pagos


def _medidor(usado, limite):
    if not limite:
        return {'usado': usado, 'limite': None, 'pct': 0, 'nivel': 'ok'}
    pct = min(100, round((usado / limite) * 100)) if limite else 0
    nivel = 'alto' if pct >= 90 else ('medio' if pct >= 70 else 'ok')
    return {'usado': usado, 'limite': limite, 'pct': pct, 'nivel': nivel}


def contexto_meu_plano(portal):
    atual = portal.plano
    pode_upgrade = atual is None or atual.e_gratuito
    preco_atual = atual.preco_mensal if atual else 0

    vitrine = []
    for plano in planos_da_vitrine(atual):
        if atual is not None and plano.pk == atual.pk:
            acao = ACAO_ATUAL
        elif pode_upgrade and plano.preco_mensal > 0:
            acao = ACAO_CHECKOUT
        else:
            acao = ACAO_SUPORTE
        vitrine.append({
            'plano': plano,
            'acao': acao,
            'atual': acao == ACAO_ATUAL,
            'recomendado': plano.codigo == CODIGO_RECOMENDADO and acao != ACAO_ATUAL,
            'superior': plano.preco_mensal > preco_atual,
            'armazenamento': formatar_armazenamento(plano.max_storage_mb),
            'usuarios': plano.max_usuarios,
            'noticias_mes': plano.max_noticias_mes,
        })

    storage_mb = format_mb(storage_bytes_portal(portal))
    membros = Membership.objects.filter(portal=portal, ativo=True).count()
    inicio_mes = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    noticias_mes = Noticia.all_objects.filter(portal=portal, data_publicacao__gte=inicio_mes).count()

    uso = {
        'armazenamento': _medidor(storage_mb, atual.max_storage_mb if atual else None),
        'armazenamento_usado': formatar_armazenamento(round(storage_mb)) if storage_mb >= 1 else f'{storage_mb:.1f} MB'.replace('.', ','),
        'armazenamento_limite': formatar_armazenamento(atual.max_storage_mb) if atual else '—',
        'usuarios': _medidor(membros, atual.max_usuarios if atual else None),
        'noticias_mes': _medidor(noticias_mes, atual.max_noticias_mes if atual else None),
    }

    from plataforma.recursos import CATALOGO, recursos_do_plano
    matriz = [
        {'recurso': r, 'planos': [r.codigo in recursos_do_plano(i['plano']) for i in vitrine]}
        for r in CATALOGO
    ]
    for item in vitrine:
        incluidos = recursos_do_plano(item['plano'])
        item['n_recursos'] = sum(1 for r in CATALOGO if r.codigo in incluidos)

    indice_atual = next((i for i, item in enumerate(vitrine) if item['atual']), -1)

    return {
        'vitrine': vitrine,
        'indice_atual': indice_atual,
        'matriz_recursos': matriz,
        'uso': uso,
        'pode_upgrade': pode_upgrade,
        'tem_superior': any(item['superior'] for item in vitrine),
    }
