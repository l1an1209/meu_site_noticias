"""Temas (layouts) da página pública do portal. Temas premium dependem do plano."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Tema:
    codigo: str
    nome: str
    descricao: str
    premium: bool


TEMAS = (
    Tema('regional', 'Regional', 'Portal de notícias regional: destaque dividido em texto e foto, manchetes em linha, cards com editoria e mais lidas numeradas.', False),
    Tema('classico', 'Clássico', 'Manchete em destaque, grade de notícias e barra lateral. Equilibrado e familiar.', False),
    Tema('editorial', 'Editorial', 'Tipografia de jornal, manchete ampla e colunas por editoria. Visual de grande redação.', True),
    Tema('revista', 'Revista', 'Imagens grandes, cartões amplos e leitura visual. Ideal para cultura, turismo e lifestyle.', True),
    Tema('agil', 'Ágil', 'Lista compacta de últimas notícias, foco em velocidade e plantão. Ótimo para hard news.', True),
)
POR_CODIGO = {t.codigo: t for t in TEMAS}
PADRAO = 'classico'


def tema_valido(codigo):
    return codigo if codigo in POR_CODIGO else PADRAO


def pode_usar_tema(portal, codigo):
    tema = POR_CODIGO.get(codigo)
    if tema is None:
        return False
    if not tema.premium:
        return True
    from plataforma.recursos import tem_recurso
    return tem_recurso(portal, 'temas_premium')


def tema_efetivo(portal):
    """Tema que o site público usa. Premium sem o recurso volta ao Clássico."""
    codigo = tema_valido(getattr(portal, 'tema', '') or PADRAO)
    if not pode_usar_tema(portal, codigo):
        return PADRAO
    return codigo
