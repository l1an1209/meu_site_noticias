"""Produção editorial do motor: porta de entrada, validação, duplicidade e aprovação antes de publicar."""
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from noticias.models import Noticia
from plataforma.models import Portal
from plataforma.models_motor import MateriaMotor
from plataforma.models_rede import NoticiaCentral
from plataforma.rede_estadual import MARCA
from plataforma.services import producao_editorial as prod

User = get_user_model()
CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'producao'}}
TOKEN = 't' * 32
CORPO = ' '.join(f'palavra{i} sobre a obra na cidade de Cacoal' for i in range(40))


def materia(**extra):
    base = {
        'uf': 'RO', 'titulo': 'Prefeitura inicia obra de drenagem no centro de Cacoal', 'subtitulo': 'Serviço deve durar 60 dias, segundo a prefeitura.',
        'conteudo': CORPO, 'categoria': 'Cidades', 'cidade': 'Cacoal', 'local_fato': 'Centro de Cacoal (RO)', 'data_fato': timezone.localdate().isoformat(),
        'fontes': [{'nome': 'Prefeitura de Cacoal', 'url': 'https://cacoal.example.org/noticia/1'}],
        'palavras_chave': ['Cacoal', 'drenagem', 'obras'], 'titulo_seo': 'Obra de drenagem no centro de Cacoal', 'meta_descricao': 'Prefeitura de Cacoal inicia obra de drenagem.',
        'imagem_sugestao': {'descricao': 'Foto da obra', 'origem_url': 'https://cacoal.example.org/foto', 'licenca': 'Uso liberado pela prefeitura'},
        'nao_confirmados': ['Valor final da obra'],
    }
    base.update(extra)
    return base


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, CACHES=CACHE, MOTOR_API_TOKEN=TOKEN, MOTOR_VERIFICAR_FONTES=False)
class ProducaoEditorialTests(TestCase):
    def setUp(self):
        cache.clear()
        self.master = User.objects.create_superuser(username='m.prod', email='m.prod@example.invalid', password='chave-teste')
        self.comum = User.objects.create_user(username='c.prod', password='chave-teste')
        self.ro = Portal.objects.create(nome='Portal Rondônia', slug='prod-ro', cidade='Porto Velho', estado='RO',
                                        status=Portal.STATUS_ATIVO, setup_concluido=True, cliente_nome=MARCA)

    def _post(self, itens, token=TOKEN):
        headers = {'HTTP_AUTHORIZATION': f'Bearer {token}'} if token else {}
        return self.client.post(reverse('motor_api_materias'), data=json.dumps({'materias': itens}),
                                content_type='application/json', HTTP_HOST='localhost', **headers)

    def test_porta_exige_token(self):
        self.assertEqual(self._post([materia()], token='').status_code, 401)
        self.assertEqual(self._post([materia()], token='x' * 32).status_code, 401)
        with override_settings(MOTOR_API_TOKEN=''):
            self.assertEqual(self._post([materia()]).status_code, 503)
        self.assertEqual(MateriaMotor.objects.count(), 0)

    def test_materia_valida_entra_em_revisao_e_nunca_publicada(self):
        resp = self._post([materia()])
        self.assertEqual(resp.json()['aceitas'], 1)
        m = MateriaMotor.objects.get()
        self.assertEqual((m.uf, m.aprovacao), ('RO', 'pendente'))
        self.assertEqual(m.central.status, NoticiaCentral.STATUS_REVISAO)
        self.assertFalse(Noticia.all_objects.filter(portal=self.ro).exists())

    def test_validacao_bloqueia_sem_fonte_curta_e_campos_faltando(self):
        ruins = [materia(fontes=[]), materia(fontes=[{'nome': 'X', 'url': 'ftp://x'}]), materia(conteudo='texto curto'),
                 materia(uf='ZZ'), materia(titulo_seo=''), materia(palavras_chave=['a']),
                 materia(data_fato=(timezone.localdate() + timedelta(days=2)).isoformat())]
        resp = self._post(ruins).json()
        self.assertEqual(resp['aceitas'], 0)
        self.assertTrue(all(not r['ok'] and r['erros'] for r in resp['resultados']))
        self.assertIn('Sem fonte verificável', ' '.join(resp['resultados'][0]['erros']))

    def test_duplicidade_com_portal_e_entre_materias(self):
        Noticia.all_objects.create(portal=self.ro, titulo='Prefeitura inicia obra de drenagem no centro de Cacoal', conteudo='x')
        r = self._post([materia()]).json()['resultados'][0]
        self.assertFalse(r['ok'])
        self.assertIn('Duplicada', r['erros'][0])
        Noticia.all_objects.all().delete()
        self.assertEqual(self._post([materia()]).json()['aceitas'], 1)
        r2 = self._post([materia(titulo='Prefeitura inicia obra de drenagem no centro de Cacoal.')]).json()['resultados'][0]
        self.assertFalse(r2['ok'])
        self.assertIn('já existe na central', r2['erros'][0])

    def test_texto_copiado_de_materia_do_portal_e_barrado(self):
        Noticia.all_objects.create(portal=self.ro, titulo='Outro assunto totalmente diferente', conteudo=CORPO)
        r = self._post([materia()]).json()['resultados'][0]
        self.assertFalse(r['ok'])
        self.assertIn('semelhante demais', ' '.join(r['erros']))

    def test_aprovar_exige_fonte_conferida_e_publicar_exige_aprovacao(self):
        self._post([materia()])
        m = MateriaMotor.objects.get()
        self.assertFalse(m.fonte_conferida)  # verificação desligada nos testes: servidor não abriu a fonte
        self.assertFalse(prod.publicar(m, self.master)[0])
        self.assertFalse(prod.aprovar(m, self.master)[0])
        self.assertTrue(prod.aprovar(m, self.master, fonte_conferida=True)[0])
        ok, msg = prod.publicar(m, self.master)
        self.assertTrue(ok, msg)
        m.central.refresh_from_db()
        self.assertEqual(m.central.status, NoticiaCentral.STATUS_PUBLICADA)
        copia = Noticia.all_objects.get(portal=self.ro)
        self.assertEqual(copia.titulo, m.central.titulo)
        self.assertFalse(prod.publicar(m, self.master)[0])

    def test_rejeitar_arquiva_e_nao_publica(self):
        self._post([materia()])
        m = MateriaMotor.objects.get()
        prod.rejeitar(m, self.master, 'Fonte fraca')
        m.refresh_from_db()
        self.assertEqual((m.aprovacao, m.motivo_rejeicao), ('rejeitada', 'Fonte fraca'))
        self.assertEqual(m.central.status, NoticiaCentral.STATUS_ARQUIVADA)
        self.assertFalse(prod.aprovar(m, self.master, fonte_conferida=True)[0])
        self.assertFalse(Noticia.all_objects.filter(portal=self.ro).exists())

    def test_briefing_e_central_no_master(self):
        pauta = self.client.get(reverse('motor_api_pauta'), HTTP_HOST='localhost', HTTP_AUTHORIZATION=f'Bearer {TOKEN}').json()
        ro = next(u for u in pauta['ufs'] if u['uf'] == 'RO')
        self.assertEqual(ro['materias_desejadas'], 2)
        self.assertTrue(pauta['regras'])
        self.assertEqual(self.client.get(reverse('motor_api_pauta'), HTTP_HOST='localhost').status_code, 401)

        self._post([materia()])
        self.client.force_login(self.comum)
        self.assertEqual(self.client.get(reverse('master_central'), HTTP_HOST='localhost').status_code, 403)
        self.client.force_login(self.master)
        page = self.client.get(reverse('master_central'), HTTP_HOST='localhost')
        for texto in ('Prefeitura inicia obra de drenagem', 'Visualizar', 'Editar', 'Aprovar', 'Rejeitar', 'Conferi a fonte'):
            self.assertContains(page, texto)
        m = MateriaMotor.objects.get()
        self.client.post(reverse('master_central'), {'materia': m.pk, 'acao': 'aprovar', 'fonte_conferida': '1'}, HTTP_HOST='localhost')
        m.refresh_from_db()
        self.assertEqual(m.aprovacao, 'aprovada')
        aprovadas = self.client.get(reverse('master_central'), {'ver': 'aprovadas'}, HTTP_HOST='localhost')
        self.assertContains(aprovadas, 'Publicar em RO')

    def test_master_anexa_imagem_com_credito_na_central(self):
        import io
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        self._post([materia()])
        m = MateriaMotor.objects.get()
        self.client.force_login(self.master)
        buf = io.BytesIO()
        Image.new('RGB', (40, 30), 'red').save(buf, 'PNG')

        def enviar(credito):
            arq = SimpleUploadedFile('capa.png', buf.getvalue(), content_type='image/png')
            return self.client.post(reverse('master_central'), {'materia': m.pk, 'acao': 'imagem', 'imagem': arq,
                                                                'credito_imagem': credito}, HTTP_HOST='localhost')
        enviar('')
        m.central.refresh_from_db()
        self.assertFalse(m.central.imagem)
        enviar('Agência Pública / divulgação')
        m.central.refresh_from_db()
        self.assertTrue(m.central.imagem)
        self.assertEqual(m.central.credito_imagem, 'Agência Pública / divulgação')
