"""Nome do portal no cadastro gratuito: aceita nome real e recusa texto aleatório."""
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from plataforma.forms import CadastroPortalForm, nome_sugerido_portal
from plataforma.models import Portal
from plataforma.tests_operacao import MockResendMixin, OfertaGratuitaMixin, RESEND_TEST_KEY
from plataforma.validacao_nome import MENSAGEM_NOME_INVALIDO, nome_portal_valido

SENHA = 'Senha-forte-portal-1'

NOMES_VALIDOS = (
    'Tudo Jipa',
    'Jaru News',
    'Bangu News',
    'Notícias de Rondônia',
    'Ji-Paraná',
    'São Paulo',
    'Alta Floresta d\'Oeste',
    'Guajará-Mirim',
    'Notícias da Ana',
    'Outro portal',
    'Portal Bruno',
    'Portal Dora',
    'Portal Carla',
    'Notícias de Vilhena',
    'Jornal do Otto',
    'Gazeta de Ariquemes',
    'TV Allamanda',
    'G1 Rondônia',
    'Folha de S. Paulo',
    'Campos dos Goytacazes',
)

NOMES_INVALIDOS = (
    '',
    '   ',
    'svdknskmyx',
    'znmmpwlnzv',
    'stuoolwuwl',
    '123456',
    '12-34-56',
    '99 100',
    'aaaaaa',
    'xxxxxxx',
    'hahahaha',
    'abababab',
    'abcabcabc',
    'qwerty',
    'qwertyuiop',
    'asdfghjkl',
    'Portal aaa',
    'a1b2c3',
    '!!!',
    'stuol',
    'boooom',
)


class NomePortalValidoTests(SimpleTestCase):
    def test_aceita_nomes_legitimos(self):
        for nome in NOMES_VALIDOS:
            with self.subTest(nome=nome):
                self.assertTrue(nome_portal_valido(nome))

    def test_rejeita_vazio_numero_repeticao_e_texto_aleatorio(self):
        for nome in NOMES_INVALIDOS:
            with self.subTest(nome=nome):
                self.assertFalse(nome_portal_valido(nome))

    def test_sugestao_pela_cidade_continua_valida(self):
        self.assertTrue(nome_portal_valido(nome_sugerido_portal('Ji-Paraná')))
        self.assertTrue(nome_portal_valido(nome_sugerido_portal('Vilhena')))


def _dados_cadastro(**extras):
    dados = {
        'plano': 'gratuito',
        'nome_pessoa': 'Lia Nova',
        'email': 'lia.nome@test.com',
        'senha': SENHA,
        'nome': 'Tudo Jipa',
        'slug': 'tudo-jipa',
        'cidade': 'Ji-Paraná',
        'estado': 'RO',
        'confirmar_local': 'on',
    }
    dados.update(extras)
    return dados


@override_settings(
    ALLOWED_HOSTS=['*'],
    TENANT_COMPAT_FALLBACK=False,
    TENANT_BASE_DOMAIN='test',
    DEBUG=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    RESEND_API_KEY=RESEND_TEST_KEY,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}},
)
class CadastroNomePortalTests(OfertaGratuitaMixin, MockResendMixin, TestCase):
    def test_post_direto_com_nome_aleatorio_nao_cria_portal(self):
        antes = Portal.objects.count()
        resp = self.client.post(reverse('app_comecar'), _dados_cadastro(
            email='bot.nome@test.com',
            nome='svdknskmyx',
            slug='nome-aleatorio',
        ), HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, MENSAGEM_NOME_INVALIDO)
        self.assertEqual(Portal.objects.count(), antes)
        self.assertFalse(Portal.objects.filter(slug='nome-aleatorio').exists())

    def test_formulario_rejeita_numero_repeticao_e_vazio(self):
        for nome in ('123456', 'hahahaha', 'znmmpwlnzv', 'stuoolwuwl'):
            with self.subTest(nome=nome):
                form = CadastroPortalForm(data=_dados_cadastro(nome=nome, slug='nao-cria'))
                self.assertFalse(form.is_valid())
                self.assertEqual(form.errors['nome'], [MENSAGEM_NOME_INVALIDO])
        sem_cidade = CadastroPortalForm(data=_dados_cadastro(nome='   ', cidade='', slug='nao-cria'))
        self.assertFalse(sem_cidade.is_valid())
        self.assertEqual(sem_cidade.errors['nome'], [MENSAGEM_NOME_INVALIDO])

    def test_post_com_nome_legitimo_cria_portal(self):
        resp = self.client.post(
            reverse('app_comecar'),
            _dados_cadastro(),
            HTTP_HOST='localhost',
        )
        self.assertEqual(resp.status_code, 302, resp.content[:500])
        portal = Portal.objects.get(slug='tudo-jipa')
        self.assertEqual(portal.nome, 'Tudo Jipa')

    def test_nome_vazio_ainda_usa_sugestao_da_cidade(self):
        form = CadastroPortalForm(data=_dados_cadastro(
            nome='',
            slug='noticias-vilhena-form',
            cidade='Vilhena',
        ))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['nome'], 'Notícias de Vilhena')

    def test_plano_pago_nao_passa_a_validar_nome_nem_cria_portal(self):
        antes = Portal.objects.count()
        resp = self.client.post(reverse('app_comecar'), {
            'plano': 'basico',
            'nome_pessoa': 'Bruno Pago',
            'email': 'bruno.nome@test.com',
            'nome': 'svdknskmyx',
            'slug': 'portal-bruno-nome',
            'cidade': 'Cacoal',
            'estado': 'RO',
        }, HTTP_HOST='localhost')
        self.assertRedirects(
            resp,
            reverse('pagina_checkout_plano', args=['basico']),
            fetch_redirect_response=False,
        )
        self.assertEqual(Portal.objects.count(), antes)

    def test_model_grava_portal_existente_sem_esta_regra(self):
        portal = Portal.objects.create(
            nome='svdknskmyx',
            slug='portal-ja-gravado',
            cidade='Cacoal',
            estado='RO',
        )
        portal.refresh_from_db()
        self.assertEqual(portal.nome, 'svdknskmyx')
        self.assertEqual(portal.slug, 'portal-ja-gravado')
