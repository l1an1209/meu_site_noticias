"""Distribuição da notícia central para portais elegíveis.

Não há fila no projeto. A publicação imediata roda na requisição do Master,
um portal por vez, em transação própria. Uma falha não cancela os demais.
O horário agendado só sai com o comando `publicar_rede_agendada`.
"""
import logging
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.text import slugify

from noticias.models import Categoria, Noticia
from noticias.utils import limpar_cache_portal
from plataforma.models import Portal
from plataforma.models_rede import DistribuicaoNoticia, NoticiaCentral
from plataforma.services.geografia import mesmo_lugar, mesmo_uf

logger = logging.getLogger(__name__)

MARCA_CREDITOS = '\n\n— Créditos —\n'
CAMPOS_EDICAO_LOCAL = {'titulo', 'resumo', 'conteudo', 'autor', 'imagem', 'video', 'categoria'}
# Cada portal é uma transação curta. Acima disto a página só registra pendência.
LIMITE_DISTRIBUICAO_WEB = 40
_SEM_RECRIAR = (
    DistribuicaoNoticia.STATUS_RETIRADA,
    DistribuicaoNoticia.STATUS_EXCLUIDA,
)


def portais_elegiveis():
    """Ativos e com setup concluído. Inativo, bloqueado e incompleto ficam de fora."""
    return Portal.objects.filter(
        status=Portal.STATUS_ATIVO,
        setup_concluido=True,
    )


def portal_elegivel(portal):
    return (
        portal is not None
        and portal.status == Portal.STATUS_ATIVO
        and portal.setup_concluido
    )


def marcar_edicao_local(form):
    """Preserva a cópia quando o portal muda o texto vindo da rede."""
    instancia = form.instance
    if not getattr(instancia, 'origem_central_id', None):
        return
    if CAMPOS_EDICAO_LOCAL.intersection(form.changed_data):
        instancia.editada_localmente = True


def texto_publicado(central):
    linhas = []
    if central.fonte:
        linhas.append(f'Fonte: {central.fonte}')
    if central.autoria:
        linhas.append(f'Autoria: {central.autoria}')
    if central.credito_imagem:
        linhas.append(f'Imagem: {central.credito_imagem}')
    if central.imagem_alt:
        linhas.append(f'Descrição da imagem: {central.imagem_alt}')
    if central.tags:
        linhas.append(f'Tags: {central.tags}')
    if central.cidade or central.estado:
        lugar = ', '.join(parte for parte in (central.cidade, central.estado) if parte)
        linhas.append(f'Praça: {lugar}')
    base = (central.conteudo or '').strip()
    if not linhas:
        return base
    return base + MARCA_CREDITOS + '\n'.join(linhas)


def _restringir_lugar(destinos, cidade='', estado='', regiao=''):
    """Filtra em memória. Não grava cidade, UF nem região de volta no portal."""
    if not (cidade or estado or regiao):
        return destinos
    escolhidos = []
    for portal in destinos:
        if cidade and not mesmo_lugar(portal.cidade, cidade):
            continue
        if estado and not mesmo_uf(portal.estado, estado):
            continue
        if regiao and not mesmo_lugar(portal.regiao, regiao):
            continue
        escolhidos.append(portal.pk)
    return destinos.filter(pk__in=escolhidos)


def portais_rede_estadual():
    """Portais autorizados para distribuição automática: os da Rede Estadual PortalUP.

    Portais de clientes nunca recebem notícia automaticamente; só por escolha manual.
    """
    from plataforma.rede_estadual import MARCA
    return portais_elegiveis().filter(cliente_nome=MARCA)


def destinos_automaticos(central):
    """Classifica a notícia e devolve (destinos, aviso). Grava a classificação na notícia."""
    from plataforma.seo.geo import classificar_central

    classe = classificar_central(central)
    dados = classe.como_dict()
    if central.pk and central.geo_classificacao != dados:
        central.geo_classificacao = dados
        NoticiaCentral.objects.filter(pk=central.pk).update(geo_classificacao=dados)
    base = portais_rede_estadual()
    if not classe.confiavel:
        motivo = f' Motivo: {classe.revisao}' if classe.revisao else ''
        return base.none(), (
            'Revisão editorial necessária: não foi possível identificar com segurança o estado ou a '
            f'abrangência desta notícia (confiança {int(classe.confianca * 100)}%).{motivo} '
            'Informe a UF ou escolha os portais manualmente.'
        )
    escolhidos = [p.pk for p in base if any(mesmo_uf(p.estado, uf) for uf in classe.ufs_destino)]
    destinos = base.filter(pk__in=escolhidos).order_by('nome')
    if not escolhidos:
        ufs = ', '.join(classe.ufs_destino[:6])
        return destinos, f'Notícia classificada para {ufs}, mas esses estados ainda não têm portal ativo na Rede Estadual.'
    return destinos, ''


def destinos_da_noticia(central):
    """Queryset de portais que a seleção salva realmente alcança, e um aviso se vier vazio."""
    base = portais_elegiveis()
    modo = central.modo_destino
    if modo == NoticiaCentral.MODO_AUTOMATICO:
        return destinos_automaticos(central)
    if modo == NoticiaCentral.MODO_TODOS:
        destinos = base
        aviso = ''
    elif modo == NoticiaCentral.MODO_ESTADO:
        estado = (central.filtro_estado or '').strip()
        if not estado:
            return base.none(), 'Informe o estado para alcançar os portais dessa UF.'
        destinos = _restringir_lugar(base, estado=estado)
        aviso = ''
    elif modo == NoticiaCentral.MODO_CIDADE:
        cidade = (central.filtro_cidade or '').strip()
        estado = (central.filtro_estado or '').strip()
        if not cidade or not estado:
            return base.none(), 'Informe a cidade e a UF para alcançar os portais desse município.'
        destinos = _restringir_lugar(base, cidade=cidade, estado=estado)
        aviso = ''
    elif modo == NoticiaCentral.MODO_REGIAO:
        regiao = (central.filtro_regiao or '').strip()
        if not regiao:
            return base.none(), 'Informe a região cadastrada nos portais.'
        destinos = _restringir_lugar(base, regiao=regiao)
        aviso = ''
    else:
        ids = list(central.portais_destino.values_list('pk', flat=True))
        destinos = base.filter(pk__in=ids)
        aviso = '' if ids else 'Selecione ao menos um portal.'

    if not central.confirmar_fora:
        if central.alcance == NoticiaCentral.ALCANCE_MUNICIPAL:
            if not (central.cidade and central.estado):
                return base.none(), 'Informe a cidade e a UF da notícia municipal, ou confirme destinos fora da área.'
            destinos = _restringir_lugar(destinos, cidade=central.cidade, estado=central.estado)
        elif central.alcance == NoticiaCentral.ALCANCE_ESTADUAL:
            if not central.estado:
                return base.none(), 'Informe a UF da notícia estadual, ou confirme destinos fora da área.'
            destinos = _restringir_lugar(destinos, estado=central.estado)

    if not destinos.exists() and not aviso:
        aviso = 'Nenhum portal ativo elegível corresponde a essa seleção.'
    return destinos.order_by('nome'), aviso


def distribuir(central, portais, limite=None):
    """Entrega a notícia a cada portal. Falha isolada não interrompe o restante.

    `limite` vale só para trabalho novo. Cópia já publicada não conta.
    O que passar do limite fica pendente para o comando `distribuir_rede_pendente`.
    """
    resultados = []
    trabalhos = 0
    adiados = 0
    for portal in portais:
        if limite is not None and trabalhos >= limite and _vai_trabalhar(central, portal):
            _marcar_pendente(central, portal)
            adiados += 1
            continue
        if limite is not None and _vai_trabalhar(central, portal):
            trabalhos += 1
        resultados.append(distribuir_para_portal(central, portal))
    return resultados, adiados


def distribuir_para_portal(central, portal, forcar=False):
    if not portal_elegivel(portal):
        return _registrar_falha(central, portal, 'Este portal não está elegível para a rede.')
    try:
        with transaction.atomic():
            dist = _obter_distribuicao(central, portal)
            copia = _copia_existente(central, portal, dist)
            if dist.status in _SEM_RECRIAR and not forcar:
                return dist
            if dist.status == DistribuicaoNoticia.STATUS_PUBLICADO and copia is None and not forcar:
                dist.status = DistribuicaoNoticia.STATUS_EXCLUIDA
                dist.noticia = None
                dist.erro = 'O portal excluiu esta cópia. Um envio geral não a recria.'
                dist.save(update_fields=['status', 'noticia', 'erro', 'atualizado_em'])
                return dist
            if dist.status == DistribuicaoNoticia.STATUS_PUBLICADO and copia is not None:
                if dist.noticia_id != copia.pk:
                    dist.noticia = copia
                    dist.save(update_fields=['noticia', 'atualizado_em'])
                return dist
            if copia is not None and copia.editada_localmente:
                dist.noticia = copia
                dist.status = DistribuicaoNoticia.STATUS_PUBLICADO
                dist.erro = ''
                dist.save(update_fields=['noticia', 'status', 'erro', 'atualizado_em'])
                return dist
            if copia is None:
                repetida = noticia_parecida_no_portal(portal, central.titulo)
                if repetida is not None:
                    dist.status = DistribuicaoNoticia.STATUS_FALHOU
                    dist.erro = (
                        f'Bloqueada para não duplicar: o portal já tem a notícia "{repetida.titulo[:120]}" '
                        f'(id {repetida.pk}) com título praticamente igual.'
                    )
                    dist.save(update_fields=['status', 'erro', 'atualizado_em'])
                    return dist
            dist.status = DistribuicaoNoticia.STATUS_PROCESSANDO
            dist.tentativas += 1
            dist.erro = ''
            dist.save(update_fields=['status', 'tentativas', 'erro', 'atualizado_em'])
            copia = materializar_copia(central, portal, dist)
            dist.noticia = copia
            dist.status = DistribuicaoNoticia.STATUS_PUBLICADO
            dist.erro = ''
            dist.publicado_em = timezone.now()
            dist.capa_nome = getattr(central.imagem, 'name', '') or ''
            dist.video_nome = getattr(central.video, 'name', '') or ''
            dist.save()
    except Exception as exc:
        logger.warning(
            'Falha ao distribuir notícia %s para o portal %s: %s',
            central.pk, portal.pk, _mensagem_erro(exc),
        )
        return _registrar_falha(central, portal, _mensagem_erro(exc))
    try:
        limpar_cache_portal(portal)
    except Exception:
        logger.exception('Falha ao limpar o cache do portal %s', portal.pk)
    return DistribuicaoNoticia.objects.get(noticia_central=central, portal=portal)


LIMIAR_TITULO_IGUAL = 0.9


def noticia_parecida_no_portal(portal, titulo, dias=30, excluir_pk=None):
    """Notícia do portal (últimos `dias`) com título praticamente igual, ou None."""
    from datetime import timedelta
    from difflib import SequenceMatcher

    from plataforma.seo.geo import normalizar

    alvo = normalizar(titulo)
    if not alvo:
        return None
    limite = timezone.now() - timedelta(days=dias)
    qs = Noticia.all_objects.filter(portal=portal, data_publicacao__gte=limite).only('pk', 'titulo')
    if excluir_pk:
        qs = qs.exclude(pk=excluir_pk)
    for item in qs.order_by('-data_publicacao')[:300]:
        if SequenceMatcher(None, alvo, normalizar(item.titulo)).ratio() >= LIMIAR_TITULO_IGUAL:
            return item
    return None


def materializar_copia(central, portal, dist):
    copia = _copia_existente(central, portal, dist)
    if copia is not None and copia.editada_localmente:
        return copia
    if copia is None:
        copia = Noticia(
            portal=portal,
            origem_central=central,
            editada_localmente=False,
            criado_por=central.criado_por,
        )
    _aplicar_conteudo(copia, central, dist)
    return copia


def atualizar_copias_nao_editadas(central):
    """Atualiza só cópias que o portal ainda não editou. Não mexe em matéria local."""
    atualizadas = 0
    preservadas = 0
    dists = central.distribuicoes.filter(
        status=DistribuicaoNoticia.STATUS_PUBLICADO,
    ).select_related('portal', 'noticia')
    for dist in dists:
        copia = _copia_existente(central, dist.portal, dist)
        if copia is None:
            continue
        if copia.editada_localmente:
            preservadas += 1
            continue
        with transaction.atomic():
            _aplicar_conteudo(copia, central, dist)
            dist.capa_nome = getattr(central.imagem, 'name', '') or ''
            dist.video_nome = getattr(central.video, 'name', '') or ''
            dist.save(update_fields=['capa_nome', 'video_nome', 'atualizado_em'])
        try:
            limpar_cache_portal(dist.portal)
        except Exception:
            logger.exception('Falha ao limpar o cache do portal %s', dist.portal_id)
        atualizadas += 1
    return atualizadas, preservadas


def retirar_copias_nao_editadas(central):
    """Remove dos portais apenas cópias que ninguém editou no destino."""
    retiradas = 0
    preservadas = 0
    dists = list(central.distribuicoes.select_related('portal', 'noticia'))
    for dist in dists:
        copia = _copia_existente(central, dist.portal, dist)
        if copia is None:
            continue
        if copia.editada_localmente:
            preservadas += 1
            continue
        portal = dist.portal
        with transaction.atomic():
            copia.delete()
            dist.noticia = None
            dist.status = DistribuicaoNoticia.STATUS_RETIRADA
            dist.erro = ''
            dist.save(update_fields=['noticia', 'status', 'erro', 'atualizado_em'])
        try:
            limpar_cache_portal(portal)
        except Exception:
            logger.exception('Falha ao limpar o cache do portal %s', portal.pk)
        retiradas += 1
    return retiradas, preservadas


def retomar_falhas(central, distribuicao_id=None):
    qs = central.distribuicoes.filter(status=DistribuicaoNoticia.STATUS_FALHOU).select_related('portal')
    if distribuicao_id:
        qs = qs.filter(pk=distribuicao_id)
    resultados, _adiados = distribuir(central, [item.portal for item in qs])
    return resultados


def reenviar_distribuicao(central, distribuicao_id):
    """Recria só a entrega retirada ou excluída que o Master apontar."""
    dist = (
        central.distribuicoes.select_related('portal')
        .filter(pk=distribuicao_id, status__in=_SEM_RECRIAR)
        .first()
    )
    if dist is None:
        return None
    return distribuir_para_portal(central, dist.portal, forcar=True)


def processar_pendentes(limite=None):
    """Continua entregas deixadas pendentes pelo limite da página."""
    qs = (
        DistribuicaoNoticia.objects.filter(status=DistribuicaoNoticia.STATUS_PENDENTE)
        .select_related('noticia_central', 'portal')
        .order_by('pk')
    )
    if limite:
        qs = qs[:limite]
    feitos = 0
    for dist in qs:
        distribuir_para_portal(dist.noticia_central, dist.portal)
        feitos += 1
    return feitos


def registrar_exclusao_local(noticia):
    """Guarda que o portal apagou a cópia. Não mexe em notícia sem origem da rede."""
    if not getattr(noticia, 'origem_central_id', None) or not noticia.portal_id:
        return None
    dist = DistribuicaoNoticia.objects.filter(
        noticia_central_id=noticia.origem_central_id,
        portal_id=noticia.portal_id,
    ).first()
    if dist is None:
        try:
            with transaction.atomic():
                dist = DistribuicaoNoticia.objects.create(
                    noticia_central_id=noticia.origem_central_id,
                    portal_id=noticia.portal_id,
                    status=DistribuicaoNoticia.STATUS_EXCLUIDA,
                    erro='O portal excluiu esta cópia. Um envio geral não a recria.',
                )
            return dist
        except IntegrityError:
            dist = DistribuicaoNoticia.objects.get(
                noticia_central_id=noticia.origem_central_id,
                portal_id=noticia.portal_id,
            )
    dist.status = DistribuicaoNoticia.STATUS_EXCLUIDA
    dist.noticia = None
    dist.erro = 'O portal excluiu esta cópia. Um envio geral não a recria.'
    dist.save(update_fields=['status', 'noticia', 'erro', 'atualizado_em'])
    return dist


def publicar_agendadas(agora=None):
    """Publica notícias cujo horário já chegou. Uma falha de item não para as outras."""
    agora = agora or timezone.now()
    pendentes = NoticiaCentral.objects.filter(
        status=NoticiaCentral.STATUS_AGENDADA,
        agendado_para__isnull=False,
        agendado_para__lte=agora,
    )
    publicadas = 0
    for central in pendentes:
        try:
            destinos, aviso = destinos_da_noticia(central)
            if aviso or not destinos.exists():
                central.status = NoticiaCentral.STATUS_REVISAO
                central.ultimo_erro = aviso or 'Nenhum portal elegível no horário agendado.'
                central.save(update_fields=['status', 'ultimo_erro', 'atualizado_em'])
                continue
            resultados, _adiados = distribuir(central, destinos)
            if not any(item.status == DistribuicaoNoticia.STATUS_PUBLICADO for item in resultados):
                central.ultimo_erro = 'Nenhuma entrega foi concluída no horário agendado.'
                central.status = NoticiaCentral.STATUS_REVISAO
                central.save(update_fields=['status', 'ultimo_erro', 'atualizado_em'])
                continue
            central.status = NoticiaCentral.STATUS_PUBLICADA
            central.publicado_em = timezone.now()
            central.ultimo_erro = ''
            central.save(update_fields=['status', 'publicado_em', 'ultimo_erro', 'atualizado_em'])
            publicadas += 1
        except Exception as exc:
            logger.exception('Falha ao publicar notícia agendada %s', central.pk)
            central.ultimo_erro = _mensagem_erro(exc)
            central.save(update_fields=['ultimo_erro', 'atualizado_em'])
    return publicadas


def indicadores_rede():
    dists = DistribuicaoNoticia.objects.all()
    return {
        'portais_elegiveis': portais_elegiveis().count(),
        'noticias_publicadas': NoticiaCentral.objects.filter(
            status=NoticiaCentral.STATUS_PUBLICADA,
        ).count(),
        'distribuicoes_publicadas': dists.filter(status=DistribuicaoNoticia.STATUS_PUBLICADO).count(),
        'distribuicoes_pendentes': dists.filter(
            status__in=(
                DistribuicaoNoticia.STATUS_PENDENTE,
                DistribuicaoNoticia.STATUS_PROCESSANDO,
            ),
        ).count(),
        'distribuicoes_falhas': dists.filter(status=DistribuicaoNoticia.STATUS_FALHOU).count(),
        'ultimas': list(
            NoticiaCentral.objects.filter(status=NoticiaCentral.STATUS_PUBLICADA)
            .order_by('-publicado_em', '-pk')[:5]
        ),
    }


def _vai_trabalhar(central, portal):
    dist = DistribuicaoNoticia.objects.filter(noticia_central=central, portal=portal).first()
    if dist is None:
        return portal_elegivel(portal)
    if dist.status in _SEM_RECRIAR:
        return False
    if dist.status == DistribuicaoNoticia.STATUS_PUBLICADO:
        return _copia_existente(central, portal, dist) is None
    return True


def _marcar_pendente(central, portal):
    dist = DistribuicaoNoticia.objects.filter(noticia_central=central, portal=portal).first()
    if dist is not None:
        return dist
    try:
        with transaction.atomic():
            return DistribuicaoNoticia.objects.create(
                noticia_central=central,
                portal=portal,
                status=DistribuicaoNoticia.STATUS_PENDENTE,
            )
    except IntegrityError:
        return DistribuicaoNoticia.objects.get(noticia_central=central, portal=portal)


def _obter_distribuicao(central, portal):
    # order_by('pk') tira o JOIN de portal__nome. No PostgreSQL, FOR UPDATE
    # com esse JOIN pode travar a linha do portal ou ser recusado.
    dist = (
        DistribuicaoNoticia.objects.select_for_update()
        .filter(noticia_central=central, portal=portal)
        .order_by('pk')
        .first()
    )
    if dist is not None:
        return dist
    try:
        with transaction.atomic():
            return DistribuicaoNoticia.objects.create(
                noticia_central=central,
                portal=portal,
                status=DistribuicaoNoticia.STATUS_PROCESSANDO,
            )
    except IntegrityError:
        return (
            DistribuicaoNoticia.objects.select_for_update()
            .order_by('pk')
            .get(noticia_central=central, portal=portal)
        )


def _copia_existente(central, portal, dist):
    if dist.noticia_id:
        viva = Noticia.all_objects.filter(pk=dist.noticia_id, portal=portal).first()
        if viva is not None:
            return viva
    return Noticia.all_objects.filter(portal=portal, origem_central=central).first()


def _aplicar_conteudo(copia, central, dist):
    copia.titulo = central.titulo[:200]
    copia.resumo = (central.resumo or '')[:300]
    copia.conteudo = texto_publicado(central)
    copia.autor = (central.autoria or 'Redação')[:100]
    copia.origem_central = central
    copia.categoria = _categoria_do_portal(copia.portal, central.categoria_nome)
    _copiar_capa(central, copia, dist)
    _copiar_video(central, copia, dist)
    copia.video_url = central.video_url or ''
    copia.save()
    return copia


def _categoria_do_portal(portal, nome):
    nome = (nome or 'Geral').strip()[:100] or 'Geral'
    slug = (slugify(nome) or 'geral')[:50]
    categoria, _criada = Categoria.all_objects.get_or_create(
        portal=portal,
        slug=slug,
        defaults={'nome': nome},
    )
    return categoria


def _copiar_capa(central, copia, dist):
    nome_central = getattr(central.imagem, 'name', '') or ''
    if not nome_central:
        return
    if dist is not None and dist.capa_nome == nome_central and copia.imagem:
        return
    central.imagem.open('rb')
    try:
        dados = central.imagem.read()
    finally:
        central.imagem.close()
    copia.imagem.save(Path(nome_central).name, ContentFile(dados), save=False)


def _copiar_video(central, copia, dist):
    """Leva o vídeo da notícia central para a cópia do portal (arquivo próprio do portal)."""
    nome_central = getattr(central.video, 'name', '') or ''
    if not nome_central:
        return
    if dist is not None and dist.video_nome == nome_central and copia.video:
        return
    central.video.open('rb')
    try:
        copia.video.save(Path(nome_central).name, ContentFile(central.video.read()), save=False)
    finally:
        central.video.close()


def _registrar_falha(central, portal, mensagem):
    dist = DistribuicaoNoticia.objects.filter(noticia_central=central, portal=portal).first()
    if dist is None:
        try:
            dist = DistribuicaoNoticia.objects.create(
                noticia_central=central,
                portal=portal,
                status=DistribuicaoNoticia.STATUS_FALHOU,
                erro=mensagem,
                tentativas=1,
            )
            return dist
        except IntegrityError:
            dist = DistribuicaoNoticia.objects.get(noticia_central=central, portal=portal)
    dist.status = DistribuicaoNoticia.STATUS_FALHOU
    dist.erro = mensagem
    dist.tentativas = (dist.tentativas or 0) + 1
    dist.save(update_fields=['status', 'erro', 'tentativas', 'atualizado_em'])
    return dist


def _mensagem_erro(exc):
    texto = f'{type(exc).__name__}: {exc}'
    return texto.replace('\n', ' ')[:300]
