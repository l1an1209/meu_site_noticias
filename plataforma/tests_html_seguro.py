import json

from django.template import Context, Template
from django.test import SimpleTestCase, override_settings

from plataforma.html_seguro import sanitizar_codigo_anuncio as sanitizar
from plataforma.identity import _json_ld_seguro


class SanitizadorAnuncioTests(SimpleTestCase):
    def test_snippet_adsense_padrao_e_mantido(self):
        html = (
            '<ins class="adsbygoogle" style="display:block" data-ad-client="ca-pub-1" '
            'data-ad-slot="2" data-ad-format="auto"></ins>'
            '<script>(adsbygoogle = window.adsbygoogle || []).push({});</script>'
        )
        out = sanitizar(html)
        self.assertIn('class="adsbygoogle"', out)
        self.assertIn('data-ad-client="ca-pub-1"', out)
        self.assertIn('(adsbygoogle = window.adsbygoogle || []).push({});', out)

    def test_script_de_rede_confiavel_com_src_https_e_mantido(self):
        out = sanitizar(
            '<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-1" '
            'crossorigin="anonymous"></script>'
        )
        self.assertIn('src="https://pagead2.googlesyndication.com/', out)
        self.assertIn('async', out)

    def test_script_de_origem_nao_confiavel_e_removido(self):
        for src in (
            'https://attacker.com/x.js',
            'https://evilgooglesyndication.com/x.js',
            'https://pagead2.googlesyndication.com.evil.com/x.js',
            'http://pagead2.googlesyndication.com/x.js',
            '//pagead2.googlesyndication.com/x.js',
            'javascript:alert(1)',
        ):
            with self.subTest(src=src):
                out = sanitizar(f'<script src="{src}"></script><p>ok</p>')
                self.assertNotIn('<script', out)
                self.assertNotIn('attacker', out)
                self.assertIn('<p>ok</p>', out)

    def test_script_inline_arbitrario_e_removido(self):
        out = sanitizar('<script>alert(document.cookie)</script><p>x</p>')
        self.assertNotIn('alert', out)
        self.assertNotIn('<script', out)

    def test_snippet_adsense_com_codigo_extra_e_removido(self):
        out = sanitizar(
            '<script>(adsbygoogle = window.adsbygoogle || []).push({}); fetch("//x")</script>'
        )
        self.assertNotIn('fetch', out)
        self.assertNotIn('<script', out)

    def test_handlers_on_e_javascript_href_sao_removidos(self):
        out = sanitizar('<img src="/media/a.png" onerror="alert(1)"><a href="javascript:alert(1)">x</a>')
        self.assertNotIn('onerror', out)
        self.assertNotIn('javascript', out)
        self.assertIn('src="/media/a.png"', out)

    def test_link_https_legitimo_e_mantido_com_rel_seguro(self):
        out = sanitizar('<a href="https://anunciante.com.br/p" target="_blank">ok</a>')
        self.assertIn('href="https://anunciante.com.br/p"', out)
        self.assertIn('target="_blank"', out)
        self.assertIn('noopener', out)

    def test_iframe_confiavel_mantido_e_nao_confiavel_removido(self):
        ok = sanitizar('<iframe src="https://googleads.g.doubleclick.net/pagead/ads?x=1" width="300"></iframe>')
        self.assertIn('googleads.g.doubleclick.net', ok)
        ruim = sanitizar('<iframe src="https://attacker.com/phish"></iframe><p>ok</p>')
        self.assertNotIn('iframe', ruim)
        self.assertNotIn('attacker', ruim)
        self.assertIn('<p>ok</p>', ruim)

    def test_css_perigoso_e_removido(self):
        out = sanitizar('<div style="width:expression(alert(1))">x</div>')
        self.assertNotIn('expression', out)
        self.assertIn('x', out)

    def test_tags_desconhecidas_sao_descartadas_mas_texto_e_mantido(self):
        out = sanitizar('<form action="/x"><input name=q>Texto <b>forte</b></form>')
        self.assertNotIn('<form', out)
        self.assertNotIn('<input', out)
        self.assertIn('Texto <b>forte</b>', out)

    def test_bloco_style_e_comentarios_sao_removidos(self):
        out = sanitizar('<style>body{display:none}</style><!-- x --><p>oi</p>')
        self.assertNotIn('display', out)
        self.assertNotIn('<!--', out)
        self.assertEqual(out, '<p>oi</p>')

    def test_texto_e_escapado(self):
        out = sanitizar('Tom &amp; Jerry <3')
        self.assertEqual(out, 'Tom &amp; Jerry &lt;3')

    def test_tags_abertas_sao_fechadas(self):
        self.assertEqual(sanitizar('<div><span>abre'), '<div><span>abre</span></div>')

    def test_entrada_vazia(self):
        self.assertEqual(sanitizar(''), '')
        self.assertEqual(sanitizar(None), '')

    @override_settings(ADS_SCRIPT_DOMAINS_EXTRA=('cdn.exemplo-rede.com.br',))
    def test_dominio_extra_configuravel_e_aceito(self):
        out = sanitizar('<script src="https://cdn.exemplo-rede.com.br/tag.js"></script>')
        self.assertIn('cdn.exemplo-rede.com.br', out)

    def test_filtro_de_template_usa_o_sanitizador(self):
        tpl = Template('{% load portal_extras %}{{ codigo|anuncio_seguro }}')
        out = tpl.render(Context({'codigo': '<script>alert(1)</script><b>ok</b>'}))
        self.assertNotIn('alert', out)
        self.assertIn('<b>ok</b>', out)


class JsonLdSeguroTests(SimpleTestCase):
    def test_nome_com_fechamento_de_script_nao_quebra_o_bloco(self):
        payload = '</script><script>alert(1)</script> & x'
        texto = _json_ld_seguro({'name': payload})
        self.assertNotIn('</script', texto)
        self.assertNotIn('<', texto)
        self.assertEqual(json.loads(texto)['name'], payload)
