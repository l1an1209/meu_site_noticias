"""Faixa de manchetes em movimento: conteúdo, isolamento, urgentes e cache."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from noticias.faixa import HORAS_URGENTE, itens_faixa
from noticias.models import Categoria, Noticia
from plataforma.models import Membership, Plano, Portal

User = get_user_model()
LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'faixa-tests'}}


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False, CACHES=LOCMEM)
class FaixaTests(TestCase):
    def setUp(self):
        cache.clear()
        plano = Plano.objects.get(codigo='gratuito')
        self.portal = Portal.objects.create(nome='Portal Faixa', slug='portal-faixa', status=Portal.STATUS_ATIVO, setup_concluido=True, plano=plano)
        self.vizinho = Portal.objects.create(nome='Vizinho', slug='vizinho-faixa', status=Portal.STATUS_ATIVO, setup_concluido=True, plano=plano)
        self.cat = Categoria.all_objects.create(portal=self.portal, nome='Cidade', slug='cidade')

    def _noticia(self, titulo, portal=None, horas=0, **extra):
        n = Noticia.all_objects.create(portal=portal or self.portal, titulo=titulo, conteudo='Texto', categoria=self.cat if (portal or self.portal) == self.portal else None, **extra)
        if horas:
            Noticia.all_objects.filter(pk=n.pk).update(data_publicacao=timezone.now() - timedelta(hours=horas))
        return n

    def host(self, portal=None):
        return {'HTTP_HOST': f'{(portal or self.portal).slug}.test'}

    def test_so_noticias_do_proprio_portal_mais_recentes_primeiro_sem_exclusivo(self):
        self._noticia('Antiga', horas=5)
        self._noticia('Recente', horas=1)
        self._noticia('Exclusiva', exclusivo_assinantes=True)
        self._noticia('Do vizinho', portal=self.vizinho)
        titulos = [i['titulo'] for i in itens_faixa(self.portal)]
        self.assertEqual(titulos, ['Recente', 'Antiga'])

    def test_urgente_abre_a_faixa_e_expira(self):
        self._noticia('Normal nova')
        self._noticia('Urgente recente', horas=2, urgente=True)
        self._noticia('Urgente velha', horas=HORAS_URGENTE + 1, urgente=True)
        itens = itens_faixa(self.portal)
        self.assertEqual(itens[0]['titulo'], 'Urgente recente')
        self.assertTrue(itens[0]['urgente'])
        velha = next(i for i in itens if i['titulo'] == 'Urgente velha')
        self.assertFalse(velha['urgente'])
        self.assertEqual(len({i['id'] for i in itens}), len(itens))

    def test_pagina_publica_mostra_faixa_acessivel(self):
        self._noticia('Manchete da faixa', urgente=True)
        html = self.client.get('/', **self.host()).content.decode()
        self.assertIn('data-faixa', html)
        self.assertIn('Manchete da faixa', html)
        self.assertIn('aria-label="Pausar manchetes"', html)
        self.assertIn('faixa__selo', html)
        self.assertIn('js/faixa.js?v=', html)
        self.assertNotIn('urgente-bar', html)

    def test_portal_pode_desligar(self):
        self._noticia('Sem faixa')
        Portal.objects.filter(pk=self.portal.pk).update(faixa_noticias=False)
        html = self.client.get('/', **self.host()).content.decode()
        self.assertNotIn('data-faixa', html)

    def test_sem_noticias_nao_renderiza(self):
        self.assertNotIn('data-faixa', self.client.get('/', **self.host()).content.decode())

    def test_json_do_proprio_portal_e_404_na_plataforma(self):
        self._noticia('No JSON')
        self._noticia('Alheia', portal=self.vizinho)
        resp = self.client.get(reverse('faixa_json'), **self.host())
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([i['titulo'] for i in resp.json()['itens']], ['No JSON'])
        self.assertIn('max-age=60', resp['Cache-Control'])
        self.assertEqual(self.client.get(reverse('faixa_json'), HTTP_HOST='localhost').status_code, 404)

    def test_publicar_pelo_painel_atualiza_a_faixa(self):
        self._noticia('Primeira')
        self.assertEqual(len(itens_faixa(self.portal)), 1)  # aquece o cache
        dono = User.objects.create_user('dono-faixa', 'f@x.test', 'senha-forte-123')
        Membership.objects.create(usuario=dono, portal=self.portal, papel=Membership.PAPEL_ADMIN)
        self.client.force_login(dono)
        resp = self.client.post(reverse('app_noticia_nova'), {
            'titulo': 'Nova urgente', 'conteudo': 'Texto', 'categoria': self.cat.pk, 'autor': 'Redação', 'urgente': 'on',
        }, **self.host())
        self.assertEqual(resp.status_code, 302)
        itens = itens_faixa(self.portal)
        self.assertEqual(itens[0]['titulo'], 'Nova urgente')
        self.assertTrue(itens[0]['urgente'])

    def test_paginas_de_erro_nao_mostram_faixa(self):
        self._noticia('Nao pode aparecer no erro')
        resp = self.client.get('/noticia/999999/', **self.host())
        self.assertEqual(resp.status_code, 404)
        self.assertNotContains(resp, 'data-faixa', status_code=404)

    def test_regional_tem_data_e_marca_centralizada(self):
        Portal.objects.filter(pk=self.portal.pk).update(tema='regional')
        html = self.client.get('/', **self.host()).content.decode()
        self.assertIn('class="tema-regional', html)
        self.assertIn('masthead__date', html)
