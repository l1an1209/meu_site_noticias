from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.shortcuts import redirect
from django.contrib import messages
from django.urls import reverse_lazy

from plataforma.permissions import PAPEIS_MODERACAO, has_portal_role, is_platform_master


def exigir_recurso_publico(request, codigo):
    """Página pública que depende do plano do portal: 404 quando o plano não inclui."""
    from django.http import Http404
    from plataforma.recursos import tem_recurso

    portal = getattr(request, 'portal', None)
    if portal is None or not tem_recurso(portal, codigo):
        raise Http404('Recurso indisponível neste portal.')


class RecursoPublicoMixin:
    recurso_publico = None

    def dispatch(self, request, *args, **kwargs):
        if self.recurso_publico:
            exigir_recurso_publico(request, self.recurso_publico)
        return super().dispatch(request, *args, **kwargs)


class AssinanteRequiredMixin(LoginRequiredMixin):
    login_url = reverse_lazy('entrar')

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if is_platform_master(request.user) or getattr(request, 'membership', None):
            return super().dispatch(request, *args, **kwargs)
        perfil = getattr(request.user, 'perfil', None)
        if not perfil or not perfil.is_assinante:
            messages.warning(
                request,
                'Área exclusiva para assinantes e parceiros. Veja /parceria/ para fechar parceria.',
            )
            return redirect('parceria')
        return super().dispatch(request, *args, **kwargs)


class PortalRoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    login_url = reverse_lazy('entrar')
    papeis_permitidos = tuple(PAPEIS_MODERACAO)

    def test_func(self):
        return has_portal_role(self.request, *self.papeis_permitidos)
