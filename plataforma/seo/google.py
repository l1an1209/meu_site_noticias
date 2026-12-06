"""Integração real com Search Console e GA4 via conta de serviço.

Nada é simulado: sem credencial, cada função devolve um diagnóstico dizendo o que falta.

Configuração (variáveis de ambiente no Render):
- GOOGLE_SERVICE_ACCOUNT_JSON  JSON da conta de serviço (texto puro ou base64).
- GSC_PROPERTY                 ex.: sc-domain:portalnoticias.com.br (cobre todos os subdomínios).
- GA4_PROPERTY_ID              número da propriedade GA4 (ex.: 512345678).
A conta de serviço precisa ser adicionada como usuário (leitura) no Search Console e no GA4.
"""
import base64
import json
import logging
from datetime import date, datetime, timedelta
from urllib.parse import quote, urlsplit

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

logger = logging.getLogger(__name__)

ESCOPOS = (
    'https://www.googleapis.com/auth/webmasters.readonly',
    'https://www.googleapis.com/auth/analytics.readonly',
)
URL_GSC = 'https://www.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query'
URL_INSPECAO = 'https://searchconsole.googleapis.com/v1/urlInspection/index:inspect'
URL_GA4 = 'https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport'
# O Search Console consolida dados com ~2-3 dias de atraso.
ATRASO_GSC_DIAS = 3
LIMITE_INSPECOES_POR_EXECUCAO = 200  # cota do Google: 2.000/dia por propriedade


class GoogleNaoConfigurado(Exception):
    pass


def _credencial_bruta():
    bruto = getattr(settings, 'GOOGLE_SERVICE_ACCOUNT_JSON', '') or ''
    if not bruto:
        return None
    texto = bruto.strip()
    if not texto.startswith('{'):
        try:
            texto = base64.b64decode(texto).decode('utf-8')
        except Exception as exc:
            raise GoogleNaoConfigurado('GOOGLE_SERVICE_ACCOUNT_JSON não é JSON nem base64 válido.') from exc
    try:
        dados = json.loads(texto)
    except ValueError as exc:
        raise GoogleNaoConfigurado('GOOGLE_SERVICE_ACCOUNT_JSON não é um JSON válido.') from exc
    if dados.get('type') != 'service_account' or not dados.get('private_key'):
        raise GoogleNaoConfigurado('O JSON informado não é de uma conta de serviço (type=service_account).')
    return dados


def diagnostico():
    """O que está configurado e o que falta, sem chamar o Google."""
    itens = []
    try:
        cred = _credencial_bruta()
        erro_cred = ''
    except GoogleNaoConfigurado as exc:
        cred, erro_cred = None, str(exc)
    itens.append({
        'nome': 'Conta de serviço Google',
        'ok': bool(cred),
        'detalhe': (f'Conta: {cred.get("client_email")}' if cred else
                    erro_cred or 'Falta GOOGLE_SERVICE_ACCOUNT_JSON no Render.'),
    })
    gsc = getattr(settings, 'GSC_PROPERTY', '')
    itens.append({
        'nome': 'Search Console',
        'ok': bool(gsc),
        'detalhe': f'Propriedade: {gsc}' if gsc else
        'Falta GSC_PROPERTY (recomendado: sc-domain:%s, verificada por DNS).' % getattr(settings, 'TENANT_BASE_DOMAIN', ''),
    })
    ga4p = getattr(settings, 'GA4_PROPERTY_ID', '')
    itens.append({
        'nome': 'GA4 — relatórios (API)',
        'ok': bool(ga4p),
        'detalhe': f'Propriedade: {ga4p}' if ga4p else 'Falta GA4_PROPERTY_ID (número da propriedade).',
    })
    ga4m = getattr(settings, 'GA4_MEASUREMENT_ID', '')
    itens.append({
        'nome': 'GA4 — tag nos portais',
        'ok': bool(ga4m),
        'detalhe': f'Medindo com {ga4m} em todos os portais.' if ga4m else
        'Falta GA4_MEASUREMENT_ID (G-XXXXXXX). Sem ele nenhum portal envia dados ao GA4.',
    })
    return {
        'itens': itens,
        'gsc_pronto': bool(cred and gsc),
        'ga4_pronto': bool(cred and ga4p),
    }


def _sessao():
    dados = _credencial_bruta()
    if not dados:
        raise GoogleNaoConfigurado('Falta GOOGLE_SERVICE_ACCOUNT_JSON.')
    import urllib3
    from google.auth.transport.urllib3 import AuthorizedHttp
    from google.oauth2 import service_account

    cred = service_account.Credentials.from_service_account_info(dados, scopes=ESCOPOS)
    return AuthorizedHttp(cred, http=urllib3.PoolManager(timeout=urllib3.Timeout(connect=10, read=60)))


def _post(sessao, url, corpo):
    resp = sessao.request(
        'POST', url, body=json.dumps(corpo).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
    )
    texto = resp.data.decode('utf-8', errors='replace')
    if resp.status >= 400:
        try:
            msg = json.loads(texto).get('error', {}).get('message', texto)
        except ValueError:
            msg = texto
        raise RuntimeError(f'Google respondeu {resp.status}: {msg[:300]}')
    return json.loads(texto or '{}')


def _mapa_hosts():
    """{host_público: portal} de todos os portais (subdomínio e domínio próprio)."""
    from plataforma.models import Portal
    from plataforma.urls_portal import host_publico_portal

    mapa = {}
    for portal in Portal.objects.all():
        host = host_publico_portal(portal)
        if host:
            mapa[host] = portal
        mapa.setdefault(portal.host_previsto.lower(), portal)
    return mapa


def _noticia_da_url(url, portal):
    from noticias.models import Noticia

    partes = urlsplit(url).path.strip('/').split('/')
    if len(partes) >= 2 and partes[0] == 'noticia' and partes[1].isdigit():
        return Noticia.all_objects.filter(pk=int(partes[1]), portal=portal).first()
    return None


def _registrar(fonte):
    from plataforma.models_seo import SincronizacaoGoogle
    return SincronizacaoGoogle.objects.create(fonte=fonte)


def _concluir(reg, ok, linhas=0, mensagem=''):
    reg.ok = ok
    reg.linhas = linhas
    reg.mensagem = mensagem[:2000]
    reg.concluido_em = timezone.now()
    reg.save()
    return reg


def sincronizar_search_console(dias=7, sessao=None):
    """Baixa consultas e páginas por dia e grava por portal (host da página)."""
    from plataforma.models_seo import BuscaDiaria, SincronizacaoGoogle

    reg = _registrar(SincronizacaoGoogle.FONTE_GSC)
    try:
        prop = getattr(settings, 'GSC_PROPERTY', '')
        if not prop:
            raise GoogleNaoConfigurado('Falta GSC_PROPERTY.')
        sessao = sessao or _sessao()
        fim = date.today() - timedelta(days=ATRASO_GSC_DIAS)
        inicio = fim - timedelta(days=max(1, dias) - 1)
        hosts = _mapa_hosts()
        url = URL_GSC.format(site=quote(prop, safe=''))
        total = 0
        # Página: dá o portal (pelo host) e a notícia. Consulta+página: dá a consulta por portal.
        for dimensoes in (['date', 'page'], ['date', 'page', 'query']):
            inicio_linha = 0
            acumulado = {}
            while True:
                resp = _post(sessao, url, {
                    'startDate': inicio.isoformat(), 'endDate': fim.isoformat(),
                    'dimensions': dimensoes, 'rowLimit': 25000, 'startRow': inicio_linha,
                    'dataState': 'final',
                })
                linhas = resp.get('rows') or []
                for linha in linhas:
                    chaves = linha['keys']
                    dia = chaves[0]
                    pagina = chaves[1]
                    portal = hosts.get((urlsplit(pagina).hostname or '').lower())
                    if portal is None:
                        continue
                    if len(chaves) == 2:
                        chave = (portal.pk, dia, BuscaDiaria.TIPO_PAGINA, pagina[:500])
                    else:
                        chave = (portal.pk, dia, BuscaDiaria.TIPO_CONSULTA, chaves[2][:500])
                    item = acumulado.setdefault(chave, {'cliques': 0, 'impressoes': 0, 'pos_peso': 0.0, 'portal': portal, 'pagina': pagina})
                    item['cliques'] += int(linha.get('clicks', 0))
                    item['impressoes'] += int(linha.get('impressions', 0))
                    item['pos_peso'] += float(linha.get('position', 0)) * int(linha.get('impressions', 0))
                if len(linhas) < 25000:
                    break
                inicio_linha += 25000
            with transaction.atomic():
                for (portal_id, dia, tipo, chave), v in acumulado.items():
                    noticia = _noticia_da_url(v['pagina'], v['portal']) if tipo == BuscaDiaria.TIPO_PAGINA else None
                    BuscaDiaria.objects.update_or_create(
                        portal_id=portal_id, dia=dia, tipo=tipo, chave=chave,
                        defaults={
                            'cliques': v['cliques'], 'impressoes': v['impressoes'],
                            'posicao': round(v['pos_peso'] / v['impressoes'], 2) if v['impressoes'] else 0,
                            'noticia': noticia,
                        },
                    )
                    total += 1
        return _concluir(reg, True, total, f'{inicio:%d/%m} a {fim:%d/%m}: {total} linhas.')
    except Exception as exc:
        logger.warning('Search Console: %s', exc)
        return _concluir(reg, False, 0, f'{type(exc).__name__}: {exc}')


def sincronizar_ga4(dias=7, sessao=None):
    """Usuários, sessões e visualizações por portal (hostName) e dia; e sessões orgânicas."""
    from plataforma.models_seo import SincronizacaoGoogle, VisitaGA4Diaria

    reg = _registrar(SincronizacaoGoogle.FONTE_GA4)
    try:
        prop = getattr(settings, 'GA4_PROPERTY_ID', '')
        if not prop:
            raise GoogleNaoConfigurado('Falta GA4_PROPERTY_ID.')
        sessao = sessao or _sessao()
        url = URL_GA4.format(prop=quote(prop, safe=''))
        periodo = [{'startDate': f'{max(1, dias)}daysAgo', 'endDate': 'yesterday'}]
        geral = _post(sessao, url, {
            'dateRanges': periodo,
            'dimensions': [{'name': 'date'}, {'name': 'hostName'}],
            'metrics': [{'name': 'activeUsers'}, {'name': 'sessions'}, {'name': 'screenPageViews'}],
            'limit': 100000,
        })
        organico = _post(sessao, url, {
            'dateRanges': periodo,
            'dimensions': [{'name': 'date'}, {'name': 'hostName'}],
            'metrics': [{'name': 'sessions'}],
            'dimensionFilter': {'filter': {'fieldName': 'sessionDefaultChannelGroup',
                                           'stringFilter': {'value': 'Organic Search'}}},
            'limit': 100000,
        })
        hosts = _mapa_hosts()
        org = {}
        for linha in organico.get('rows') or []:
            d, h = (v['value'] for v in linha['dimensionValues'])
            org[(d, h.lower())] = int(linha['metricValues'][0]['value'])
        total = 0
        with transaction.atomic():
            for linha in geral.get('rows') or []:
                d, h = (v['value'] for v in linha['dimensionValues'])
                portal = hosts.get(h.lower())
                if portal is None:
                    continue
                m = [int(float(v['value'])) for v in linha['metricValues']]
                VisitaGA4Diaria.objects.update_or_create(
                    portal=portal, dia=datetime.strptime(d, '%Y%m%d').date(),
                    defaults={'usuarios': m[0], 'sessoes': m[1], 'visualizacoes': m[2],
                              'sessoes_organicas': org.get((d, h.lower()), 0)},
                )
                total += 1
        # Geografia dos leitores: falha aqui não derruba a sincronização principal do GA4.
        try:
            geo_linhas = _ga4_local(sessao, url, periodo, hosts)
            extra = f' Local dos leitores: {geo_linhas} linhas.'
        except Exception as exc:
            logger.warning('GA4 local: %s', exc)
            extra = f' Local dos leitores falhou: {type(exc).__name__}: {exc}'
        return _concluir(reg, True, total, f'Últimos {dias} dias: {total} linhas portal/dia.{extra}')
    except Exception as exc:
        logger.warning('GA4: %s', exc)
        return _concluir(reg, False, 0, f'{type(exc).__name__}: {exc}')


def _uf_do_ga4(regiao_id, regiao_nome):
    """UF a partir do regionId ('BR-RO') ou, se faltar, do nome da região."""
    from plataforma.services.geografia import UFS, normalizar_uf

    sigla = (regiao_id or '').split('-')[-1].upper()
    if sigla in UFS:
        return sigla
    nome = (regiao_nome or '').strip()
    if nome.casefold().startswith('state of '):
        nome = nome[9:]
    return normalizar_uf(nome)


def _ga4_local(sessao, url, periodo, hosts):
    """Usuários, sessões e visualizações por portal, dia, estado e cidade (só totais)."""
    from plataforma.models_seo import VisitaGA4Local

    acumulado = {}
    offset = 0
    while True:
        resp = _post(sessao, url, {
            'dateRanges': periodo,
            'dimensions': [{'name': n} for n in ('date', 'hostName', 'country', 'regionId', 'region', 'city')],
            'metrics': [{'name': 'activeUsers'}, {'name': 'sessions'}, {'name': 'screenPageViews'}],
            'limit': 100000, 'offset': offset,
        })
        linhas = resp.get('rows') or []
        for linha in linhas:
            d, host, pais, regiao_id, regiao, cidade = (v['value'] for v in linha['dimensionValues'])
            portal = hosts.get(host.lower())
            if portal is None:
                continue
            uf, cid = '', ''
            if pais == 'Brazil':
                uf = _uf_do_ga4(regiao_id, regiao)
                if uf and cidade and cidade != '(not set)':
                    cid = cidade[:80]
            m = [int(float(v['value'])) for v in linha['metricValues']]
            item = acumulado.setdefault((portal.pk, datetime.strptime(d, '%Y%m%d').date(), uf, cid), [0, 0, 0])
            for i in range(3):
                item[i] += m[i]
        if len(linhas) < 100000:
            break
        offset += 100000
    with transaction.atomic():
        for (portal_id, dia, uf, cid), (u, s, v) in acumulado.items():
            VisitaGA4Local.objects.update_or_create(
                portal_id=portal_id, dia=dia, uf=uf, cidade=cid,
                defaults={'usuarios': u, 'sessoes': s, 'visualizacoes': v},
            )
    return len(acumulado)


def inspecionar_noticias(limite=LIMITE_INSPECOES_POR_EXECUCAO, sessao=None):
    """URL Inspection API: estado real de indexação das notícias canônicas mais recentes."""
    from noticias.models import Noticia
    from plataforma.models_seo import InspecaoIndexacao, SincronizacaoGoogle
    from plataforma.seo.meta import eh_principal, url_noticia

    reg = _registrar(SincronizacaoGoogle.FONTE_INSPECAO)
    try:
        prop = getattr(settings, 'GSC_PROPERTY', '')
        if not prop:
            raise GoogleNaoConfigurado('Falta GSC_PROPERTY.')
        sessao = sessao or _sessao()
        recentes = timezone.now() - timedelta(days=30)
        # Primeiro as nunca inspecionadas; depois as não indexadas mais antigas na fila.
        candidatas = (
            Noticia.all_objects.filter(publicada=True, exclusivo_assinantes=False, data_publicacao__gte=recentes)
            .select_related('portal', 'inspecao_google', 'origem_central')
            .order_by(F('inspecao_google__verificado_em').asc(nulls_first=True), '-data_publicacao')
        )
        feitas = 0
        falhas = []
        for noticia in candidatas:
            if feitas + len(falhas) >= limite or len(falhas) >= 5:
                break
            ja = getattr(noticia, 'inspecao_google', None)
            if ja is not None and ja.indexada and ja.verificado_em > timezone.now() - timedelta(days=7):
                continue
            if not eh_principal(noticia):
                continue
            url = url_noticia(noticia)
            if not url.startswith('http'):
                continue
            try:
                resp = _post(sessao, URL_INSPECAO, {'inspectionUrl': url, 'siteUrl': prop, 'languageCode': 'pt-BR'})
            except Exception as exc:  # uma URL com problema não derruba as demais
                falhas.append(str(exc)[:200])
                continue
            idx = (resp.get('inspectionResult') or {}).get('indexStatusResult') or {}
            rastreio = idx.get('lastCrawlTime')
            InspecaoIndexacao.objects.update_or_create(
                noticia=noticia,
                defaults={
                    'url': url,
                    'veredito': idx.get('verdict', '')[:40],
                    'cobertura': idx.get('coverageState', '')[:200],
                    'estado_indexacao': idx.get('indexingState', '')[:60],
                    'canonical_google': (idx.get('googleCanonical') or '')[:500],
                    'ultimo_rastreio': datetime.fromisoformat(rastreio.replace('Z', '+00:00')) if rastreio else None,
                },
            )
            feitas += 1
        if falhas and not feitas:
            return _concluir(reg, False, 0, 'Nenhuma URL inspecionada. Erro do Google: ' + falhas[0])
        extra = f' {len(falhas)} com erro (ex.: {falhas[0]})' if falhas else ''
        return _concluir(reg, True, feitas, f'{feitas} URLs inspecionadas.{extra}')
    except Exception as exc:
        logger.warning('Inspeção de URL: %s', exc)
        return _concluir(reg, False, 0, f'{type(exc).__name__}: {exc}')


def sincronizar_tudo(dias=7, inspecoes=LIMITE_INSPECOES_POR_EXECUCAO):
    diag = diagnostico()
    resultados = []
    sessao = None
    if diag['gsc_pronto'] or diag['ga4_pronto']:
        try:
            sessao = _sessao()
        except Exception as exc:
            return [{'fonte': 'credencial', 'ok': False, 'mensagem': str(exc)}]
    if diag['gsc_pronto']:
        resultados.append(sincronizar_search_console(dias, sessao))
        if inspecoes:
            resultados.append(inspecionar_noticias(inspecoes, sessao))
    if diag['ga4_pronto']:
        resultados.append(sincronizar_ga4(dias, sessao))
    return resultados
