"""Classificação geográfica de notícias: estado, cidade, região e abrangência.

Regras (determinísticas, sem IA e sem chamadas externas):
- Nome do estado e sigla entre parênteses/barra/hífen ("Ji-Paraná (RO)") pesam mais.
- Gentílico ("rondoniense", "potiguar") pesa médio.
- Município (lista oficial do IBGE) pesa 1. Nome repetido em vários estados só conta
  se o estado já tiver outra evidência. Nomes que também são palavras comuns
  ("Natal", "Vitória", "União", "Planalto") pesam pouco, a não ser que venham com a UF.
- Sinais nacionais (governo federal, STF, Congresso, IBGE, INSS, "todo o país")
  puxam a notícia para abrangência nacional quando nenhum estado domina.
- Contexto antes do nome: "bairro Campo Grande", "Santuário da Penha", "Fortaleza de São José"
  não são municípios; "Prefeitura de Salvador" é. Bairros de capitais têm lista própria.
- Listas de estados/cidades numa mesma frase pesam pouco (não são o assunto).
- Empate entre estados ou pouca evidência => 'indefinida' com motivo em `revisao`.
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

MUNICIPIOS_AMBIGUOS |= {
    # Homônimos de países, cidades estrangeiras, nomes próprios e termos religiosos.
    'colombia', 'barcelona', 'buenos aires', 'lourdes', 'virginia', 'jordao', 'marco', 'moeda',
    'romaria', 'bandeira', 'penha', 'conceicao', 'imaculada', 'catarina', 'pedro ii', 'belem de maria',
    'paris', 'roma', 'lisboa', 'madri', 'montevideu', 'quito', 'bogota', 'mexico', 'canada', 'italia',
    'alemanha', 'japao', 'china', 'portugal', 'franca', 'inglaterra', 'holanda', 'russia', 'cuba',
    'ana', 'maria', 'helena', 'joao', 'jose', 'pedro', 'paulo', 'lucas', 'mateus', 'gabriel', 'rafael',
    'francisco', 'antonio', 'teresa', 'luzia', 'rita', 'cecilia', 'eldorado', 'progresso', 'esperanca',
    'triunfo', 'vitoria', 'gloria', 'alegre', 'saudade', 'capela', 'cruzeiro', 'palmares', 'olimpia',
    'america dourada', 'campo alegre', 'jardim', 'industrial', 'comercial', 'nacional', 'federal',
}

# Palavras que, antes de um nome, indicam que o nome é parte de outro lugar
# (igreja, morro, rua, bairro, fortificação…), não o município.
NOMES_DE_LUGAR = {
    'igreja', 'santuario', 'capela', 'paroquia', 'catedral', 'basilica', 'senhora', 'senhor',
    'morro', 'festa', 'procissao', 'romaria', 'rua', 'avenida', 'av', 'travessa', 'praca', 'largo',
    'estrada', 'rodovia', 'bairro', 'vila', 'jardim', 'parque', 'museu', 'hospital', 'escola', 'colegio',
    'estadio', 'arena', 'teatro', 'cinema', 'ponte', 'lagoa', 'rio', 'serra', 'ilha', 'praia', 'distrito',
    'comunidade', 'conjunto', 'residencial', 'loteamento', 'condominio', 'shopping', 'terminal', 'estacao',
    'clube', 'edificio', 'fazenda', 'sitio', 'engenho', 'linha', 'fortaleza', 'forte', 'fortim', 'casa',
    'palacio', 'monumento', 'memorial', 'mercado', 'feira', 'canal', 'baia', 'cachoeira', 'reserva',
    'aldeia', 'favela', 'povoado', 'localidade', 'setor', 'quadra', 'orla', 'avenida', 'viaduto',
}
# Palavras que, antes de um nome, indicam que o nome É o município (Prefeitura de X).
NOMES_INSTITUCIONAIS = {
    'prefeitura', 'prefeito', 'prefeita', 'camara', 'guarda', 'aeroporto', 'porto', 'diocese',
    'arquidiocese', 'comarca', 'forum', 'municipio', 'cidade', 'metropolitana', 'grande', 'capital',
}
# Com "de" + nome, estes equipamentos costumam indicar a cidade ("Hospital Regional de Picos").
EQUIPAMENTOS = {
    'hospital', 'escola', 'colegio', 'museu', 'teatro', 'theatro', 'cinema', 'estadio', 'arena', 'terminal',
    'estacao', 'shopping', 'mercado', 'feira', 'clube', 'edificio', 'parque', 'mostra', 'festival', 'universidade',
    'campus', 'biblioteca', 'aeroporto', 'rodoviaria', 'porto',
}
# Estes indicam bairro/localidade: o nome seguinte não é o município.
TIPOS_BAIRRO = {'bairro', 'comunidade', 'favela', 'conjunto', 'setor', 'distrito', 'localidade', 'vila', 'loteamento', 'residencial'}
CONECTORES = {'de', 'da', 'do', 'dos', 'das', "d'", 'e', 'municipal', 'internacional', 'regional', 'nossa'}

# Bairros (ou regiões administrativas) de capitais, inclusive os que têm nome de município.
BAIRROS_CAPITAIS = {
    'RJ': {'campo grande', 'santa cruz', 'sepetiba', 'guaratiba', 'bangu', 'cosmos', 'inhoaiba', 'paciencia',
           'copacabana', 'ipanema', 'leblon', 'tijuca', 'botafogo', 'flamengo', 'gloria', 'lapa', 'penha',
           'madureira', 'meier', 'jacarepagua', 'taquara', 'barra da tijuca', 'recreio', 'realengo',
           'campo dos afonsos', 'mare', 'rocinha', 'sao cristovao', 'catete', 'laranjeiras', 'urca', 'leme',
           'grajau', 'vila isabel', 'andarai', 'iraja', 'olaria', 'ramos', 'bonsucesso', 'ilha do governador'},
    'SP': {'paraisopolis', 'pinheiros', 'mooca', 'itaquera', 'santana', 'lapa', 'butanta', 'morumbi',
           'vila madalena', 'bela vista', 'liberdade', 'brasilandia', 'capao redondo', 'jardim angela',
           'penha', 'tatuape', 'ipiranga', 'perdizes', 'consolacao', 'bras', 'bom retiro', 'heliopolis',
           'campo limpo', 'jabaquara', 'santo amaro', 'cidade tiradentes', 'guaianases', 'sao mateus'},
    'PE': {'campo grande', 'boa viagem', 'boa vista', 'casa amarela', 'derby', 'iputinga', 'coelhos',
           'santo amaro', 'afogados', 'madalena', 'torre', 'gracas', 'espinheiro', 'pina', 'ibura',
           'cordeiro', 'varzea', 'macaxeira', 'morro da conceicao', 'joana bezerra', 'cais do apolo'},
    'BA': {'pituba', 'barra', 'rio vermelho', 'itapua', 'liberdade', 'brotas', 'ondina', 'cabula',
           'pelourinho', 'comercio', 'paripe', 'periperi', 'stiep', 'imbui', 'caminho das arvores'},
    'CE': {'aldeota', 'meireles', 'joaquim tavora', 'vila uniao', 'pici', 'parque araxa', 'farias brito',
           'amadeu furtado', 'monte castelo', 'fatima', 'messejana', 'mucuripe', 'praia de iracema',
           'benfica', 'montese', 'jangurussu'},
    'MG': {'savassi', 'pampulha', 'barreiro', 'venda nova', 'lourdes', 'funcionarios', 'santa efigenia',
           'floresta', 'buritis', 'serra', 'sion', 'gutierrez'},
    'DF': {'sao sebastiao', 'ceilandia', 'taguatinga', 'samambaia', 'gama', 'sobradinho', 'planaltina',
           'asa norte', 'asa sul', 'lago sul', 'lago norte', 'guara', 'aguas claras', 'recanto das emas',
           'riacho fundo', 'brazlandia', 'paranoa', 'itapoa', 'santa maria', 'cruzeiro', 'sudoeste',
           'vicente pires', 'estrutural', 'sol nascente', 'jardim botanico', 'noroeste'},
    'RS': {'moinhos de vento', 'menino deus', 'cidade baixa', 'bom fim', 'restinga', 'partenon',
           'petropolis', 'sarandi', 'navegantes', 'vila ipiranga', 'centro historico', 'quarto distrito'},
    'PR': {'batel', 'agua verde', 'boqueirao', 'cajuru', 'portao', 'santa felicidade', 'cic', 'bacacheri'},
    'AM': {'adrianopolis', 'cidade nova', 'compensa', 'ponta negra', 'aleixo', 'educandos'},
    'PA': {'umarizal', 'nazare', 'batista campos', 'jurunas', 'guama', 'marco', 'icoaraci'},
    'SE': {'atalaia', 'coroa do meio', 'jardins', 'farolandia', 'siqueira campos', 'grageru'},
    'RN': {'ponta negra', 'tirol', 'petropolis', 'lagoa nova', 'alecrim', 'rocas'},
    'PB': {'tambau', 'manaira', 'cabo branco', 'bessa', 'mangabeira', 'altiplano'},
    'AL': {'pajucara', 'ponta verde', 'jatiuca', 'trapiche da barra', 'benedito bentes', 'jaragua'},
    'MA': {'renascenca', 'cohama', 'calhau', 'ponta d areia', 'anil'},
    'PI': {'jockey', 'fatima', 'dirceu', 'mocambinho'},
    'ES': {'praia do canto', 'jardim camburi', 'jardim da penha', 'praia da costa', 'itangua'},
    'SC': {'trindade', 'canasvieiras', 'jurere', 'ingleses', 'campeche', 'coqueiros', 'lagoa da conceicao'},
    'GO': {'setor bueno', 'setor oeste', 'setor marista', 'campinas'},
    'MT': {'porto', 'coxipo', 'cpa'},
    'MS': {'tiradentes', 'coronel antonino'},
    'RO': {'nacional', 'caiari', 'olaria'},
}

# Capitais cujo nome também é bairro conhecido de outra capital.
CAPITAIS_HOMONIMAS = {'campo grande', 'boa vista'}

# Órgãos e empresas que identificam o estado.
ORGAOS_UF = {
    'Unicamp': 'SP', 'USP': 'SP', 'Unesp': 'SP', 'Fapesp': 'SP', 'Sabesp': 'SP', 'CPTM': 'SP',
    'UFRGS': 'RS', 'Corsan': 'RS', 'Brigada Militar': 'RS', 'UFSC': 'SC', 'Celesc': 'SC', 'Casan': 'SC',
    'UFMG': 'MG', 'Cemig': 'MG', 'Copasa': 'MG', 'UFPR': 'PR', 'Copel': 'PR', 'Sanepar': 'PR',
    'UFBA': 'BA', 'Embasa': 'BA', 'Coelba': 'BA', 'Hemoba': 'BA', 'UFPE': 'PE', 'Compesa': 'PE', 'Hemope': 'PE',
    'UFRN': 'RN', 'Caern': 'RN', 'Ufersa': 'RN', 'UFPB': 'PB', 'Cagepa': 'PB', 'UFAL': 'AL',
    'UFS': 'SE', 'Emdagro': 'SE', 'Deso': 'SE', 'UFPI': 'PI', 'Hemopi': 'PI', 'Agespisa': 'PI',
    'UFMA': 'MA', 'Caema': 'MA', 'Cagece': 'CE', 'Metrofor': 'CE', 'Hemoce': 'CE', 'UFES': 'ES',
    'Cesan': 'ES', 'Ceturb': 'ES', 'Fapes': 'ES', 'UnB': 'DF', 'Caesb': 'DF', 'Novacap': 'DF',
    'UFRJ': 'RJ', 'Uerj': 'RJ', 'Cedae': 'RJ', 'UFPA': 'PA', 'UFAM': 'AM', 'Ufac': 'AC', 'Unir': 'RO',
    'UFRR': 'RR', 'Unifap': 'AP', 'UFT': 'TO', 'UFG': 'GO', 'Saneago': 'GO', 'UFMT': 'MT', 'UFMS': 'MS',
    'Sanesul': 'MS', 'Chapecoense': 'SC',
}
_PREFIXOS_ORGAO = r'(?:PM|PC|CBM|BM|SES|SSP|SSPDS|DER|Detran|DETRAN|TJ|TRE|TCE|MPE?|GDF|Sefaz|SEFAZ|Seduc|SEDUC|Sesa|SESA|Emater|Iterpa|Idaf|Adepara)'

# "Zona Oeste do Rio", "Prefeitura do Rio", "Centro do Rio": a cidade do Rio de Janeiro.
_RE_RIO = re.compile(
    r'\b(?:Prefeitura|Câmara|Centro|Zona (?:Norte|Sul|Leste|Oeste)|cidade|Região Metropolitana|Grande|capital|'
    r'Estado|governo|Governo|Baixada|Sistema RIO|CET)[- ](?:do|de)? ?Rio\b'
    r'(?! (?:Grande|Branco|Verde|Claro|Negro|Preto|Doce|Largo|Bonito|Pardo|Novo|Bananal|das|dos|da|de|do)\b)'
    r'|\bCET-Rio\b|\bCOR-Rio\b|\bprefeitura\.rio\b|\bSistema RIO\b|\b[Pp]refeit[oa] do Rio\b'
    r'|\bMunicipal(?: de [A-ZÀ-Ý][\wÀ-ÿ]+)+ do Rio\b|\b[Nn]o Rio,'
)

_RE_PALAVRA = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ'’\-\.]+")
_RE_SENTENCA = re.compile(r'(?<=[.!?;])\s+|\n+')
_RE_SIGLA = re.compile(
    r'(?:\(|/|\s-\s|\s–\s|\s—\s|,\s|(?<=[A-Za-zÀ-ÿ])-)(' + '|'.join(sorted(UFS)) + r')(?:\)|(?=[\s.,;:!?)]|$))'
)
_RE_SIGLA_PREP = re.compile(r'\b(?:de|do|da|no|na|em|ao|pelo|pela)\s(' + '|'.join(sorted(UFS)) + r')\b(?!-)')
_RE_ORGAO_UF = re.compile(r'\b' + _PREFIXOS_ORGAO + r'[-/]?(' + '|'.join(sorted(UFS)) + r')\b')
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


@lru_cache(maxsize=1)
def _bairros():
    """{bairro_normalizado: {UF, ...}}"""
    mapa = {}
    for uf, nomes in BAIRROS_CAPITAIS.items():
        for nome in nomes:
            mapa.setdefault(nome, set()).add(uf)
    return mapa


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
    revisao: str = ''

    @property
    def confiavel(self):
        return self.abrangencia != ABRANGENCIA_INDEFINIDA and self.confianca >= CONFIANCA_MINIMA

    def como_dict(self):
        dados = asdict(self)
        dados['confiavel'] = self.confiavel
        return dados


@dataclass
class _Token:
    texto: str
    norm: str
    ini: int
    fim: int
    sent: int
    titulo: bool

    @property
    def maiuscula(self):
        return self.texto[:1].isupper()


class _Analise:
    """Lê a notícia uma vez e junta evidências com peso e contexto."""

    def __init__(self, titulo, texto):
        self.titulo = (titulo or '').strip()
        self.corpo = f'{self.titulo}\n{texto or ""}'
        self.limite_titulo = len(self.titulo)
        self.forte = {}       # evidência de nível estadual (estado, sigla, órgão, gentílico)
        self.cidades = {}     # pontos de municípios/bairros
        self.no_titulo = set()
        self.evid = []
        self.mencoes = {}     # (nome, uf) -> vezes
        self.ignoradas = []
        self._sentencas()
        self._tokens()

    # ---- estrutura do texto -------------------------------------------------
    def _sentencas(self):
        self.cortes = [0]
        for m in _RE_SENTENCA.finditer(self.corpo):
            self.cortes.append(m.end())

    def _sent(self, pos):
        n = 0
        for i, c in enumerate(self.cortes):
            if c <= pos:
                n = i
        return n

    def _tokens(self):
        self.toks = []
        for m in _RE_PALAVRA.finditer(self.corpo):
            txt = m.group(0).rstrip('.')
            if not txt:
                continue
            self.toks.append(_Token(txt, normalizar(txt), m.start(), m.start() + len(txt),
                                    self._sent(m.start()), m.start() < self.limite_titulo))

    def _soma(self, alvo, uf, peso, pos, rotulo):
        if pos < self.limite_titulo:
            peso *= 2
            self.no_titulo.add(uf)
        alvo[uf] = alvo.get(uf, 0) + peso
        self.evid.append(f'{rotulo} → {uf} (+{peso:g})')

    # ---- evidência de nível estadual ---------------------------------------
    def estados(self):
        achados = []
        for uf, nome in NOME_DA_UF.items():
            padrao = _FORA + re.escape(nome) + _FIM
            if uf == 'MT':
                padrao += r'(?!\s+do\s+Sul)'
            if uf == 'ES':
                padrao = r'(?<!Divino\s)' + padrao
            if uf == 'RJ':
                padrao += r'(?!\s+(?:do|de)\s+(?:Sul|Janeiro))'
            for m in re.finditer(padrao, self.corpo):
                achados.append((m.start(), m.end(), uf, nome))
        self.trechos_estado = [(a, b) for a, b, _uf, _n in achados]
        por_sent = {}
        for ini, _fim, uf, _n in achados:
            por_sent.setdefault(self._sent(ini), set()).add(uf)
        listas = set()
        for n, ini in enumerate(self.cortes):
            fim = self.cortes[n + 1] if n + 1 < len(self.cortes) else len(self.corpo)
            if re.search(r'(?:[A-ZÀ-Ý][\wÀ-ÿ\.\-]*(?:\s+(?:d[eao]s?\s+)?[A-ZÀ-Ý][\wÀ-ÿ\.\-]*)*,\s+){2,}', self.corpo[ini:fim]):
                listas.add(n)
        for ini, _fim, uf, nome in achados:
            if re.search(r'[A-ZÀ-Ý][\wÀ-ÿ\-]+,\s+(?:em|no|na)\s+$', self.corpo[max(0, ini - 40):ini]):
                continue  # "Guarulhos, em São Paulo": qualifica a cidade, já contada como UF explícita
            lista = len(por_sent[self._sent(ini)]) >= 3 or self._sent(ini) in listas
            self._soma(self.forte, uf, 1 if lista else 3, ini, f'estado "{nome}"' + (' (lista)' if lista else ''))
        vistos = set()
        for rx in (_RE_SIGLA, _RE_ORGAO_UF, _RE_SIGLA_PREP):
            for m in rx.finditer(self.corpo):
                if m.start(1) in vistos:
                    continue
                vistos.add(m.start(1))
                self._soma(self.forte, m.group(1), 3, m.start(), f'sigla "{m.group(0).strip()}"')
        for nome, uf in ORGAOS_UF.items():
            for m in re.finditer(r'\b' + re.escape(nome) + r'\b', self.corpo):
                self._soma(self.forte, uf, 2, m.start(), f'órgão "{nome}"')
        for m in _RE_RIO.finditer(self.corpo):
            self._soma(self.forte, 'RJ', 3, m.start(), f'referência à cidade do Rio "{m.group(0)}"')
        mapa = _gentilicos()
        for t in self.toks:
            uf = mapa.get(t.norm)
            if uf:
                self._soma(self.forte, uf, 1.5, t.ini, f'gentílico "{t.texto}"')

    # ---- municípios e bairros -----------------------------------------------
    def _dentro_de_estado(self, tok):
        return any(a <= tok.ini < b for a, b in self.trechos_estado)

    def _contexto_anterior(self, i):
        """Olha para trás no mesmo trecho (sem atravessar pontuação).

        'bairro Campo Grande' / 'comunidade de Paraisópolis' -> bairro;
        'Santuário da Penha' / 'Hospital Pedro II' / 'Fortaleza de São José' -> nome próprio;
        'Prefeitura de Salvador' / 'Teatro Municipal de Boa Vista' -> é a cidade.
        """
        j = i - 1
        passos = 0
        viu_conector = False
        viu_municipal = False
        while j >= 0 and passos < 7 and self.toks[j].sent == self.toks[i].sent:
            t = self.toks[j]
            entre = self.corpo[t.fim:self.toks[j + 1].ini]
            if re.search(r'[,;:()\[\]"“”«»|]', entre):
                break
            if t.norm in NOMES_INSTITUCIONAIS:
                return 'institucional'
            if t.norm in TIPOS_BAIRRO:
                return 'bairro'
            if t.norm in EQUIPAMENTOS:
                if viu_conector or viu_municipal:
                    return 'institucional' if viu_municipal else 'cidade'
                return 'nome_proprio'
            if t.norm in NOMES_DE_LUGAR:
                return 'nome_proprio'
            if t.norm in ('municipal', 'regional', 'estadual', 'metropolitano', 'metropolitana'):
                viu_municipal = True
            if t.norm in CONECTORES or t.maiuscula:
                viu_conector = viu_conector or t.norm in CONECTORES
                j -= 1
                passos += 1
                continue
            break
        return ''

    def _uf_explicita(self, tok_fim, opcoes):
        """'Cidade (UF)', 'Cidade/UF', 'Cidade-UF', 'Cidade, UF' ou 'Cidade, no Estado'."""
        resto = self.corpo[tok_fim:tok_fim + 40]
        m = re.match(r'\s*(?:\(|/|-|–|,\s*)(' + '|'.join(sorted(UFS)) + r')\b', resto)
        ufs = {o[1] for o in opcoes}
        if m and m.group(1) in ufs:
            return m.group(1)
        m = re.match(r',?\s+(?:n[oa]|em)\s+([A-ZÀ-Ý][\wÀ-ÿ]+(?:\s+(?:d[eao]s?\s+)?[A-ZÀ-Ý][\wÀ-ÿ]+){0,3})', resto)
        if m:
            for uf, nome in NOME_DA_UF.items():
                if m.group(1).startswith(nome) and uf in ufs:
                    return uf
        return ''

    def _fortificacao(self, i, chave):
        if chave != 'fortaleza':
            return False
        prox = self.toks[i + 1:i + 3]
        if len(prox) == 2 and prox[0].norm in ('de', 'da', 'do', 'dos') and (prox[1].maiuscula or prox[1].texto[:1].isdigit()):
            return True
        return bool(re.search(r'\b(?:fortaleza|fortalezas|fortifica\w+|forte|fortes)\b', self.corpo))

    def municipios(self):
        indice = _municipios()
        bairros = _bairros()
        nomes_estado = {normalizar(n) for n in NOME_DA_UF.values()}
        capitais = _capitais()
        mencoes = []
        i, total = 0, len(self.toks)
        while i < total:
            t = self.toks[i]
            if not t.maiuscula or self._dentro_de_estado(t):
                i += 1
                continue
            achou = None
            for tam in range(min(6, total - i), 0, -1):
                trecho = self.toks[i:i + tam]
                if not trecho[-1].maiuscula or len({x.sent for x in trecho}) > 1:
                    continue
                chave = normalizar(' '.join(x.texto for x in trecho))
                if chave in nomes_estado:
                    achou = ('__estado__', tam)
                    break
                if chave in indice or chave in bairros:
                    achou = (chave, tam)
                    break
            if achou is None:
                i += 1
                continue
            chave, tam = achou
            if chave == '__estado__':
                i += tam
                continue
            fim = self.toks[i + tam - 1].fim
            mencoes.append({
                'chave': chave, 'nome': ' '.join(x.texto for x in self.toks[i:i + tam]), 'pos': t.ini,
                'sent': t.sent, 'opcoes': indice.get(chave, []), 'bairro_de': bairros.get(chave, set()),
                'contexto': self._contexto_anterior(i), 'uf_explicita': self._uf_explicita(fim, indice.get(chave, [])),
                'fortificacao': self._fortificacao(i, chave), 'capital': capitais.get(chave),
            })
            i += tam
        # Enumeração: três ou mais lugares diferentes na mesma frase.
        por_sent = {}
        for m in mencoes:
            por_sent.setdefault(m['sent'], set()).add(m['chave'])
        for m in mencoes:
            m['lista'] = len(por_sent[m['sent']]) >= 3
        self._resolver(mencoes)

    def _conta(self, nome, uf, peso, pos, rotulo):
        self._soma(self.cidades, uf, peso, pos, rotulo)
        self.mencoes[(nome, uf)] = self.mencoes.get((nome, uf), 0) + 1

    def _ignora(self, m, motivo):
        self.ignoradas.append(f'"{m["nome"]}" ignorado: {motivo}')

    def _resolver(self, mencoes):
        forte = self.forte
        adiadas = []
        for m in mencoes:
            opcoes, chave = m['opcoes'], m['chave']
            ufs = {o[1] for o in opcoes}
            peso_lista = 0.5 if m['lista'] else 1
            if m['fortificacao']:
                self._ignora(m, 'fortificação histórica, não a cidade')
                continue
            if m['contexto'] == 'nome_proprio':
                self._ignora(m, 'parte de nome próprio (igreja, morro, rua, monumento…)')
                continue
            if m['uf_explicita']:
                nome = next(o[0] for o in opcoes if o[1] == m['uf_explicita'])
                self._conta(nome, m['uf_explicita'], 3, m['pos'], f'município "{nome}" com UF explícita')
                continue
            if m['contexto'] == 'bairro' or (not opcoes and m['bairro_de']):
                adiadas.append(('bairro', m))
                continue
            if m['contexto'] == 'cidade':
                m['contexto'] = ''
            if m['contexto'] == 'institucional' and opcoes:
                if m['capital'] and m['capital'] in ufs:
                    uf = m['capital']
                elif len(ufs) == 1:
                    uf = next(iter(ufs))
                else:
                    adiadas.append(('ambigua', m))
                    continue
                nome = next(o[0] for o in opcoes if o[1] == uf)
                self._conta(nome, uf, 2, m['pos'], f'"{nome}" como instituição municipal')
                continue
            ambigua = chave in MUNICIPIOS_AMBIGUOS or len(opcoes) > 1 or bool(m['bairro_de'])
            if m['capital'] and chave not in MUNICIPIOS_AMBIGUOS:
                if chave in CAPITAIS_HOMONIMAS or m['bairro_de']:
                    adiadas.append(('capital_homonima', m))
                else:
                    nome = next(o[0] for o in opcoes if o[1] == m['capital'])
                    self._conta(nome, m['capital'], 2 * peso_lista, m['pos'], f'capital "{nome}"')
                continue
            if not ambigua and opcoes:
                nome, uf, _r = opcoes[0]
                self._conta(nome, uf, 1 * peso_lista, m['pos'], f'município "{nome}"')
                continue
            adiadas.append(('ambigua', m))

        # Dois ou mais bairros diferentes da mesma capital = a notícia é dessa cidade.
        por_uf = {}
        for m in mencoes:
            if m['contexto'] in ('nome_proprio',) or m['fortificacao']:
                continue
            # Só bairros de nome exclusivo: nada de capital, município ou palavra comum.
            if m['opcoes'] or m['capital'] or m['chave'] in MUNICIPIOS_AMBIGUOS:
                continue
            for uf in m['bairro_de']:
                por_uf.setdefault(uf, set()).add(m['chave'])
        for uf, nomes in por_uf.items():
            if len(nomes) >= 2:
                forte[uf] = forte.get(uf, 0) + 2
                self.evid.append(f'bairros de capital {sorted(nomes)[:4]} → {uf} (+2)')

        # Segunda rodada: só decide com apoio de evidência independente.
        def apoio(uf):
            return forte.get(uf, 0) + self.cidades.get(uf, 0)

        for tipo, m in adiadas:
            opcoes = m['opcoes']
            if tipo == 'bairro':
                cands = [uf for uf in m['bairro_de'] if apoio(uf) >= 2]
                if len(cands) == 1:
                    self._conta(m['nome'] + ' (bairro)', cands[0], 0.5, m['pos'], f'bairro "{m["nome"]}"')
                else:
                    self._ignora(m, 'bairro sem cidade identificada')
                continue
            if tipo == 'capital_homonima':
                uf_cap = m['capital']
                bairro_apoiado = [uf for uf in m['bairro_de'] if uf != uf_cap and apoio(uf) >= 2]
                if bairro_apoiado and apoio(uf_cap) < 2:
                    if len(bairro_apoiado) == 1:
                        self._conta(m['nome'] + ' (bairro)', bairro_apoiado[0], 0.5, m['pos'], f'"{m["nome"]}" lido como bairro')
                    else:
                        self._ignora(m, 'nome de capital que também é bairro de outra capital citada')
                    continue
                nome = next(o[0] for o in opcoes if o[1] == uf_cap)
                self._conta(nome, uf_cap, 2, m['pos'], f'capital "{nome}"')
                continue
            cands = [o for o in opcoes if forte.get(o[1], 0) >= 1.5 or self.cidades.get(o[1], 0) >= 2]
            if len({o[1] for o in cands}) == 1:
                nome, uf, _r = cands[0]
                self._conta(nome, uf, 0.5, m['pos'], f'"{nome}" (homônimo resolvido pelo contexto)')
            else:
                self._ignora(m, 'nome ambíguo sem contexto suficiente')

    def pontos(self):
        tudo = dict(self.forte)
        for uf, v in self.cidades.items():
            tudo[uf] = tudo.get(uf, 0) + v
        return tudo


def classificar(titulo='', texto='', cidade_informada='', uf_informada=''):
    """Classifica a notícia. Cidade/UF informadas pelo editor têm prioridade.

    Na dúvida devolve 'indefinida' com o motivo em `revisao`: o sistema não adivinha.
    """
    a = _Analise(titulo, texto)
    a.estados()
    a.municipios()
    pontos = a.pontos()
    evid = a.evid + a.ignoradas

    norm = ' ' + normalizar(a.corpo) + ' '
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
    lider = ranking[0][0] if ranking else ''
    vice = ranking[1][0] if len(ranking) > 1 else ''
    fortes = [uf for uf, p in ranking if p >= 3]

    def _cidade_de(uf):
        if cidade_informada and uf == uf_editor:
            return cidade_informada.strip()
        da_uf = [(n, v) for (n, u), v in a.mencoes.items() if u == uf and not n.endswith('(bairro)')]
        return max(da_uf, key=lambda x: x[1])[0] if da_uf else ''

    ancora = lider in a.no_titulo and vice not in a.no_titulo
    estado_domina = s1 >= 3 and (s1 >= 2 * max(s2, 0.5) or (ancora and s1 >= 1.25 * s2 and s1 - s2 >= 2))
    if uf_editor:
        estado_domina = True
    if estado_domina and not (nacional >= 3 and len(fortes) >= 3 and not uf_editor):
        uf = uf_editor or lider
        resultado.uf = uf
        resultado.estado = NOME_DA_UF[uf]
        resultado.regiao = REGIAO_DA_UF[uf]
        resultado.cidade = _cidade_de(uf)
        resultado.ufs_destino = [uf]
        resultado.abrangencia = ABRANGENCIA_ESTADUAL
        margem = (s1 - s2) / (s1 + 1)
        resultado.confianca = round(min(1.0, 0.5 + margem * 0.5 + (0.1 if lider in a.no_titulo else 0)
                                        - min(nacional, 4) * 0.05), 2)
        if uf_editor:
            resultado.confianca = 1.0
        if resultado.cidade and cidade_informada and uf_editor:
            resultado.abrangencia = ABRANGENCIA_MUNICIPAL
        if resultado.confianca < CONFIANCA_MINIMA:
            resultado.revisao = f'Estado provável {uf}, mas com pouca margem sobre {vice or "outros"}: revisar.'
        return resultado

    if regioes and nacional >= 1:
        ufs = sorted(uf for uf, reg in REGIAO_DA_UF.items() if reg in regioes)
        resultado.abrangencia = ABRANGENCIA_REGIONAL
        resultado.regiao = ', '.join(regioes)
        resultado.ufs_destino = ufs
        resultado.confianca = round(min(1.0, 0.55 + 0.1 * nacional), 2)
        return resultado

    if nacional >= 2 or (nacional >= 1 and not ranking):
        resultado.abrangencia = ABRANGENCIA_NACIONAL
        resultado.ufs_destino = sorted(UFS)
        resultado.confianca = round(min(1.0, 0.45 + 0.1 * nacional), 2)
        return resultado

    # Indefinida: nunca adivinhar. Explica o motivo para a revisão editorial.
    resultado.confianca = round(min(0.5, s1 / 10), 2)
    if ranking:
        resultado.uf = lider
        resultado.estado = NOME_DA_UF[lider]
    if len(fortes) >= 2:
        resultado.revisao = 'Mais de um estado com peso parecido (' + ', '.join(fortes[:4]) + '): escolha o destino.'
    elif ranking:
        resultado.revisao = f'Pouca evidência geográfica (melhor palpite {lider}, sem margem segura): informe a UF.'
    else:
        resultado.revisao = 'Nenhum lugar identificado no texto: informe a UF ou escolha os portais.'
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
