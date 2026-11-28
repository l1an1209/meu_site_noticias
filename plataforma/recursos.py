"""Catálogo de recursos por plano (entitlements). Fonte única da verdade.

Cada Plano guarda em `recursos_habilitados` a lista de códigos liberados.
O Master pode conceder recursos extras a um portal em `Portal.recursos_extras`.
Views, templates e site público perguntam aqui: `tem_recurso(portal, codigo)`.

Legado: portal sem plano, ou no plano `inicial` (cortesia antiga), mantém
acesso completo para nenhum cliente perder o que já usa. O Master vê esses
portais marcados como "Legado" e pode reclassificá-los.
"""
from dataclasses import dataclass

CODIGOS_LEGADO = frozenset({'inicial'})


@dataclass(frozen=True)
class Recurso:
    codigo: str
    nome: str
    descricao: str
    icone: str


CATALOGO = (
    Recurso('remover_marca', 'Site sem a marca PortalUP',
            'Remove o selo "Feito com PortalUP" do rodapé do seu portal.', 'badge-check'),
    Recurso('estatisticas', 'Estatísticas de audiência',
            'Leituras, visitas, origem e dispositivo dos leitores no painel.', 'chart-column'),
    Recurso('equipe_editorial', 'Equipe editorial com papéis',
            'Convide editores, autores e moderadores com permissões próprias.', 'users'),
    Recurso('envios_leitores', 'Envios de leitores',
            'Receba fotos e notícias da comunidade e aprove antes de publicar.', 'inbox'),
    Recurso('seo_avancado', 'SEO avançado',
            'Título, descrição e imagem social personalizados para buscadores.', 'search'),
    Recurso('temas_premium', 'Temas premium',
            'Layouts editoriais exclusivos para a página inicial do portal.', 'layout-template'),
    Recurso('publicidade_propria', 'Publicidade própria',
            'Venda espaços no seu portal e use o seu próprio AdSense.', 'megaphone'),
    Recurso('conteudo_exclusivo', 'Conteúdo exclusivo',
            'Marque matérias como exclusivas para assinantes do portal.', 'lock'),
    Recurso('dominio_proprio', 'Domínio próprio',
            'Publique o portal no seu endereço, como www.seujornal.com.br.', 'globe'),
    Recurso('suporte_prioritario', 'Suporte prioritário',
            'Seus atendimentos aparecem primeiro na fila do suporte.', 'life-buoy'),
)

POR_CODIGO = {r.codigo: r for r in CATALOGO}
TODOS = tuple(r.codigo for r in CATALOGO)

# Padrão de fábrica. O Master pode mudar por plano no painel.
PADRAO_POR_PLANO = {
    'gratuito': (),
    'basico': ('remover_marca', 'estatisticas'),
    'profissional': (
        'remover_marca', 'estatisticas', 'equipe_editorial', 'envios_leitores',
        'seo_avancado', 'temas_premium',
    ),
    'premium': TODOS,
    'inicial': TODOS,
}


def recursos_validos(codigos):
    """Filtra para códigos conhecidos, sem duplicar, na ordem do catálogo."""
    pedidos = set(codigos or ())
    return [c for c in TODOS if c in pedidos]


def portal_e_legado(portal):
    plano = getattr(portal, 'plano', None)
    return plano is None or plano.codigo in CODIGOS_LEGADO


def recursos_do_plano(plano):
    if plano is None:
        return set(TODOS)
    return set(recursos_validos(getattr(plano, 'recursos_habilitados', None) or ()))


def recursos_do_portal(portal):
    if portal is None:
        return set()
    if portal_e_legado(portal):
        return set(TODOS)
    base = recursos_do_plano(portal.plano)
    extras = set(recursos_validos(getattr(portal, 'recursos_extras', None) or ()))
    return base | extras


def tem_recurso(portal, codigo):
    if codigo not in POR_CODIGO:
        raise KeyError(f'Recurso desconhecido: {codigo}')
    cache = getattr(portal, '_recursos_cache', None) if portal is not None else None
    if cache is None:
        cache = recursos_do_portal(portal)
        if portal is not None:
            portal._recursos_cache = cache
    return codigo in cache


def plano_minimo_com(codigo):
    """Plano ativo mais barato que inclui o recurso (para o convite de upgrade)."""
    from plataforma.models import Plano

    for plano in Plano.objects.filter(ativo=True).order_by('preco_mensal', 'ordem'):
        if plano.codigo in CODIGOS_LEGADO:
            continue
        if codigo in recursos_do_plano(plano):
            return plano
    return None


# ------------------------------------------------------------------ limites

class LimiteExcedido(Exception):
    def __init__(self, mensagem, recurso='limite'):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.recurso = recurso


def _limite(portal, campo):
    if portal is None or portal_e_legado(portal):
        return None
    return getattr(portal.plano, campo, None) or None


def verificar_limite_usuarios(portal):
    from plataforma.models import Membership

    limite = _limite(portal, 'max_usuarios')
    if limite is None:
        return
    usados = Membership.objects.filter(portal=portal, ativo=True).count()
    if usados >= limite:
        raise LimiteExcedido(
            f'Seu plano permite até {limite} pessoas na equipe. Faça upgrade para adicionar mais.',
            'usuarios',
        )


def verificar_limite_noticias(portal):
    from django.utils import timezone
    from noticias.models import Noticia

    limite = _limite(portal, 'max_noticias_mes')
    if limite is None:
        return
    inicio = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    usados = Noticia.all_objects.filter(portal=portal, data_publicacao__gte=inicio).count()
    if usados >= limite:
        raise LimiteExcedido(
            f'Seu plano permite {limite} notícias por mês e o limite deste mês foi atingido.',
            'noticias',
        )


def verificar_limite_armazenamento(portal, arquivos):
    """`arquivos`: iterável de UploadedFile. Só calcula o uso quando há upload."""
    arquivos = [a for a in (arquivos or ()) if a is not None and getattr(a, 'size', None)]
    if not arquivos:
        return
    limite_mb = _limite(portal, 'max_storage_mb')
    if limite_mb is None:
        return
    from plataforma.metrics import storage_bytes_portal

    novos = sum(int(a.size) for a in arquivos)
    usado = storage_bytes_portal(portal, fresco=True)
    if usado + novos > limite_mb * 1024 * 1024:
        raise LimiteExcedido(
            'O armazenamento de mídia do seu plano está cheio. Remova arquivos antigos ou faça upgrade.',
            'armazenamento',
        )
