"""Comparação de cidade, UF e região sem gravar nada no portal.

Sigla e nome por extenso se equivalem. Acento, hífen e maiúsculas não
separam o mesmo lugar. A comparação é o texto inteiro, não um pedaço:
Rio não casa com Rio Branco, e Pará não casa com Paraná.
"""
import unicodedata

UFS = {
    'AC', 'AL', 'AP', 'AM', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MT', 'MS',
    'MG', 'PA', 'PB', 'PR', 'PE', 'PI', 'RJ', 'RN', 'RS', 'RO', 'RR', 'SC',
    'SP', 'SE', 'TO',
}

NOMES_UF = {
    'acre': 'AC',
    'alagoas': 'AL',
    'amapa': 'AP',
    'amazonas': 'AM',
    'bahia': 'BA',
    'ceara': 'CE',
    'distrito federal': 'DF',
    'espirito santo': 'ES',
    'goias': 'GO',
    'maranhao': 'MA',
    'mato grosso': 'MT',
    'mato grosso do sul': 'MS',
    'minas gerais': 'MG',
    'para': 'PA',
    'paraiba': 'PB',
    'parana': 'PR',
    'pernambuco': 'PE',
    'piaui': 'PI',
    'rio de janeiro': 'RJ',
    'rio grande do norte': 'RN',
    'rio grande do sul': 'RS',
    'rondonia': 'RO',
    'roraima': 'RR',
    'santa catarina': 'SC',
    'sao paulo': 'SP',
    'sergipe': 'SE',
    'tocantins': 'TO',
}


def normalizar_lugar(texto):
    bruto = unicodedata.normalize('NFKD', texto or '')
    sem_acento = ''.join(ch for ch in bruto if not unicodedata.combining(ch))
    trocado = sem_acento.replace('-', ' ').replace('_', ' ')
    return ' '.join(trocado.casefold().split())


def normalizar_uf(texto):
    lugar = normalizar_lugar(texto)
    if not lugar:
        return ''
    compacto = lugar.replace(' ', '')
    if len(compacto) == 2:
        sigla = compacto.upper()
        return sigla if sigla in UFS else ''
    return NOMES_UF.get(lugar, '')


def mesmo_lugar(esquerda, direita):
    a = normalizar_lugar(esquerda)
    b = normalizar_lugar(direita)
    return bool(a) and a == b


def mesmo_uf(esquerda, direita):
    a = normalizar_uf(esquerda)
    b = normalizar_uf(direita)
    return bool(a) and a == b
