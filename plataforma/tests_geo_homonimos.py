"""Classificador geográfico: homônimos de bairros, monumentos, países e capitais.

Regra de ouro: na dúvida, 'indefinida' com motivo — nunca adivinhar o estado.
"""
import json
from pathlib import Path

from django.test import SimpleTestCase

from plataforma.seo.geo import classificar

DADOS = Path(__file__).resolve().parent / 'rede_estadual' / 'dados'


def uf(titulo, texto=''):
    r = classificar(titulo, texto)
    return r.uf if r.abrangencia in ('estadual', 'municipal') else r.abrangencia


class BairrosComNomeDeCapitalTests(SimpleTestCase):
    def test_campo_grande_bairro_do_rio(self):
        self.assertEqual(uf(
            'Prefeitura entrega ônibus no bairro Campo Grande, no Rio de Janeiro',
            'Os veículos vão circular pela Zona Oeste do Rio, em Campo Grande, Santa Cruz e Sepetiba.',
        ), 'RJ')

    def test_campo_grande_bairro_do_recife(self):
        self.assertEqual(uf(
            'Homem é baleado no bairro de Campo Grande, no Recife',
            'O crime aconteceu no bairro de Campo Grande, na Zona Norte do Recife. A Polícia Civil de Pernambuco investiga.',
        ), 'PE')

    def test_campo_grande_capital_de_ms_continua_valendo(self):
        self.assertEqual(uf(
            'Campo Grande tem 673 vagas de emprego abertas',
            'A Funsat oferece vagas em Campo Grande nesta segunda. A sede fica na Vila Glória.',
        ), 'MS')
        self.assertEqual(uf('Chuva alaga ruas de Campo Grande (MS)', 'A Defesa Civil de Campo Grande atendeu 20 chamados.'), 'MS')

    def test_boa_vista_capital_e_boa_vista_bairro_do_recife(self):
        self.assertEqual(uf('Samu de Boa Vista faz simulação', 'Equipes do Samu em Boa Vista treinaram resgate.'), 'RR')
        self.assertEqual(uf(
            'Espetáculo no Teatro do Parque, na Boa Vista',
            'A sessão no Recife acontece na Boa Vista, área central da capital pernambucana.',
        ), 'PE')

    def test_bairros_sem_cidade_nao_inventam_estado(self):
        r = classificar('Ônibus novos em Santa Cruz', 'A linha passa por Santa Cruz.')
        self.assertEqual(r.abrangencia, 'indefinida')
        self.assertTrue(r.revisao)


class MonumentosEFortificacoesTests(SimpleTestCase):
    def test_fortaleza_historica_de_florianopolis_nao_e_o_ceara(self):
        self.assertEqual(uf(
            'Fortaleza de 286 anos em Florianópolis tem visitação gratuita',
            'A Fortaleza de São José da Ponta Grossa, na Praia do Forte, abre as fortalezas da UFSC '
            'para a temporada de verão em Santa Catarina.',
        ), 'SC')

    def test_fortaleza_cidade_do_ceara_continua_valendo(self):
        self.assertEqual(uf(
            'Prefeitura de Fortaleza amplia coleta seletiva',
            'A capital cearense terá novos ecopontos em bairros como Aldeota e Messejana.',
        ), 'CE')

    def test_nomes_religiosos_e_de_morro_nao_sao_municipios(self):
        self.assertEqual(uf(
            'Romaria da Penha reúne fiéis em João Pessoa',
            'A caminhada vai da Igreja de Nossa Senhora de Lourdes ao Santuário de Nossa Senhora da Penha, em João Pessoa.',
        ), 'PB')
        pouco = classificar(
            'Procissão abre a Festa do Morro da Conceição',
            'Fiéis seguiram até o Santuário de Nossa Senhora da Conceição, na Zona Norte do Recife.',
        )
        self.assertNotIn('PB', pouco.pontos)  # "Conceição/PB" não é contado
        self.assertNotEqual(pouco.uf if pouco.abrangencia == 'estadual' else '', 'PB')
        self.assertEqual(uf(
            'Procissão abre a Festa do Morro da Conceição, no Recife',
            'Fiéis seguiram até o Santuário de Nossa Senhora da Conceição, na Zona Norte do Recife. '
            'A festa é uma das maiores de Pernambuco.',
        ), 'PE')

    def test_hospital_e_casa_com_nome_de_municipio(self):
        self.assertEqual(uf(
            'Nova linha liga Santa Cruz ao Distrito Industrial',
            'A linha passa pelo Hospital Pedro II e pela Casa da Moeda, na Zona Oeste do Rio.',
        ), 'RJ')

    def test_comunidade_paraisopolis_e_sao_paulo_nao_minas(self):
        self.assertEqual(uf(
            'PM resgata aves em Paraisópolis',
            'A ação foi na comunidade de Paraisópolis, na zona sul de São Paulo.',
        ), 'SP')


class HomonimosDiversosTests(SimpleTestCase):
    def test_pais_estrangeiro_nao_vira_municipio(self):
        r = classificar('Acidente aéreo na Colômbia completa dez anos', 'O avião caiu perto de Medellín, na Colômbia.')
        self.assertNotEqual(r.uf, 'SP')
        self.assertEqual(r.abrangencia, 'indefinida')

    def test_estado_nao_se_quebra_em_municipio(self):
        r = classificar('Festival em Santa Catarina', 'O evento acontece em Florianópolis, Santa Catarina.')
        self.assertEqual(r.uf, 'SC')
        self.assertNotIn('CE', r.pontos)  # "Catarina/CE" não pode aparecer

    def test_sao_sebastiao_precisa_de_contexto(self):
        self.assertEqual(classificar('Homem é preso em São Sebastião', 'A prisão foi no Centro de São Sebastião.').abrangencia, 'indefinida')
        self.assertEqual(uf('Homem é preso em São Sebastião', 'Segundo a Polícia Civil do DF, a prisão foi no Centro de São Sebastião.'), 'DF')

    def test_cidade_com_uf_explicita_resolve_homonimo(self):
        self.assertEqual(uf('Bom Jesus (PI) recebe feira de agricultura', 'A feira em Bom Jesus reúne produtores.'), 'PI')

    def test_prefeitura_de_resolve_nome_ambiguo(self):
        self.assertEqual(uf('Guarda Municipal de Salvador terá arma de choque', 'A portaria foi publicada pela Prefeitura de Salvador.'), 'BA')

    def test_lista_de_estados_nao_vira_assunto(self):
        self.assertEqual(uf(
            'DF registra recorde de casos de covid',
            'O Distrito Federal teve 494 casos. A variante já foi detectada no DF e em São Paulo, Minas Gerais, '
            'Espírito Santo, Mato Grosso, Paraná, Santa Catarina e Rio Grande do Sul.',
        ), 'DF')

    def test_cidade_qualificada_por_estado_nao_conta_estado_duas_vezes(self):
        self.assertEqual(uf(
            'Aeroporto de Aracati passa à GRU Airport',
            'O Aeroporto de Aracati, no litoral leste do Ceará, passa à concessionária de Guarulhos, em São Paulo.',
        ), 'CE')

    def test_disputa_entre_dois_estados_fica_para_o_editor(self):
        r = classificar(
            'Fortaleza vence o Criciúma e volta à Série A',
            'O Fortaleza venceu o Criciúma no Castelão. Os catarinenses do Criciúma pressionaram no fim.',
        )
        self.assertEqual(r.abrangencia, 'indefinida')
        self.assertIn('estado', r.revisao.lower())
        self.assertEqual(r.ufs_destino, [])


class NacionalERegionalContinuamTests(SimpleTestCase):
    def test_nacional(self):
        r = classificar('Copom mantém a Selic', 'O Banco Central decidiu manter a taxa; IBGE divulga inflação no Brasil.')
        self.assertEqual(r.abrangencia, 'nacional')
        self.assertEqual(len(r.ufs_destino), 27)
        self.assertTrue(r.confiavel)

    def test_regional_nordeste(self):
        r = classificar('Chuvas atingem o Nordeste', 'O governo federal monitora Bahia, Pernambuco e Ceará; alerta vale para o Nordeste.')
        self.assertEqual(r.abrangencia, 'regional')
        self.assertIn('PE', r.ufs_destino)

    def test_estadual_simples(self):
        self.assertEqual(uf('Ji-Paraná recebe feira', 'A feira em Ji-Paraná (RO) reúne produtores de Cacoal.'), 'RO')


class NoticiasPublicadasTests(SimpleTestCase):
    """As 132 notícias reais da Rede Estadual: nenhuma pode ir para o estado errado."""

    def test_nenhuma_noticia_publicada_vai_para_estado_errado(self):
        certas, erradas, revisao = 0, [], []
        for arq in ('lote_2026-11-29.json', 'lote_2026-11-29b.json'):
            lote = json.loads((DADOS / arq).read_text(encoding='utf-8'))
            for sigla, itens in lote.items():
                for it in itens:
                    r = classificar(it['titulo'], f"{it.get('resumo', '')}\n{it.get('texto', '')}")
                    if r.abrangencia in ('estadual', 'municipal'):
                        if r.uf == sigla:
                            certas += 1
                        else:
                            erradas.append((sigla, r.uf, it['titulo']))
                    elif r.abrangencia == 'indefinida':
                        revisao.append(it['titulo'])
                    else:
                        erradas.append((sigla, r.abrangencia, it['titulo']))
        self.assertEqual(erradas, [])
        self.assertGreaterEqual(certas, 120)
        self.assertEqual(certas + len(revisao), 132)
