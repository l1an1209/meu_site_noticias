"""Exige o segundo fator (TOTP) das contas da plataforma (superuser).

- Superuser com 2FA ativo precisa confirmar o código uma vez por sessão.
- Com MASTER_2FA_OBRIGATORIO=true, superuser sem 2FA é levado a ativar antes
  de usar o Master. Padrão: desligado, para nenhum deploy trancar o acesso.
"""
from urllib.parse import urlencode

from django.conf import settings
from django.shortcuts import redirect

SESSAO_OK = 'portalup_2fa_ok'
LIVRES = ('/entrar/2fa/', '/sair/', '/static/', '/media/', '/healthz', '/master/seguranca/')


def sessao_verificada(request):
    return request.session.get(SESSAO_OK) == request.user.pk


def marcar_verificada(request):
    request.session[SESSAO_OK] = request.user.pk


class SegundoFatorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated or not user.is_superuser:
            return self.get_response(request)
        caminho = request.path or '/'
        if caminho.startswith(LIVRES):
            return self.get_response(request)

        from plataforma.models import SegundoFator
        fator = SegundoFator.objects.filter(usuario=user, ativo=True).first()
        if fator is not None:
            if not sessao_verificada(request):
                return redirect('/entrar/2fa/?' + urlencode({'next': request.get_full_path()}))
        elif getattr(settings, 'MASTER_2FA_OBRIGATORIO', False) and caminho.startswith(('/master/', '/admin/')):
            return redirect('/master/seguranca/')
        return self.get_response(request)
