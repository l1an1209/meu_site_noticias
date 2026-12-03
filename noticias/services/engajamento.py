"""Curtir e comentar sem cadastro, com proteção contra spam.

Privacidade: o visitante recebe um cookie funcional próprio (``pu_vis``) só
quando curta ou comenta. No banco guardamos apenas um hash dele — nunca o IP.
O limite de frequência usa o cache temporário (expira em minutos).
"""
import hashlib
import re
import secrets
import time

from django.core import signing

COOKIE_VISITANTE = 'pu_vis'
COOKIE_MAX_AGE = 60 * 60 * 24 * 365

_TOKEN_RE = re.compile(r'^[A-Za-z0-9_-]{20,64}$')
_LINK_RE = re.compile(
    r'(https?://|www\.|\b[a-z0-9-]+\.(com|net|org|info|xyz|top|ru|cn|click|link|shop|site)\b)',
    re.IGNORECASE,
)

TEMPO_MINIMO = 3          # segundos entre abrir a página e enviar
TEMPO_MAXIMO = 60 * 60 * 12
_SALT = 'noticias.comentario.tempo'


def token_visitante(request):
    """Cookie bruto do visitante (válido) ou ''."""
    valor = request.COOKIES.get(COOKIE_VISITANTE, '')
    return valor if _TOKEN_RE.match(valor) else ''


def novo_token():
    return secrets.token_urlsafe(24)


def hash_visitante(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()[:32] if token else ''


def id_visitante(request):
    """Hash do visitante atual ('' se ele ainda não tem cookie)."""
    return hash_visitante(token_visitante(request))


def gravar_cookie(response, request, token):
    response.set_cookie(
        COOKIE_VISITANTE, token,
        max_age=COOKIE_MAX_AGE, httponly=True, samesite='Lax',
        secure=request.is_secure(),
    )
    return response


def tem_link(texto):
    return bool(_LINK_RE.search(texto or ''))


def gerar_marca_tempo():
    return signing.dumps(int(time.time()), salt=_SALT)


def marca_tempo_ok(valor):
    """True se o formulário foi aberto há mais de 3 s e menos de 12 h."""
    try:
        aberto = signing.loads(valor or '', salt=_SALT, max_age=TEMPO_MAXIMO)
    except signing.BadSignature:
        return False
    return (time.time() - int(aberto)) >= TEMPO_MINIMO
