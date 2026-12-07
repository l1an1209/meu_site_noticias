"""Passagem de sessão do domínio da plataforma para o subdomínio do portal.

O cookie de sessão vale só para o host em que foi criado (de propósito: um
portal não enxerga a sessão do outro). Ao criar ou configurar o portal, o
cliente recebe um endereço de uso único, válido por poucos segundos, que abre a
sessão no host do próprio portal. Contas de equipe da plataforma não usam esse
caminho: entram sempre com senha (e 2FA).
"""
from django.core import signing
from django.urls import reverse

SAL = 'portalup.entrada'
VALIDADE = 90  # segundos


def url_com_entrada(url_app, usuario, portal):
    """`url_app` é o /app/ absoluto do host do portal."""
    if not getattr(usuario, 'is_authenticated', False) or usuario.is_staff or usuario.is_superuser:
        return url_app
    token = signing.dumps(
        {'u': usuario.pk, 'p': portal.pk, 'h': usuario.get_session_auth_hash(), 'l': str(usuario.last_login)},
        salt=SAL, compress=True,
    )
    base = url_app[: -len(reverse('app_home'))]
    return f"{base}{reverse('app_entrada')}?t={token}"


def usuario_da_entrada(token, portal):
    """Devolve o usuário do token (uma única vez) ou None."""
    from django.contrib.auth.models import User

    from plataforma.models import Membership

    try:
        dados = signing.loads(token or '', salt=SAL, max_age=VALIDADE)
    except signing.BadSignature:
        return None
    if portal is None or dados.get('p') != portal.pk:
        return None
    usuario = User.objects.filter(pk=dados.get('u'), is_active=True, is_staff=False, is_superuser=False).first()
    if usuario is None or usuario.get_session_auth_hash() != dados.get('h'):
        return None
    if not Membership.objects.filter(usuario=usuario, portal=portal, ativo=True).exists():
        return None
    # Uso único: entrar atualiza last_login e o mesmo endereço deixa de valer.
    if str(usuario.last_login) != dados.get('l'):
        return None
    return usuario
