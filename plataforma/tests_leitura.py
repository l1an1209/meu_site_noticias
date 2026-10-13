"""Audiência dos portais: contagem real, isolamento e retenção."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from noticias.models import Noticia
from plataforma.models import Portal
from plataforma.models_leitura import LeituraDiaria
from plataforma.services.leitura import registrar_leitura

User = get_user_model()

CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'leituras'}}


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, CACHES=CACHE)
class LeituraTests(TestCase):
    def setUp(self):
        self.master = User.objects.create_superuser(
            username='master.leitura', email='master.leitura@example.invalid', password='chave-teste',
        )
        self.comum = User.objects.create_user(username='comum.leitura', password='chave-teste')
        self.a = Portal.objects.create(
            nome='Portal A', slug='leitura-a', cidade='Vilhena', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True,
        )
        self.b = Portal.objects.create(
            nome='Portal B', slug='leitura-b', cidade='Cacoal', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True,
        )

    def test_conta_home_uma_vez_ignora_robo_e_isola_portal(self):
        self.client.get('/', HTTP_HOST='leitura-a.test', HTTP_USER_AGENT='Mozilla/5.0')
        self.client.get('/', HTTP_HOST='leitura-a.test', HTTP_USER_AGENT='Mozilla/5.0')
        self.client.get('/', HTTP_HOST='leitura-a.test', HTTP_USER_AGENT='Googlebot/2.1')
        self.client.get('/', HTTP_HOST='leitura-b.test', HTTP_USER_AGENT='Mozilla/5.0')
        self.assertEqual(sum(LeituraDiaria.objects.filter(portal=self.a).values_list('visualizacoes', flat=True)), 1)
        self.assertEqual(sum(LeituraDiaria.objects.filter(portal=self.b).values_list('visualizacoes', flat=True)), 1)
        self.assertEqual(LeituraDiaria.objects.filter(portal=self.a).get().visitas, 1)

    def test_noticia_filtro_permissao_e_vazio(self):
        noticia = Noticia.all_objects.create(portal=self.a, titulo='Manchete lida', conteudo='Texto.')
        self.client.get(reverse('detalhe', args=[noticia.pk]), HTTP_HOST='leitura-a.test', HTTP_USER_AGENT='Mozilla/5.0')
        self.client.force_login(self.comum)
        self.assertEqual(self.client.get(reverse('master_audiencia'), HTTP_HOST='localhost').status_code, 403)
        self.client.force_login(self.master)
        vazio = self.client.get(reverse('master_audiencia'), {'dias': 7, 'portal': self.b.pk}, HTTP_HOST='localhost')
        self.assertContains(vazio, 'Ainda não há leituras')
        cheio = self.client.get(reverse('master_audiencia'), {'cidade': 'Vilhena'}, HTTP_HOST='localhost')
        self.assertContains(cheio, 'Manchete lida')
        self.assertContains(cheio, 'Entregas da rede')
        self.assertNotContains(cheio, 'R$')

    def test_limite_e_retencao(self):
        fabrica = RequestFactory()
        pedido = fabrica.get('/', HTTP_USER_AGENT='Mozilla/5.0', HTTP_ACCEPT_LANGUAGE='pt-BR')
        pedido.portal = self.a
        for indice in range(65):
            registrar_leitura(pedido, tipo='pagina', referencia=f'p{indice}')
        total = sum(LeituraDiaria.objects.filter(portal=self.a).values_list('visualizacoes', flat=True))
        self.assertEqual(total, 60)
        antiga = LeituraDiaria.objects.create(
            portal=self.b, dia=timezone.localdate() - timedelta(days=800),
            tipo='home', origem='direto', dispositivo='desktop', referencia='home', visualizacoes=3,
        )
        call_command('expirar_leituras', dias=730)
        self.assertFalse(LeituraDiaria.objects.filter(pk=antiga.pk).exists())
        self.assertTrue(LeituraDiaria.objects.filter(portal=self.a).exists())
