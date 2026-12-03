from django.conf import settings
from django.contrib.auth import get_user_model

from plataforma.models import EmailLog
from plataforma.services.email import enviar_email


def _destinatarios_admin(portal=None):
    emails = set()
    extra = getattr(settings, 'NOTIFY_EMAILS', [])
    if extra:
        emails.update(e for e in extra if e)
    if portal and portal.email:
        emails.add(portal.email)
    User = get_user_model()
    if portal is not None:
        for membro in portal.membros.filter(ativo=True).select_related('usuario'):
            if membro.usuario.email:
                emails.add(membro.usuario.email)
    else:
        for user in User.objects.filter(is_staff=True, is_active=True):
            if user.email:
                emails.add(user.email)
    return list(emails)


def enviar_notificacao_admin(assunto, mensagem, portal=None):
    destinatarios = _destinatarios_admin(portal)
    if not destinatarios:
        return False
    ok = True
    for dest in destinatarios:
        resultado = enviar_email(
            dest,
            assunto,
            mensagem,
            tipo=EmailLog.TIPO_ADMIN,
            portal=portal,
        )
        ok = ok and resultado.ok
    return ok


def notificar_comentario(comentario):
    noticia = comentario.noticia
    portal = getattr(noticia, 'portal', None)
    marca = portal.nome if portal else 'Portal'
    retido = not comentario.ativo
    quem = comentario.autor_nome + ('' if comentario.usuario_id else ' (visitante, sem conta)')
    assunto = (
        f'[{marca}] {"Comentário aguardando moderação" if retido else "Novo comentário"}: '
        f'{noticia.titulo[:50]}'
    )
    mensagem = (
        f'{"Comentário retido para moderação (contém link)" if retido else "Novo comentário"} '
        f'no portal {marca}\n\n'
        f'Notícia: {noticia.titulo}\n'
        f'Autor: {quem}\n'
        f'Comentário:\n{comentario.texto}\n\n'
        f'---\nPara {"aprovar" if retido else "ocultar"}: Admin → Comentários (campo "Ativo").'
    )
    return enviar_notificacao_admin(assunto, mensagem, portal)


def notificar_curtida(curtida):
    noticia = curtida.noticia
    usuario = curtida.usuario
    portal = getattr(noticia, 'portal', None)
    marca = portal.nome if portal else 'Portal'
    assunto = f'[{marca}] Nova curtida: {noticia.titulo[:50]}'
    mensagem = (
        f'Nova curtida no portal {marca}\n\n'
        f'Notícia: {noticia.titulo}\n'
        f'Usuário: {usuario.get_username()}\n'
        f'Total de curtidas: {noticia.curtidas.count()}\n'
    )
    return enviar_notificacao_admin(assunto, mensagem, portal)


def notificar_novo_envio(contribuicao):
    portal = getattr(contribuicao, 'portal', None)
    marca = portal.nome if portal else 'Portal'
    assunto = f'[{marca}] Novo envio para análise: {contribuicao.titulo[:50]}'
    midia = []
    if contribuicao.imagem:
        midia.append('foto')
    if contribuicao.video:
        midia.append('vídeo')
    mensagem = (
        f'Novo envio da comunidade\n\n'
        f'Título: {contribuicao.titulo}\n'
        f'Por: {contribuicao.nome} ({contribuicao.get_tipo_display()})\n'
        f'E-mail: {contribuicao.email}\n'
        f'Telefone: {contribuicao.telefone or "—"}\n'
        f'Mídia: {", ".join(midia) or "texto apenas"}\n\n'
        f'Analise em: /painel/'
    )
    return enviar_notificacao_admin(assunto, mensagem, portal)
