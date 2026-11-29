"""Rede de demonstração: 26 estados + DF, com notícias reais resumidas e link para a fonte.

Só roda em banco local separado (ver o comando `criar_rede_demo`). Nunca altera
portais que não sejam da demonstração (marcados em `Portal.cliente_nome`).
"""
import hashlib
import io
import json
import secrets
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils.text import slugify

MARCA_DEMO = 'Rede de demonstração PortalUP'
DIR = Path(__file__).resolve().parent
CATEGORIAS = ('Política', 'Economia', 'Segurança', 'Cultura', 'Esporte', 'Turismo', 'Cidades')

# uf: (nome do estado, capital, primária, secundária, destaque, tema)
ESTADOS = {
    'AC': ('Acre', 'Rio Branco', '#0b6e4f', '#123524', '#f2c14e', 'regional'),
    'AL': ('Alagoas', 'Maceió', '#b3261e', '#1d3557', '#2a9d8f', 'editorial'),
    'AP': ('Amapá', 'Macapá', '#1b7f3b', '#0f2d52', '#f4a300', 'regional'),
    'AM': ('Amazonas', 'Manaus', '#005f73', '#0a2e36', '#e9c46a', 'revista'),
    'BA': ('Bahia', 'Salvador', '#1d4e89', '#0b1f3a', '#e63946', 'regional'),
    'CE': ('Ceará', 'Fortaleza', '#1a7f37', '#0f2b46', '#f4b400', 'agil'),
    'DF': ('Distrito Federal', 'Brasília', '#1f5f99', '#0e2238', '#d4a017', 'editorial'),
    'ES': ('Espírito Santo', 'Vitória', '#2b59a8', '#14213d', '#e76f51', 'regional'),
    'GO': ('Goiás', 'Goiânia', '#2d6a4f', '#1b3a2b', '#f2a900', 'classico'),
    'MA': ('Maranhão', 'São Luís', '#a4161a', '#161a1d', '#1d6fa5', 'regional'),
    'MT': ('Mato Grosso', 'Cuiabá', '#1e5aa8', '#0f2742', '#3aa655', 'agil'),
    'MS': ('Mato Grosso do Sul', 'Campo Grande', '#167a5c', '#12324a', '#e0a100', 'revista'),
    'MG': ('Minas Gerais', 'Belo Horizonte', '#9b2226', '#2b2d42', '#ca8a04', 'editorial'),
    'PA': ('Pará', 'Belém', '#b5172b', '#13315c', '#2a9d8f', 'regional'),
    'PB': ('Paraíba', 'João Pessoa', '#7a1d2b', '#1a1a2e', '#d62828', 'classico'),
    'PR': ('Paraná', 'Curitiba', '#1b6e3a', '#103a5d', '#e9b949', 'regional'),
    'PE': ('Pernambuco', 'Recife', '#1d4f91', '#0d1b2a', '#e8b100', 'editorial'),
    'PI': ('Piauí', 'Teresina', '#16794a', '#123047', '#f0a202', 'regional'),
    'RJ': ('Rio de Janeiro', 'Rio de Janeiro', '#1f4e9c', '#0b1d3a', '#e63946', 'revista'),
    'RN': ('Rio Grande do Norte', 'Natal', '#1a6e43', '#0e2a3f', '#f4a261', 'regional'),
    'RS': ('Rio Grande do Sul', 'Porto Alegre', '#1f6b3a', '#7a1c1c', '#e9c46a', 'editorial'),
    'RO': ('Rondônia', 'Porto Velho', '#0f6e3f', '#0c2d48', '#f2b705', 'regional'),
    'RR': ('Roraima', 'Boa Vista', '#1565a0', '#0b2540', '#2e9e4f', 'agil'),
    'SC': ('Santa Catarina', 'Florianópolis', '#b3202c', '#1e2a38', '#2a9d8f', 'regional'),
    'SP': ('São Paulo', 'São Paulo', '#b1121b', '#111827', '#1f4e9c', 'editorial'),
    'SE': ('Sergipe', 'Aracaju', '#1e6e3a', '#132f4c', '#e9b000', 'classico'),
    'TO': ('Tocantins', 'Palmas', '#1d5fa3', '#0f2a44', '#f0b100', 'regional'),
}
FUSO = ZoneInfo('America/Sao_Paulo')
# Preposição correta antes do nome do estado ("do Ceará", "da Bahia", "de Goiás").
PREPOSICAO = {
    **{uf: 'do' for uf in ('AC', 'AP', 'AM', 'CE', 'DF', 'ES', 'MA', 'MT', 'MS', 'PA', 'PR', 'PI', 'RJ', 'RN', 'RS', 'TO')},
    **{uf: 'da' for uf in ('BA', 'PB')},
    **{uf: 'de' for uf in ('AL', 'GO', 'MG', 'PE', 'RO', 'RR', 'SC', 'SP', 'SE')},
}


EM = {'do': 'no', 'da': 'na', 'de': 'em'}


def do_estado(uf):
    return f'{PREPOSICAO[uf]} {ESTADOS[uf][0]}'


def slug_portal(uf):
    return 'portal-' + slugify(ESTADOS[uf][0])


def carregar_noticias():
    dados = {}
    for arquivo in sorted(DIR.glob('noticias_*.json')):
        dados.update(json.loads(arquivo.read_text(encoding='utf-8')))
    return dados


# ------------------------------------------------------------------ imagens

def _fonte(nomes, tamanho):
    from PIL import ImageFont
    for nome in nomes:
        for base in ('C:/Windows/Fonts/', '/usr/share/fonts/truetype/dejavu/', ''):
            try:
                return ImageFont.truetype(base + nome, tamanho)
            except OSError:
                continue
    return ImageFont.load_default()


SERIF = ('georgiab.ttf', 'DejaVuSerif-Bold.ttf')
SANS_B = ('segoeuib.ttf', 'arialbd.ttf', 'DejaVuSans-Bold.ttf')
SANS = ('segoeui.ttf', 'arial.ttf', 'DejaVuSans.ttf')


def _rgb(hexa):
    hexa = hexa.lstrip('#')
    return tuple(int(hexa[i:i + 2], 16) for i in (0, 2, 4))


def gerar_logo(uf, tamanho=512):
    from PIL import Image, ImageDraw
    nome, _, prim, sec, dest, _ = ESTADOS[uf]
    img = Image.new('RGBA', (tamanho, tamanho), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = tamanho // 5
    d.rounded_rectangle((0, 0, tamanho - 1, tamanho - 1), radius=r, fill=_rgb(prim))
    d.rounded_rectangle((0, tamanho * 0.62, tamanho - 1, tamanho - 1), radius=r, fill=_rgb(sec))
    d.rectangle((0, tamanho * 0.62, tamanho - 1, tamanho * 0.72), fill=_rgb(sec))
    d.rectangle((tamanho * 0.18, tamanho * 0.6, tamanho * 0.82, tamanho * 0.63), fill=_rgb(dest))
    f_uf = _fonte(SERIF, int(tamanho * 0.40))
    d.text((tamanho / 2, tamanho * 0.36), uf, font=f_uf, fill='white', anchor='mm')
    f_p = _fonte(SANS_B, int(tamanho * 0.11))
    d.text((tamanho / 2, tamanho * 0.81), 'PORTAL', font=f_p, fill='white', anchor='mm')
    buf = io.BytesIO()
    img.save(buf, 'PNG', optimize=True)
    return buf.getvalue()


def _mistura(c1, c2, t):
    return tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3))


# Cada editoria ganha um tom próprio sobre as cores do portal (as capas não ficam iguais).
TOM_EDITORIA = {
    'Política': (30, 41, 82), 'Economia': (12, 90, 70), 'Segurança': (120, 24, 32),
    'Cultura': (98, 37, 110), 'Esporte': (20, 96, 150), 'Turismo': (0, 120, 140), 'Cidades': (70, 80, 92),
}


def gerar_imagem_noticia(uf, categoria, semente, largura=1200, altura=675):
    """Arte ilustrativa da notícia (não é foto do fato): cores do portal + editoria.

    Todo o texto fica centralizado, na faixa segura que sobrevive ao recorte dos cards
    e do destaque (object-fit: cover).
    """
    from PIL import Image, ImageDraw, ImageFilter
    nome, _, prim, sec, dest, _ = ESTADOS[uf]
    h = hashlib.sha256(semente.encode('utf-8')).digest()
    tom = TOM_EDITORIA.get(categoria, (40, 40, 40))
    a = _mistura(_rgb(prim), tom, 0.45)
    b = _mistura(_rgb(sec), tom, 0.25)
    c = _rgb(dest)
    mascara = Image.linear_gradient('L').rotate(-90 + (h[0] % 50) - 25, expand=True).resize((largura, altura))
    img = Image.composite(Image.new('RGB', (largura, altura), b), Image.new('RGB', (largura, altura), a), mascara)
    camada = Image.new('RGBA', (largura, altura), (0, 0, 0, 0))
    d = ImageDraw.Draw(camada)
    for i in range(6):
        cx = int(h[1 + i] / 255 * largura)
        cy = int(h[7 + i] / 255 * altura)
        r = 80 + h[13 + i] % 260
        cor = c if i % 3 == 0 else (255, 255, 255)
        alfa = 46 if cor == c else 18
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=cor + (alfa + 40,), width=3 + h[19 + i] % 6, fill=cor + (alfa // 2,))
    for i in range(0, largura + altura, 38):
        d.line((i, 0, i - altura, altura), fill=(255, 255, 255, 10), width=2)
    camada = camada.filter(ImageFilter.GaussianBlur(0.6))
    img = Image.alpha_composite(img.convert('RGBA'), camada)
    # Metade de baixo escurece: temas que põem o título sobre a foto ficam legíveis.
    sombra = Image.linear_gradient('L').resize((largura, altura)).point(lambda v: max(0, v - 110) * 1.4)
    img = Image.composite(Image.new('RGBA', (largura, altura), (8, 12, 22, 255)), img, sombra)
    d = ImageDraw.Draw(img)
    cx = largura / 2
    f_cat = _fonte(SERIF, 84)
    d.text((cx, altura * 0.25), categoria, font=f_cat, fill=(255, 255, 255, 235), anchor='mm')
    d.rectangle((cx - 46, altura * 0.33, cx + 46, altura * 0.33 + 5), fill=c + (255,))
    f_uf = _fonte(SANS_B, 22)
    d.text((cx, altura * 0.385), nome.upper(), font=f_uf, fill=(255, 255, 255, 205), anchor='mm')
    f_rod = _fonte(SANS, 17)
    d.text((cx, altura * 0.435), 'Imagem ilustrativa', font=f_rod, fill=(255, 255, 255, 140), anchor='mm')
    buf = io.BytesIO()
    img.convert('RGB').save(buf, 'JPEG', quality=84, optimize=True, progressive=True)
    return buf.getvalue()


# ------------------------------------------------------------------ criação

class PortalNaoDemo(Exception):
    pass


def _texto(item):
    data = datetime.strptime(item['data'], '%Y-%m-%d').strftime('%d/%m/%Y')
    return (
        item['texto'].strip()
        + f"\n\nResumo produzido pela rede de demonstração do PortalUP a partir de publicação de "
        f"{item['fonte']} em {data}. Leia a íntegra na fonte original."
    )


def _data_publicacao(item, indice):
    dia = datetime.strptime(item['data'], '%Y-%m-%d').date()
    hora = time(hour=max(7, 20 - indice * 2), minute=(indice * 17) % 60)
    return datetime.combine(dia, hora, tzinfo=FUSO)


@transaction.atomic
def criar_portal_estado(uf, itens, plano, senha_redacao=None, log=print, refazer_imagens=False):
    from noticias.models import Categoria, Noticia
    from noticias.utils import limpar_cache_portal
    from plataforma.models import Membership, Portal

    nome, capital, prim, sec, dest, tema = ESTADOS[uf]
    slug = slug_portal(uf)
    nome_portal = f'Portal {nome}'
    portal = Portal.objects.filter(slug=slug).first()
    if portal is not None and portal.cliente_nome != MARCA_DEMO:
        raise PortalNaoDemo(f'{slug} já existe e não é da rede de demonstração; nada foi alterado.')
    aviso = (
        f'{nome_portal} faz parte da rede de demonstração do PortalUP. As notícias são resumos '
        'de publicações reais, sempre com o link da fonte original. As imagens são ilustrativas.'
    )
    campos = dict(
        nome=nome_portal, cidade=capital, estado=uf, regiao=nome,
        slogan=f'Notícias {do_estado(uf)}', tagline=f'O que acontece {EM[PREPOSICAO[uf]]} {nome}, todos os dias.',
        descricao=aviso, texto_rodape=aviso,
        cor_primaria=prim, cor_secundaria=sec, cor_destaque=dest,
        seo_title=f'{nome_portal} — notícias {do_estado(uf)}'[:70],
        seo_description=f'Política, economia, segurança, cultura, esporte e turismo {do_estado(uf)}. Rede de demonstração PortalUP.'[:180],
        plano=plano, status=Portal.STATUS_ATIVO, pagamento_status=Portal.PAGAMENTO_CORTESIA,
        setup_concluido=True, faixa_noticias=True, tema=tema,
        cliente_nome=MARCA_DEMO, cliente_email='',
    )
    if portal is None:
        portal = Portal.objects.create(slug=slug, **campos)
        criado = True
    else:
        for chave, valor in campos.items():
            setattr(portal, chave, valor)
        portal.save()
        criado = False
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
        senha_nova = senha_redacao or secrets.token_urlsafe(12)
        redacao = User.objects.create_user(
            usuario, f'{usuario}@exemplo.test', senha_nova, first_name='Redação', last_name=nome,
        )
    Membership.objects.get_or_create(
        usuario=redacao, portal=portal, defaults={'papel': Membership.PAPEL_ADMIN},
    )

    novas = 0
    ordenados = sorted(itens, key=lambda i: i['data'], reverse=True)
    for indice, item in enumerate(ordenados):
        noticia = Noticia.all_objects.filter(portal=portal, fonte_url=item['url']).first()
        dados = dict(
            titulo=item['titulo'][:200], resumo=item['resumo'][:300], conteudo=_texto(item),
            autor=f'Redação {nome_portal}'[:100], categoria=cats[item['categoria']],
            fonte_nome=item['fonte'][:160], destaque=indice < 2, publicada=True,
        )
        if noticia is None:
            noticia = Noticia.all_objects.create(portal=portal, fonte_url=item['url'], criado_por=redacao, **dados)
            novas += 1
        else:
            for chave, valor in dados.items():
                setattr(noticia, chave, valor)
            noticia.save()
        if refazer_imagens and noticia.imagem:
            noticia.imagem.delete(save=False)
        if not noticia.imagem:
            arte = gerar_imagem_noticia(uf, item['categoria'], item['url'])
            noticia.imagem.save(f'{uf.lower()}-{noticia.pk}.jpg', ContentFile(arte), save=True)
        Noticia.all_objects.filter(pk=noticia.pk).update(data_publicacao=_data_publicacao(item, indice))
    limpar_cache_portal(portal)
    log(f'{uf} {nome_portal}: {"criado" if criado else "atualizado"}, {len(ordenados)} notícias ({novas} novas)')
    return portal, senha_nova
