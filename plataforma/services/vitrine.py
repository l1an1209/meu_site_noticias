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


def oferta_gratuita():
    """Plano gratuito oferecido ao público, ou None.

    O gratuito pode existir (e atender portais antigos) sem estar à venda: só
    entra na vitrine e no cadastro público se `exibir_na_vitrine` estiver ligado.
    Qualquer plano de preço zero exibido serve (ex.: um futuro "Básico" grátis).
    """
    return (
        Plano.objects.filter(ativo=True, exibir_na_vitrine=True, preco_mensal=0)
        .exclude(codigo__in=CODIGOS_LEGADO)
        .order_by('ordem', 'nome')
        .first()
    )


def planos_pagos_da_vitrine():
    return [
        p for p in Plano.objects.filter(ativo=True, exibir_na_vitrine=True).exclude(preco_mensal=0)
        if p.codigo not in CODIGOS_LEGADO
    ]


def planos_da_vitrine():
    """Gratuito (se oferecido) primeiro, depois os pagos ativos na ordem do Master. Sem legado."""
    gratuito = oferta_gratuita()
    return ([gratuito] if gratuito else []) + planos_pagos_da_vitrine()


def _limites(plano):
    return {
        'usuarios': plano.max_usuarios,
        'storage_mb': plano.max_storage_mb,
        'noticias_mes': plano.max_noticias_mes,  # None = sem limite
    }


def texto_equipe(plano, recursos=None):
    """Como a equipe funciona de verdade: sem 'equipe_editorial' todos entram como administradores."""
    recursos = recursos if recursos is not None else recursos_do_plano(plano)
    n = plano.max_usuarios
    if 'equipe_editorial' in recursos:
        return f'Até {n} pessoas, com papéis de editor, autor e moderador' if n != 1 else '1 pessoa na equipe'
    return f'Até {n} administradores' if n != 1 else '1 administrador'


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
            'equipe_texto': texto_equipe(plano, recursos),
            'papeis': 'equipe_editorial' in recursos,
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


def numeros_da_plataforma():
    """Números reais para a página comercial (nada estimado). Zero = não exibir."""
    from noticias.models import Noticia
    from plataforma.models import Portal

    ativos = Portal.objects.filter(status=Portal.STATUS_ATIVO)
    return {
        'portais_no_ar': ativos.count(),
        'noticias_publicadas': Noticia.all_objects.filter(publicada=True, portal__status=Portal.STATUS_ATIVO).count(),
        'estados': ativos.exclude(estado='').values('estado').distinct().count(),
    }


def _resumo_curto(texto, limite=140):
    """Corta no fim de uma palavra e fecha com reticências (nunca no meio dela)."""
    texto = ' '.join(str(texto).split())
    if len(texto) <= limite:
        return texto
    corte = texto[:limite].rsplit(' ', 1)[0].rstrip(' ,;:.-')
    return corte + '…'


def manchetes_da_rede(limite=6):
    """Últimas notícias reais publicadas nos portais da própria PortalUP.

    Só portais da marca (Rede Estadual e rede de demonstração), ativos, e
    nunca conteúdo exclusivo de assinantes: portal de cliente não aparece na
    vitrine sem autorização. Uma notícia por portal, para mostrar a rede.
    """
    from noticias.models import Noticia
    from plataforma.demo_rede import MARCA_DEMO
    from plataforma.models import Portal
    from plataforma.rede_estadual import MARCA
    from plataforma.urls_portal import url_publica_portal

    candidatas = (
        Noticia.all_objects
        .filter(
            publicada=True, exclusivo_assinantes=False,
            portal__status=Portal.STATUS_ATIVO,
            portal__cliente_nome__in=[MARCA, MARCA_DEMO],
        )
        .select_related('portal', 'categoria')
        .order_by('-data_publicacao')[:limite * 8]
    )
    itens, vistos = [], set()
    for noticia in candidatas:
        if noticia.portal_id in vistos:
            continue
        base = url_publica_portal(noticia.portal)
        if not base:
            continue
        vistos.add(noticia.portal_id)
        try:
            imagem = noticia.imagem.url if noticia.imagem else ''
        except Exception:
            imagem = ''
        itens.append({
            'imagem': imagem,
            'resumo': _resumo_curto(getattr(noticia, 'resumo_curto', '') or ''),
            'titulo': noticia.titulo,
            'categoria': noticia.categoria.nome if noticia.categoria else '',
            'uf': noticia.portal.estado,
            'portal': noticia.portal.nome,
            'portal_url': base,
            'url': base.rstrip('/') + noticia.get_absolute_url(),
            'publicada': noticia.data_publicacao,
        })
        if len(itens) >= limite:
            break
    # O destaque da vitrine é o primeiro com foto: sem foto, entra como linha comum.
    for i, item in enumerate(itens):
        if item['imagem']:
            itens.insert(0, itens.pop(i))
            break
    return itens


def prontidao_kiwify():
    """O que falta configurar para vender cada plano pago pela Kiwify (para o Master)."""
    from django.conf import settings

    segredo = bool(getattr(settings, 'KIWIFY_WEBHOOK_SECRET', ''))
    itens = []
    for plano in planos_pagos_da_vitrine():
        checagens = [
            ('Link de checkout', bool(plano.checkout_url)),
            ('ID do produto Kiwify', bool(plano.kiwify_product_id)),
            ('ID do plano (assinatura) Kiwify', bool(plano.kiwify_plan_id)),
        ]
        itens.append({
            'plano': plano,
            'checagens': checagens,
            'pronto': all(ok for _, ok in checagens) and segredo,
        })
    return {
        'segredo_webhook': segredo,
        'planos': itens,
        'tudo_pronto': bool(segredo and itens and all(i['pronto'] for i in itens)),
    }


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
        'equipe_texto': texto_equipe(plano, recursos),
        'oferta_gratuita': oferta_gratuita(),
        'reais': reais,
        'centavos': centavos,
        'incluidos': [r for r in CATALOGO if r.codigo in recursos],
        'fora': fora,
        'outros_planos': outros,
    }
