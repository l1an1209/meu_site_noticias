"""Campanha local: aprovação, isolamento, clique e posição."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from plataforma.models import Membership, Portal
from plataforma.models_campanha import CampanhaLocal, PreferenciaAnuncio

User = get_user_model()


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False)
class CampanhaLocalTests(TestCase):
    def setUp(self):
        self.master = User.objects.create_superuser(
            username='master.camp', email='master.camp@example.invalid', password='chave-teste',
        )
        self.admin = User.objects.create_user(username='admin.camp', password='chave-teste')
        self.comum = User.objects.create_user(username='comum.camp', password='chave-teste')
        self.a = Portal.objects.create(
            nome='Portal A', slug='camp-a', cidade='Vilhena', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True,
        )
        self.b = Portal.objects.create(
            nome='Portal B', slug='camp-b', cidade='Cacoal', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True,
        )
        Membership.objects.create(usuario=self.admin, portal=self.a, papel=Membership.PAPEL_ADMIN, ativo=True)

    def _enviar(self):
        hoje = timezone.localdate()
        self.client.force_login(self.admin)
        return self.client.post(reverse('app_publicidade'), {
            'acao': 'campanha',
            'anunciante': 'Padaria Central',
            'titulo': 'Pão quente na esquina',
            'posicao': 'top',
            'inicio': hoje.isoformat(),
            'fim': (hoje + timedelta(days=5)).isoformat(),
            'url_destino': 'https://example.invalid/padaria',
        }, HTTP_HOST='camp-a.test')

    def test_so_aparece_depois_da_aprovacao_e_no_portal_certo(self):
        self.assertEqual(self._enviar().status_code, 302)
        campanha = CampanhaLocal.objects.get(titulo='Pão quente na esquina')
        self.assertEqual(campanha.status, CampanhaLocal.STATUS_ANALISE)
        self.assertNotContains(self.client.get('/', HTTP_HOST='camp-a.test'), 'Pão quente')
        self.client.force_login(self.comum)
        self.assertEqual(self.client.post(reverse('master_campanhas'), {
            'acao': 'aprovar', 'campanha': campanha.pk,
        }, HTTP_HOST='localhost').status_code, 403)
        self.client.force_login(self.master)
        self.client.post(reverse('master_campanhas'), {
            'acao': 'aprovar', 'campanha': campanha.pk,
        }, HTTP_HOST='localhost')
        campanha.refresh_from_db()
        self.assertEqual(campanha.status, CampanhaLocal.STATUS_APROVADA)
        pagina = self.client.get('/', HTTP_HOST='camp-a.test', HTTP_USER_AGENT='Mozilla/5.0')
        self.assertContains(pagina, 'Pão quente na esquina')
        self.assertNotContains(self.client.get('/', HTTP_HOST='camp-b.test'), 'Pão quente')
        self.assertEqual(self.client.get(reverse('campanha_ir', args=[campanha.pk]), HTTP_HOST='camp-b.test').status_code, 404)
        clique = self.client.get(reverse('campanha_ir', args=[campanha.pk]), HTTP_HOST='camp-a.test', HTTP_USER_AGENT='Mozilla/5.0')
        self.assertEqual(clique.status_code, 302)
        self.assertEqual(clique['Location'], 'https://example.invalid/padaria')
        self.client.get(reverse('campanha_ir', args=[campanha.pk]), HTTP_HOST='camp-a.test', HTTP_USER_AGENT='Mozilla/5.0')
        campanha.refresh_from_db()
        self.assertEqual(campanha.cliques, 1)
        self.assertGreaterEqual(campanha.impressoes, 1)
        painel = self.client.get(reverse('master_campanhas'), HTTP_HOST='localhost')
        self.assertContains(painel, 'Sem cobrança')
        self.assertNotContains(painel, 'R$')

    def test_posicao_desligada_esconde_a_campanha(self):
        self._enviar()
        campanha = CampanhaLocal.objects.get()
        campanha.status = CampanhaLocal.STATUS_APROVADA
        campanha.save(update_fields=['status'])
        PreferenciaAnuncio.objects.create(portal=self.a, top=False)
        self.assertNotContains(self.client.get('/', HTTP_HOST='camp-a.test'), 'Pão quente')
