"""{% static_v 'css/app.css' %} -> /static/css/app.css?v=<hash do conteúdo>.

Evita que o navegador continue usando CSS/JS antigos depois de um deploy:
a URL muda sempre que o arquivo muda. Sem dependência de collectstatic com
manifest. Em produção o hash é calculado uma vez por processo; em DEBUG é
recalculado a cada requisição para refletir edições locais.
"""
import hashlib
from functools import lru_cache

from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


def _hash_arquivo(caminho):
    encontrado = finders.find(caminho)
    if not encontrado:
        return ''
    if isinstance(encontrado, (list, tuple)):
        encontrado = encontrado[0]
    try:
        with open(encontrado, 'rb') as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:10]
    except OSError:
        return ''


@lru_cache(maxsize=128)
def _hash_cacheado(caminho):
    return _hash_arquivo(caminho)


@register.simple_tag
def static_v(caminho):
    url = static(caminho)
    versao = _hash_arquivo(caminho) if settings.DEBUG else _hash_cacheado(caminho)
    return f'{url}?v={versao}' if versao else url
