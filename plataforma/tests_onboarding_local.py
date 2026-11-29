"""Confirmação de cidade e UF só no cadastro novo. Portais antigos permanecem como estão."""
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from noticias.models import Noticia
from plataforma.models import AuditLog, Membership, Portal
from plataforma.services.onboarding import ACAO_CONFIRMAR_LOCAL, ACAO_LOCAL_CONFIRMADA
from plataforma.services.primeiro_acesso import etapa_primeiro_acesso
from plataforma.tests_operacao import MockResendMixin, OfertaGratuitaMixin, RESEND_TEST_KEY

User = get_user_model()
SENHA = 'Senha-forte-portal-1'


@override_settings(
    ALLOWED_HOSTS=['*'],
    TENANT_COMPAT_FALLBACK=False,
    TENANT_BASE_DOMAIN='test',
    DEBUG=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    RESEND_API_KEY=RESEND_TEST_KEY,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}},
)
class OnboardingLocalNovoCadastroTests(OfertaGratuitaMixin, MockResendMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.antigo = Portal.objects.create(
            nome='Portal Antigo Intocado',
            slug='portal-antigo-intocado',
            cidade='Ji-Paraná',
            estado='RO',
            status=Portal.STATUS_ATIVO,
            setup_concluido=True,
            pagamento_status=Portal.PAGAMENTO_CORTESIA,
        )
        cls.noticia = Noticia.all_objects.create(
            portal=cls.antigo,
            titulo='Notícia local antiga',
            conteudo='Não pode sumir',
        )
        cls.dono = User.objects.create_user('dono-antigo', password='senha-antiga-1')
        Membership.objects.create(
            usuario=cls.dono, portal=cls.antigo, papel=Membership.PAPEL_ADMIN,
        )
        cls.incompleto = Portal.objects.create(
            nome='Portal Provisório',
            slug='portal-provisorio-local',
            cidade='Cacoal',
            estado='RO',
            status=Portal.STATUS_ATIVO,
            setup_concluido=False,
        )
        cls.admin_incompleto = User.objects.create_user('admin-incompleto', password=SENHA)
        Membership.objects.create(
            usuario=cls.admin_incompleto,
            portal=cls.incompleto,
            papel=Membership.PAPEL_ADMIN,
        )

    def _snapshot(self, portal):
        portal.refresh_from_db()
        return (
            portal.nome, portal.slug, portal.cidade, portal.estado,
            portal.setup_concluido, portal.pagamento_status,
            Noticia.all_objects.filter(portal=portal).count(),
            Membership.objects.filter(portal=portal).count(),
        )

    def test_sem_confirmacao_nao_cria_portal(self):
        antes = Portal.objects.count()
        antigo = self._snapshot(self.antigo)
        resp = self.client.post('/app/comecar/', {
            'plano': 'gratuito',
            'nome_pessoa': 'Lia Nova',
            'email': 'lia.nova@test.com',
            'senha': SENHA,
            'nome': 'Notícias de Vilhena',
            'slug': 'noticias-vilhena-nova',
            'cidade': 'Vilhena',
            'estado': 'RO',
        }, HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Portal.objects.filter(slug='noticias-vilhena-nova').exists())
        self.assertEqual(Portal.objects.count(), antes)
        self.assertFalse(User.objects.filter(email='lia.nova@test.com').exists())
        self.assertEqual(self._snapshot(self.antigo), antigo)

    def test_nome_vazio_usa_sugestao_e_nao_mexe_no_portal_antigo(self):
        antigo = self._snapshot(self.antigo)
        resp = self.client.post('/app/comecar/', {
            'plano': 'gratuito',
            'nome_pessoa': 'Lia Nova',
            'email': 'lia.nova@test.com',
            'senha': SENHA,
            'nome': '',
            'slug': 'noticias-vilhena-nova',
            'cidade': 'Vilhena',
            'estado': 'RO',
            'confirmar_local': 'on',
        }, HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 302, getattr(resp, 'content', b'')[:400])
        novo = Portal.objects.get(slug='noticias-vilhena-nova')
        self.assertEqual(novo.nome, 'Notícias de Vilhena')
        self.assertEqual(novo.cidade, 'Vilhena')
        self.assertEqual(novo.estado, 'RO')
        self.assertTrue(novo.setup_concluido)
        self.assertTrue(AuditLog.objects.filter(portal=novo, acao='primeiro_acesso').exists())
        self.assertEqual(self._snapshot(self.antigo), antigo)
        self.assertTrue(self.dono.check_password('senha-antiga-1'))
        self.assertEqual(self.noticia.titulo, 'Notícia local antiga')

    def test_nome_editado_pelo_usuario_e_preservado(self):
        resp = self.client.post('/app/comecar/', {
            'plano': 'gratuito',
            'nome_pessoa': 'Otto',
            'email': 'otto.novo@test.com',
            'senha': SENHA,
            'nome': 'Jornal do Otto',
            'slug': 'jornal-otto',
            'cidade': 'Vilhena',
            'estado': 'RO',
            'confirmar_local': 'on',
        }, HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Portal.objects.get(slug='jornal-otto').nome, 'Jornal do Otto')

    def test_portal_antigo_incompleto_nao_pede_confirmacao_de_cidade(self):
        self.client.force_login(self.admin_incompleto)
        resp = self.client.get('/app/comecar/', HTTP_HOST='portal-provisorio-local.test')
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'Confirmo a cidade e a UF deste portal')
        self.client.post('/app/comecar/', {
            'nome': 'Portal que já existia',
            'slug': 'portal-que-ja-existia',
        }, HTTP_HOST='portal-provisorio-local.test')
        self.incompleto.refresh_from_db()
        self.assertEqual(self.incompleto.nome, 'Portal que já existia')
        self.assertEqual(self.incompleto.cidade, 'Cacoal')
        self.assertEqual(self.incompleto.estado, 'RO')
        self.assertTrue(self.incompleto.setup_concluido)
        self.assertTrue(AuditLog.objects.filter(portal=self.incompleto, acao='primeiro_acesso').exists())
        self.assertFalse(
            AuditLog.objects.filter(portal=self.incompleto, acao=ACAO_LOCAL_CONFIRMADA).exists()
        )

    def test_portal_novo_pago_so_grava_cidade_depois_da_confirmacao(self):
        novo = Portal.objects.create(
            nome='Portal em configuração',
            slug='setup-novo-pago',
            cidade='Brasil',
            estado='BR',
            status=Portal.STATUS_ATIVO,
            setup_concluido=False,
        )
        admin = User.objects.create_user('admin-novo-pago', password=SENHA)
        Membership.objects.create(usuario=admin, portal=novo, papel=Membership.PAPEL_ADMIN)
        AuditLog.objects.create(
            portal=novo, acao=ACAO_CONFIRMAR_LOCAL, objeto='Portal', objeto_id=str(novo.pk),
        )
        antigo = self._snapshot(self.antigo)
        self.client.force_login(admin)
        host = {'HTTP_HOST': 'setup-novo-pago.test'}
        pagina = self.client.get('/app/comecar/', **host)
        self.assertContains(pagina, 'Confirmo a cidade e a UF deste portal')
        self.assertContains(pagina, 'name="cidade"')
        self.assertContains(pagina, 'name="estado"')
        recusa = self.client.post('/app/comecar/', {
            'nome': 'Notícias de Ariquemes',
            'slug': 'noticias-ariquemes',
            'cidade': 'Ariquemes',
            'estado': 'RO',
        }, **host)
        self.assertEqual(recusa.status_code, 200)
        novo.refresh_from_db()
        self.assertEqual(novo.cidade, 'Brasil')
        self.assertFalse(novo.setup_concluido)
        ok = self.client.post('/app/comecar/', {
            'nome': 'Gazeta de Ariquemes',
            'slug': 'noticias-ariquemes',
            'cidade': 'Ariquemes',
            'estado': 'RO',
            'confirmar_local': 'on',
        }, **host)
        self.assertEqual(ok.status_code, 302)
        novo.refresh_from_db()
        self.assertEqual(novo.nome, 'Gazeta de Ariquemes')
        self.assertEqual(novo.cidade, 'Ariquemes')
        self.assertEqual(novo.estado, 'RO')
        self.assertTrue(novo.setup_concluido)
        self.assertEqual(etapa_primeiro_acesso(novo), 'identidade')
        self.assertTrue(AuditLog.objects.filter(portal=novo, acao=ACAO_LOCAL_CONFIRMADA).exists())
        self.assertEqual(self._snapshot(self.antigo), antigo)
        self.assertEqual(Noticia.all_objects.filter(portal=self.antigo).count(), 1)
