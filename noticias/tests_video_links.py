from unittest import mock
from urllib.error import HTTPError, URLError

from django.test import SimpleTestCase

from noticias import video_links as vl


class InterpretarLinkTests(SimpleTestCase):
    def test_formatos_do_youtube(self):
        casos = [
            'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
            'https://youtu.be/dQw4w9WgXcQ?si=abc',
            'https://m.youtube.com/watch?v=dQw4w9WgXcQ&t=10s',
            'https://www.youtube.com/embed/dQw4w9WgXcQ',
            'https://www.youtube.com/shorts/dQw4w9WgXcQ',
            'https://www.youtube.com/live/dQw4w9WgXcQ',
            'youtube.com/watch?v=dQw4w9WgXcQ',
        ]
        for url in casos:
            with self.subTest(url=url):
                self.assertEqual(vl.interpretar_link(url), ('youtube', 'dQw4w9WgXcQ'))
        self.assertEqual(
            vl.url_incorporada('https://youtu.be/dQw4w9WgXcQ'),
            'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0',
        )
        self.assertEqual(vl.url_canonica('https://youtu.be/dQw4w9WgXcQ'), 'https://www.youtube.com/watch?v=dQw4w9WgXcQ')

    def test_vimeo(self):
        self.assertEqual(vl.interpretar_link('https://vimeo.com/123456789'), ('vimeo', '123456789'))
        self.assertEqual(vl.interpretar_link('https://player.vimeo.com/video/123456789'), ('vimeo', '123456789'))
        self.assertEqual(vl.url_incorporada('https://vimeo.com/123456789'), 'https://player.vimeo.com/video/123456789?dnt=1')

    def test_recusa_o_que_nao_e_video_aceito(self):
        ruins = [
            '', 'https://example.com/video.mp4', 'javascript:alert(1)',
            'https://www.youtube.com/', 'https://www.youtube.com/watch?v=curto',
            'https://youtube.com.evil.test/watch?v=dQw4w9WgXcQ',
            'https://www.youtube.com/watch?v=dQw4w9WgXcQ"onload="x',
            'https://vimeo.com/canal/nome', 'ftp://youtu.be/dQw4w9WgXcQ',
        ]
        for url in ruins:
            with self.subTest(url=url):
                self.assertIsNone(vl.interpretar_link(url))
                self.assertEqual(vl.url_incorporada(url), '')


class ConfirmarDisponivelTests(SimpleTestCase):
    def _resposta(self, status=200, corpo=b'{"title": "Video", "html": "<iframe></iframe>"}'):
        resp = mock.MagicMock()
        resp.status = status
        resp.read.return_value = corpo
        resp.__enter__.return_value = resp
        return resp

    def test_video_existente(self):
        with mock.patch.object(vl, 'urlopen', return_value=self._resposta()):
            self.assertTrue(vl.confirmar_disponivel('https://youtu.be/dQw4w9WgXcQ'))

    def test_video_apagado_privado_ou_sem_incorporacao(self):
        for codigo in (401, 403, 404):
            erro = HTTPError('u', codigo, 'x', {}, None)
            with mock.patch.object(vl, 'urlopen', side_effect=erro):
                self.assertFalse(vl.confirmar_disponivel('https://youtu.be/dQw4w9WgXcQ'))

    def test_falha_de_rede_ou_resposta_estranha_nao_libera(self):
        with mock.patch.object(vl, 'urlopen', side_effect=URLError('sem rede')):
            self.assertFalse(vl.confirmar_disponivel('https://youtu.be/dQw4w9WgXcQ'))
        with mock.patch.object(vl, 'urlopen', return_value=self._resposta(corpo=b'nao json')):
            self.assertFalse(vl.confirmar_disponivel('https://youtu.be/dQw4w9WgXcQ'))
        with mock.patch.object(vl, 'urlopen') as chamada:
            self.assertFalse(vl.confirmar_disponivel('https://example.com/x'))
            chamada.assert_not_called()
