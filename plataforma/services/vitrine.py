"""Vitrine comercial dos planos (/comece/ e passo de contratação).

Tudo vem do banco: preço, limites e `Plano.recursos_habilitados`. Nada aqui
promete recurso que o plano não libera: a mesma função `recursos_do_plano`
decide a vitrine e o acesso real (`tem_recurso`).
"""
from decimal import Decimal

from plataforma.models import Plano
from plataforma.recursos import CATALOGO, CODIGOS_LEGADO, recursos_do_plano


def _preco_partes(valor):
    valor = Decimal(valor or 0).quantize(Decimal('0.01'))
    reais, centavos = f'{valor:.2f}'.split('.')
    return reais, centavos


def planos_da_vitrine():
    """Gratuito primeiro, depois os pagos ativos na ordem do Master. Sem legado."""
    gratuito = Plano.objects.filter(ativo=True, codigo='gratuito').first()
    pagos = [
        p for p in Plano.objects.filter(ativo=True).exclude(preco_mensal=0)
        if p.codigo not in CODIGOS_LEGADO
    ]
    return ([gratuito] if gratuito else []) + pagos


def _limites(plano):
    return {
        'usuarios': plano.max_usuarios,
        'storage_mb': plano.max_storage_mb,
        'noticias_mes': plano.max_noticias_mes,  # None = sem limite
    }


def montar_vitrine(destaque='profissional'):
    planos = planos_da_vitrine()
    itens = []
    anterior = None
    recursos_anterior = set()
    for indice, plano in enumerate(planos):
        recursos = recursos_do_plano(plano)
        # "Tudo do anterior, mais:" só quando é verdade (o Master pode montar planos fora de escada).
        herda = anterior is not None and recursos_anterior <= recursos
        base = recursos_anterior if herda else set()
        reais, centavos = _preco_partes(plano.preco_mensal)
        itens.append({
            'plano': plano,
            'indice': indice,
            'gratuito': plano.e_gratuito,
            'destaque': plano.codigo == destaque,
            'reais': reais,
            'centavos': centavos,
            'limites': _limites(plano),
            'recursos': recursos,
            'incluidos': [r for r in CATALOGO if r.codigo in recursos],
            'novos': [r for r in CATALOGO if r.codigo in recursos and r.codigo not in base],
            'herda_de': anterior if herda else None,
            'tem_checkout': bool(plano.checkout_url),
        })
        anterior = plano
        recursos_anterior = recursos

    linhas = []
    for recurso in CATALOGO:
        com = [item for item in itens if recurso.codigo in item['recursos']]
        minimo = com[0]['plano'] if com else None
        exclusivo = len(com) == 1 and len(itens) > 1
        linhas.append({
            'recurso': recurso,
            'celulas': [
                {'ok': recurso.codigo in item['recursos'], 'item': item} for item in itens
            ],
            'minimo': minimo,
            'exclusivo': exclusivo,
        })
    minimos = {linha['recurso'].codigo: linha['minimo'] for linha in linhas}
    return {'itens': itens, 'linhas': linhas, 'minimos': minimos}


def contexto_contratacao(plano):
    """O que o plano escolhido inclui, o que fica de fora e onde está."""
    vitrine = montar_vitrine()
    item = next((i for i in vitrine['itens'] if i['plano'].pk == plano.pk), None)
    recursos = recursos_do_plano(plano)
    fora = []
    for linha in vitrine['linhas']:
        if linha['recurso'].codigo not in recursos:
            fora.append({'recurso': linha['recurso'], 'minimo': linha['minimo']})
    outros = [i for i in vitrine['itens'] if i['plano'].pk != plano.pk]
    reais, centavos = _preco_partes(plano.preco_mensal)
    return {
        'item': item,
        'reais': reais,
        'centavos': centavos,
        'incluidos': [r for r in CATALOGO if r.codigo in recursos],
        'fora': fora,
        'outros_planos': outros,
    }
