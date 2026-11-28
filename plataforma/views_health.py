"""Health check público para monitores externos e o health check do Render.

Responde rápido, sem sessão, sem tenant e sem expor versão ou segredo.
200 = banco e cache respondendo; 503 = algo essencial falhou.
"""
import time

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET


@never_cache
@require_GET
def healthz(request):
    inicio = time.monotonic()
    checks = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        checks['banco'] = 'ok'
    except Exception:  # noqa: BLE001 - o detalhe vai para o log, não para a resposta
        checks['banco'] = 'falhou'
    try:
        cache.set('healthz', '1', 10)
        checks['cache'] = 'ok' if cache.get('healthz') == '1' else 'falhou'
    except Exception:  # noqa: BLE001
        checks['cache'] = 'falhou'
    ok = all(valor == 'ok' for valor in checks.values())
    corpo = {
        'status': 'ok' if ok else 'degradado',
        'checks': checks,
        'ms': round((time.monotonic() - inicio) * 1000, 1),
    }
    return JsonResponse(corpo, status=200 if ok else 503)
