from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from plataforma.permissions import is_platform_master
from plataforma.security import throttle_blocked, throttle_response

from .forms import ComentarioForm
from .models import Comentario, Curtida, Noticia
from .services.engajamento import (
    gravar_cookie,
    hash_visitante,
    marca_tempo_ok,
    novo_token,
    tem_link,
    token_visitante,
)


def _pode_interagir(request, noticia):
    """Conteúdo exclusivo só recebe curtida/comentário de quem pode lê-lo."""
    if not noticia.exclusivo_assinantes:
        return True
    user = request.user
    if not user.is_authenticated:
        return False
    perfil = getattr(user, 'perfil', None)
    return bool(
        is_platform_master(user)
        or getattr(request, 'membership', None)
        or (perfil and perfil.is_assinante)
    )


def _ajax(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest'


def _voltar(noticia_id, ancora=''):
    return redirect(reverse('detalhe', kwargs={'id': noticia_id}) + ancora)


@require_POST
def toggle_curtida(request, noticia_id):
    """Curtir/descurtir. Funciona sem conta: o visitante é um hash do cookie."""
    noticia = get_object_or_404(Noticia, pk=noticia_id, publicada=True)
    if not _pode_interagir(request, noticia):
        if _ajax(request):
            return JsonResponse({'erro': 'exclusivo'}, status=403)
        return redirect('entrar')
    if throttle_blocked(request, 'curtida', 60, 600):
        if _ajax(request):
            return JsonResponse({'erro': 'limite'}, status=429)
        return throttle_response()

    token = ''
    if request.user.is_authenticated:
        filtro = {'usuario': request.user}
        criar = {'usuario': request.user}
    else:
        token = token_visitante(request) or novo_token()
        vid = hash_visitante(token)
        filtro = {'visitante': vid, 'usuario__isnull': True}
        criar = {'visitante': vid}

    existente = Curtida.objects.filter(noticia=noticia, **filtro).first()
    if existente:
        existente.delete()
        curtiu = False
    else:
        try:
            with transaction.atomic():
                Curtida.objects.create(noticia=noticia, **criar)
            curtiu = True
        except IntegrityError:
            curtiu = True  # duplo clique: já existe
    total = noticia.curtidas.count()

    if _ajax(request):
        response = JsonResponse({'curtiu': curtiu, 'total': total})
    else:
        response = _voltar(noticia_id)
    if token:
        gravar_cookie(response, request, token)
    return response


LIMITE_DENUNCIAS = 3


@require_POST
def denunciar_comentario(request, noticia_id, comentario_id):
    """Qualquer leitor denuncia; uma vez por sessão. 3 denúncias ocultam para revisão."""
    comentario = get_object_or_404(
        Comentario, pk=comentario_id, noticia_id=noticia_id, noticia__publicada=True, ativo=True,
    )
    if throttle_blocked(request, 'denuncia', 10, 600):
        return throttle_response()
    feitas = request.session.get('denuncias', [])
    if comentario.pk not in feitas:
        Comentario.objects.filter(pk=comentario.pk).update(denuncias=F('denuncias') + 1)
        comentario.refresh_from_db(fields=['denuncias'])
        if comentario.denuncias >= LIMITE_DENUNCIAS:
            Comentario.objects.filter(pk=comentario.pk).update(ativo=False)
        request.session['denuncias'] = feitas + [comentario.pk]
    messages.info(request, 'Obrigado! Sua denúncia foi enviada à moderação.')
    return _voltar(noticia_id, '#comentarios')


@require_POST
def adicionar_comentario(request, noticia_id):
    """Comentar sem conta (nome obrigatório), com antispam e moderação de links."""
    noticia = get_object_or_404(Noticia, pk=noticia_id, publicada=True)
    if not _pode_interagir(request, noticia):
        messages.error(request, 'Este conteúdo é exclusivo para assinantes.')
        return redirect('entrar')
    if throttle_blocked(request, 'comentario', 5, 600):
        return throttle_response()

    autenticado = request.user.is_authenticated
    form = ComentarioForm(request.POST, autenticado=autenticado)
    if not form.is_valid():
        erros = ' '.join(e for lista in form.errors.values() for e in lista)
        messages.error(request, erros or 'Não foi possível publicar o comentário.')
        return _voltar(noticia_id, '#comentarios')

    # Robô preencheu o campo invisível: finge sucesso e descarta.
    if form.cleaned_data.get('website'):
        messages.success(request, 'Comentário publicado.')
        return _voltar(noticia_id, '#comentarios')
    if not marca_tempo_ok(form.cleaned_data.get('tempo')):
        messages.error(request, 'Aguarde alguns segundos e envie o comentário novamente.')
        return _voltar(noticia_id, '#comentarios')

    comentario = form.save(commit=False)
    comentario.noticia = noticia
    token = ''
    if autenticado:
        comentario.usuario = request.user
        comentario.nome_visitante = ''
        em_moderacao = False
    else:
        token = token_visitante(request) or novo_token()
        comentario.usuario = None
        comentario.visitante = hash_visitante(token)
        # Link em comentário anônimo é o padrão de spam: fica para moderação.
        em_moderacao = tem_link(comentario.texto)
    comentario.ativo = not em_moderacao
    comentario.save()  # signal avisa a redação por e-mail

    if em_moderacao:
        messages.info(request, 'Recebemos seu comentário. Ele será publicado após a moderação.')
    else:
        messages.success(request, 'Comentário publicado.')
    response = _voltar(noticia_id, '#comentarios')
    if token:
        gravar_cookie(response, request, token)
    return response
