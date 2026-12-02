"""Vídeo por link (YouTube ou Vimeo) em vez de arquivo.

Aceita só endereços que a gente consegue transformar em player oficial e confirma,
antes de salvar, que o vídeo existe e permite incorporação. Link quebrado, privado,
apagado ou com incorporação bloqueada é recusado, para não publicar player vazio.
"""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlparse
from urllib.request import Request, urlopen

_ID_YOUTUBE = re.compile(r'^[A-Za-z0-9_-]{11}$')
_ID_VIMEO = re.compile(r'^\d{6,12}$')
_HOSTS_YOUTUBE = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtube-nocookie.com', 'www.youtube-nocookie.com'}
_HOSTS_VIMEO = {'vimeo.com', 'www.vimeo.com', 'player.vimeo.com'}
TIMEOUT_SEGUNDOS = 8


def interpretar_link(url):
    """Devolve ('youtube'|'vimeo', id) ou None se o endereço não for aceito."""
    url = (url or '').strip()
    if not url:
        return None
    if '://' not in url:
        url = 'https://' + url
    try:
        partes = urlparse(url)
    except ValueError:
        return None
    if partes.scheme not in ('http', 'https'):
        return None
    host = (partes.hostname or '').lower()
    trechos = [t for t in partes.path.split('/') if t]
    if host == 'youtu.be' and trechos:
        ident = trechos[0]
    elif host in _HOSTS_YOUTUBE:
        if partes.path == '/watch':
            ident = (parse_qs(partes.query).get('v') or [''])[0]
        elif len(trechos) >= 2 and trechos[0] in ('embed', 'shorts', 'live', 'v'):
            ident = trechos[1]
        else:
            return None
    elif host in _HOSTS_VIMEO:
        ident = next((t for t in trechos if t.isdigit()), '')
        if _ID_VIMEO.match(ident):
            return ('vimeo', ident)
        return None
    else:
        return None
    if _ID_YOUTUBE.match(ident or ''):
        return ('youtube', ident)
    return None


def url_incorporada(url):
    """Endereço do player para o iframe, ou '' se o link não for aceito."""
    achado = interpretar_link(url)
    if not achado:
        return ''
    provedor, ident = achado
    if provedor == 'youtube':
        return f'https://www.youtube-nocookie.com/embed/{ident}?rel=0'
    return f'https://player.vimeo.com/video/{ident}?dnt=1'


def url_canonica(url):
    achado = interpretar_link(url)
    if not achado:
        return ''
    provedor, ident = achado
    if provedor == 'youtube':
        return f'https://www.youtube.com/watch?v={ident}'
    return f'https://vimeo.com/{ident}'


def confirmar_disponivel(url):
    """True só se o provedor responde que o vídeo existe e pode ser incorporado."""
    canonica = url_canonica(url)
    if not canonica:
        return False
    provedor, _ident = interpretar_link(url)
    if provedor == 'youtube':
        api = 'https://www.youtube.com/oembed?format=json&url=' + quote(canonica, safe='')
    else:
        api = 'https://vimeo.com/api/oembed.json?url=' + quote(canonica, safe='')
    pedido = Request(api, headers={'User-Agent': 'Mozilla/5.0 (compatible; PortalUP-verificador)'})
    try:
        with urlopen(pedido, timeout=TIMEOUT_SEGUNDOS) as resposta:
            if resposta.status != 200:
                return False
            dados = json.loads(resposta.read(65536).decode('utf-8', 'replace'))
    except (HTTPError, URLError, TimeoutError, ValueError, OSError):
        return False
    return bool(dados.get('html') or dados.get('title'))
