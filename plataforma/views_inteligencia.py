"""PortalUP Intelligence — Audiência e SEO (área do Master)."""
import logging
import threading
from datetime import timedelta

from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views import View

from plataforma.views_master import MasterRequiredMixin, contexto_shell_master

logger = logging.getLogger(__name__)

PERIODOS = (7, 28, 90)
# Sem agendador no plano gratuito: abrir o painel dispara a rotina se a última for antiga.
INTERVALO_AUTOMATICO = timedelta(hours=12)
# Evita duas sincronizações ao mesmo tempo (e cliques repetidos).
JANELA_EM_ANDAMENTO = timedelta(minutes=10)
_trava = threading.Lock()


def _limpar_cache():
    from django.core.cache import cache
    for dias in PERIODOS:
        cache.delete(f'portalup_intelligence:{dias}')


def _rodar_sincronizacao():
    """Roda fora da requisição: o servidor corta requisições longas (~30 s)."""
    from django.db import connection

    from plataforma.seo.google import sincronizar_tudo
    try:
        sincronizar_tudo(dias=7, inspecoes=40)
    except Exception:
        logger.exception('Sincronização com o Google falhou')
    else:
        try:
            from plataforma.services.motor_nacional import gerar_relatorio
            gerar_relatorio()
        except Exception:
            logger.exception('Relatório do motor nacional falhou')
    finally:
        _limpar_cache()
        connection.close()
        _trava.release()


def iniciar_sincronizacao_em_segundo_plano():
    """Inicia a sincronização numa thread. Devolve False se já há uma rodando."""
    from plataforma.models_seo import SincronizacaoGoogle

    recente = SincronizacaoGoogle.objects.filter(
        iniciado_em__gte=timezone.now() - JANELA_EM_ANDAMENTO, concluido_em__isnull=True,
    ).exists()
    if recente or not _trava.acquire(blocking=False):
        return False
    threading.Thread(target=_rodar_sincronizacao, name='sync-google', daemon=True).start()
    return True


def sincronizacao_automatica_pendente():
    from plataforma.models_seo import SincronizacaoGoogle
    from plataforma.seo.google import diagnostico

    diag = diagnostico()
    if not (diag['gsc_pronto'] or diag['ga4_pronto']):
        return False
    ultima = SincronizacaoGoogle.objects.order_by('-iniciado_em').first()
    return ultima is None or ultima.iniciado_em < timezone.now() - INTERVALO_AUTOMATICO


class MasterInteligenciaView(MasterRequiredMixin, View):
    app_active = 'inteligencia'

    def get(self, request):
        from plataforma.seo.inteligencia import painel

        if sincronizacao_automatica_pendente() and iniciar_sincronizacao_em_segundo_plano():
            messages.info(request, 'Buscando os dados mais recentes do Google em segundo plano. Atualize a página em 1 a 2 minutos.')
        dias = request.GET.get('dias') or '28'
        dias = int(dias) if dias.isdigit() and int(dias) in PERIODOS else 28
        dados = painel(dias=dias, usar_cache=request.GET.get('atualizar') != '1')
        dados.update({
            **contexto_shell_master('inteligencia'),
            'periodos': PERIODOS,
        })
        return render(request, 'plataforma/master/inteligencia.html', dados)

    def post(self, request):
        """Pede a sincronização com o Google (só funciona com credenciais reais)."""
        from plataforma.seo.google import diagnostico

        diag = diagnostico()
        if not (diag['gsc_pronto'] or diag['ga4_pronto']):
            messages.warning(request, 'Integração com o Google ainda não configurada. Veja abaixo o que falta.')
            return redirect('master_inteligencia')
        if iniciar_sincronizacao_em_segundo_plano():
            messages.success(request, 'Sincronização com o Google iniciada em segundo plano. '
                                      'Atualize a página em 1 a 2 minutos para ver o resultado em "Últimas sincronizações".')
        else:
            messages.info(request, 'Já existe uma sincronização em andamento. Aguarde 1 a 2 minutos e atualize a página.')
        return redirect('master_inteligencia')
