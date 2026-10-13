"""Nome de portal no cadastro: rejeita vazio, número, repetição e texto aleatório.

A checagem usa a ortografia do português (e de palavras comuns de portal, como
"news"), não uma cota de vogais. Um nome passa quando cada palavra é conhecida
ou se encaixa em sequências de letras que aparecem em palavras reais.
"""
import re
import unicodedata

MENSAGEM_NOME_INVALIDO = 'Digite um nome válido para seu portal.'

_SEPARADORES = set(" \t\n\r\u00a0-–—‐'’‘.")
_VOGAIS = set('aeiouy')
_ABREVIACOES = frozenset({
    'tv', 'fm', 'am', 'hd', 'uhf', 'sbt', 'cnn', 'bbc', 'cbn', 'rbs', 'jp', 'uol',
})
_REPETICAO_LETRA = re.compile(r'(.)\1{2,}')
_REPETICAO_BLOCO = re.compile(r'(.{1,4})\1{2,}')

# Palavras e trechos reais. Servem de vocabulário e de amostra das sequências
# de letras aceitas. Não é uma lista fechada de nomes de portal.
_CORPUS = """
a o os as e em um uma de da do das dos no na nos nas ao aos num numa
por para com sem que se ou ate apos sobre sob entre desde contra como
mais menos muito pouco todo toda outro outra novo nova grande pequeno
bom boa dia hoje agora aqui cidade interior capital norte sul leste oeste
centro regiao regional local nacional brasil brasileiro brasileira
noticia noticias jornal diario gazeta folha tribuna correio observador
portal radio televisao tv fm news blog web online digital midia imprensa
redacao reporter plantao urgente extra flash tempo real oficial popular
independente comunitario esportivo esporte politica economia cultura
policial municipal metropole amazonia pantanal cerrado sertao agreste
tudo jipa jaru bangu rondonia vilhena ariquemes cacoal campinas otto ana
dora bruno carla porto velho sao paulo rio janeiro curitiba manaus belem
fortaleza recife salvador goiania brasilia palmas cacoal ji parana
crianca brinca clube fruta livro show presidente trabalho saude educacao
seguranca povo praca pao cafe semana chuva filho mulher ninho guerra agua
domingo ingles carro rua principal escola campo praia serra vale
ocupar culpa subir cujo clube poesia oeste floresta alvorada selvagem
prazer azar zagueiro teatro real ideia riqueza quem helena henrique
estudo mudo gato tipo palavra jipe jiboia janeiro jacare barulho cruzeiro
bahia baixo ano andar manga guia banda quarto quando qualidade grande
abra abrir pedra drama flor frente gloria globo praca proprio simples
plano atleta atlas treze tribuna livro palavra chacara machado palha
nosso assado escola nascer esporte esposo estar gosto esquina menos
transito verso falso bolsa onde santo pimenta banco tambem ambos campo
tempo infantil conferir enviar inverso tarde acordo verbo barba cerca
arco perfeito garfo largura carga perla merlim arma forma dormir carne
forno corpo apto optar psicologia objeto ritmo pacto distrito texto extra
observar absoluto advogado administrar digno signo amigo abaixo taxa
taxi maximo mexer igreja beijo madeira primeira fronteira feira irma
imagem mira olho lindo rolo modo ouro toalha boa fazer sete gazeta
carlos caju quatro guerra helena cena banana portal campinas jornal
outro dora bruno carla ana otto bangu jaru jipa news sky web blog show
sport sports flash online digital wilson wagner wellington wesley
karate kilo yara yasmin the presidente francisco teixeira jorge
colorado primavera uniao mamore monte negro crespo paraiso alto alegre
cabixi castanha cereja mirante serra campo santo santa maria jose pedro
paulo joao nova velha boa vista costa marques pimenta bueno rolim moura
ministro governador machado andre brasilandia felipe guapore espigao
chuva humano pinga domingo ingles agua quatro caixa dia feliz raiz
feliz maximo abaixo cuja ocupacao poesia floresta teoria suor cooperar
coordenar zoologico alcool fluorescente duodeno quota liquido
abstrato instrumento transformar transito desde mesmo observacao
henrique hoje habilidade chuva chapeu lhama ninho banho extra texto
psychology press times post daily media channel plus top hit mix pop
rock funk gospel forro sertanejo pagode podcast streaming jovem record
band globo folha tribuna correio gazeta diario noticias rondonia
vilhena ariquemes cacoal campinas porto velho ji parana sao paulo
tudo jipa jaru bangu news otto jornal portal outro ana dora bruno carla
gazeta de da do das dos e em no na os as um ao
silva santos oliveira souza pereira rodrigues almeida ferreira carvalho
gomes martins araujo melo barbosa ribeiro cardoso teixeira correia dias
moreira nunes mendes freitas barros pinto moura cavalcante duarte
machado ramos rocha nogueira campos batista andrade freire pacheco
tavares bezerra farias cunha azevedo camargo bueno pimenta
voz foz noz vizinho ciencia serie especie braziliense brasiliense
noite coisa oito pois boi quota duo suor
conquista tranquilo caldas aldeia alfabeto golfe saldo
"""


def _sem_acento(texto):
    nfkd = unicodedata.normalize('NFKD', (texto or '').lower())
    return ''.join(caractere for caractere in nfkd if not unicodedata.combining(caractere))


def _bigramas_e_vocabulario():
    vocabulario = set()
    bigramas = set()
    for bruto in _CORPUS.split():
        palavra = _sem_acento(bruto)
        palavra = ''.join(caractere for caractere in palavra if caractere.isalpha())
        if not palavra:
            continue
        vocabulario.add(palavra)
        for indice in range(len(palavra) - 1):
            bigramas.add(palavra[indice:indice + 2])
    return frozenset(vocabulario), frozenset(bigramas)


_VOCABULARIO, _BIGRAMAS = _bigramas_e_vocabulario()


def _repeticao_artificial(letras):
    if not letras:
        return False
    if _REPETICAO_LETRA.search(letras):
        return True
    return _REPETICAO_BLOCO.fullmatch(letras) is not None


def _consoantes_em_sequencia(letras, limite=5):
    seguidas = 0
    for caractere in letras:
        if caractere.isalpha() and caractere not in _VOGAIS:
            seguidas += 1
            if seguidas >= limite:
                return True
        else:
            seguidas = 0
    return False


def _par_conhecido(par):
    if par[0] == par[1] and par[0] not in _VOGAIS:
        return True
    if par in _BIGRAMAS:
        return True
    # "y" funciona como "i" em nome próprio (Goytacazes, Paraty).
    if 'y' in par and par.replace('y', 'i') in _BIGRAMAS:
        return True
    return False


def _bigramas_desconhecidos(letras):
    desconhecidos = []
    for indice in range(len(letras) - 1):
        par = letras[indice:indice + 2]
        if not _par_conhecido(par):
            desconhecidos.append(par)
    return desconhecidos


def _e_consoante(caractere):
    return caractere.isalpha() and caractere not in _VOGAIS


def _token_legivel(token):
    if token in _VOCABULARIO or token in _ABREVIACOES:
        return True
    # "uo"/"uu" quase não formam palavra em português; lista fechada fica no vocabulário.
    if 'uo' in token or 'uu' in token:
        return False
    if _consoantes_em_sequencia(token):
        return False
    desconhecidos = _bigramas_desconhecidos(token)
    if any(_e_consoante(par[0]) and _e_consoante(par[1]) for par in desconhecidos):
        return False
    quantidade = len(desconhecidos)
    if len(token) <= 3:
        return quantidade == 0
    return quantidade < 2


def _partes_de_token(token):
    """Separa marca com número no fim ou no início. Mistura no meio não vale."""
    if token.isdigit():
        return []
    final = re.fullmatch(r'([a-z]+)(\d{1,4})', token)
    if final:
        return [final.group(1)]
    inicio = re.fullmatch(r'(\d{1,4})([a-z]+)', token)
    if inicio:
        return [inicio.group(2)]
    if any(caractere.isdigit() for caractere in token):
        return None
    return [token]


def nome_portal_valido(nome):
    """True quando o nome pode ser publicado no cadastro de um portal novo."""
    if not isinstance(nome, str):
        return False
    bruto = nome.strip()
    if not bruto:
        return False
    if any(caractere not in _SEPARADORES and not caractere.isalnum() for caractere in bruto):
        return False

    letras_do_nome = []
    tokens = []
    partes_alfabeticas = []
    atual = []
    for caractere in _sem_acento(bruto):
        if caractere in _SEPARADORES or not caractere.isalnum():
            if atual:
                tokens.append(''.join(atual))
                atual = []
            continue
        atual.append(caractere)
        if caractere.isalpha():
            letras_do_nome.append(caractere)
    if atual:
        tokens.append(''.join(atual))

    letras = ''.join(letras_do_nome)
    if not letras:
        return False
    if _repeticao_artificial(letras):
        return False

    for token in tokens:
        if _repeticao_artificial(token):
            return False
        partes = _partes_de_token(token)
        if partes is None:
            return False
        for parte in partes:
            if not parte.isalpha():
                return False
            partes_alfabeticas.append(parte)
            if not _token_legivel(parte):
                return False
    longas = [parte for parte in partes_alfabeticas if len(parte) >= 3]
    isoladas = [parte for parte in partes_alfabeticas if len(parte) == 1]
    if len(isoladas) >= 4 and not longas:
        return False
    return True
