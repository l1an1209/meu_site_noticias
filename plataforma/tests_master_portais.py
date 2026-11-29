"""Master → Portais: indicadores, filtros, ordenação, visualizações e paginação."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from noticias.models import Noticia
from plataforma.models import Cliente, Membership, Plano, Portal
from plataforma.templatetags.master_ui import iniciais, tom

HOST = {'HTTP_HOST': 'localhost'}


class MasterPortaisTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.master = User.objects.create_superuser('mp_master', 'mp@test.local', 'senha-forte-mp1')
        self.comum = User.objects.create_user('mp_comum', 'mc@test.local', 'senha-forte-mp2')
        self.pro = Plano.objects.create(codigo='mp-pro', nome='MP Pro', preco_mensal=Decimal('49.90'))
        self.cli = Cliente.objects.create(nome='Cli MP', email='cli@mp.test')
        self.a = Portal.objects.create(nome='MP Alfa', slug='mp-alfa', cidade='Vilhena', estado='RO', plano=self.pro, cliente=self.cli)
        self.b = Portal.objects.create(nome='MP Beta', slug='mp-beta', cidade='Rio Branco', estado='AC', status=Portal.STATUS_INATIVO)
        self.c = Portal.objects.create(nome='MP Gama', slug='mp-gama', cidade='Cacoal', estado='RO', status=Portal.STATUS_BLOQUEADO)
        for i in range(3):
            Noticia.all_objects.create(portal=self.b, titulo=f'MP {i}', conteudo='x', publicada=True)
        Membership.objects.create(usuario=self.comum, portal=self.a)
        self.client.force_login(self.master)

    def get(self, **params):
        return self.client.get(reverse('master_portais'), params, **HOST)

    def test_indicadores_por_status(self):
        resp = self.get()
        c = resp.context['contagem']
        self.assertEqual(c['total'], Portal.objects.count())
        self.assertEqual(c['inativo'], Portal.objects.filter(status='inativo').count())
        self.assertEqual(c['bloqueado'], Portal.objects.filter(status='bloqueado').count())
        self.assertContains(resp, 'Total de portais')
        self.assertContains(resp, 'Bloqueados')

    def test_filtros_status_plano_estado_e_busca(self):
        nomes = lambda r: {p.nome for p in r.context['portais']}
        self.assertEqual(nomes(self.get(status='bloqueado')) & {'MP Alfa', 'MP Beta', 'MP Gama'}, {'MP Gama'})
        self.assertEqual(nomes(self.get(plano=self.pro.pk)), {'MP Alfa'})
        self.assertIn('MP Beta', nomes(self.get(plano='sem')))
        self.assertNotIn('MP Alfa', nomes(self.get(plano='sem')))
        self.assertEqual(nomes(self.get(estado='AC', q='MP')), {'MP Beta'})
        self.assertEqual(nomes(self.get(q='cacoal')) & {'MP Alfa', 'MP Gama'}, {'MP Gama'})
        self.assertEqual(self.get(plano='abc').status_code, 200)  # valor inválido não quebra

    def test_ordenacao(self):
        lista = [p.nome for p in self.get(q='MP', ordem='noticias').context['portais']]
        self.assertEqual(lista[0], 'MP Beta')
        self.assertEqual(self.get(ordem='hackeado').context['ordem'], 'nome')

    def test_tabela_e_cartoes_com_atalhos(self):
        for vista in ('', 'cards'):
            with self.subTest(vista=vista):
                resp = self.get(vista=vista, q='MP Alfa')
                self.assertContains(resp, reverse('master_portal', args=[self.a.pk]))
                self.assertContains(resp, reverse('master_cliente', args=[self.cli.pk]))
                self.assertContains(resp, 'Abrir site')
                self.assertContains(resp, 'Abrir painel')
                self.assertContains(resp, 'MP Pro')
        self.assertContains(self.get(vista='cards'), 'mx-portal-card')

    def test_paginacao_preserva_filtros(self):
        for i in range(25):
            Portal.objects.create(nome=f'MP Lote {i:02d}', slug=f'mp-lote-{i}', cidade='Ji-Paraná', estado='RO')
        resp = self.get(estado='RO', vista='cards')
        self.assertTrue(resp.context['is_paginated'])
        self.assertContains(resp, 'page=2')
        self.assertContains(resp, 'estado=RO')
        self.assertEqual(self.get(estado='RO', page=2).status_code, 200)

    def test_somente_master(self):
        self.client.force_login(self.comum)
        self.assertEqual(self.get().status_code, 403)
        self.client.logout()
        self.assertEqual(self.get().status_code, 302)

    def test_iniciais_e_tom(self):
        self.assertEqual(iniciais('Portal Mato Grosso'), 'MG')
        self.assertEqual(iniciais('Notícias Ji-Paraná'), 'JP')
        self.assertEqual(iniciais('Portal'), 'PO')
        self.assertIn(tom(13), range(8))


class MasterClientesListaTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.master = User.objects.create_superuser('mc_master', 'mcm@test.local', 'senha-forte-mc1')
        self.ativo = Cliente.objects.create(nome='Ana Ativa', email='ana@mc.test')
        self.inativo = Cliente.objects.create(nome='Bruno Inativo', email='bruno@mc.test', status=Cliente.STATUS_INATIVO)
        Portal.objects.create(nome='Portal da Ana', slug='mc-ana', cidade='Vilhena', estado='RO', cliente=self.ativo)
        self.client.force_login(self.master)

    def test_indicadores_filtro_e_atalho_para_portais(self):
        resp = self.client.get(reverse('master_clientes'), **HOST)
        c = resp.context['contagem']
        self.assertEqual(c['total'], Cliente.objects.count())
        self.assertEqual(c['inativo'], Cliente.objects.filter(status='inativo').count())
        self.assertContains(resp, 'Total de clientes')
        so_inativos = self.client.get(reverse('master_clientes'), {'status': 'inativo'}, **HOST)
        self.assertEqual({x.nome for x in so_inativos.context['clientes']}, {'Bruno Inativo'})
        # O número de portais leva à busca por e-mail na lista de Portais.
        portais = self.client.get(reverse('master_portais'), {'q': 'ana@mc.test'}, **HOST)
        self.assertEqual({p.nome for p in portais.context['portais']}, {'Portal da Ana'})


class ShellMasterConsistenteTests(TestCase):
    """Toda página do Master traz o contexto do topo (sino de alertas e atendimento)."""

    def test_paginas_com_render_direto_tem_contexto_do_shell(self):
        from plataforma.models_rede import NoticiaCentral
        from plataforma.models import WebhookEvent
        User = get_user_model()
        master = User.objects.create_superuser('sh_master', 'sh@test.local', 'senha-forte-sh1')
        cli = Cliente.objects.create(nome='Cli SH', email='cli@sh.test')
        noticia = NoticiaCentral.objects.create(titulo='SH rede', resumo='r', conteudo='c', criado_por=master)
        evento = WebhookEvent.objects.create(provedor='kiwify', tipo='order_approved', id_externo='sh-1', payload={})
        self.client.force_login(master)
        urls = [
            reverse('master_audiencia'), reverse('master_inteligencia'), reverse('master_campanhas'),
            reverse('master_seguranca'), reverse('master_rede_detalhe', args=[noticia.pk]),
            reverse('master_rede_previa', args=[noticia.pk]),
            reverse('master_webhook_reprocessar', args=[evento.pk]),
            reverse('master_cliente_reenviar', args=[cli.pk]),
        ]
        for url in urls:
            with self.subTest(url=url):
                resp = self.client.get(url, **HOST)
                self.assertEqual(resp.status_code, 200)
                self.assertIn('master_alertas', resp.context)
                self.assertIn('atendimento_nao_lidas', resp.context)
                self.assertTrue(resp.context['is_master_shell'])


class MasterPlanoFormTests(TestCase):
    def test_formulario_do_plano_mostra_todos_os_campos_e_salva(self):
        from plataforma.forms import PlanoMasterForm
        User = get_user_model()
        master = User.objects.create_superuser('pf_master', 'pf@test.local', 'senha-forte-pf1')
        plano = Plano.objects.create(codigo='pf-pro', nome='PF Pro', preco_mensal=Decimal('39.90'))
        self.client.force_login(master)
        url = reverse('master_plano', args=[plano.pk])
        resp = self.client.get(url, **HOST)
        self.assertEqual(resp.status_code, 200)
        form = resp.context['form']
        for nome in PlanoMasterForm.Meta.fields:
            with self.subTest(campo=nome):
                self.assertContains(resp, f'name="{nome}"')
        dados = {}
        for nome, campo in form.fields.items():
            valor = form.initial.get(nome, campo.initial)
            if valor is None:
                continue
            dados[nome] = valor
        dados['nome'] = 'PF Pro 2'
        dados['preco_mensal'] = '41.90'
        resp = self.client.post(url, dados, **HOST)
        self.assertEqual(resp.status_code, 302, getattr(resp, 'context', {}) and resp.context['form'].errors)
        plano.refresh_from_db()
        self.assertEqual(plano.nome, 'PF Pro 2')
        self.assertEqual(plano.preco_mensal, Decimal('41.90'))
