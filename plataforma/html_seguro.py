"""Sanitização de HTML de anúncios (código fornecido por clientes).

Clientes precisam colar código de redes de anúncio (ex.: AdSense), então
`<script>` e `<iframe>` são permitidos, mas somente quando apontam para
domínios confiáveis. Todo o resto é removido ou escapado:

- scripts inline só são aceitos se forem o snippet padrão de inicialização do AdSense;
- atributos `on*`, `javascript:` e CSS perigoso são removidos;
- tags desconhecidas são descartadas, mas o texto delas é preservado escapado;
- o resultado é sempre balanceado (tags abertas são fechadas no fim).

A sanitização roda na saída (renderização). O HTML original permanece no banco.
"""
import re
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit

from django.conf import settings
from django.utils.safestring import mark_safe

# Domínios de redes de anúncio aceitos. Sufixos: "x.com" aceita "x.com" e "*.x.com".
DOMINIOS_SCRIPT_CONFIAVEIS = (
    'pagead2.googlesyndication.com',
    'googlesyndication.com',
    'googletagservices.com',
    'googleadservices.com',
    'adservice.google.com',
    'securepubads.g.doubleclick.net',
    'doubleclick.net',
    'cdn.taboola.com',
    'cdn.outbrain.com',
)
DOMINIOS_FRAME_CONFIAVEIS = (
    'googlesyndication.com',
    'doubleclick.net',
    'googleadservices.com',
    'taboola.com',
    'outbrain.com',
)

# Snippets inline aceitos (comparados sem espaços em branco).
SCRIPTS_INLINE_PERMITIDOS = {
    '(adsbygoogle=window.adsbygoogle||[]).push({});': '(adsbygoogle = window.adsbygoogle || []).push({});',
}

TAGS_PERMITIDAS = {
    'a', 'img', 'span', 'div', 'p', 'br', 'strong', 'em', 'b', 'i', 'small',
    'ins', 'iframe', 'script', 'section', 'figure', 'figcaption', 'picture',
}
TAGS_VAZIAS = {'img', 'br'}
TAGS_SEM_CONTEUDO = {'style', 'noscript', 'template', 'object', 'embed', 'svg', 'math', 'textarea', 'title'}

ATRIBUTOS_GERAIS = {
    'class', 'id', 'title', 'role', 'aria-label', 'aria-hidden', 'style', 'width', 'height',
    'data-ad-client', 'data-ad-slot', 'data-ad-format', 'data-full-width-responsive',
    'data-rede-slot',
}
ATRIBUTOS_POR_TAG = {
    'a': {'href', 'target', 'rel'},
    'img': {'src', 'alt', 'loading'},
    'script': {'src', 'async', 'crossorigin', 'referrerpolicy'},
    'iframe': {'src', 'loading', 'frameborder', 'scrolling', 'allow', 'allowfullscreen'},
}
ATRIBUTOS_URL = {'href', 'src'}
ESQUEMAS_LINK = {'http', 'https', ''}

_CSS_PERIGOSO = re.compile(r'expression|url\s*\(|javascript|behavior|@import|\\|-moz-binding', re.IGNORECASE)


def _dominios_confiaveis(nome_setting, padrao):
    extras = getattr(settings, nome_setting, ())
    return tuple(padrao) + tuple(extras)


def _host_confiavel(url, dominios):
    partes = urlsplit(url)
    if partes.scheme != 'https' or not partes.hostname:
        return False
    host = partes.hostname.lower()
    return any(host == d or host.endswith('.' + d) for d in dominios)


def _url_segura(valor, tag, atributo, dominios_script, dominios_frame):
    valor = (valor or '').strip()
    if not valor:
        return False
    partes = urlsplit(valor)
    if tag == 'script':
        return _host_confiavel(valor, dominios_script)
    if tag == 'iframe':
        return _host_confiavel(valor, dominios_frame)
    if partes.scheme.lower() not in ESQUEMAS_LINK:
        return False
    if partes.scheme == '' and valor.startswith('//'):
        return False
    return True


class _SanitizadorAnuncio(HTMLParser):
    def __init__(self, dominios_script, dominios_frame):
        super().__init__(convert_charrefs=True)
        self.dominios_script = dominios_script
        self.dominios_frame = dominios_frame
        self.saida = []
        self.abertas = []          # pilha de tags emitidas e ainda não fechadas
        self.ignorando = []        # pilha de tags cujo conteúdo é descartado
        self.script_inline = None  # buffer de script inline em coleta

    # --- helpers -------------------------------------------------------
    def _atributos(self, tag, attrs):
        permitidos = ATRIBUTOS_GERAIS | ATRIBUTOS_POR_TAG.get(tag, set())
        limpos = {}
        for nome, valor in attrs:
            nome = (nome or '').lower()
            if nome.startswith('on') or nome not in permitidos:
                continue
            valor = valor or ''
            if nome in ATRIBUTOS_URL and not _url_segura(
                valor, tag, nome, self.dominios_script, self.dominios_frame
            ):
                continue
            if nome == 'style' and _CSS_PERIGOSO.search(valor):
                continue
            if nome == 'target' and valor != '_blank':
                continue
            limpos[nome] = valor
        if tag == 'a':
            limpos['rel'] = 'noopener nofollow sponsored'
        if tag == 'script' and 'src' not in limpos:
            return None  # script só com src confiável
        if tag == 'script':
            limpos.setdefault('async', '')
            limpos.setdefault('crossorigin', 'anonymous')
        return limpos

    def _montar(self, tag, limpos):
        partes = [tag]
        for nome, valor in limpos.items():
            if valor == '' and nome in ('async', 'allowfullscreen'):
                partes.append(nome)
            else:
                partes.append(f'{nome}="{escape(valor, quote=True)}"')
        return '<' + ' '.join(partes) + '>'

    # --- HTMLParser ----------------------------------------------------
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self.ignorando:
            if tag in TAGS_SEM_CONTEUDO:
                self.ignorando.append(tag)
            return
        if tag in TAGS_SEM_CONTEUDO:
            self.ignorando.append(tag)
            return
        if tag == 'script':
            nomes = {(n or '').lower() for n, _ in attrs}
            if 'src' not in nomes:
                # Inline: só o snippet padrão do AdSense é aceito, decidido no fim do bloco.
                self.script_inline = ''
                self.ignorando.append('script')
                return
            limpos = self._atributos(tag, attrs)
            self.script_inline = None
            self.ignorando.append('script')  # conteúdo de script com src é descartado
            if limpos is not None and 'src' in limpos:
                self.saida.append(self._montar('script', limpos) + '</script>')
            return
        if tag not in TAGS_PERMITIDAS:
            return
        limpos = self._atributos(tag, attrs)
        if tag == 'iframe' and 'src' not in limpos:
            self.ignorando.append('iframe')  # origem não confiável: descarta o frame inteiro
            return
        self.saida.append(self._montar(tag, limpos))
        if tag not in TAGS_VAZIAS:
            self.abertas.append(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.ignorando:
            if self.ignorando[-1] == tag:
                self.ignorando.pop()
                if tag == 'script' and self.script_inline is not None:
                    codigo = re.sub(r'\s+', '', self.script_inline)
                    if codigo in SCRIPTS_INLINE_PERMITIDOS:
                        self.saida.append(
                            '<script>' + SCRIPTS_INLINE_PERMITIDOS[codigo] + '</script>'
                        )
                    self.script_inline = None
            return
        if tag in TAGS_VAZIAS or tag not in self.abertas:
            return
        while self.abertas:
            fechada = self.abertas.pop()
            self.saida.append(f'</{fechada}>')
            if fechada == tag:
                break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in TAGS_VAZIAS:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.ignorando:
            if self.ignorando[-1] == 'script' and self.script_inline is not None:
                self.script_inline += data
            return
        self.saida.append(escape(data, quote=False))

    def handle_comment(self, data):
        return

    def handle_decl(self, decl):
        return

    def handle_pi(self, data):
        return

    def unknown_decl(self, data):
        return

    def close(self):
        super().close()
        while self.abertas:
            self.saida.append(f'</{self.abertas.pop()}>')
        return ''.join(self.saida)


def sanitizar_codigo_anuncio(html):
    """Devolve HTML seguro para renderizar. Entrada vazia vira string vazia."""
    if not html:
        return ''
    parser = _SanitizadorAnuncio(
        _dominios_confiaveis('ADS_SCRIPT_DOMAINS_EXTRA', DOMINIOS_SCRIPT_CONFIAVEIS),
        _dominios_confiaveis('ADS_FRAME_DOMAINS_EXTRA', DOMINIOS_FRAME_CONFIAVEIS),
    )
    parser.feed(str(html))
    return mark_safe(parser.close())
