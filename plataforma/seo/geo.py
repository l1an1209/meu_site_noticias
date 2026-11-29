"""Classificação geográfica de notícias: estado, cidade, região e abrangência.

Regras (determinísticas, sem IA e sem chamadas externas):
- Nome do estado e sigla entre parênteses/barra/hífen ("Ji-Paraná (RO)") pesam mais.
- Gentílico ("rondoniense", "potiguar") pesa médio.
- Município (lista oficial do IBGE) pesa 1. Nome repetido em vários estados só conta
  se o estado já tiver outra evidência. Nomes que também são palavras comuns
  ("Natal", "Vitória", "União", "Planalto") pesam pouco, a não ser que venham com a UF.
- Sinais nacionais (governo federal, STF, Congresso, IBGE, INSS, "todo o país")
  puxam a notícia para abrangência nacional quando nenhum estado domina.
- Confiança baixa => 'indefinida': o sistema não escolhe destino sozinho.
"""
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

from plataforma.services.geografia import NOMES_UF, UFS

DADOS = Path(__file__).resolve().parent / 'dados' / 'municipios_ibge.json'

REGIAO_DA_UF = {
    'AC': 'Norte', 'AM': 'Norte', 'AP': 'Norte', 'PA': 'Norte', 'RO': 'Norte', 'RR': 'Norte', 'TO': 'Norte',
    'AL': 'Nordeste', 'BA': 'Nordeste', 'CE': 'Nordeste', 'MA': 'Nordeste', 'PB': 'Nordeste',
    'PE': 'Nordeste', 'PI': 'Nordeste', 'RN': 'Nordeste', 'SE': 'Nordeste',
    'DF': 'Centro-Oeste', 'GO': 'Centro-Oeste', 'MS': 'Centro-Oeste', 'MT': 'Centro-Oeste',
    'ES': 'Sudeste', 'MG': 'Sudeste', 'RJ': 'Sudeste', 'SP': 'Sudeste',
    'PR': 'Sul', 'RS': 'Sul', 'SC': 'Sul',
}

NOME_DA_UF = {
    'AC': 'Acre', 'AL': 'Alagoas', 'AP': 'Amapá', 'AM': 'Amazonas', 'BA': 'Bahia', 'CE': 'Ceará',
    'DF': 'Distrito Federal', 'ES': 'Espírito Santo', 'GO': 'Goiás', 'MA': 'Maranhão',
    'MT': 'Mato Grosso', 'MS': 'Mato Grosso do Sul', 'MG': 'Minas Gerais', 'PA': 'Pará',
    'PB': 'Paraíba', 'PR': 'Paraná', 'PE': 'Pernambuco', 'PI': 'Piauí', 'RJ': 'Rio de Janeiro',
    'RN': 'Rio Grande do Norte', 'RS': 'Rio Grande do Sul', 'RO': 'Rondônia', 'RR': 'Roraima',
    'SC': 'Santa Catarina', 'SP': 'São Paulo', 'SE': 'Sergipe', 'TO': 'Tocantins',
}

GENTILICOS = {
    'AC': ('acreano', 'acreana', 'acreanos', 'acreanas'),
    'AL': ('alagoano', 'alagoana', 'alagoanos', 'alagoanas'),
    'AP': ('amapaense', 'amapaenses'),
    'AM': ('amazonense', 'amazonenses'),
    'BA': ('baiano', 'baiana', 'baianos', 'baianas'),
    'CE': ('cearense', 'cearenses'),
    'DF': ('brasiliense', 'brasilienses', 'candango', 'candangos'),
    'ES': ('capixaba', 'capixabas', 'espirito-santense'),
    'GO': ('goiano', 'goiana', 'goianos', 'goianas'),
    'MA': ('maranhense', 'maranhenses'),
    'MT': ('mato-grossense', 'mato-grossenses'),
    'MS': ('sul-mato-grossense', 'sul-mato-grossenses'),
    'MG': ('mineiro', 'mineira', 'mineiros', 'mineiras'),
    'PA': ('paraense', 'paraenses'),
    'PB': ('paraibano', 'paraibana', 'paraibanos', 'paraibanas'),
    'PR': ('paranaense', 'paranaenses'),
    'PE': ('pernambucano', 'pernambucana', 'pernambucanos', 'pernambucanas'),
    'PI': ('piauiense', 'piauienses'),
    'RJ': ('fluminense', 'fluminenses'),
    'RN': ('potiguar', 'potiguares', 'norte-rio-grandense'),
    'RS': ('gaucho', 'gaucha', 'gauchos', 'gauchas', 'sul-rio-grandense'),
    'RO': ('rondoniense', 'rondonienses'),
    'RR': ('roraimense', 'roraimenses'),
    'SC': ('catarinense', 'catarinenses'),
    'SP': ('paulista', 'paulistas'),
    'SE': ('sergipano', 'sergipana', 'sergipanos', 'sergipanas'),
    'TO': ('tocantinense', 'tocantinenses'),
}

# Gentílicos das capitais (contam como gentílico do estado).
GENTILICOS_CAPITAIS = {
    'AC': ('rio-branquense', 'rio-branquenses'), 'AL': ('maceioense', 'maceioenses'),
    'AP': ('macapaense', 'macapaenses'), 'AM': ('manauara', 'manauaras', 'manauense'),
    'BA': ('soteropolitano', 'soteropolitana', 'soteropolitanos'), 'CE': ('fortalezense', 'fortalezenses'),
    'ES': ('vitoriense', 'vitorienses'), 'GO': ('goianiense', 'goianienses'),
    'MA': ('ludovicense', 'ludovicenses'), 'MT': ('cuiabano', 'cuiabana', 'cuiabanos', 'cuiabanas'),
    'MS': ('campo-grandense', 'campo-grandenses'), 'MG': ('belo-horizontino', 'belo-horizontina', 'belo-horizontinos'),
    'PA': ('belenense', 'belenenses'), 'PB': ('pessoense', 'pessoenses'),
    'PR': ('curitibano', 'curitibana', 'curitibanos', 'curitibanas'), 'PE': ('recifense', 'recifenses'),
    'PI': ('teresinense', 'teresinenses'), 'RJ': ('carioca', 'cariocas'),
    'RN': ('natalense', 'natalenses'), 'RS': ('porto-alegrense', 'porto-alegrenses'),
    'RO': ('porto-velhense', 'porto-velhenses'), 'RR': ('boa-vistense', 'boa-vistenses'),
    'SC': ('florianopolitano', 'florianopolitana', 'florianopolitanos'),
    'SP': ('paulistano', 'paulistana', 'paulistanos', 'paulistanas'), 'SE': ('aracajuano', 'aracajuana', 'aracajuanos'),
    'TO': ('palmense', 'palmenses'),
}

CAPITAIS = {
    'AC': 'Rio Branco', 'AL': 'Maceió', 'AP': 'Macapá', 'AM': 'Manaus', 'BA': 'Salvador',
    'CE': 'Fortaleza', 'DF': 'Brasília', 'ES': 'Vitória', 'GO': 'Goiânia', 'MA': 'São Luís',
    'MT': 'Cuiabá', 'MS': 'Campo Grande', 'MG': 'Belo Horizonte', 'PA': 'Belém', 'PB': 'João Pessoa',
    'PR': 'Curitiba', 'PE': 'Recife', 'PI': 'Teresina', 'RJ': 'Rio de Janeiro', 'RN': 'Natal',
    'RS': 'Porto Alegre', 'RO': 'Porto Velho', 'RR': 'Boa Vista', 'SC': 'Florianópolis',
    'SP': 'São Paulo', 'SE': 'Aracaju', 'TO': 'Palmas',
}

# Municípios cujo nome também é palavra comum, clube, instituição ou nome próprio frequente.
MUNICIPIOS_AMBIGUOS = {
    'natal', 'vitoria', 'palmas', 'esperanca', 'bonito', 'formosa', 'prata', 'saudade', 'alegria',
    'caridade', 'liberdade', 'barra', 'central', 'floresta', 'ouro', 'paraiso', 'planalto',
    'brasileira', 'cruz', 'uniao', 'independencia', 'palmeiras', 'santos', 'lajes', 'pinheiro',
    'mineiros', 'paulista', 'buriti', 'cachoeira', 'castelo', 'colina', 'conquista', 'gloria',
    'guarani', 'horizonte', 'ipiranga', 'jardim', 'luz', 'maravilha', 'mirante', 'monte',
    'nazare', 'oriente', 'palmeira', 'pedra', 'piranhas', 'ponte', 'primavera', 'progresso',
    'recreio', 'serra', 'sorriso', 'tabuleiro', 'tupi', 'alianca', 'amparo', 'areia',
    'bandeirantes', 'canaa', 'divino', 'estrela', 'salvador', 'messias', 'america', 'brasil',
    'patos', 'humaita', 'jacare', 'cascavel', 'lagoa', 'major', 'coronel', 'general', 'presidente',
    'governador', 'senador', 'deputado', 'vereador', 'ministro', 'diamante', 'carmo', 'goias',
    'parana', 'tocantins', 'amazonas', 'amapa', 'acre', 'sergipe', 'mato grosso', 'jardins',
    'aurora', 'bela vista', 'boa esperanca', 'sao joao', 'sao jose', 'santa rita', 'santana',
    'santa luzia', 'trindade', 'vale', 'vista alegre', 'congonhas', 'cristal', 'fortuna',
    'feliz natal', 'centro', 'municipal', 'vila nova', 'campo', 'nova', 'esperantina',
    'saude', 'agua doce', 'aparecida', 'bom jesus', 'educacao', 'cultura', 'turismo',
}

SINAIS_NACIONAIS = (
    'governo federal', 'governo lula', 'presidente lula', 'presidente da republica', 'palacio do planalto',
    'congresso nacional', 'camara dos deputados', 'senado federal', 'supremo tribunal federal', 'stf',
    'superior tribunal de justica', 'stj', 'tribunal superior eleitoral', 'tse', 'tcu', 'banco central',
    'copom', 'selic', 'ibge', 'inss', 'receita federal', 'policia federal', 'petrobras', 'enem', 'sisu',
    'ministerio da', 'ministerio do', 'ministerio das', 'ministerio dos', 'ministro da', 'ministro do',
    'ministra da', 'ministra do', 'todo o pais', 'todo o brasil', 'em todo o territorio nacional',
    'no brasil', 'do brasil', 'brasileiros', 'brasileiras', 'nivel nacional', 'ambito nacional',
    'em todos os estados', 'todos os estados', 'nacionalmente', 'sinesp', 'anvisa', 'anatel', 'aneel',
)

REGIOES_TEXTO = {
    'regiao norte': 'Norte', 'norte do pais': 'Norte', 'amazonia legal': 'Norte',
    'nordeste': 'Nordeste', 'centro oeste': 'Centro-Oeste', 'sudeste': 'Sudeste',
    'regiao sul': 'Sul', 'sul do pais': 'Sul',
}

_RE_PALAVRA = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ'’\-]+")
_RE_SIGLA = re.compile(
    r'(?:\(|/|\s-\s|\s–\s|\s—\s|,\s|(?<=[A-Za-zÀ-ÿ])-)(' + '|'.join(sorted(UFS)) + r')(?:\)|(?=[\s.,;:!?)]|$))'
)
_FORA = r'(?<![\wÀ-ÿ\-])'
_FIM = r'(?![\wÀ-ÿ\-])'

ABRANGENCIA_MUNICIPAL = 'municipal'
ABRANGENCIA_ESTADUAL = 'estadual'
ABRANGENCIA_REGIONAL = 'regional'
ABRANGENCIA_NACIONAL = 'nacional'
ABRANGENCIA_INDEFINIDA = 'indefinida'

CONFIANCA_MINIMA = 0.6


def normalizar(texto):
    bruto = unicodedata.normalize('NFKD', texto or '')
    sem = ''.join(ch for ch in bruto if not unicodedata.combining(ch))
    sem = sem.replace('’', "'").replace('-', ' ').replace('_', ' ')
    return ' '.join(sem.casefold().split())


@lru_cache(maxsize=1)
def _municipios():
    """{nome_normalizado: [(nome, uf, regiao_imediata), ...]}"""
    indice = {}
    with DADOS.open(encoding='utf-8') as arq:
        for nome, uf, regiao_imediata in json.load(arq):
            indice.setdefault(normalizar(nome), []).append((nome, uf, regiao_imediata))
    return indice


@lru_cache(maxsize=1)
def _gentilicos():
    mapa = {}
    for fonte in (GENTILICOS, GENTILICOS_CAPITAIS):
        for uf, palavras in fonte.items():
            for palavra in palavras:
                mapa[normalizar(palavra)] = uf
    return mapa


@lru_cache(maxsize=1)
def _capitais():
    return {normalizar(nome): uf for uf, nome in CAPITAIS.items()}


@dataclass
class ClassificacaoGeo:
    abrangencia: str = ABRANGENCIA_INDEFINIDA
    uf: str = ''
    estado: str = ''
    cidade: str = ''
    regiao: str = ''
    ufs_destino: list = field(default_factory=list)
    confianca: float = 0.0
    evidencias: list = field(default_factory=list)
    pontos: dict = field(default_factory=dict)

    @property
    def confiavel(self):
        return self.abrangencia != ABRANGENCIA_INDEFINIDA and self.confianca >= CONFIANCA_MINIMA

    def como_dict(self):
        dados = asdict(self)
        dados['confiavel'] = self.confiavel
        return dados


def _palavras(texto):
    return [m.group(0) for m in _RE_PALAVRA.finditer(texto or '')]


def _contar_estados(texto, pontos, evid):
    """Nome do estado escrito com maiúscula e acento correto (evita 'para' x 'Pará')."""
    for uf, nome in NOME_DA_UF.items():
        # "Mato Grosso" não conta dentro de "Mato Grosso do Sul"; "Rio Grande" exige o resto.
        padrao = _FORA + re.escape(nome) + _FIM
        if uf == 'MT':
            padrao += r'(?!\s+do\s+Sul)'
        if uf == 'ES':
            # "Divino Espírito Santo" é festa religiosa, não o estado.
            padrao = r'(?<!Divino\s)' + padrao
        achados = len(re.findall(padrao, texto))
        if achados:
            pontos[uf] = pontos.get(uf, 0) + 3 * achados
            evid.append(f'estado "{nome}" x{achados}')
    for m in _RE_SIGLA.finditer(texto):
        uf = m.group(1)
        pontos[uf] = pontos.get(uf, 0) + 3
        evid.append(f'sigla {uf}')


def _contar_gentilicos(palavras, pontos, evid):
    mapa = _gentilicos()
    for palavra in palavras:
        uf = mapa.get(normalizar(palavra))
        if uf:
            pontos[uf] = pontos.get(uf, 0) + 1.5
            evid.append(f'gentílico "{palavra}"')


def _contar_cidades(palavras, pontos, evid):
    indice = _municipios()
    nomes_estado = {normalizar(n) for n in NOME_DA_UF.values()}
    cidades = {}
    ambiguas = []
    i = 0
    total = len(palavras)
    while i < total:
        if not palavras[i][:1].isupper():
            i += 1
            continue
        achou = None
        for tamanho in range(min(6, total - i), 0, -1):
            trecho = palavras[i:i + tamanho]
            if not trecho[-1][:1].isupper():
                continue
            chave = normalizar(' '.join(trecho))
            if chave in indice and chave not in nomes_estado:
                achou = (chave, tamanho)
                break
        if achou is None:
            i += 1
            continue
        chave, tamanho = achou
        opcoes = indice[chave]
        uf_capital = _capitais().get(chave)
        if uf_capital and chave not in MUNICIPIOS_AMBIGUOS:
            # Capital vence homônimos do interior (Boa Vista/RR x Boa Vista/PB).
            nome = next(o[0] for o in opcoes if o[1] == uf_capital)
            pontos[uf_capital] = pontos.get(uf_capital, 0) + 2
            cidades[(nome, uf_capital)] = cidades.get((nome, uf_capital), 0) + 1
        elif len(opcoes) == 1 and chave not in MUNICIPIOS_AMBIGUOS:
            nome, uf, _reg = opcoes[0]
            pontos[uf] = pontos.get(uf, 0) + 1
            cidades[(nome, uf)] = cidades.get((nome, uf), 0) + 1
        else:
            ambiguas.append(opcoes)
        i += tamanho
    # Ambíguas só reforçam um estado que já tem evidência própria.
    for opcoes in ambiguas:
        candidatas = [o for o in opcoes if pontos.get(o[1], 0) >= 1]
        if len(candidatas) == 1:
            nome, uf, _reg = candidatas[0]
            pontos[uf] += 0.5
            cidades[(nome, uf)] = cidades.get((nome, uf), 0) + 1
    for (nome, uf), vezes in sorted(cidades.items(), key=lambda x: -x[1])[:5]:
        evid.append(f'município "{nome}/{uf}" x{vezes}')
    return cidades


def classificar(titulo='', texto='', cidade_informada='', uf_informada=''):
    """Classifica a notícia. Cidade/UF informadas pelo editor têm prioridade."""
    corpo = f'{titulo or ""}\n{titulo or ""}\n{texto or ""}'  # título pesa em dobro
    pontos = {}
    evid = []
    _contar_estados(corpo, pontos, evid)
    palavras = _palavras(corpo)
    _contar_gentilicos(palavras, pontos, evid)
    cidades = _contar_cidades(palavras, pontos, evid)

    norm = ' ' + normalizar(corpo) + ' '
    sinais = sorted({s for s in SINAIS_NACIONAIS if f' {s} ' in norm})
    nacional = len(sinais)
    if sinais:
        evid.append('sinais nacionais: ' + ', '.join(sinais[:6]))
    regioes = sorted({r for chave, r in REGIOES_TEXTO.items() if f' {chave} ' in norm})
    if regioes:
        evid.append('região citada: ' + ', '.join(regioes))

    uf_editor = ''
    if uf_informada:
        from plataforma.services.geografia import normalizar_uf
        uf_editor = normalizar_uf(uf_informada)
        if uf_editor:
            pontos[uf_editor] = pontos.get(uf_editor, 0) + 10
            evid.append(f'UF informada pelo editor: {uf_editor}')

    resultado = ClassificacaoGeo(evidencias=evid, pontos={k: round(v, 1) for k, v in pontos.items()})
    ranking = sorted(pontos.items(), key=lambda x: -x[1])
    s1 = ranking[0][1] if ranking else 0
    s2 = ranking[1][1] if len(ranking) > 1 else 0
    fortes = [uf for uf, p in ranking if p >= 3]

    def _cidade_de(uf):
        if cidade_informada and uf == uf_editor:
            return cidade_informada.strip()
        da_uf = [(n, v) for (n, u), v in cidades.items() if u == uf]
        return max(da_uf, key=lambda x: x[1])[0] if da_uf else ''

    estado_domina = s1 >= 3 and s1 >= 2 * max(s2, 0.5)
    if uf_editor:
        estado_domina = True
    if estado_domina and not (nacional >= 3 and len(fortes) >= 3 and not uf_editor):
        uf = uf_editor or ranking[0][0]
        resultado.uf = uf
        resultado.estado = NOME_DA_UF[uf]
        resultado.regiao = REGIAO_DA_UF[uf]
        resultado.cidade = _cidade_de(uf)
        resultado.ufs_destino = [uf]
        resultado.abrangencia = ABRANGENCIA_ESTADUAL
        margem = (s1 - s2) / (s1 + 1)
        resultado.confianca = round(min(1.0, 0.45 + margem * 0.6 - min(nacional, 4) * 0.05), 2)
        if uf_editor:
            resultado.confianca = 1.0
        if resultado.cidade and cidade_informada and uf_editor:
            resultado.abrangencia = ABRANGENCIA_MUNICIPAL
        return resultado

    if regioes and nacional >= 1:
        ufs = sorted(uf for uf, reg in REGIAO_DA_UF.items() if reg in regioes)
        resultado.abrangencia = ABRANGENCIA_REGIONAL
        resultado.regiao = ', '.join(regioes)
        resultado.ufs_destino = ufs
        resultado.confianca = round(min(1.0, 0.55 + 0.1 * nacional), 2)
        return resultado

    if len(fortes) >= 2 and nacional < 2:
        resultado.abrangencia = ABRANGENCIA_REGIONAL
        resultado.ufs_destino = sorted(fortes)
        resultado.regiao = ', '.join(sorted({REGIAO_DA_UF[u] for u in fortes}))
        resultado.confianca = round(min(1.0, 0.5 + 0.05 * len(fortes)), 2)
        return resultado

    if nacional >= 2 or (nacional >= 1 and not ranking):
        resultado.abrangencia = ABRANGENCIA_NACIONAL
        resultado.ufs_destino = sorted(UFS)
        resultado.confianca = round(min(1.0, 0.45 + 0.1 * nacional), 2)
        return resultado

    resultado.confianca = round(min(0.5, s1 / 10), 2)
    if ranking:
        resultado.uf = ranking[0][0]
        resultado.estado = NOME_DA_UF[resultado.uf]
    return resultado


def classificar_noticia(noticia):
    """Para `noticias.Noticia` (texto local) — usa só o conteúdo."""
    return classificar(noticia.titulo, f'{noticia.resumo or ""}\n{noticia.conteudo or ""}')


def classificar_central(central):
    """Para `NoticiaCentral` — respeita cidade/UF do editor quando informadas."""
    return classificar(
        central.titulo,
        f'{central.resumo or ""}\n{central.conteudo or ""}\n{central.tags or ""}',
        cidade_informada=central.cidade,
        uf_informada=central.estado,
    )
