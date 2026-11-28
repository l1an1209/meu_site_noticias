from django import template

from plataforma.urls_portal import url_app_portal, url_publica_portal, url_publica_portal_para_request

register = template.Library()


@register.filter
def url_site_portal(portal):
    return url_publica_portal(portal)


@register.filter
def url_painel_portal(portal):
    return url_app_portal(portal)


@register.simple_tag(takes_context=True)
def portal_site_url(context, portal):
    """URL do site do portal para links do painel.

    Em produção é igual a url_site_portal. Em desenvolvimento local (DEBUG e host
    localhost/*.localhost/127.0.0.1) aponta para http://{slug}.localhost:{porta}/,
    para o link abrir o servidor local em vez do domínio de produção.
    """
    return url_publica_portal_para_request(context.get('request'), portal)


@register.simple_tag(takes_context=True)
def portal_painel_url(context, portal):
    return url_publica_portal_para_request(context.get('request'), portal, caminho='app/')
