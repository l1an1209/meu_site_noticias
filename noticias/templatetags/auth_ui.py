"""Componentes das telas de autenticação: ícones SVG inline e campo padronizado."""
from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()

# Traços no estilo Lucide (licença ISC), inline para não depender de CDN.
_ICONES = {
    'user': '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    'mail': '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
    'lock': '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    'eye': '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
    'eye-off': '<path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.53 13.53 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" x2="22" y1="2" y2="22"/>',
    'alert': '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>',
    'check': '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
    'arrow-left': '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
    'arrow-right': '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    'shield': '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
    'key': '<path d="m15.5 7.5 2.3 2.3a1 1 0 0 0 1.4 0l2.1-2.1a1 1 0 0 0 0-1.4L19 4"/><path d="m21 2-9.6 9.6"/><circle cx="7.5" cy="15.5" r="5.5"/>',
    'phone': '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.9.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.91.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92z"/>',
    'tag': '<path d="M12.59 2.59A2 2 0 0 0 11.17 2H4a2 2 0 0 0-2 2v7.17a2 2 0 0 0 .59 1.42l8.7 8.7a2.43 2.43 0 0 0 3.42 0l6.58-6.58a2.43 2.43 0 0 0 0-3.42z"/><circle cx="7.5" cy="7.5" r=".5" fill="currentColor"/>',
    'log-out': '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" x2="9" y1="12" y2="12"/>',
}


@register.simple_tag
def icone(nome, classe='au-ico'):
    corpo = _ICONES.get(nome, '')
    return format_html(
        '<svg class="{}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">{}</svg>',
        classe, mark_safe(corpo),
    )


@register.simple_tag(takes_context=True)
def portal_da_tela(context):
    """Portal cuja marca a tela de acesso assume.

    Só o login (`entrar`) dentro de um portal leva a marca dele: é a porta da
    redação daquele portal. Cadastro, conta e senha são da plataforma (a conta
    vale para todos os portais) e continuam com a identidade PortalUP.
    """
    request = context.get('request')
    if request is None or getattr(request, 'portal_from_compat_fallback', False):
        return None
    match = getattr(request, 'resolver_match', None)
    if not match or match.url_name != 'entrar':
        return None
    return getattr(request, 'portal', None)


@register.simple_tag(takes_context=True)
def manchetes_login(context, portal=None, limite=3):
    """Manchetes reais para a lateral do login.

    No portal do cliente: as últimas do próprio portal (nada de outro portal).
    Na plataforma: as da rede da própria PortalUP (mesma regra da home).
    Nunca derruba a tela de login.
    """
    try:
        if portal is not None:
            from noticias.models import Noticia
            from noticias.templatetags.portal_extras import ha_quanto
            itens = (
                Noticia.all_objects
                .filter(portal=portal, publicada=True, exclusivo_assinantes=False)
                .select_related('categoria')
                .order_by('-data_publicacao')[:limite]
            )
            return [
                {'titulo': n.titulo, 'categoria': n.categoria.nome if n.categoria else '',
                 'url': n.get_absolute_url(), 'quando': ha_quanto(n.data_publicacao), 'uf': portal.estado}
                for n in itens
            ]
        from noticias.templatetags.portal_extras import ha_quanto
        from plataforma.views_vendas import manchetes_da_rede_em_cache
        return [
            {**m, 'quando': ha_quanto(m['publicada'])}
            for m in manchetes_da_rede_em_cache()[:limite]
        ]
    except Exception:
        return []


@register.inclusion_tag('noticias/auth/_campo.html')
def campo_auth(field, icone_nome='', link_url='', link_texto=''):
    """Campo com rótulo, ícone, erro ligado ao input (aria) e ajuda."""
    widget = field.field.widget
    tipo = getattr(widget, 'input_type', '')
    id_campo = field.id_for_label or field.html_name
    if icone_nome == 'auto':
        nome = field.html_name
        if tipo == 'password':
            icone_nome = 'lock'
        elif tipo == 'email' or 'email' in nome:
            icone_nome = 'mail'
        elif 'telefone' in nome or 'whatsapp' in nome:
            icone_nome = 'phone'
        elif tipo == 'select':
            icone_nome = 'tag'
        else:
            icone_nome = 'user'
    descritores = []
    if field.errors:
        descritores.append(f'{id_campo}-erro')
    if field.help_text:
        descritores.append(f'{id_campo}-ajuda')
    attrs = {'class': 'au-input' + (' au-input--icone' if icone_nome else '')}
    if tipo == 'password':
        attrs['class'] += ' au-input--senha'
    if field.errors:
        attrs['aria-invalid'] = 'true'
    if descritores:
        attrs['aria-describedby'] = ' '.join(descritores)
    if tipo == 'select':
        attrs['class'] = 'au-input au-select' + (' au-input--icone' if icone_nome else '')
    return {
        'field': field,
        'widget_html': field.as_widget(attrs=attrs),
        'icone_nome': icone_nome,
        'senha': tipo == 'password',
        'id_campo': id_campo,
        'link_url': link_url,
        'link_texto': link_texto,
    }
