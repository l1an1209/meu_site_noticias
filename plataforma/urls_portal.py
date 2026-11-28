"""URLs canônicas do tenant a partir de slug / host_previsto / custom_domain."""
from plataforma.resolvers import _host_only


def _host_de_custom_domain(valor):
    valor = (valor or '').strip()
    if '://' in valor:
        valor = valor.split('://', 1)[1]
    valor = valor.split('/')[0]
    return _host_only(valor)


def host_publico_portal(portal):
    """Host do site do cliente. custom_domain tem prioridade sobre host_previsto."""
    if portal is None:
        return ''
    custom = _host_de_custom_domain(getattr(portal, 'custom_domain', '') or '')
    if custom:
        return custom
    return (portal.host_previsto or '').strip().lower()


def url_publica_portal(portal, scheme='https'):
    host = host_publico_portal(portal)
    if not host:
        return ''
    return f'{scheme}://{host}/'


def url_app_portal(portal, scheme='https'):
    host = host_publico_portal(portal)
    if not host:
        return ''
    return f'{scheme}://{host}/app/'


_HOSTS_DEV = {'localhost', '127.0.0.1', '[::1]'}


def _eh_host_dev(host):
    host = _host_only(host)
    return host in _HOSTS_DEV or host.endswith('.localhost')


def url_publica_portal_para_request(request, portal, caminho=''):
    """
    URL do portal para links do painel.

    Produção (DEBUG=False) ou host real: a URL canônica de sempre, em https.
    Desenvolvimento (DEBUG=True em localhost/*.localhost/127.0.0.1): o servidor
    local, em http://{slug}.localhost:{porta}/, que o TenantMiddleware resolve
    para o mesmo portal. Nunca troca o tenant: usa o slug do próprio portal.
    """
    from django.conf import settings

    if portal is None:
        return ''
    if request is not None and settings.DEBUG and getattr(portal, 'slug', ''):
        host_atual = request.get_host() or ''
        if _eh_host_dev(host_atual):
            porta = ''
            if host_atual.count(':') == 1 and not host_atual.endswith(']'):
                porta = ':' + host_atual.rsplit(':', 1)[1]
            return f'http://{portal.slug}.localhost{porta}/{caminho}'
    base = url_publica_portal(portal)
    return f'{base}{caminho}' if base else ''
