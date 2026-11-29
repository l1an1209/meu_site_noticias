"""Rede estadual PortalUP (produção): portais por estado com notícias reais e atuais.

Diferente da rede de demonstração (`plataforma.demo_rede`), este módulo foi feito para
o banco de produção. Regras de segurança:
- só cria portais novos ou atualiza portais marcados com MARCA (cliente_nome);
  qualquer outro portal com o mesmo endereço faz o comando parar sem alterar nada;
- notícias são identificadas pelo link da fonte: rodar de novo não duplica;
- imagens vêm de arquivos com licença livre (Wikimedia Commons), com autor e licença
  registrados no texto da notícia.
"""
import secrets
import urllib.request
from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils.text import slugify

from plataforma.demo_rede import CATEGORIAS, EM, ESTADOS, PREPOSICAO, do_estado, gerar_logo, slug_portal

MARCA = 'Rede Estadual PortalUP'
FUSO = ZoneInfo('America/Sao_Paulo')
UA = 'PortalUP-imagens/1.0 (imagens com licenca livre)'


class PortalDeOutroDono(Exception):
    pass


def baixar_imagem(url, esperas=(0, 20, 60)):
    """Baixa a imagem; se o Commons limitar (429/503), espera e tenta de novo."""
    import time as _t
    import urllib.error
    ultimo = None
    for espera in esperas:
        _t.sleep(espera)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 (URL do Wikimedia Commons)
                dados = resp.read()
            if len(dados) < 5000:
                raise ValueError(f'imagem muito pequena ({len(dados)} bytes)')
            _t.sleep(1.5)  # ritmo educado com o servidor de imagens
            return dados
        except urllib.error.HTTPError as exc:
            ultimo = exc
            if exc.code not in (429, 503):
                raise
    raise ultimo


def texto_noticia(item, imagem):
    partes = [item['texto'].strip(), f"Com informações de {item['fonte']}."]
    if imagem:
        arquivo = imagem['arquivo'].removeprefix('File:').rsplit('.', 1)[0]
        partes.append(
            f"Imagem ilustrativa: {arquivo} — {imagem['imagem_autor']}, {imagem['imagem_licenca']}, via Wikimedia Commons."
        )
    return '\n\n'.join(partes)


def data_publicacao(item, indice):
    dia = datetime.strptime(item['data'], '%Y-%m-%d').date()
    hora = time(hour=max(7, 19 - indice * 2), minute=(indice * 13) % 60)
    return datetime.combine(dia, hora, tzinfo=FUSO)


def textos_portal(uf):
    nome = ESTADOS[uf][0]
    nome_portal = f'Portal {nome}'
    sobre = (
        f'{nome_portal} faz parte da Rede PortalUP. As notícias são escritas pela nossa redação a partir '
        'de fontes públicas, sempre com o link para a publicação original.'
    )
    return nome_portal, sobre


@transaction.atomic
def criar_portal(uf, itens, imagens, plano, log=print):
    """Cria (ou completa) o portal do estado. Retorna (portal, senha_nova_ou_None, novas_noticias)."""
    from noticias.models import Categoria, Noticia
    from noticias.utils import limpar_cache_portal
    from plataforma.models import Membership, Portal

    nome, capital, prim, sec, dest, tema = ESTADOS[uf]
    slug = slug_portal(uf)
    nome_portal, sobre = textos_portal(uf)
    portal = Portal.objects.filter(slug=slug).first()
    if portal is not None and portal.cliente_nome != MARCA:
        raise PortalDeOutroDono(f'{slug} já existe e não pertence à {MARCA}; nada foi alterado.')

    campos = dict(
        nome=nome_portal, cidade=capital, estado=uf, regiao=nome,
        slogan=f'Notícias {do_estado(uf)}',
        tagline=f'O que acontece {EM[PREPOSICAO[uf]]} {nome}, todos os dias.',
        descricao=sobre, texto_rodape=sobre,
        cor_primaria=prim, cor_secundaria=sec, cor_destaque=dest,
        seo_title=f'{nome_portal} — notícias {do_estado(uf)}'[:70],
        seo_description=f'Política, economia, segurança, cultura, esporte e turismo {do_estado(uf)}.'[:180],
        plano=plano, status=Portal.STATUS_ATIVO, pagamento_status=Portal.PAGAMENTO_CORTESIA,
        setup_concluido=True, faixa_noticias=True, tema=tema,
        cliente_nome=MARCA, cliente_email='',
    )
    criado = portal is None
    if criado:
        portal = Portal.objects.create(slug=slug, **campos)
    if not portal.logo:
        portal.logo.save(f'logo-{uf.lower()}.png', ContentFile(gerar_logo(uf)), save=False)
        portal.favicon.save(f'favicon-{uf.lower()}.png', ContentFile(gerar_logo(uf, 192)), save=False)
        portal.save(update_fields=['logo', 'favicon'])

    cats = {}
    for nome_cat in CATEGORIAS:
        cats[nome_cat], _ = Categoria.all_objects.get_or_create(
            portal=portal, slug=slugify(nome_cat), defaults={'nome': nome_cat},
        )

    User = get_user_model()
    usuario = f'redacao-{uf.lower()}'
    redacao = User.objects.filter(username=usuario).first()
    senha_nova = None
    if redacao is None:
        senha_nova = secrets.token_urlsafe(12)
        redacao = User.objects.create_user(usuario, '', senha_nova, first_name='Redação', last_name=nome)
    Membership.objects.get_or_create(usuario=redacao, portal=portal, defaults={'papel': Membership.PAPEL_ADMIN})

    novas = 0
    ordenados = sorted(itens, key=lambda i: i['data'], reverse=True)
    for indice, item in enumerate(ordenados):
        imagem = imagens.get(item['url'])
        existente = Noticia.all_objects.filter(portal=portal, fonte_url=item['url']).first()
        if existente is not None:
            # Já publicada: não mexe no texto (preserva edições); só completa imagem que faltou.
            if imagem and not existente.imagem:
                try:
                    existente.imagem.save(f'{uf.lower()}-{existente.pk}.jpg', ContentFile(baixar_imagem(imagem['imagem_url'])), save=True)
                    log(f'  imagem completada: "{item["titulo"][:50]}"')
                except Exception as exc:
                    log(f'  aviso: imagem ainda não baixada para "{item["titulo"][:50]}": {exc}')
            continue
        noticia = Noticia.all_objects.create(
            portal=portal, fonte_url=item['url'], criado_por=redacao,
            titulo=item['titulo'][:200], resumo=item['resumo'][:300], conteudo=texto_noticia(item, imagem),
            autor=f'Redação {nome_portal}'[:100], categoria=cats[item['categoria']],
            fonte_nome=item['fonte'][:160], destaque=indice < 2, publicada=True,
        )
        if imagem:
            try:
                noticia.imagem.save(f'{uf.lower()}-{noticia.pk}.jpg', ContentFile(baixar_imagem(imagem['imagem_url'])), save=True)
            except Exception as exc:  # sem imagem é melhor que sem notícia; o log avisa
                log(f'  aviso: imagem não baixada para "{item["titulo"][:50]}": {exc}')
        Noticia.all_objects.filter(pk=noticia.pk).update(data_publicacao=data_publicacao(item, indice))
        novas += 1
    limpar_cache_portal(portal)
    log(f'{uf} {nome_portal}: {"criado" if criado else "já existia"}, {novas} notícia(s) nova(s) de {len(ordenados)}')
    return portal, senha_nova, novas
