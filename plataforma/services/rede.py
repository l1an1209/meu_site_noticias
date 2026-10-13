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

logger = logging.getLogger(__name__)

MARCA_CREDITOS = '\n\n— Créditos —\n'
CAMPOS_EDICAO_LOCAL = {'titulo', 'resumo', 'conteudo', 'autor', 'imagem', 'categoria'}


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


def destinos_da_noticia(central):
    """Queryset de portais que a seleção salva realmente alcança, e um aviso se vier vazio."""
    base = portais_elegiveis()
    modo = central.modo_destino
    if modo == NoticiaCentral.MODO_TODOS:
        destinos = base
        aviso = ''
    elif modo == NoticiaCentral.MODO_ESTADO:
        estado = (central.filtro_estado or '').strip()
        if not estado:
            return base.none(), 'Informe o estado para alcançar os portais dessa UF.'
        destinos = base.filter(estado__iexact=estado)
        aviso = ''
    elif modo == NoticiaCentral.MODO_CIDADE:
        cidade = (central.filtro_cidade or '').strip()
        estado = (central.filtro_estado or '').strip()
        if not cidade or not estado:
            return base.none(), 'Informe a cidade e a UF para alcançar os portais desse município.'
        destinos = base.filter(cidade__iexact=cidade, estado__iexact=estado)
        aviso = ''
    elif modo == NoticiaCentral.MODO_REGIAO:
        regiao = (central.filtro_regiao or '').strip()
        if not regiao:
            return base.none(), 'Informe a região cadastrada nos portais.'
        destinos = base.filter(regiao__iexact=regiao)
        aviso = ''
    else:
        ids = list(central.portais_destino.values_list('pk', flat=True))
        destinos = base.filter(pk__in=ids)
        aviso = '' if ids else 'Selecione ao menos um portal.'

    if not central.confirmar_fora:
        if central.alcance == NoticiaCentral.ALCANCE_MUNICIPAL:
            if not (central.cidade and central.estado):
                return base.none(), 'Informe a cidade e a UF da notícia municipal, ou confirme destinos fora da área.'
            destinos = destinos.filter(cidade__iexact=central.cidade, estado__iexact=central.estado)
        elif central.alcance == NoticiaCentral.ALCANCE_ESTADUAL:
            if not central.estado:
                return base.none(), 'Informe a UF da notícia estadual, ou confirme destinos fora da área.'
            destinos = destinos.filter(estado__iexact=central.estado)

    if not destinos.exists() and not aviso:
        aviso = 'Nenhum portal ativo elegível corresponde a essa seleção.'
    return destinos.order_by('nome'), aviso


def distribuir(central, portais):
    """Entrega a notícia a cada portal. Falha isolada não interrompe o restante."""
    resultados = []
    for portal in portais:
        resultados.append(distribuir_para_portal(central, portal))
    return resultados


def distribuir_para_portal(central, portal):
    if not portal_elegivel(portal):
        return _registrar_falha(central, portal, 'Este portal não está elegível para a rede.')
    try:
        with transaction.atomic():
            dist = _obter_distribuicao(central, portal)
            copia = _copia_existente(central, portal, dist)
            if dist.status == DistribuicaoNoticia.STATUS_PUBLICADO and copia is not None:
                if dist.noticia_id != copia.pk:
                    dist.noticia = copia
                    dist.save(update_fields=['noticia', 'atualizado_em'])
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
            dist.save(update_fields=['capa_nome', 'atualizado_em'])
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
    return distribuir(central, [item.portal for item in qs])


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
            resultados = distribuir(central, destinos)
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
