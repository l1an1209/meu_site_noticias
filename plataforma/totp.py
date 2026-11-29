"""TOTP (RFC 6238) com a biblioteca padrão: compatível com Google Authenticator,
Authy, 1Password e Microsoft Authenticator. Códigos de 6 dígitos, passo de 30 s."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

PASSO = 30
DIGITOS = 6
JANELA = 1  # aceita o código anterior e o próximo (relógio do celular adiantado/atrasado)


def gerar_segredo():
    return base64.b32encode(secrets.token_bytes(20)).decode('ascii').rstrip('=')


def _chave(segredo):
    limpo = (segredo or '').replace(' ', '').upper()
    return base64.b32decode(limpo + '=' * (-len(limpo) % 8))


def codigo(segredo, contador):
    digest = hmac.new(_chave(segredo), struct.pack('>Q', contador), hashlib.sha1).digest()
    deslocamento = digest[-1] & 0x0F
    valor = struct.unpack('>I', digest[deslocamento:deslocamento + 4])[0] & 0x7FFFFFFF
    return str(valor % (10 ** DIGITOS)).zfill(DIGITOS)


def contador_atual(agora=None):
    return int((agora if agora is not None else time.time()) // PASSO)


def verificar(segredo, informado, ultimo_contador=None, agora=None):
    """Devolve o contador aceito, ou None. Recusa reuso de um código já usado."""
    informado = ''.join(ch for ch in str(informado or '') if ch.isdigit())
    if len(informado) != DIGITOS or not segredo:
        return None
    base = contador_atual(agora)
    for delta in range(-JANELA, JANELA + 1):
        contador = base + delta
        if ultimo_contador is not None and contador <= ultimo_contador:
            continue
        if hmac.compare_digest(codigo(segredo, contador), informado):
            return contador
    return None


def uri_provisionamento(segredo, conta, emissor='PortalUP'):
    rotulo = quote(f'{emissor}:{conta}')
    return (
        f'otpauth://totp/{rotulo}?secret={segredo}&issuer={quote(emissor)}'
        f'&algorithm=SHA1&digits={DIGITOS}&period={PASSO}'
    )
