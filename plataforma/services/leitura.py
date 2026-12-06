"""Contagem de leitura no próprio Django, separada do analytics comercial.

Visualização: um GET de página pública, não identificado como robô nem como
equipe logada, no máximo uma vez a cada 30 minutos para a mesma página e o
mesmo leitor. Visita: a primeira visualização desse leitor no portal, no dia.

O leitor é distinguido por um hash do IP, do navegador e do idioma, com um
sal que muda todo dia (e inclui o portal). O hash vive só no cache, por no
máximo 26 horas: o IP nunca é gravado no banco, e o mesmo leitor não pode ser
reconhecido de um dia para o outro. Sem cookie novo.
"""
import hashlib
import logging
from datetime import timedelta
from urllib.parse import urlparse

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone

from plataforma.models_leitura import LeituraDiaria

logger = logging.getLogger(__name__)

JANELA_VISUALIZACAO = 60 * 30
LIMITE_POR_HORA = 60
RETENCAO_DIAS = 730
_ROBOS = (
    'bot', 'spider', 'crawl', 'slurp', 'mediapartners', 'facebookexternalhit',
    'preview', 'wget', 'curl', 'python-requests', 'python-urllib', 'headless', 'scrapy',
    'powershell', 'httpclient', 'libwww', 'go-http-client', 'java/', 'axios', 'node-fetch',
    'postman', 'insomnia', 'monitor', 'uptime', 'pingdom', 'lighthouse', 'gtmetrix',
    'feedfetcher', 'feedly', 'whatsapp/', 'embedly', 'skypeuripreview', 'validator',
    'ahrefs', 'semrush', 'screaming frog', 'render/', 'okhttp/2',
)


def registrar_leitura(request, *, tipo, noticia=None, referencia=''):
    """Registra a leitura. Devolve True só quando ela foi contada (leitor real e não repetido)."""
    try:
        return bool(_registrar(request, tipo=tipo, noticia=noticia, referencia=referencia))
    except Exception:
        logger.exception('Falha ao registrar leitura do portal %s', getattr(getattr(request, 'portal', None), 'pk', None))
        return False


def painel_leituras(*, dias=30, portal_id=None, cidade=''):
    from plataforma.models import Portal
    from plataforma.models_rede import DistribuicaoNoticia
    from plataforma.services.geografia import mesmo_lugar

    dias = dias if dias in (7, 30, 90) else 30
    inicio = timezone.localdate() - timedelta(days=dias - 1)
    qs = LeituraDiaria.objects.filter(dia__gte=inicio)
    if portal_id:
        qs = qs.filter(portal_id=portal_id)
    elif cidade:
        ids = [
            portal.pk for portal in Portal.objects.all().only('id', 'cidade')
            if mesmo_lugar(portal.cidade, cidade)
        ]
        qs = qs.filter(portal_id__in=ids)
    totais = qs.aggregate(
        visualizacoes=Sum('visualizacoes'),
        visitas=Sum('visitas'),
    )
    visualizacoes = totais['visualizacoes'] or 0
    visitas = totais['visitas'] or 0
    por_dia = list(
        qs.values('dia').annotate(visualizacoes=Sum('visualizacoes'), visitas=Sum('visitas')).order_by('dia')
    )
    maior = max((item['visualizacoes'] or 0 for item in por_dia), default=0)
    for item in por_dia:
        item['largura'] = 0 if not maior else round(100 * (item['visualizacoes'] or 0) / maior)
    top_noticias = list(
        qs.exclude(noticia_id=None)
        .values('noticia_id', 'noticia__titulo', 'portal__nome')
        .annotate(visualizacoes=Sum('visualizacoes'))
        .order_by('-visualizacoes', 'noticia__titulo')[:8]
    )
    por_portal = list(
        qs.values('portal_id', 'portal__nome', 'portal__cidade', 'portal__estado')
        .annotate(visualizacoes=Sum('visualizacoes'), visitas=Sum('visitas'))
        .order_by('-visualizacoes', 'portal__nome')[:12]
    )
    por_origem = list(qs.values('origem').annotate(visualizacoes=Sum('visualizacoes')).order_by('-visualizacoes'))
    por_dispositivo = list(
        qs.values('dispositivo').annotate(visualizacoes=Sum('visualizacoes')).order_by('-visualizacoes')
    )
    entregas = DistribuicaoNoticia.objects.filter(
        status=DistribuicaoNoticia.STATUS_PUBLICADO,
        publicado_em__date__gte=inicio,
    )
    if portal_id:
        entregas = entregas.filter(portal_id=portal_id)
    ids_copia = list(entregas.values_list('noticia_id', flat=True))
    leituras_entregues = 0
    if ids_copia:
        leituras_entregues = (
            qs.filter(noticia_id__in=ids_copia).aggregate(n=Sum('visualizacoes'))['n'] or 0
        )
    return {
        'dias': dias,
        'inicio': inicio,
        'visualizacoes': visualizacoes,
        'visitas': visitas,
        'vazio': visualizacoes == 0,
        'por_dia': por_dia,
        'top_noticias': top_noticias,
        'por_portal': por_portal,
        'por_origem': por_origem,
        'por_dispositivo': por_dispositivo,
        'entregas': entregas.count(),
        'leituras_entregues': leituras_entregues,
    }


def expirar_leituras(dias=RETENCAO_DIAS):
    limite = timezone.localdate() - timedelta(days=dias)
    apagadas, _ = LeituraDiaria.objects.filter(dia__lt=limite).delete()
    return apagadas


def _registrar(request, *, tipo, noticia=None, referencia=''):
    if request is None or request.method != 'GET':
        return False
    portal = getattr(request, 'portal', None)
    if portal is None:
        return False
    if _prefetch(request) or _eh_robo(request) or _eh_equipe(request):
        return False
    dispositivo = _dispositivo(request)
    if dispositivo is None:
        return False
    assinatura = _assinatura(request, dispositivo, portal)
    taxa_chave = f'leitura-taxa:{portal.pk}:{assinatura}'
    taxa = cache.get(taxa_chave, 0)
    if taxa >= LIMITE_POR_HORA:
        return False
    ref = (referencia or tipo)[:80]
    dedup = f'leitura:{portal.pk}:{tipo}:{ref}:{assinatura}'
    if cache.get(dedup):
        return False
    hoje = timezone.localdate()
    visita_chave = f'visita:{portal.pk}:{assinatura}:{hoje.isoformat()}'
    nova_visita = not cache.get(visita_chave)
    origem = _origem(request)
    with transaction.atomic():
        try:
            with transaction.atomic():
                linha, _criada = LeituraDiaria.objects.get_or_create(
                    portal=portal,
                    dia=hoje,
                    tipo=tipo,
                    origem=origem,
                    dispositivo=dispositivo,
                    referencia=ref,
                    defaults={'noticia': noticia, 'visualizacoes': 0, 'visitas': 0},
                )
        except IntegrityError:
            linha = LeituraDiaria.objects.get(
                portal=portal,
                dia=hoje,
                tipo=tipo,
                origem=origem,
                dispositivo=dispositivo,
                referencia=ref,
            )
        LeituraDiaria.objects.filter(pk=linha.pk).update(
            visualizacoes=F('visualizacoes') + 1,
            visitas=F('visitas') + (1 if nova_visita else 0),
        )
    cache.set(dedup, 1, JANELA_VISUALIZACAO)
    cache.set(taxa_chave, taxa + 1, 3600)
    if nova_visita:
        cache.set(visita_chave, 1, 60 * 60 * 26)
    try:
        _somar_hora(portal, hoje, timezone.localtime().hour)
    except Exception:
        logger.exception('Falha ao registrar leitura por hora do portal %s', portal.pk)
    return True


def _somar_hora(portal, dia, hora):
    from plataforma.models_leitura import LeituraHoraria

    filtro = {'portal': portal, 'dia': dia, 'hora': hora}
    if LeituraHoraria.objects.filter(**filtro).update(visualizacoes=F('visualizacoes') + 1):
        return
    try:
        with transaction.atomic():
            LeituraHoraria.objects.create(visualizacoes=1, **filtro)
    except IntegrityError:
        LeituraHoraria.objects.filter(**filtro).update(visualizacoes=F('visualizacoes') + 1)


LIMITE_SEGUNDOS = 900
SEGUNDOS_ENGAJADO = 30


def registrar_comportamento(request, *, noticia_id, segundos, ate_fim):
    """Tempo ativo e leitura até o fim de uma notícia. Só vale para leitor que teve a leitura contada,
    e uma vez por leitor e notícia. Devolve True quando gravou."""
    from noticias.models import Noticia
    from plataforma.models_leitura import ComportamentoLeitura

    portal = getattr(request, 'portal', None)
    assinatura = assinatura_leitor(request)
    if portal is None or not assinatura:
        return False
    segundos = max(0, min(int(segundos), LIMITE_SEGUNDOS))
    if segundos < 3:
        return False
    if not cache.get(f'leitura:{portal.pk}:noticia:{noticia_id}:{assinatura}'):
        return False
    if not Noticia.all_objects.filter(pk=noticia_id, portal=portal).exists():
        return False
    if not cache.add(f'sinal:{portal.pk}:{noticia_id}:{assinatura}', 1, 60 * 60 * 6):
        return False
    filtro = {'portal': portal, 'noticia_id': noticia_id, 'dia': timezone.localdate()}
    mudancas = {
        'medidas': F('medidas') + 1,
        'segundos': F('segundos') + segundos,
        'engajadas': F('engajadas') + (1 if segundos >= SEGUNDOS_ENGAJADO else 0),
        'ate_fim': F('ate_fim') + (1 if ate_fim else 0),
    }
    if ComportamentoLeitura.objects.filter(**filtro).update(**mudancas):
        return True
    try:
        with transaction.atomic():
            ComportamentoLeitura.objects.create(
                medidas=1, segundos=segundos,
                engajadas=1 if segundos >= SEGUNDOS_ENGAJADO else 0,
                ate_fim=1 if ate_fim else 0, **filtro,
            )
    except IntegrityError:
        ComportamentoLeitura.objects.filter(**filtro).update(**mudancas)
    return True


def _eh_equipe(request):
    """Quem está logado como equipe (administrador ou membro de portal) não conta como leitor."""
    usuario = getattr(request, 'user', None)
    if usuario is None or not usuario.is_authenticated:
        return False
    return bool(
        usuario.is_staff or usuario.is_superuser or getattr(request, 'membership', None)
    )


def _prefetch(request):
    proposito = (request.META.get('HTTP_PURPOSE') or request.META.get('HTTP_SEC_PURPOSE') or '').casefold()
    return 'prefetch' in proposito


def _eh_robo(request):
    agente = (request.META.get('HTTP_USER_AGENT') or '').casefold()
    if not agente:
        return True
    return any(marca in agente for marca in _ROBOS)


def _dispositivo(request):
    agente = (request.META.get('HTTP_USER_AGENT') or '').casefold()
    if not agente or _eh_robo(request):
        return None
    if 'ipad' in agente or 'tablet' in agente:
        return LeituraDiaria.DISP_TABLET
    if 'mobile' in agente or 'android' in agente or 'iphone' in agente:
        return LeituraDiaria.DISP_MOBILE
    return LeituraDiaria.DISP_DESKTOP


def _assinatura(request, dispositivo, portal):
    from plataforma.security import client_ip

    idioma = (request.META.get('HTTP_ACCEPT_LANGUAGE') or '')[:32]
    agente = (request.META.get('HTTP_USER_AGENT') or '')[:300]
    sal = f'{settings.SECRET_KEY}|{timezone.localdate().isoformat()}|{portal.pk}'
    bruto = f'{sal}|{client_ip(request) or ""}|{dispositivo}|{agente}|{idioma}'
    return hashlib.sha256(bruto.encode('utf-8')).hexdigest()[:24]


def assinatura_leitor(request):
    """Mesma assinatura usada na contagem; None se não for um leitor contável."""
    portal = getattr(request, 'portal', None)
    if portal is None or _eh_robo(request) or _eh_equipe(request):
        return None
    dispositivo = _dispositivo(request)
    return None if dispositivo is None else _assinatura(request, dispositivo, portal)


def _origem(request):
    bruto = request.META.get('HTTP_REFERER') or ''
    if not bruto:
        return LeituraDiaria.ORIGEM_DIRETO
    partes = urlparse(bruto)
    host_ref = (partes.netloc or '').casefold()
    host = (request.get_host() or '').casefold()
    if host and host in host_ref:
        return LeituraDiaria.ORIGEM_INTERNO
    baixo = host_ref
    if any(marca in baixo for marca in ('google.', 'bing.', 'yahoo.', 'duckduckgo.')):
        return LeituraDiaria.ORIGEM_BUSCA
    if any(marca in baixo for marca in ('facebook.', 'instagram.', 't.co', 'twitter.', 'whatsapp.', 'linkedin.')):
        return LeituraDiaria.ORIGEM_SOCIAL
    return LeituraDiaria.ORIGEM_OUTRO
