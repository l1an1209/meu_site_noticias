"""Verificação em duas etapas (TOTP) das contas Master."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from plataforma import totp
from plataforma.models import AuditLog, SegundoFator

User = get_user_model()
CONFIG = dict(ALLOWED_HOSTS=['*'], CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': '2fa'}})


class TotpTests(TestCase):
    RFC_SEGREDO = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'  # b'12345678901234567890'

    def test_vetor_rfc6238(self):
        # RFC 6238, SHA1, T=59 s -> 94287082 (8 dígitos); os 6 finais: 287082.
        self.assertEqual(totp.codigo(self.RFC_SEGREDO, totp.contador_atual(59)), '287082')

    def test_verifica_janela_e_recusa_reuso(self):
        segredo = totp.gerar_segredo()
        agora = 1_800_000_000
        atual = totp.codigo(segredo, totp.contador_atual(agora))
        contador = totp.verificar(segredo, atual, agora=agora)
        self.assertEqual(contador, totp.contador_atual(agora))
        self.assertIsNone(totp.verificar(segredo, atual, ultimo_contador=contador, agora=agora))
        anterior = totp.codigo(segredo, totp.contador_atual(agora) - 1)
        self.assertIsNotNone(totp.verificar(segredo, anterior, agora=agora))
        velho = totp.codigo(segredo, totp.contador_atual(agora) - 3)
        self.assertIsNone(totp.verificar(segredo, velho, agora=agora))
        self.assertIsNone(totp.verificar(segredo, 'abc', agora=agora))

    def test_uri_para_aplicativo(self):
        uri = totp.uri_provisionamento('ABC', 'master@x')
        self.assertTrue(uri.startswith('otpauth://totp/PortalUP%3Amaster%40x?secret=ABC'))


@override_settings(**CONFIG)
class Fluxo2FATests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.master = User.objects.create_superuser('master-2fa', 'm2@x.test', 'senha-forte-123')
        self.client.force_login(self.master)

    def _codigo(self, fator):
        return totp.codigo(fator.segredo, totp.contador_atual())

    def _ativar(self):
        self.client.post(reverse('master_seguranca'), {'acao': 'iniciar'})
        fator = SegundoFator.objects.get(usuario=self.master)
        self.assertFalse(fator.ativo)
        resp = self.client.post(reverse('master_seguranca'), {'acao': 'confirmar', 'codigo': self._codigo(fator)})
        self.assertEqual(resp.status_code, 302)
        fator.refresh_from_db()
        self.assertTrue(fator.ativo)
        return fator

    def test_sem_2fa_master_funciona_normalmente(self):
        self.assertEqual(self.client.get(reverse('master_home')).status_code, 200)

    def test_ativacao_exige_codigo_valido(self):
        self.client.post(reverse('master_seguranca'), {'acao': 'iniciar'})
        resp = self.client.post(reverse('master_seguranca'), {'acao': 'confirmar', 'codigo': '000000'})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(SegundoFator.objects.get(usuario=self.master).ativo)

    def test_novo_login_pede_codigo_antes_do_master(self):
        fator = self._ativar()
        self.client.logout()
        self.client.force_login(self.master)
        resp = self.client.get(reverse('master_home'))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp['Location'].startswith('/entrar/2fa/'))
        self.assertEqual(self.client.get('/app/').status_code, 302)

        errado = self.client.post('/entrar/2fa/', {'codigo': '123456', 'next': '/master/'})
        self.assertEqual(errado.status_code, 400)
        self.assertTrue(AuditLog.objects.filter(acao='2fa_falhou').exists())

        # Código usado na ativação não vale de novo: avança um passo.
        with mock.patch('plataforma.totp.time.time', return_value=(fator.ultimo_contador + 1) * totp.PASSO + 1):
            certo = totp.codigo(fator.segredo, fator.ultimo_contador + 1)
            ok = self.client.post('/entrar/2fa/', {'codigo': certo, 'next': '/master/'})
        self.assertEqual(ok.status_code, 302)
        self.assertEqual(ok['Location'], '/master/')
        self.assertEqual(self.client.get(reverse('master_home')).status_code, 200)

    def test_next_externo_e_ignorado(self):
        fator = self._ativar()
        self.client.logout()
        self.client.force_login(self.master)
        with mock.patch('plataforma.totp.time.time', return_value=(fator.ultimo_contador + 1) * totp.PASSO + 1):
            certo = totp.codigo(fator.segredo, fator.ultimo_contador + 1)
            resp = self.client.post('/entrar/2fa/', {'codigo': certo, 'next': 'https://evil.example/'})
        self.assertEqual(resp['Location'], '/master/')

    def test_limite_de_tentativas(self):
        self._ativar()
        self.client.logout()
        self.client.force_login(self.master)
        status = [self.client.post('/entrar/2fa/', {'codigo': '000000'}).status_code for _ in range(12)]
        self.assertIn(429, status)

    @override_settings(MASTER_2FA_OBRIGATORIO=True)
    def test_obrigatorio_leva_para_ativacao(self):
        resp = self.client.get(reverse('master_home'))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], '/master/seguranca/')
        self.assertEqual(self.client.get(reverse('master_seguranca')).status_code, 200)

    def test_usuario_comum_nao_e_afetado(self):
        comum = User.objects.create_user('comum-2fa', 'c@x.test', 'senha-forte-123')
        self.client.force_login(comum)
        resp = self.client.get('/conta/')
        self.assertFalse(resp.get('Location', '').startswith('/entrar/2fa/'))
