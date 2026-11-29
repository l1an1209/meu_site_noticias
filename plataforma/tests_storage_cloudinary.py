"""Armazenamento Cloudinary: mapeamento de nomes, URLs e chamadas (sem rede: SDK simulado)."""
from unittest import mock

import cloudinary
import cloudinary.exceptions
from django.conf import settings
from django.core.files.base import ContentFile
from django.test import SimpleTestCase

from portal_noticias.storage_cloudinary import CloudinaryStorage, tipo_recurso


class CloudinaryStorageTests(SimpleTestCase):
    def setUp(self):
        with mock.patch.dict('os.environ', {'CLOUDINARY_URL': 'cloudinary://123:segredo@demo-nuvem'}):
            self.st = CloudinaryStorage(prefixo='portalup')

    def tearDown(self):
        cloudinary.reset_config()

    def test_testes_nunca_usam_a_nuvem(self):
        self.assertEqual(settings.STORAGES['default']['BACKEND'], 'django.core.files.storage.FileSystemStorage')

    def test_tipo_por_extensao(self):
        self.assertEqual(tipo_recurso('a/b.JPG'), 'image')
        self.assertEqual(tipo_recurso('a/b.mp4'), 'video')
        self.assertEqual(tipo_recurso('a/b.pdf'), 'raw')

    def test_public_id_mantem_caminho_e_tira_extensao_de_midia(self):
        self.assertEqual(self.st.public_id('portais/x/noticias/abc.jpg'), 'portalup/portais/x/noticias/abc')
        self.assertEqual(self.st.public_id('portais\\x\\v.mp4'), 'portalup/portais/x/v')
        self.assertEqual(self.st.public_id('portais/x/doc.pdf'), 'portalup/portais/x/doc.pdf')

    def test_url_de_imagem_otimizada_e_https(self):
        url = self.st.url('portais/x/noticias/abc.jpg')
        self.assertTrue(url.startswith('https://res.cloudinary.com/demo-nuvem/image/upload/'))
        self.assertIn('f_auto', url)
        self.assertIn('q_auto', url)
        self.assertTrue(url.endswith('/portalup/portais/x/noticias/abc.jpg'))

    def test_url_de_video_e_raw(self):
        self.assertIn('/video/upload/', self.st.url('a/v.mp4'))
        self.assertTrue(self.st.url('a/v.mp4').endswith('/portalup/a/v.mp4'))
        self.assertTrue(self.st.url('a/d.pdf').endswith('/raw/upload/v1/portalup/a/d.pdf'))
        self.assertEqual(self.st.url(''), '')

    def test_save_envia_com_mesmo_nome(self):
        with mock.patch('cloudinary.uploader.upload') as up:
            nome = self.st._save('portais/x/noticias/abc.png', ContentFile(b'png', name='abc.png'))
        self.assertEqual(nome, 'portais/x/noticias/abc.png')
        kwargs = up.call_args.kwargs
        self.assertEqual(kwargs['public_id'], 'portalup/portais/x/noticias/abc')
        self.assertEqual(kwargs['resource_type'], 'image')

    def test_video_usa_envio_em_partes(self):
        with mock.patch('cloudinary.uploader.upload_large') as up:
            self.st._save('a/v.mp4', ContentFile(b'mp4', name='v.mp4'))
        self.assertEqual(up.call_args.kwargs['resource_type'], 'video')

    def test_exists(self):
        with mock.patch('cloudinary.api.resource', return_value={'bytes': 10}):
            self.assertTrue(self.st.exists('a/b.jpg'))
            self.assertEqual(self.st.size('a/b.jpg'), 10)
        with mock.patch('cloudinary.api.resource', side_effect=cloudinary.exceptions.NotFound('x')):
            self.assertFalse(self.st.exists('a/b.jpg'))

    def test_public_ids_existentes_pagina_por_tipo(self):
        respostas = {
            'image': [{'resources': [{'public_id': 'portalup/a/1'}], 'next_cursor': 'c2'},
                      {'resources': [{'public_id': 'portalup/a/2'}]}],
            'video': [{'resources': []}],
            'raw': [{'resources': [{'public_id': 'portalup/a/d.pdf'}]}],
        }

        def falso(**kw):
            return respostas[kw['resource_type']].pop(0)

        with mock.patch('cloudinary.api.resources', side_effect=falso) as r:
            ids = self.st.public_ids_existentes()
        self.assertEqual(ids, {'portalup/a/1', 'portalup/a/2', 'portalup/a/d.pdf'})
        self.assertEqual(r.call_count, 4)
        self.assertEqual(r.call_args_list[0].kwargs['prefix'], 'portalup/')

    def test_delete(self):
        with mock.patch('cloudinary.uploader.destroy') as d:
            self.st.delete('a/b.jpg')
        d.assert_called_once_with('portalup/a/b', resource_type='image', invalidate=True)

    def test_open_baixa_o_original_sem_transformacao(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.return_value = b'dados'
        with mock.patch('urllib.request.urlopen', return_value=resp) as uo:
            f = self.st._open('a/b.jpg')
        self.assertEqual(f.read(), b'dados')
        url = uo.call_args.args[0]
        self.assertNotIn('f_auto', url)
        self.assertTrue(url.endswith('/image/upload/v1/portalup/a/b.jpg'))
