"""Redesign: marca unificada, Personalização, Meu plano e links locais. Sem migration."""
from django.contrib.auth import get_user_model
from django.template import Context, Template
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from plataforma.models import Membership, Plano, Portal
from plataforma.services.meu_plano import (
    ACAO_ATUAL,
    ACAO_CHECKOUT,
    ACAO_SUPORTE,
    contexto_meu_plano,
    formatar_armazenamento,
)
from plataforma.urls_portal import url_publica_portal_para_request

User = get_user_model()

CONFIG = dict(
    ALLOWED_HOSTS=['*'],
    TENANT_COMPAT_FALLBACK=False,
    TENANT_BASE_DOMAIN='test',
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}},
)


@override_settings(**CONFIG, DEBUG=False)
class LinkPortalLocalTests(TestCase):
    def setUp(self):
        self.portal = Portal.objects.create(
            nome='Portal Link', slug='portal-link', cidade='Cacoal', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True,
        )
        self.rf = RequestFactory()

    def test_producao_mantem_url_canonica(self):
        req = self.rf.get('/app/', HTTP_HOST='localhost:8000')
        self.assertEqual(url_publica_portal_para_request(req, self.portal), 'https://portal-link.test/')

    @override_settings(DEBUG=True)
    def test_debug_em_localhost_aponta_para_servidor_local(self):
        req = self.rf.get('/app/', HTTP_HOST='portal-link.localhost:8010')
        self.assertEqual(url_publica_portal_para_request(req, self.portal), 'http://portal-link.localhost:8010/')
        self.assertEqual(
            url_publica_portal_para_request(req, self.portal, caminho='app/'),
            'http://portal-link.localhost:8010/app/',
        )

    @override_settings(DEBUG=True)
    def test_debug_em_host_real_nao_troca_para_local(self):
        req = self.rf.get('/app/', HTTP_HOST='portal-link.test')
        self.assertEqual(url_publica_portal_para_request(req, self.portal), 'https://portal-link.test/')

    @override_settings(DEBUG=True)
    def test_link_local_usa_slug_do_proprio_portal_mesmo_com_dominio(self):
        self.portal.custom_domain = 'noticias.cidade.com.br'
        self.portal.save(update_fields=['custom_domain'])
        req = self.rf.get('/master/', HTTP_HOST='localhost:8010')
        self.assertEqual(url_publica_portal_para_request(req, self.portal), 'http://portal-link.localhost:8010/')

    def test_sem_portal_retorna_vazio(self):
        req = self.rf.get('/', HTTP_HOST='localhost')
        self.assertEqual(url_publica_portal_para_request(req, None), '')


class StaticVersionadoTests(TestCase):
    def test_static_v_acrescenta_hash(self):
        html = Template("{% load static_v %}{% static_v 'css/ds.css' %}").render(Context())
        self.assertRegex(html, r'^/static/css/ds\.css\?v=[0-9a-f]{10}$')

    def test_static_v_arquivo_inexistente_sem_versao(self):
        html = Template("{% load static_v %}{% static_v 'css/nao-existe.css' %}").render(Context())
        self.assertEqual(html, '/static/css/nao-existe.css')


@override_settings(**CONFIG, DEBUG=False)
class MeuPlanoTests(TestCase):
    def setUp(self):
        self.gratuito = Plano.objects.get(codigo='gratuito')
        self.pro = Plano.objects.get(codigo='profissional')
        self.portal = Portal.objects.create(
            nome='Portal Plano', slug='portal-plano', cidade='Cacoal', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True, plano=self.gratuito,
        )
        self.user = User.objects.create_user('dono-plano', 'dono@plano.test', 'senha-forte-123')
        Membership.objects.create(usuario=self.user, portal=self.portal, papel=Membership.PAPEL_ADMIN)
        self.client.force_login(self.user)

    def _get(self):
        return self.client.get(reverse('app_assinatura'), HTTP_HOST=f'{self.portal.slug}.test')

    def test_gratuito_ve_checkout_dos_pagos_e_marca_plano_atual(self):
        ctx = contexto_meu_plano(self.portal)
        acoes = {item['plano'].codigo: item['acao'] for item in ctx['vitrine']}
        self.assertEqual(acoes['gratuito'], ACAO_ATUAL)
        self.assertEqual(acoes['profissional'], ACAO_CHECKOUT)
        self.assertNotIn('inicial', acoes)
        recomendados = [i['plano'].codigo for i in ctx['vitrine'] if i['recomendado']]
        self.assertEqual(recomendados, ['profissional'])

        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Seu plano')
        self.assertContains(resp, 'Recomendado')
        self.assertContains(resp, reverse('pagina_checkout_plano', args=['profissional']))
        self.assertContains(resp, 'Limites e recursos lado a lado')
        self.assertContains(resp, 'Domínio próprio')

    def test_pago_nao_recebe_checkout_novo_so_suporte(self):
        self.portal.plano = self.pro
        self.portal.save(update_fields=['plano'])
        ctx = contexto_meu_plano(self.portal)
        acoes = {item['plano'].codigo: item['acao'] for item in ctx['vitrine']}
        self.assertEqual(acoes['profissional'], ACAO_ATUAL)
        self.assertEqual(acoes['premium'], ACAO_SUPORTE)
        # Gratuito fora da vitrine não é oferecido a quem não está nele.
        self.assertNotIn('gratuito', acoes)
        resp = self._get()
        self.assertNotContains(resp, reverse('pagina_checkout_plano', args=['premium']))
        self.assertContains(resp, 'Falar com o suporte')

    def test_uso_conta_equipe_ativa_do_proprio_portal(self):
        outro = Portal.objects.create(nome='Outro', slug='outro-plano', status=Portal.STATUS_ATIVO, setup_concluido=True)
        Membership.objects.create(usuario=User.objects.create_user('alheio'), portal=outro)
        ctx = contexto_meu_plano(self.portal)
        self.assertEqual(ctx['uso']['usuarios']['usado'], 1)
        self.assertEqual(ctx['uso']['usuarios']['limite'], self.gratuito.max_usuarios)

    def test_pagina_nao_altera_plano_nem_assinatura(self):
        antes = list(Plano.objects.values_list('codigo', 'preco_mensal', 'checkout_url'))
        self._get()
        self.assertEqual(antes, list(Plano.objects.values_list('codigo', 'preco_mensal', 'checkout_url')))
        self.portal.refresh_from_db()
        self.assertEqual(self.portal.plano_id, self.gratuito.pk)

    def test_formatar_armazenamento(self):
        self.assertEqual(formatar_armazenamento(1024), '1 GB')
        self.assertEqual(formatar_armazenamento(15360), '15 GB')
        self.assertEqual(formatar_armazenamento(1536), '1,5 GB')
        self.assertEqual(formatar_armazenamento(500), '500 MB')


@override_settings(**CONFIG, DEBUG=False)
class PersonalizacaoTests(TestCase):
    def setUp(self):
        self.portal = Portal.objects.create(
            nome='Portal Visual', slug='portal-visual', cidade='Cacoal', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True,
        )
        self.user = User.objects.create_user('dono-visual', 'dono@visual.test', 'senha-forte-123')
        Membership.objects.create(usuario=self.user, portal=self.portal, papel=Membership.PAPEL_ADMIN)
        self.client.force_login(self.user)
        self.host = {'HTTP_HOST': f'{self.portal.slug}.test'}

    def test_tela_tem_secoes_rotulos_com_acento_e_todos_os_campos(self):
        resp = self.client.get(reverse('app_aparencia'), **self.host)
        self.assertEqual(resp.status_code, 200)
        for texto in ('Região', 'Descrição', 'Cor principal', 'Cor secundária', 'Endereço', 'Prévia ao vivo'):
            self.assertContains(resp, texto)
        for campo in resp.context['form'].fields:
            self.assertContains(resp, f'name="{campo}"')
        self.assertContains(resp, 'js/identidade.js?v=')

    def test_salvar_continua_gravando_so_neste_portal(self):
        outro = Portal.objects.create(nome='Vizinho', slug='vizinho-visual', status=Portal.STATUS_ATIVO, setup_concluido=True)
        dados = {
            'nome': 'Portal Visual Novo', 'cidade': 'Cacoal', 'estado': 'RO',
            'cor_primaria': '#123456', 'cor_secundaria': '#0f172a', 'cor_destaque': '#ea580c',
        }
        resp = self.client.post(reverse('app_aparencia'), dados, **self.host)
        self.assertEqual(resp.status_code, 302)
        self.portal.refresh_from_db()
        outro.refresh_from_db()
        self.assertEqual(self.portal.nome, 'Portal Visual Novo')
        self.assertEqual(self.portal.cor_primaria, '#123456')
        self.assertEqual(outro.nome, 'Vizinho')

    def test_marca_unificada_no_painel(self):
        resp = self.client.get(reverse('app_home'), **self.host)
        self.assertContains(resp, 'css/ds.css?v=')
        self.assertContains(resp, 'css/app.css?v=')
        self.assertNotContains(resp, '#4f46e5')
