from django.contrib.auth import login
from django.shortcuts import redirect
from django.views import View

from plataforma.security import log_audit
from plataforma.services.entrada import usuario_da_entrada


class AppEntradaView(View):
    """Recebe o cliente recém-cadastrado já autenticado no host do portal."""

    def get(self, request):
        usuario = usuario_da_entrada(request.GET.get('t'), getattr(request, 'portal', None))
        if usuario is None:
            return redirect('app_home')  # sem sessão, o painel pede o login
        login(request, usuario, backend='django.contrib.auth.backends.ModelBackend')
        log_audit(request, 'entrada_pos_cadastro', objeto='User', objeto_id=usuario.pk)
        response = redirect('app_home')
        response['Cache-Control'] = 'no-store'
        return response
