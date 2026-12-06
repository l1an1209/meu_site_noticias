import json

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from plataforma.services.leitura import registrar_comportamento


@csrf_exempt
@require_POST
def sinal_leitura(request):
    """Recebe, no fim da leitura, o tempo ativo e se o leitor chegou ao fim do texto.

    Sempre responde 204: o navegador não precisa saber se o sinal foi aceito.
    """
    try:
        dados = json.loads((request.body or b'{}')[:1000].decode('utf-8'))
        noticia_id = int(dados.get('n'))
        segundos = int(dados.get('s'))
        ate_fim = bool(dados.get('f'))
    except (ValueError, TypeError, UnicodeDecodeError, AttributeError):
        return HttpResponse(status=204)
    try:
        registrar_comportamento(request, noticia_id=noticia_id, segundos=segundos, ate_fim=ate_fim)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Falha ao registrar comportamento de leitura')
    return HttpResponse(status=204)
