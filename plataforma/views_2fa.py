"""Telas do segundo fator: confirmação no login e ativação no Master."""
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils.timezone import now
from django.views import View

from plataforma import totp
from plataforma.middleware_2fa import marcar_verificada, sessao_verificada
from plataforma.models import SegundoFator
from plataforma.security import log_audit, safe_redirect, throttle_blocked, throttle_response
from plataforma.views_master import MasterRequiredMixin


class Verificar2FAView(View):
    template_name = 'plataforma/auth_2fa.html'

    def _fator(self, request):
        if not request.user.is_authenticated:
            return None
        return SegundoFator.objects.filter(usuario=request.user, ativo=True).first()

    def get(self, request):
        fator = self._fator(request)
        if fator is None or sessao_verificada(request):
            return safe_redirect(request, request.GET.get('next'), '/master/')
        return render(request, self.template_name, {'next': request.GET.get('next', '')})

    def post(self, request):
        fator = self._fator(request)
        if fator is None:
            return redirect('entrar')
        if throttle_blocked(request, f'2fa:{request.user.pk}', settings.LOGIN_THROTTLE_LIMIT, settings.LOGIN_THROTTLE_WINDOW):
            return throttle_response()
        contador = totp.verificar(fator.segredo, request.POST.get('codigo'), fator.ultimo_contador)
        if contador is None:
            log_audit(request, '2fa_falhou', objeto='User', objeto_id=request.user.pk)
            return render(request, self.template_name, {
                'next': request.POST.get('next', ''),
                'erro': 'Código inválido ou já usado. Confira o horário do celular e tente o próximo código.',
            }, status=400)
        fator.ultimo_contador = contador
        fator.save(update_fields=['ultimo_contador'])
        marcar_verificada(request)
        log_audit(request, '2fa_ok', objeto='User', objeto_id=request.user.pk)
        return safe_redirect(request, request.POST.get('next'), '/master/')


class MasterSegurancaView(MasterRequiredMixin, View):
    template_name = 'plataforma/master/seguranca.html'

    def _ctx(self, request, **extra):
        fator = SegundoFator.objects.filter(usuario=request.user).first()
        ctx = {
            'app_active': 'seguranca',
            'is_master_shell': True,
            'fator': fator,
            'obrigatorio': getattr(settings, 'MASTER_2FA_OBRIGATORIO', False),
        }
        if fator is not None and not fator.ativo:
            ctx['uri'] = totp.uri_provisionamento(fator.segredo, request.user.get_username())
            ctx['segredo_formatado'] = ' '.join(fator.segredo[i:i + 4] for i in range(0, len(fator.segredo), 4))
        ctx.update(extra)
        return ctx

    def get(self, request):
        return render(request, self.template_name, self._ctx(request))

    def post(self, request):
        acao = request.POST.get('acao')
        fator = SegundoFator.objects.filter(usuario=request.user).first()
        if acao == 'iniciar':
            if fator is not None and fator.ativo:
                messages.info(request, 'A verificação em duas etapas já está ativa.')
                return redirect('master_seguranca')
            SegundoFator.objects.update_or_create(
                usuario=request.user,
                defaults={'segredo': totp.gerar_segredo(), 'ativo': False, 'ultimo_contador': None},
            )
            return redirect('master_seguranca')
        if acao in ('confirmar', 'desativar'):
            if fator is None:
                return redirect('master_seguranca')
            if throttle_blocked(request, f'2fa-cfg:{request.user.pk}', settings.LOGIN_THROTTLE_LIMIT, settings.LOGIN_THROTTLE_WINDOW):
                return throttle_response()
            contador = totp.verificar(fator.segredo, request.POST.get('codigo'), fator.ultimo_contador)
            if contador is None:
                return render(request, self.template_name, self._ctx(request, erro='Código inválido. Use o código atual do aplicativo.'), status=400)
            if acao == 'confirmar':
                fator.ativo = True
                fator.ativado_em = now()
                fator.ultimo_contador = contador
                fator.save()
                marcar_verificada(request)
                log_audit(request, '2fa_ativado', objeto='User', objeto_id=request.user.pk)
                messages.success(request, 'Verificação em duas etapas ativada. Ela será pedida a cada novo login.')
            else:
                fator.delete()
                log_audit(request, '2fa_desativado', objeto='User', objeto_id=request.user.pk)
                messages.warning(request, 'Verificação em duas etapas desativada para esta conta.')
            return redirect('master_seguranca')
        messages.error(request, 'Ação inválida.')
        return redirect('master_seguranca')
