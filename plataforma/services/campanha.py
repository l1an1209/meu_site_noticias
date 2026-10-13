"""Exibição e clique de campanha local. Sem valor financeiro."""
import hashlib

from django.core.cache import cache
from django.db.models import F
from django.utils import timezone

from plataforma.models_campanha import CampanhaLocal, PreferenciaAnuncio
from plataforma.services.leitura import _eh_robo

SLOTS = PreferenciaAnuncio.SLOTS


def slot_liberado(portal, slot):
    if portal is None or slot not in SLOTS:
        return False
    preferencia = PreferenciaAnuncio.objects.filter(portal=portal).first()
    if preferencia is None:
        return slot != 'rodape'
    return preferencia.slot_ativo(slot)


def campanha_ativa(portal, slot):
    if not slot_liberado(portal, slot):
        return None
    hoje = timezone.localdate()
    return (
        CampanhaLocal.objects.filter(
            portal=portal,
            posicao=slot,
            status=CampanhaLocal.STATUS_APROVADA,
            inicio__lte=hoje,
            fim__gte=hoje,
        )
        .order_by('-pk')
        .first()
    )


def registrar_impressao(request, campanha):
    if campanha is None or _eh_robo(request):
        return
    chave = f'campanha-imp:{campanha.pk}:{_assinatura(request)}'
    if cache.get(chave):
        return
    cache.set(chave, 1, 60 * 30)
    CampanhaLocal.objects.filter(pk=campanha.pk).update(impressoes=F('impressoes') + 1)


def registrar_clique(request, campanha):
    if _eh_robo(request):
        return False
    taxa = cache.get(f'campanha-taxa:{campanha.pk}', 0)
    if taxa >= 120:
        return False
    chave = f'campanha-clique:{campanha.pk}:{_assinatura(request)}'
    if cache.get(chave):
        return False
    cache.set(chave, 1, 60 * 30)
    cache.set(f'campanha-taxa:{campanha.pk}', taxa + 1, 60)
    CampanhaLocal.objects.filter(pk=campanha.pk).update(cliques=F('cliques') + 1)
    return True


def _assinatura(request):
    agente = (request.META.get('HTTP_USER_AGENT') or '')[:80]
    idioma = (request.META.get('HTTP_ACCEPT_LANGUAGE') or '')[:32]
    return hashlib.sha256(f'{agente}|{idioma}'.encode('utf-8')).hexdigest()[:20]
