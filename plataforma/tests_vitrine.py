"""/comece/ e passo de contratação: tudo vem do banco e bate com o acesso real."""
import re

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from plataforma import recursos as R
from plataforma.models import Plano, Portal
from plataforma.services.vitrine import montar_vitrine

User = get_user_model()
CONFIG = dict(
    ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}},
)
HOST = {'HTTP_HOST': 'localhost'}


def _card(html, codigo):
    """Trecho do card de um plano (do id dele até o próximo card ou o fim da lista)."""
    inicio = html.index(f'id="plano-{codigo}"')
    fim = html.find('<article class="pl-plan', inicio + 1)
    return html[inicio:fim if fim != -1 else html.index('pl-plans__foot', inicio)]


@override_settings(**CONFIG)
class VitrineTests(TestCase):
    def pagina(self):
        resp = self.client.get(reverse('pagina_vendas'), **HOST)
        self.assertEqual(resp.status_code, 200)
        return resp.content.decode()

    def test_quatro_planos_com_preco_do_banco_e_destaque_no_pro(self):
        html = self.pagina()
        for codigo in ('gratuito', 'basico', 'profissional', 'premium'):
            self.assertIn(f'id="plano-{codigo}"', html)
        self.assertNotIn('id="plano-inicial"', html)
        self.assertIn('R$ 29,90 por mês', html)
        self.assertIn('pl-plan--featured" id="plano-profissional"', html)
        Plano.objects.filter(codigo='profissional').update(preco_mensal='59.90')
        html = self.pagina()
        self.assertIn('R$ 59,90 por mês', html)
        self.assertIn('<strong>59</strong><span class="pl-price__cents">,90</span>', _card(html, 'profissional'))

    def test_card_lista_so_o_que_o_plano_acrescenta(self):
        html = self.pagina()
        pro, premium = _card(html, 'profissional'), _card(html, 'premium')
        self.assertIn('Tudo do Start, mais:', pro)
        self.assertIn('Tudo do Pro, mais:', premium)
        self.assertIn('Equipe editorial com papéis', pro)
        self.assertNotIn('Domínio próprio', pro)
        self.assertIn('Domínio próprio', premium)
        self.assertIn('Feito com PortalUP', _card(html, 'gratuito'))
        self.assertNotIn('Feito com PortalUP', pro)
        self.assertIn('Exclusivo do Premium', html)

    def test_tabela_bate_com_o_acesso_real_de_cada_plano(self):
        vitrine = montar_vitrine()
        for linha in vitrine['linhas']:
            for celula in linha['celulas']:
                portal = Portal(nome='x', slug='x', plano=celula['item']['plano'])
                self.assertEqual(celula['ok'], R.tem_recurso(portal, linha['recurso'].codigo),
                                 (linha['recurso'].codigo, celula['item']['plano'].codigo))

    def test_mudanca_do_master_aparece_na_pagina(self):
        start = Plano.objects.get(codigo='basico')
        start.recursos_habilitados = ['remover_marca']
        start.max_usuarios = 4
        start.save()
        card = _card(self.pagina(), 'basico')
        self.assertNotIn('Estatísticas de audiência', card)
        self.assertIn('<strong>4</strong> pessoas na equipe', card)

    def test_nao_promete_heranca_quando_plano_nao_inclui_o_anterior(self):
        pro = Plano.objects.get(codigo='profissional')
        pro.recursos_habilitados = ['equipe_editorial']
        pro.save()
        card = _card(self.pagina(), 'profissional')
        self.assertNotIn('Tudo do Start', card)
        self.assertIn('Inclui:', card)

    def test_criar_gratis_abre_o_formulario_direto(self):
        html = self.pagina()
        self.assertIn(f'href="{reverse("app_comecar")}?plano=gratuito"', html)
        aberto = self.client.get(reverse('app_comecar') + '?plano=gratuito', **HOST)
        self.assertContains(aberto, 'comecar__form is-open')
        fechado = self.client.get(reverse('app_comecar'), **HOST)
        self.assertNotContains(fechado, 'comecar__form is-open')

    def test_ctas_e_analytics_preservados(self):
        html = self.pagina()
        for codigo in ('basico', 'profissional', 'premium'):
            self.assertIn(f'data-plano="{codigo}" data-pup-event="click_plan" href="{reverse("pagina_checkout_plano", args=[codigo])}"', html)
        self.assertIn('data-pup-event="click_subscribe"', html)
        self.assertIn('application/ld+json', html)
        self.assertEqual(len(re.findall(r'<h1\b', html)), 1)


@override_settings(**CONFIG)
class ContratacaoTests(TestCase):
    def test_resumo_mostra_incluido_e_o_que_fica_de_fora(self):
        Plano.objects.filter(codigo='basico').update(checkout_url='https://pay.kiwify.com.br/ck-start')
        resp = self.client.get(reverse('pagina_checkout_plano', args=['basico']), **HOST)
        html = resp.content.decode()
        self.assertIn('Estatísticas de audiência', html)
        self.assertIn('Não incluído no Start', html)
        self.assertIn(f'href="{reverse("pagina_checkout_plano", args=["premium"])}">no Premium', html)
        self.assertIn('name="robots" content="noindex, follow"', html)
        self.assertIn('href="https://pay.kiwify.com.br/ck-start"', html)
        self.assertIn('data-pup-event="click_subscribe"', html)

    def test_premium_nao_tem_nada_de_fora(self):
        resp = self.client.get(reverse('pagina_checkout_plano', args=['premium']), **HOST)
        self.assertNotContains(resp, 'Não incluído no')
        for recurso in R.CATALOGO:
            self.assertContains(resp, recurso.nome)
