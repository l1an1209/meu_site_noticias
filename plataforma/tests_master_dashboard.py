"""Central de comando do Master: números vêm do banco, sem dados inventados."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from noticias.models import Noticia
from plataforma.models import Assinatura, Cliente, Plano, Portal, WebhookEvent
from plataforma.services.master_dashboard import dados_dashboard, periodo_de
from plataforma.templatetags.master_ui import brl

HOST = {'HTTP_HOST': 'localhost'}


class DashboardMasterTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.master = User.objects.create_superuser('mx_master', 'mx@test.local', 'senha-forte-mx1')
        self.comum = User.objects.create_user('mx_comum', 'c@test.local', 'senha-forte-mx2')
        self.plano = Plano.objects.create(codigo='mx-pro', nome='MX Pro', preco_mensal=Decimal('49.90'))
        self.cliente = Cliente.objects.create(nome='Cliente MX', email='cli@mx.test')
        self.p1 = Portal.objects.create(nome='MX Um', slug='mx-um', cidade='Vilhena', estado='RO', plano=self.plano, cliente=self.cliente)
        self.p2 = Portal.objects.create(nome='MX Dois', slug='mx-dois', cidade='Rio Branco', estado='AC', status=Portal.STATUS_INATIVO)
        Assinatura.objects.create(cliente=self.cliente, portal=self.p1, plano=self.plano, status=Assinatura.STATUS_ATIVA, kiwify_order_id='mx-1')
        for i in range(3):
            Noticia.all_objects.create(portal=self.p1, titulo=f'MX notícia {i}', conteudo='texto', publicada=True)
        Noticia.all_objects.create(portal=self.p2, titulo='MX rascunho', conteudo='texto', publicada=False)

    def test_indicadores_refletem_o_banco(self):
        d = dados_dashboard('30d')
        k = d['kpis']
        self.assertEqual(k['total_portais'], Portal.objects.count())
        self.assertEqual(k['portais_inativos'], Portal.objects.filter(status=Portal.STATUS_INATIVO).count())
        self.assertEqual(k['assinaturas_ativas'], 1)
        self.assertEqual(k['mrr'], Decimal('49.90'))
        self.assertEqual(k['noticias_publicadas'], Noticia.all_objects.filter(publicada=True).count())
        self.assertEqual(k['receita_total'], Decimal('0'))  # sem compra registrada, nada é inventado
        estados = {e['estado']: e['n'] for e in d['por_estado']}
        self.assertGreaterEqual(estados.get('RO', 0), 1)
        self.assertEqual(d['por_portal'][0]['id'], self.p1.pk)

    def test_series_tem_tamanho_do_periodo_e_zeros_reais(self):
        d7 = dados_dashboard('7d')
        self.assertEqual(len(d7['graficos']['noticias']['labels']), 7)
        self.assertEqual(sum(d7['graficos']['noticias']['series'][0]['data']), 3)
        d12 = dados_dashboard('12m')
        self.assertEqual(len(d12['graficos']['crescimento']['labels']), 12)
        self.assertEqual(periodo_de('xyz'), '30d')

    def test_variacao_sem_base_anterior_nao_inventa_percentual(self):
        d = dados_dashboard('7d')
        self.assertIsNone(d['comparativos']['portais']['variacao'])
        antigo = timezone.now() - timedelta(days=10)
        Portal.objects.filter(pk=self.p2.pk).update(criado_em=antigo)
        d = dados_dashboard('7d')
        self.assertEqual(d['comparativos']['portais']['anterior'], 1)
        self.assertIsNotNone(d['comparativos']['portais']['variacao'])

    def test_webhook_com_erro_aparece_na_saude_das_integracoes(self):
        WebhookEvent.objects.create(provedor='kiwify', tipo='order_approved', id_externo='mx-err', payload={}, status=WebhookEvent.STATUS_ERRO)
        d = dados_dashboard()
        self.assertEqual(d['kpis']['webhooks_erro'], 1)
        wh = next(i for i in d['integracoes'] if i['url_nome'] == 'master_webhooks')
        self.assertEqual(wh['erro'], 1)

    def test_pagina_renderiza_periodos_e_permissoes(self):
        self.client.force_login(self.master)
        for periodo in ('7d', '30d', '90d', '12m', 'invalido'):
            resp = self.client.get(reverse('master_home'), {'periodo': periodo}, **HOST)
            self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Central de comando')
        self.assertContains(resp, 'Receita recorrente (MRR)')
        self.assertContains(resp, 'R$ 49,90')
        self.assertContains(resp, 'chCrescimento')
        self.assertContains(resp, 'MX Um')
        self.client.force_login(self.comum)
        self.assertEqual(self.client.get(reverse('master_home'), **HOST).status_code, 403)

    def test_paginas_master_respondem(self):
        self.client.force_login(self.master)
        nomes = [
            'master_home', 'master_analytics', 'master_inteligencia', 'master_audiencia',
            'master_experimentos', 'master_saude', 'master_busca', 'master_atendimento',
            'master_clientes', 'master_portais', 'master_rede', 'master_campanhas',
            'master_assinaturas', 'master_planos', 'master_monetizacao', 'master_webhooks',
            'master_configuracoes', 'master_auditoria', 'master_seguranca',
        ]
        for nome in nomes:
            with self.subTest(pagina=nome):
                resp = self.client.get(reverse(nome), **HOST)
                self.assertEqual(resp.status_code, 200)
                self.assertContains(resp, 'master.css')
        for nome, pk in (('master_portal', self.p1.pk), ('master_cliente', self.cliente.pk)):
            self.assertEqual(self.client.get(reverse(nome, args=[pk]), **HOST).status_code, 200)

    def test_filtros_com_chips_preservam_busca(self):
        self.client.force_login(self.master)
        resp = self.client.get(reverse('master_portais'), {'q': 'MX', 'status': 'inativo'}, **HOST)
        self.assertContains(resp, 'MX Dois')
        self.assertNotContains(resp, '>MX Um<')
        self.assertContains(resp, '?q=MX&amp;status=ativo')

    def test_painel_do_cliente_nao_carrega_camada_master(self):
        resp = self.client.get('/entrar/', **HOST)
        self.assertNotContains(resp, 'master.css')

    def test_formatacao_brl(self):
        self.assertEqual(brl(Decimal('1234.5')), 'R$ 1.234,50')
        self.assertEqual(brl(None), 'R$ 0,00')
        self.assertEqual(brl('abc'), '—')
