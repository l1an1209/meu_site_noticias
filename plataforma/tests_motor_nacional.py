"""Motor Nacional: aprendizado com resultados reais, distribuição sugerida e relatórios."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from noticias.models import Categoria, Noticia
from plataforma.models import Portal
from plataforma.models_leitura import LeituraDiaria
from plataforma.models_motor import RelatorioMotor
from plataforma.models_rede import DistribuicaoNoticia, NoticiaCentral
from plataforma.rede_estadual import MARCA
from plataforma.services.motor_nacional import aprendizado, distribuicao_sugerida, gerar_relatorio

User = get_user_model()
CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'motor'}}


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, CACHES=CACHE)
class MotorNacionalTests(TestCase):
    def setUp(self):
        cache.clear()
        self.master = User.objects.create_superuser(username='m.motor', email='m.motor@example.invalid', password='chave-teste')
        self.comum = User.objects.create_user(username='c.motor', password='chave-teste')
        self.ro = Portal.objects.create(nome='Portal Rondônia', slug='mot-ro', cidade='Porto Velho', estado='RO',
                                        status=Portal.STATUS_ATIVO, setup_concluido=True, cliente_nome=MARCA)
        self.ba = Portal.objects.create(nome='Portal Bahia', slug='mot-ba', cidade='Salvador', estado='BA',
                                        status=Portal.STATUS_ATIVO, setup_concluido=True, cliente_nome=MARCA)
        self.cat_ro = Categoria.all_objects.create(portal=self.ro, nome='Segurança')
        self.cat_ba = Categoria.all_objects.create(portal=self.ba, nome='Segurança')
        antigo = timezone.now() - timedelta(days=6)
        hoje = timezone.localdate()
        # RO: Segurança rende muito (10 leituras por matéria); BA: pouco (1).
        for i in range(12):
            for portal, cat, v in ((self.ro, self.cat_ro, 10), (self.ba, self.cat_ba, 1)):
                n = Noticia.all_objects.create(portal=portal, titulo=f'{portal.slug} {i}', conteudo='texto ' * 40, categoria=cat)
                Noticia.all_objects.filter(pk=n.pk).update(data_publicacao=antigo)
                LeituraDiaria.objects.create(portal=portal, noticia=n, dia=hoje - timedelta(days=2), tipo='noticia',
                                             origem='direto', dispositivo='mobile', referencia=str(n.pk), visualizacoes=v, visitas=v)

    def test_aprendizado_separa_o_que_rende_do_que_nao_rende(self):
        a = aprendizado()
        self.assertTrue(a['tem_base'])
        self.assertEqual(a['materias'], 24)
        self.assertEqual(a['media_rede'], 5.5)
        self.assertEqual([(c['uf'], c['editoria']) for c in a['reforcar']], [('RO', 'Segurança')])
        self.assertEqual([(c['uf'], c['editoria']) for c in a['rever']], [('BA', 'Segurança')])
        self.assertEqual(a['acerto'], 100)  # cada matéria rende o esperado do seu próprio grupo

    def test_base_pequena_nao_conclui(self):
        LeituraDiaria.objects.all().delete()
        Noticia.all_objects.filter(portal=self.ba).delete()
        a = aprendizado()
        self.assertFalse(a['tem_base'])
        self.assertEqual((a['reforcar'], a['rever']), ([], []))

    def test_distribuicao_so_sugere_nacional_ou_regional_sem_duplicar(self):
        agora = timezone.now()
        base = dict(resumo='r', conteudo='c', categoria_nome='Segurança', status=NoticiaCentral.STATUS_PUBLICADA, publicado_em=agora)
        nacional = NoticiaCentral.objects.create(titulo='Nacional', geo_classificacao={'abrangencia': 'nacional'}, **base)
        municipal = NoticiaCentral.objects.create(titulo='Municipal', geo_classificacao={'abrangencia': 'municipal'}, **base)
        sugestoes = distribuicao_sugerida()
        self.assertEqual([s['central_id'] for s in sugestoes], [nacional.pk])
        self.assertEqual(sugestoes[0]['ufs'], ['RO'])
        # Já entregue em RO: some a sugestão.
        DistribuicaoNoticia.objects.create(noticia_central=nacional, portal=self.ro, status=DistribuicaoNoticia.STATUS_PUBLICADO)
        self.assertEqual(distribuicao_sugerida(), [])
        self.assertNotIn(municipal.pk, [s['central_id'] for s in distribuicao_sugerida()])

    def test_relatorio_e_criado_uma_vez_por_dia(self):
        self.assertEqual(len(gerar_relatorio()) >= 1, True)
        total = RelatorioMotor.objects.count()
        self.assertEqual(gerar_relatorio(), [])
        self.assertEqual(RelatorioMotor.objects.count(), total)
        self.assertEqual(len(gerar_relatorio(forcar=True)), total)

    def test_painel_master_e_permissoes(self):
        self.client.force_login(self.comum)
        self.assertEqual(self.client.get(reverse('master_motor'), HTTP_HOST='localhost').status_code, 403)
        self.client.force_login(self.master)
        resp = self.client.get(reverse('master_motor'), HTTP_HOST='localhost')
        self.assertContains(resp, 'Fluxo de 8 etapas')
        self.assertContains(resp, 'Radar do dia')
        self.assertContains(resp, 'Segurança em RO')
        self.assertTrue(RelatorioMotor.objects.exists())
        lixo = self.client.get(reverse('master_motor'), {'relatorio': 'x'}, HTTP_HOST='localhost')
        self.assertEqual(lixo.status_code, 200)
