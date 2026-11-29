"""Página comercial: Start/Pro/Premium, gratuito preservado e preparo da Kiwify."""
import importlib
from decimal import Decimal

from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from noticias.models import Noticia
from plataforma.models import Plano, Portal
from plataforma.services.vitrine import (
    numeros_da_plataforma, oferta_gratuita, planos_da_vitrine, prontidao_kiwify, texto_equipe,
)

HOST = {'HTTP_HOST': 'localhost'}
CONFIG = dict(
    ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}},
)
MIGRACAO = importlib.import_module('plataforma.migrations.0023_planos_vitrine_comercial')


@override_settings(**CONFIG)
class PlanosComerciaisTests(TestCase):
    def test_tres_planos_pagos_com_precos_e_nomes_comerciais(self):
        planos = {p.codigo: p for p in planos_da_vitrine()}
        self.assertEqual(list(planos), ['basico', 'profissional', 'premium'])
        self.assertEqual([p.nome for p in planos.values()], ['Start', 'Pro', 'Premium'])
        self.assertEqual(planos['basico'].preco_mensal, Decimal('29.90'))
        self.assertEqual(planos['profissional'].preco_mensal, Decimal('49.90'))
        self.assertEqual(planos['premium'].preco_mensal, Decimal('99.90'))
        for plano in planos.values():
            texto = f'{plano.descricao} {plano.recursos}'
            self.assertNotIn('Básico', texto)
            self.assertNotIn('Profissional', texto)
            self.assertNotIn('domínio futuro', texto)

    def test_precos_em_todas_as_paginas_comerciais(self):
        paginas = ['/', reverse('pagina_vendas')]
        for url in paginas:
            html = self.client.get(url, **HOST).content.decode()
            for preco in ('29,90', '49,90', '99,90'):
                self.assertIn(preco, html, url)
            self.assertNotIn('69,90', html, url)
        for codigo, preco in (('basico', '29,90'), ('profissional', '49,90'), ('premium', '99,90')):
            self.assertContains(self.client.get(reverse('pagina_checkout_plano', args=[codigo]), **HOST), preco)

    def test_equipe_descrita_como_o_sistema_aplica(self):
        start = Plano.objects.get(codigo='basico')
        pro = Plano.objects.get(codigo='profissional')
        self.assertEqual(texto_equipe(start), f'Até {start.max_usuarios} administradores')
        self.assertTrue(texto_equipe(pro).startswith(f'Até {pro.max_usuarios} pessoas, com papéis'))


@override_settings(**CONFIG)
class GratuitoPreservadoTests(TestCase):
    def test_gratuito_existe_mas_fora_da_oferta(self):
        gratuito = Plano.objects.get(codigo='gratuito')
        self.assertTrue(gratuito.ativo)
        self.assertFalse(gratuito.exibir_na_vitrine)
        self.assertIsNone(oferta_gratuita())
        html = self.client.get('/', **HOST).content.decode()
        self.assertNotIn('Criar grátis', html)
        self.assertNotIn('plano gratuito', html.lower())

    def test_master_reativa_o_gratuito_sem_deploy(self):
        User = get_user_model()
        master = User.objects.create_superuser('cp_master', 'cp@test.local', 'senha-forte-cp1')
        self.client.force_login(master)
        gratuito = Plano.objects.get(codigo='gratuito')
        form = self.client.get(reverse('master_plano', args=[gratuito.pk]), **HOST).context['form']
        dados = {k: v for k, v in form.initial.items() if v is not None}
        dados['exibir_na_vitrine'] = 'on'
        dados['recursos_habilitados'] = form.initial.get('recursos_habilitados') or []
        resp = self.client.post(reverse('master_plano', args=[gratuito.pk]), dados, **HOST)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(oferta_gratuita().codigo, 'gratuito')
        html = self.client.get('/', **HOST).content.decode()
        self.assertIn('Criar grátis', html)
        self.assertIn('id="plano-gratuito"', html)
        self.assertContains(self.client.get(reverse('app_comecar'), **HOST), 'comecar__form')

    def test_portais_gratuitos_existentes_nao_mudam(self):
        gratuito = Plano.objects.get(codigo='gratuito')
        portal = Portal.objects.create(nome='Grátis Antigo', slug='gratis-antigo', cidade='Cacoal', estado='RO',
                                       plano=gratuito, status=Portal.STATUS_ATIVO, setup_concluido=True)
        resp = self.client.get('/', HTTP_HOST='gratis-antigo.test')
        self.assertEqual(resp.status_code, 200)
        portal.refresh_from_db()
        self.assertEqual(portal.plano_id, gratuito.pk)

    def test_plano_oculto_nao_abre_contratacao(self):
        Plano.objects.filter(codigo='premium').update(exibir_na_vitrine=False)
        self.assertEqual(self.client.get(reverse('pagina_checkout_plano', args=['premium']), **HOST).status_code, 404)
        self.assertEqual(self.client.get(reverse('pagina_checkout_plano', args=['gratuito']), **HOST).status_code, 404)


@override_settings(**CONFIG)
class MigracaoComercialTests(TestCase):
    def test_migracao_e_reversivel_e_respeita_edicao_do_master(self):
        Plano.objects.filter(codigo='premium').update(preco_mensal=Decimal('69.90'))
        MIGRACAO.aplicar(django_apps, None)
        self.assertEqual(Plano.objects.get(codigo='premium').preco_mensal, Decimal('99.90'))
        MIGRACAO.reverter(django_apps, None)
        self.assertEqual(Plano.objects.get(codigo='premium').preco_mensal, Decimal('69.90'))
        # Preço editado pelo Master (diferente do antigo conhecido) não é sobrescrito.
        Plano.objects.filter(codigo='premium').update(preco_mensal=Decimal('89.90'))
        Plano.objects.filter(codigo='profissional').update(descricao='Texto do Master')
        MIGRACAO.aplicar(django_apps, None)
        self.assertEqual(Plano.objects.get(codigo='premium').preco_mensal, Decimal('89.90'))
        self.assertEqual(Plano.objects.get(codigo='profissional').descricao, 'Texto do Master')


@override_settings(**CONFIG, KIWIFY_WEBHOOK_SECRET='')
class PreparoKiwifyTests(TestCase):
    def test_sem_link_nao_ha_cobranca_e_botao_leva_ao_contato(self):
        Plano.objects.update(checkout_url='', kiwify_product_id='', kiwify_plan_id='')
        resp = self.client.get(reverse('pagina_checkout_plano', args=['profissional']), **HOST)
        self.assertContains(resp, 'data-checkout-pendente="1"')
        self.assertContains(resp, reverse('pagina_contato'))
        self.assertNotContains(resp, 'pay.kiwify')

    def test_com_link_o_botao_vai_para_o_checkout_do_plano_certo(self):
        Plano.objects.filter(codigo='premium').update(checkout_url='https://pay.kiwify.com.br/premium-teste')
        resp = self.client.get(reverse('pagina_checkout_plano', args=['premium']), **HOST)
        self.assertContains(resp, 'href="https://pay.kiwify.com.br/premium-teste"')
        self.assertContains(resp, 'data-checkout-plano="premium"')

    def test_prontidao_aponta_o_que_falta(self):
        Plano.objects.update(checkout_url='', kiwify_product_id='', kiwify_plan_id='')
        p = prontidao_kiwify()
        self.assertFalse(p['segredo_webhook'])
        self.assertFalse(p['tudo_pronto'])
        self.assertEqual([i['plano'].codigo for i in p['planos']], ['basico', 'profissional', 'premium'])
        with self.settings(KIWIFY_WEBHOOK_SECRET='segredo-de-teste'):
            Plano.objects.filter(codigo__in=['basico', 'profissional', 'premium']).update(
                checkout_url='https://pay.kiwify.com.br/x', kiwify_product_id='prod', kiwify_plan_id='plan')
            self.assertTrue(prontidao_kiwify()['tudo_pronto'])

    def test_master_planos_mostra_prontidao_e_vitrine(self):
        User = get_user_model()
        self.client.force_login(User.objects.create_superuser('kw_master', 'kw@test.local', 'senha-forte-kw1'))
        resp = self.client.get(reverse('master_planos'), **HOST)
        self.assertContains(resp, 'Prontidão para vender pela Kiwify')
        self.assertContains(resp, 'KIWIFY_WEBHOOK_SECRET')
        self.assertContains(resp, 'fora da vitrine')
        self.assertContains(resp, reverse('webhook_kiwify'))


@override_settings(**CONFIG)
class NumerosReaisTests(TestCase):
    def test_numeros_vem_do_banco(self):
        Portal.objects.update(status=Portal.STATUS_INATIVO)
        self.assertEqual(numeros_da_plataforma()['portais_no_ar'], 0)
        self.assertNotIn('Portais no ar', self.client.get('/', **HOST).content.decode())
        p = Portal.objects.create(nome='Num', slug='num', cidade='Vilhena', estado='RO', status=Portal.STATUS_ATIVO)
        Noticia.all_objects.create(portal=p, titulo='N1', conteudo='x', publicada=True)
        n = numeros_da_plataforma()
        self.assertEqual((n['portais_no_ar'], n['estados'], n['noticias_publicadas']), (1, 1, 1))
        self.assertIn('Portais no ar', self.client.get('/', **HOST).content.decode())


@override_settings(**CONFIG)
class MeuPlanoComGratuitoOcultoTests(TestCase):
    def test_portal_gratuito_ve_o_proprio_plano_e_pode_assinar(self):
        from plataforma.services.meu_plano import ACAO_ATUAL, ACAO_CHECKOUT, contexto_meu_plano
        gratuito = Plano.objects.get(codigo='gratuito')
        portal = Portal.objects.create(nome='Meu Grátis', slug='meu-gratis', cidade='X', estado='RO', plano=gratuito)
        acoes = {i['plano'].codigo: i['acao'] for i in contexto_meu_plano(portal)['vitrine']}
        self.assertEqual(acoes['gratuito'], ACAO_ATUAL)
        self.assertEqual(acoes['premium'], ACAO_CHECKOUT)
