"""PortalUP Intelligence — Audiência e SEO (área do Master)."""
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views import View

from plataforma.views_master import MasterRequiredMixin

PERIODOS = (7, 28, 90)


class MasterInteligenciaView(MasterRequiredMixin, View):
    app_active = 'inteligencia'

    def get(self, request):
        from plataforma.seo.inteligencia import painel

        dias = request.GET.get('dias') or '28'
        dias = int(dias) if dias.isdigit() and int(dias) in PERIODOS else 28
        dados = painel(dias=dias, usar_cache=request.GET.get('atualizar') != '1')
        dados.update({
            'app_active': 'inteligencia',
            'is_master_shell': True,
            'periodos': PERIODOS,
        })
        return render(request, 'plataforma/master/inteligencia.html', dados)

    def post(self, request):
        """Sincroniza com o Google agora (só funciona com credenciais reais)."""
        from django.core.cache import cache

        from plataforma.seo.google import diagnostico, sincronizar_tudo

        diag = diagnostico()
        if not (diag['gsc_pronto'] or diag['ga4_pronto']):
            messages.warning(request, 'Integração com o Google ainda não configurada. Veja abaixo o que falta.')
            return redirect('master_inteligencia')
        # Na requisição web, inspeção limitada para não estourar o tempo do servidor.
        resultados = sincronizar_tudo(dias=7, inspecoes=20)
        for r in resultados:
            ok = getattr(r, 'ok', None) if not isinstance(r, dict) else r.get('ok')
            texto = getattr(r, 'mensagem', '') if not isinstance(r, dict) else r.get('mensagem', '')
            fonte = r.get_fonte_display() if hasattr(r, 'get_fonte_display') else 'Google'
            (messages.success if ok else messages.error)(request, f'{fonte}: {texto}')
        for dias in PERIODOS:
            cache.delete(f'portalup_intelligence:{dias}')
        return redirect('master_inteligencia')
