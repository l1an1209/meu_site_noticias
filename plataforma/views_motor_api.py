"""Porta de entrada do agente diário do motor: pauta (GET) e envio de matérias (POST), com token."""
import hmac
import json
import logging

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from plataforma.models_motor import MateriaMotor
from plataforma.services.producao_editorial import LIMITE_LOTE_DIA, briefing, registrar_materia

logger = logging.getLogger(__name__)
MAX_CORPO = 600_000


def _autorizado(request):
    """None se autorizado; senão a resposta de erro. Sem MOTOR_API_TOKEN configurado, a porta fica fechada."""
    token = getattr(settings, 'MOTOR_API_TOKEN', '')
    if len(token) < 24:
        return JsonResponse({'erro': 'Entrada do motor não configurada.'}, status=503)
    recebido = request.headers.get('Authorization', '')
    if not recebido.startswith('Bearer ') or not hmac.compare_digest(recebido[7:].strip(), token):
        return JsonResponse({'erro': 'Não autorizado.'}, status=401)
    return None


@csrf_exempt
@never_cache
@require_http_methods(['GET'])
def pauta(request):
    negado = _autorizado(request)
    if negado:
        return negado
    return JsonResponse(briefing(), json_dumps_params={'ensure_ascii': False})


@csrf_exempt
@never_cache
@require_http_methods(['POST'])
def materias(request):
    """Recebe {"materias": [...]}. Cada matéria é validada; as válidas entram em revisão (nunca publicadas)."""
    negado = _autorizado(request)
    if negado:
        return negado
    if len(request.body) > MAX_CORPO:
        return JsonResponse({'erro': 'Corpo grande demais.'}, status=413)
    try:
        corpo = json.loads(request.body or b'{}')
        lista = corpo['materias']
        if not isinstance(lista, list) or not all(isinstance(i, dict) for i in lista):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return JsonResponse({'erro': 'Envie JSON {"materias": [ {...} ]}.'}, status=400)
    enviadas_hoje = MateriaMotor.objects.filter(lote=timezone.localdate()).count()
    resultados = []
    for item in lista[:40]:
        if enviadas_hoje >= LIMITE_LOTE_DIA:
            resultados.append({'ok': False, 'erros': ['Limite diário de matérias atingido.']})
            continue
        try:
            r = registrar_materia(item)
        except Exception:
            logger.exception('Falha ao registrar matéria do motor')
            r = {'ok': False, 'erros': ['Erro interno ao registrar.']}
        enviadas_hoje += 1 if r['ok'] else 0
        resultados.append(r)
    return JsonResponse({'recebidas': len(resultados), 'aceitas': sum(1 for r in resultados if r['ok']), 'resultados': resultados},
                        json_dumps_params={'ensure_ascii': False})
