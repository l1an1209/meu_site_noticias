"""Rede de notícias: criação, permissão, distribuição e isolamento."""
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from noticias.models import Noticia
from noticias.utils import cache_key_portal
from plataforma.models import Membership, Portal
from plataforma.models_rede import DistribuicaoNoticia, NoticiaCentral
from plataforma.services import rede as rede_svc

User = get_user_model()


def _png():
    buf = BytesIO()
    Image.new('RGB', (16, 16), 'blue').save(buf, format='PNG')
    return SimpleUploadedFile('capa.png', buf.getvalue(), content_type='image/png')


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False)
class RedeNoticiasTests(TestCase):
    def setUp(self):
        self.master = User.objects.create_superuser(
            username='master.rede', email='master.rede@example.invalid', password='chave-teste',
        )
        self.comum = User.objects.create_user(username='comum.rede', password='chave-teste')
        self.vilhena = self._portal('noticias-vilhena', 'Vilhena', 'RO', regiao='Norte')
        self.cacoal = self._portal('noticias-cacoal', 'Cacoal', 'RO', regiao='Norte')
        self.saopaulo = self._portal('noticias-sp', 'São Paulo', 'SP', regiao='Sudeste')
        self.bloqueado = self._portal(
            'noticias-off', 'Porto Velho', 'RO', status=Portal.STATUS_BLOQUEADO,
        )
        self.incompleto = self._portal('noticias-setup', 'Ji-Paraná', 'RO', setup=False)
        self.client.force_login(self.master)

    def _portal(self, slug, cidade, estado, regiao='', status=Portal.STATUS_ATIVO, setup=True):
        return Portal.objects.create(
            nome=f'Portal {cidade}',
            slug=slug,
            cidade=cidade,
            estado=estado,
            regiao=regiao,
            status=status,
            setup_concluido=setup,
        )

    def _central(self, **kwargs):
        dados = {
            'titulo': 'Obra na ponte',
            'resumo': 'Trecho segue em meia pista.',
            'conteudo': 'A prefeitura informou o cronograma da obra.',
            'categoria_nome': 'Cidade',
            'cidade': 'Vilhena',
            'estado': 'RO',
            'alcance': NoticiaCentral.ALCANCE_NACIONAL,
            'status': NoticiaCentral.STATUS_REVISAO,
            'fonte': 'Redação da rede',
            'autoria': 'Mesa central',
            'criado_por': self.master,
        }
        dados.update(kwargs)
        return NoticiaCentral.objects.create(**dados)

    def _post_publicar(self, central, **extra):
        dados = {'acao': 'publicar', 'modo_destino': NoticiaCentral.MODO_SELECIONADOS}
        dados.update(extra)
        return self.client.post(
            reverse('master_rede_detalhe', args=[central.pk]),
            dados,
            HTTP_HOST='localhost',
            follow=True,
        )

    def test_criar_e_editar_noticia_central(self):
        resp = self.client.post(reverse('master_rede_nova'), {
            'titulo': 'Feira do produtor',
            'resumo': 'Edição de sábado.',
            'conteudo': 'A feira abre às 6h.',
            'categoria_nome': 'Economia',
            'cidade': 'Cacoal',
            'estado': 'RO',
            'alcance': NoticiaCentral.ALCANCE_MUNICIPAL,
            'situacao': NoticiaCentral.STATUS_REVISAO,
            'fonte': 'Assessoria',
            'autoria': 'Redação',
            'tags': 'feira, sábado',
        }, HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 302)
        central = NoticiaCentral.objects.get(titulo='Feira do produtor')
        self.assertEqual(central.criado_por, self.master)
        self.assertEqual(central.status, NoticiaCentral.STATUS_REVISAO)
        resp = self.client.post(reverse('master_rede_editar', args=[central.pk]), {
            'titulo': 'Feira do produtor neste sábado',
            'resumo': central.resumo,
            'conteudo': central.conteudo,
            'categoria_nome': central.categoria_nome,
            'cidade': central.cidade,
            'estado': central.estado,
            'alcance': central.alcance,
            'situacao': NoticiaCentral.STATUS_REVISAO,
            'fonte': central.fonte,
            'autoria': central.autoria,
            'tags': central.tags,
        }, HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 302)
        central.refresh_from_db()
        self.assertEqual(central.titulo, 'Feira do produtor neste sábado')

    def test_detalhe_mostra_autor_e_historico(self):
        central = self._central()
        self.client.post(reverse('master_rede_editar', args=[central.pk]), {
            'titulo': central.titulo,
            'resumo': central.resumo,
            'conteudo': central.conteudo,
            'categoria_nome': central.categoria_nome,
            'cidade': central.cidade,
            'estado': central.estado,
            'alcance': central.alcance,
            'situacao': NoticiaCentral.STATUS_REVISAO,
            'fonte': central.fonte,
            'autoria': central.autoria,
        }, HTTP_HOST='localhost')
        resp = self.client.get(reverse('master_rede_detalhe', args=[central.pk]), HTTP_HOST='localhost')
        self.assertContains(resp, 'master.rede')
        self.assertContains(resp, 'Histórico')
        self.assertContains(resp, 'rede_editar')

    def test_usuario_sem_permissao_nao_entra_no_master(self):
        self.client.force_login(self.comum)
        for nome in ('master_rede', 'master_rede_nova', 'master_home'):
            resp = self.client.get(reverse(nome), HTTP_HOST='localhost')
            self.assertEqual(resp.status_code, 403, nome)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('master_rede'), HTTP_HOST='localhost').status_code, 302)

    def test_distribui_para_um_portal_e_aparece_na_pagina_publica(self):
        central = self._central()
        resp = self._post_publicar(central, portais=[self.vilhena.pk])
        self.assertContains(resp, '1 portal.')
        copia = Noticia.all_objects.get(origem_central=central)
        self.assertEqual(copia.portal, self.vilhena)
        self.assertIn('Fonte: Redação da rede', copia.conteudo)
        pagina = self.client.get(copia.get_absolute_url(), HTTP_HOST='noticias-vilhena.test')
        self.assertContains(pagina, 'Obra na ponte')
        self.assertNotContains(
            self.client.get('/', HTTP_HOST='noticias-cacoal.test'),
            'Obra na ponte',
        )

    def test_distribui_para_varios_sem_duplicar_no_segundo_clique(self):
        central = self._central()
        ids = [self.vilhena.pk, self.cacoal.pk]
        self._post_publicar(central, portais=ids)
        self._post_publicar(central, portais=ids)
        self.assertEqual(Noticia.all_objects.filter(origem_central=central).count(), 2)
        self.assertEqual(
            DistribuicaoNoticia.objects.filter(
                noticia_central=central, status=DistribuicaoNoticia.STATUS_PUBLICADO,
            ).count(),
            2,
        )
        urls = {
            item.get_absolute_url()
            for item in Noticia.all_objects.filter(origem_central=central)
        }
        self.assertEqual(len(urls), 2)

    def test_filtra_cidade_estado_regiao_e_todos_os_elegiveis(self):
        central = self._central(alcance=NoticiaCentral.ALCANCE_NACIONAL)
        self._post_publicar(central, modo_destino='cidade', filtro_cidade='Vilhena', filtro_estado='RO')
        self.assertEqual(
            list(Noticia.all_objects.filter(origem_central=central).values_list('portal_id', flat=True)),
            [self.vilhena.pk],
        )
        estadual = self._central(titulo='Chuva no estado', alcance=NoticiaCentral.ALCANCE_ESTADUAL, estado='RO')
        self._post_publicar(estadual, modo_destino='estado', filtro_estado='RO')
        self.assertEqual(
            set(Noticia.all_objects.filter(origem_central=estadual).values_list('portal__slug', flat=True)),
            {'noticias-vilhena', 'noticias-cacoal', 'noticiasjiparana'},
        )
        self.assertFalse(Noticia.all_objects.filter(origem_central=estadual, portal=self.saopaulo).exists())
        regional = self._central(titulo='Agenda do Norte', alcance=NoticiaCentral.ALCANCE_NACIONAL)
        self._post_publicar(regional, modo_destino='regiao', filtro_regiao='Norte')
        self.assertEqual(Noticia.all_objects.filter(origem_central=regional).count(), 2)
        geral = self._central(titulo='Feriado nacional', alcance=NoticiaCentral.ALCANCE_NACIONAL, cidade='', estado='')
        self._post_publicar(geral, modo_destino='todos')
        self.assertEqual(
            Noticia.all_objects.filter(origem_central=geral).count(),
            Portal.objects.filter(status=Portal.STATUS_ATIVO, setup_concluido=True).count(),
        )
        self.assertFalse(Noticia.all_objects.filter(origem_central=geral, portal=self.bloqueado).exists())
        self.assertFalse(Noticia.all_objects.filter(origem_central=geral, portal=self.incompleto).exists())

    def test_portal_inelegivel_nao_recebe_mesmo_se_o_id_vier_no_post(self):
        central = self._central()
        resp = self._post_publicar(central, portais=[self.bloqueado.pk, self.incompleto.pk])
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Noticia.all_objects.filter(origem_central=central).exists())
        dist = rede_svc.distribuir_para_portal(central, self.bloqueado)
        self.assertEqual(dist.status, DistribuicaoNoticia.STATUS_FALHOU)
        self.assertIn('não está elegível', dist.erro)

    def test_falha_em_um_destino_nao_interrompe_os_outros_e_pode_ser_retomada(self):
        central = self._central()
        real = rede_svc.materializar_copia

        def bomb(central, portal, dist):
            if portal.pk == self.cacoal.pk:
                raise RuntimeError('disco indisponivel')
            return real(central, portal, dist)

        with patch('plataforma.services.rede.materializar_copia', side_effect=bomb):
            rede_svc.distribuir(central, [self.vilhena, self.cacoal])
        self.assertTrue(Noticia.all_objects.filter(origem_central=central, portal=self.vilhena).exists())
        self.assertFalse(Noticia.all_objects.filter(origem_central=central, portal=self.cacoal).exists())
        falha = DistribuicaoNoticia.objects.get(noticia_central=central, portal=self.cacoal)
        self.assertEqual(falha.status, DistribuicaoNoticia.STATUS_FALHOU)
        self.assertIn('disco indisponivel', falha.erro)
        resp = self.client.post(reverse('master_rede_detalhe', args=[central.pk]), {
            'acao': 'retomar',
            'distribuicao': falha.pk,
        }, HTTP_HOST='localhost', follow=True)
        self.assertContains(resp, 'Tentativa refeita')
        falha.refresh_from_db()
        self.assertEqual(falha.status, DistribuicaoNoticia.STATUS_PUBLICADO)
        self.assertTrue(Noticia.all_objects.filter(origem_central=central, portal=self.cacoal).exists())

    def test_preserva_noticia_local_e_copia_editada(self):
        local = Noticia.all_objects.create(
            portal=self.vilhena, titulo='Segredo local Alfa', conteudo='somente deste portal',
        )
        central = self._central(titulo='Versão central')
        self._post_publicar(central, portais=[self.vilhena.pk, self.cacoal.pk])
        local.refresh_from_db()
        self.assertEqual(local.titulo, 'Segredo local Alfa')
        self.assertIsNone(local.origem_central_id)
        editada = Noticia.all_objects.get(origem_central=central, portal=self.vilhena)
        editor = User.objects.create_user(username='editor.rede', password='chave-teste')
        Membership.objects.create(usuario=editor, portal=self.vilhena, papel=Membership.PAPEL_ADMIN, ativo=True)
        self.client.force_login(editor)
        self.client.post(reverse('app_noticia_editar', args=[editada.pk]), {
            'titulo': 'Texto do portal',
            'resumo': editada.resumo,
            'conteudo': 'O portal reescreveu.',
            'autor': editada.autor,
            'categoria': editada.categoria_id,
        }, HTTP_HOST='noticias-vilhena.test')
        editada.refresh_from_db()
        self.assertTrue(editada.editada_localmente)
        self.client.force_login(self.master)
        central.titulo = 'Versão central atualizada'
        central.conteudo = 'Texto novo da rede.'
        central.save()
        resp = self.client.post(reverse('master_rede_detalhe', args=[central.pk]), {
            'acao': 'atualizar',
        }, HTTP_HOST='localhost', follow=True)
        self.assertContains(resp, 'preservadas')
        editada.refresh_from_db()
        outra = Noticia.all_objects.get(origem_central=central, portal=self.cacoal)
        local.refresh_from_db()
        self.assertEqual(editada.titulo, 'Texto do portal')
        self.assertEqual(outra.titulo, 'Versão central atualizada')
        self.assertEqual(local.titulo, 'Segredo local Alfa')
        self.assertNotContains(
            self.client.get('/', HTTP_HOST='noticias-cacoal.test'),
            'Segredo local Alfa',
        )

    def test_noticia_municipal_nao_vaza_para_outro_municipio_sem_confirmacao(self):
        central = self._central(alcance=NoticiaCentral.ALCANCE_MUNICIPAL, cidade='Vilhena', estado='RO')
        self._post_publicar(central, modo_destino='todos')
        self.assertEqual(
            list(Noticia.all_objects.filter(origem_central=central).values_list('portal_id', flat=True)),
            [self.vilhena.pk],
        )

    def test_agendamento_sai_pelo_comando(self):
        central = self._central(status=NoticiaCentral.STATUS_AGENDADA, alcance=NoticiaCentral.ALCANCE_NACIONAL)
        central.modo_destino = NoticiaCentral.MODO_CIDADE
        central.filtro_cidade = 'São Paulo'
        central.filtro_estado = 'SP'
        central.agendado_para = timezone.now() - timedelta(minutes=5)
        central.save()
        call_command('publicar_rede_agendada')
        central.refresh_from_db()
        self.assertEqual(central.status, NoticiaCentral.STATUS_PUBLICADA)
        self.assertTrue(Noticia.all_objects.filter(origem_central=central, portal=self.saopaulo).exists())
        self.assertFalse(Noticia.all_objects.filter(origem_central=central, portal=self.vilhena).exists())
        antes = Noticia.all_objects.filter(origem_central=central).count()
        call_command('publicar_rede_agendada')
        central.refresh_from_db()
        self.assertEqual(central.status, NoticiaCentral.STATUS_PUBLICADA)
        self.assertEqual(Noticia.all_objects.filter(origem_central=central).count(), antes)
        futura = self._central(
            titulo='Ainda não saiu',
            status=NoticiaCentral.STATUS_AGENDADA,
            alcance=NoticiaCentral.ALCANCE_NACIONAL,
        )
        futura.modo_destino = NoticiaCentral.MODO_CIDADE
        futura.filtro_cidade = 'São Paulo'
        futura.filtro_estado = 'SP'
        futura.agendado_para = timezone.now() + timedelta(hours=2)
        futura.save()
        call_command('publicar_rede_agendada')
        futura.refresh_from_db()
        self.assertEqual(futura.status, NoticiaCentral.STATUS_AGENDADA)
        self.assertFalse(Noticia.all_objects.filter(origem_central=futura).exists())

    def test_rascunho_nao_distribui_e_formulario_rejeita_imagem_invalida(self):
        central = self._central(status=NoticiaCentral.STATUS_RASCUNHO)
        resp = self._post_publicar(central, portais=[self.vilhena.pk])
        self.assertContains(resp, 'revisão')
        self.assertFalse(Noticia.all_objects.filter(origem_central=central).exists())
        ruim = SimpleUploadedFile('malware.svg', b'<svg xmlns="http://www.w3.org/2000/svg"/>', content_type='image/svg+xml')
        resp = self.client.post(reverse('master_rede_nova'), {
            'titulo': 'Com imagem',
            'conteudo': 'Texto.',
            'categoria_nome': 'Cidade',
            'alcance': NoticiaCentral.ALCANCE_NACIONAL,
            'situacao': NoticiaCentral.STATUS_RASCUNHO,
            'imagem': ruim,
        }, HTTP_HOST='localhost')
        self.assertContains(resp, 'JPG, PNG, WEBP ou GIF')
        self.assertFalse(NoticiaCentral.objects.filter(titulo='Com imagem').exists())

    def test_upload_de_imagem_aceito(self):
        resp = self.client.post(reverse('master_rede_nova'), {
            'titulo': 'Com capa',
            'conteudo': 'Texto da capa.',
            'categoria_nome': 'Cidade',
            'alcance': NoticiaCentral.ALCANCE_NACIONAL,
            'situacao': NoticiaCentral.STATUS_REVISAO,
            'imagem': _png(),
            'imagem_alt': 'Ponte sobre o rio',
        }, HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 302)
        central = NoticiaCentral.objects.get(titulo='Com capa')
        self.assertTrue(central.imagem)
        self._post_publicar(central, portais=[self.vilhena.pk])
        copia = Noticia.all_objects.get(origem_central=central)
        self.assertTrue(copia.imagem)
        self.assertTrue(copia.imagem.name.startswith(f'portais/{self.vilhena.slug}/noticias/'))
        self.assertEqual(copia.categoria.portal_id, self.vilhena.pk)
        self.assertEqual(copia.categoria.nome, 'Cidade')
        pagina = self.client.get(copia.get_absolute_url(), HTTP_HOST='noticias-vilhena.test')
        self.assertContains(pagina, 'Ponte sobre o rio')
        outra = self.client.get(copia.get_absolute_url(), HTTP_HOST='noticias-cacoal.test')
        self.assertEqual(outra.status_code, 404)

    def _mp4(self, nome='clipe.mp4', extra=b''):
        cabecalho = b'\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom'
        return SimpleUploadedFile(nome, cabecalho + b'\x00' * 2048 + extra, content_type='video/mp4')

    def _dados_video(self, titulo, **extra):
        dados = {
            'titulo': titulo,
            'conteudo': 'Texto com vídeo.',
            'categoria_nome': 'Cidade',
            'alcance': NoticiaCentral.ALCANCE_NACIONAL,
            'situacao': NoticiaCentral.STATUS_REVISAO,
            'imagem': _png(),
            'imagem_alt': 'Capa',
        }
        dados.update(extra)
        return dados

    def test_video_vai_da_rede_para_o_portal_e_aparece_na_pagina_publica(self):
        resp = self.client.post(
            reverse('master_rede_nova'),
            self._dados_video('Com vídeo', video=self._mp4()),
            HTTP_HOST='localhost',
        )
        self.assertEqual(resp.status_code, 302)
        central = NoticiaCentral.objects.get(titulo='Com vídeo')
        self.assertTrue(central.video)
        self.assertTrue(central.video.name.startswith('rede/videos/'))
        self._post_publicar(central, portais=[self.vilhena.pk])
        copia = Noticia.all_objects.get(origem_central=central)
        self.assertTrue(copia.tem_video)
        self.assertTrue(copia.video.name.startswith(f'portais/{self.vilhena.slug}/videos/'))
        dist = central.distribuicoes.get(portal=self.vilhena)
        self.assertEqual(dist.video_nome, central.video.name)
        pagina = self.client.get(copia.get_absolute_url(), HTTP_HOST='noticias-vilhena.test')
        self.assertContains(pagina, '<video')
        self.assertContains(pagina, copia.video.url)
        previa = self.client.get(reverse('master_rede_previa', args=[central.pk]), HTTP_HOST='localhost')
        self.assertContains(previa, '<video')

    def test_link_de_video_vai_da_rede_para_o_portal_como_player(self):
        with patch('plataforma.forms_rede.confirmar_disponivel', return_value=True):
            resp = self.client.post(
                reverse('master_rede_nova'),
                self._dados_video('Com link', video_url='https://youtu.be/dQw4w9WgXcQ?si=x'),
                HTTP_HOST='localhost',
            )
        self.assertEqual(resp.status_code, 302)
        central = NoticiaCentral.objects.get(titulo='Com link')
        self.assertEqual(central.video_url, 'https://www.youtube.com/watch?v=dQw4w9WgXcQ')
        self._post_publicar(central, portais=[self.vilhena.pk])
        copia = Noticia.all_objects.get(origem_central=central)
        self.assertEqual(copia.video_url, central.video_url)
        pagina = self.client.get(copia.get_absolute_url(), HTTP_HOST='noticias-vilhena.test')
        self.assertContains(pagina, 'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ')
        self.assertContains(pagina, 'referrerpolicy="strict-origin-when-cross-origin"')

    def test_link_de_video_ruim_e_recusado(self):
        casos = [
            ('https://example.com/filme.mp4', True, 'YouTube ou do Vimeo'),
            ('https://youtu.be/dQw4w9WgXcQ', False, 'Não consegui confirmar'),
        ]
        for url, existe, texto in casos:
            with self.subTest(url=url):
                with patch('plataforma.forms_rede.confirmar_disponivel', return_value=existe):
                    resp = self.client.post(
                        reverse('master_rede_nova'),
                        self._dados_video('Link ruim', video_url=url),
                        HTTP_HOST='localhost',
                    )
                self.assertContains(resp, texto)
                self.assertFalse(NoticiaCentral.objects.filter(titulo='Link ruim').exists())

    def test_arquivo_e_link_juntos_sao_recusados(self):
        with patch('plataforma.forms_rede.confirmar_disponivel', return_value=True):
            resp = self.client.post(
                reverse('master_rede_nova'),
                self._dados_video('Os dois', video=self._mp4(), video_url='https://youtu.be/dQw4w9WgXcQ'),
                HTTP_HOST='localhost',
            )
        self.assertContains(resp, 'não os dois')
        self.assertFalse(NoticiaCentral.objects.filter(titulo='Os dois').exists())

    def test_video_invalido_e_rejeitado(self):
        falso = SimpleUploadedFile('falso.mp4', b'isto nao e um mp4', content_type='video/mp4')
        resp = self.client.post(
            reverse('master_rede_nova'),
            self._dados_video('Video falso', video=falso),
            HTTP_HOST='localhost',
        )
        self.assertContains(resp, 'MP4')
        self.assertFalse(NoticiaCentral.objects.filter(titulo='Video falso').exists())
        outro = SimpleUploadedFile('filme.avi', b'RIFF....AVI ', content_type='video/x-msvideo')
        resp = self.client.post(
            reverse('master_rede_nova'),
            self._dados_video('Video avi', video=outro),
            HTTP_HOST='localhost',
        )
        self.assertContains(resp, 'MP4')
        self.assertFalse(NoticiaCentral.objects.filter(titulo='Video avi').exists())

    def test_atualizar_copias_leva_o_video_novo_e_preserva_a_copia_editada(self):
        central = self._central()
        self._post_publicar(central, portais=[self.vilhena.pk, self.cacoal.pk])
        self.assertFalse(Noticia.all_objects.get(origem_central=central, portal=self.vilhena).tem_video)
        editar = reverse('master_rede_editar', args=[central.pk])
        dados = self._dados_video(central.titulo, video=self._mp4('novo.mp4'))
        dados.update({
            'conteudo': central.conteudo,
            'categoria_nome': central.categoria_nome,
            'alcance': central.alcance,
        })
        dados.pop('imagem')
        dados.pop('imagem_alt')
        resp = self.client.post(editar, dados, HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 302)
        cacoal = Noticia.all_objects.get(origem_central=central, portal=self.cacoal)
        cacoal.editada_localmente = True
        cacoal.save(update_fields=['editada_localmente'])
        self.client.post(
            reverse('master_rede_detalhe', args=[central.pk]),
            {'acao': 'atualizar'},
            HTTP_HOST='localhost',
        )
        self.assertTrue(Noticia.all_objects.get(origem_central=central, portal=self.vilhena).tem_video)
        self.assertFalse(Noticia.all_objects.get(origem_central=central, portal=self.cacoal).tem_video)

    def test_retirar_remove_somente_copia_nao_editada(self):
        central = self._central()
        self._post_publicar(central, portais=[self.vilhena.pk, self.cacoal.pk])
        editada = Noticia.all_objects.get(origem_central=central, portal=self.cacoal)
        editada.titulo = 'Fica no ar'
        editada.editada_localmente = True
        editada.save(update_fields=['titulo', 'editada_localmente'])
        resp = self.client.post(reverse('master_rede_detalhe', args=[central.pk]), {
            'acao': 'retirar',
        }, HTTP_HOST='localhost', follow=True)
        self.assertContains(resp, 'retiradas')
        self.assertFalse(Noticia.all_objects.filter(origem_central=central, portal=self.vilhena).exists())
        editada.refresh_from_db()
        self.assertEqual(editada.titulo, 'Fica no ar')
        self.assertEqual(
            DistribuicaoNoticia.objects.get(noticia_central=central, portal=self.vilhena).status,
            DistribuicaoNoticia.STATUS_RETIRADA,
        )

    def test_lista_filtra_e_mostra_indicadores_sem_inventar_visita(self):
        self._central(titulo='Buscável de Vilhena', status=NoticiaCentral.STATUS_PUBLICADA, publicado_em=timezone.now())
        resp = self.client.get(reverse('master_rede'), {
            'q': 'Buscável',
            'cidade': 'Vilhena',
            'estado': 'RO',
            'categoria': 'Cidade',
            'status': 'publicada',
        }, HTTP_HOST='localhost')
        self.assertContains(resp, 'Buscável de Vilhena')
        self.assertContains(resp, 'Portais elegíveis')
        self.assertContains(resp, 'não entram nestes números')
        home = self.client.get(reverse('master_home'), HTTP_HOST='localhost')
        self.assertContains(home, 'Rede de Notícias')
        self.assertContains(home, 'Visitas de leitores não entram aqui')

    def test_permissoes_de_url_edicao_exclusao_e_isolamento(self):
        central = self._central()
        self._post_publicar(central, portais=[self.vilhena.pk, self.cacoal.pk])
        copia = Noticia.all_objects.get(origem_central=central, portal=self.vilhena)
        local = Noticia.all_objects.create(
            portal=self.vilhena, titulo='Pauta só de Vilhena', conteudo='não sai daqui',
        )
        editor = User.objects.create_user(username='editor.vilhena', password='chave-teste')
        autor = User.objects.create_user(username='autor.vilhena', password='chave-teste')
        moderador = User.objects.create_user(username='mod.vilhena', password='chave-teste')
        outro = User.objects.create_user(username='editor.cacoal', password='chave-teste')
        Membership.objects.create(usuario=editor, portal=self.vilhena, papel=Membership.PAPEL_EDITOR, ativo=True)
        Membership.objects.create(usuario=autor, portal=self.vilhena, papel=Membership.PAPEL_AUTOR, ativo=True)
        Membership.objects.create(usuario=moderador, portal=self.vilhena, papel=Membership.PAPEL_MODERADOR, ativo=True)
        Membership.objects.create(usuario=outro, portal=self.cacoal, papel=Membership.PAPEL_EDITOR, ativo=True)

        self.client.force_login(self.comum)
        negado = self.client.post(reverse('master_rede_detalhe', args=[central.pk]), {
            'acao': 'publicar',
            'modo_destino': 'todos',
        }, HTTP_HOST='localhost')
        self.assertEqual(negado.status_code, 403)
        self.client.force_login(editor)
        for nome in ('master_rede', 'master_rede_detalhe', 'master_rede_editar', 'master_rede_previa'):
            resp = self.client.get(reverse(nome, args=[central.pk]) if nome != 'master_rede' else reverse(nome), HTTP_HOST='noticias-vilhena.test')
            self.assertEqual(resp.status_code, 403, nome)
        self.client.post(reverse('master_rede_detalhe', args=[central.pk]), {
            'acao': 'retirar',
        }, HTTP_HOST='noticias-vilhena.test')
        self.assertTrue(Noticia.all_objects.filter(pk=copia.pk).exists())

        self.client.force_login(autor)
        self.assertEqual(
            self.client.get(reverse('app_noticia_editar', args=[copia.pk]), HTTP_HOST='noticias-vilhena.test').status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse('app_noticia_excluir', args=[copia.pk]), HTTP_HOST='noticias-vilhena.test').status_code,
            404,
        )
        self.assertNotContains(
            self.client.get(reverse('app_noticias'), HTTP_HOST='noticias-vilhena.test'),
            'Obra na ponte',
        )
        self.client.force_login(moderador)
        self.assertEqual(
            self.client.get(reverse('app_noticia_editar', args=[copia.pk]), HTTP_HOST='noticias-vilhena.test').status_code,
            403,
        )

        self.client.force_login(outro)
        self.assertEqual(
            self.client.get(reverse('app_noticia_editar', args=[copia.pk]), HTTP_HOST='noticias-cacoal.test').status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse('app_noticia_excluir', args=[copia.pk]), HTTP_HOST='noticias-vilhena.test').status_code,
            403,
        )
        self.assertTrue(Noticia.all_objects.filter(pk=copia.pk).exists())

        self.client.force_login(editor)
        editado = self.client.post(reverse('app_noticia_editar', args=[copia.pk]), {
            'titulo': 'Editor reescreveu',
            'resumo': copia.resumo,
            'conteudo': 'Texto do editor.',
            'autor': copia.autor,
            'categoria': copia.categoria_id,
        }, HTTP_HOST='noticias-vilhena.test')
        self.assertEqual(editado.status_code, 302)
        copia.refresh_from_db()
        self.assertTrue(copia.editada_localmente)
        self.assertEqual(copia.titulo, 'Editor reescreveu')
        self.client.post(reverse('app_noticia_excluir', args=[local.pk]), HTTP_HOST='noticias-vilhena.test')
        self.assertFalse(Noticia.all_objects.filter(pk=local.pk).exists())
        self.assertTrue(Noticia.all_objects.filter(pk=copia.pk).exists())
        self.assertTrue(Noticia.all_objects.filter(origem_central=central, portal=self.cacoal).exists())

        self.client.force_login(self.master)
        invalido = self.client.post(reverse('master_rede_detalhe', args=[central.pk]), {
            'acao': 'retomar',
            'distribuicao': 'nao-e-numero',
        }, HTTP_HOST='localhost', follow=True)
        self.assertEqual(invalido.status_code, 200)
        self.assertContains(invalido, 'não pertence')
        copia.refresh_from_db()
        self.assertEqual(copia.titulo, 'Editor reescreveu')

    def test_exclusao_e_retirada_nao_recriam_sem_reenvio_explicito(self):
        from django.core.management import call_command as comando
        central = self._central()
        self._post_publicar(central, portais=[self.vilhena.pk, self.cacoal.pk])
        copia = Noticia.all_objects.get(origem_central=central, portal=self.vilhena)
        local = Noticia.all_objects.create(
            portal=self.vilhena, titulo='Pauta local intacta', conteudo='fora da rede',
        )
        editor = User.objects.create_user(username='editor.exclui', password='chave-teste')
        Membership.objects.create(usuario=editor, portal=self.vilhena, papel=Membership.PAPEL_EDITOR, ativo=True)
        self.client.force_login(editor)
        self.client.post(
            reverse('app_noticia_excluir', args=[copia.pk]),
            HTTP_HOST='noticias-vilhena.test',
        )
        self.assertFalse(Noticia.all_objects.filter(pk=copia.pk).exists())
        self.assertTrue(Noticia.all_objects.filter(pk=local.pk).exists())
        self.assertTrue(Noticia.all_objects.filter(origem_central=central, portal=self.cacoal).exists())
        dist = DistribuicaoNoticia.objects.get(noticia_central=central, portal=self.vilhena)
        self.assertEqual(dist.status, DistribuicaoNoticia.STATUS_EXCLUIDA)
        self.client.force_login(self.master)
        self._post_publicar(central, portais=[self.vilhena.pk, self.cacoal.pk])
        self.assertFalse(Noticia.all_objects.filter(origem_central=central, portal=self.vilhena).exists())
        self.assertEqual(
            Noticia.all_objects.filter(origem_central=central, portal=self.cacoal).count(),
            1,
        )
        resp = self.client.post(reverse('master_rede_detalhe', args=[central.pk]), {
            'acao': 'reenviar',
            'distribuicao': dist.pk,
        }, HTTP_HOST='localhost', follow=True)
        self.assertContains(resp, 'enviada de novo')
        self.assertEqual(
            Noticia.all_objects.filter(origem_central=central, portal=self.vilhena).count(),
            1,
        )
        outra = self._central(titulo='Para retirar')
        self._post_publicar(outra, portais=[self.cacoal.pk])
        self.client.post(reverse('master_rede_detalhe', args=[outra.pk]), {
            'acao': 'retirar',
        }, HTTP_HOST='localhost')
        self._post_publicar(outra, portais=[self.cacoal.pk])
        self.assertFalse(Noticia.all_objects.filter(origem_central=outra).exists())
        retirada = DistribuicaoNoticia.objects.get(noticia_central=outra, portal=self.cacoal)
        self.client.post(reverse('master_rede_detalhe', args=[outra.pk]), {
            'acao': 'reenviar',
            'distribuicao': retirada.pk,
        }, HTTP_HOST='localhost')
        self.assertTrue(Noticia.all_objects.filter(origem_central=outra, portal=self.cacoal).exists())
        self.assertTrue(Noticia.all_objects.filter(pk=local.pk).exists())

    def test_normaliza_uf_e_cidade_sem_gravar_o_portal(self):
        self.vilhena.estado = 'Rondônia'
        self.vilhena.cidade = 'Ji-Paraná'
        self.vilhena.save(update_fields=['estado', 'cidade'])
        self._portal('noticias-parana', 'Curitiba', 'Paraná')
        self._portal('noticias-rio-branco', 'Rio Branco', 'AC')
        central = self._central(titulo='Chuva em Rondônia', alcance=NoticiaCentral.ALCANCE_NACIONAL, cidade='', estado='')
        self._post_publicar(central, modo_destino='estado', filtro_estado='RO')
        self.vilhena.refresh_from_db()
        self.assertEqual(self.vilhena.estado, 'Rondônia')
        slugs = set(Noticia.all_objects.filter(origem_central=central).values_list('portal__slug', flat=True))
        self.assertIn('noticias-vilhena', slugs)
        self.assertIn('noticias-cacoal', slugs)
        self.assertNotIn('noticias-parana', slugs)
        self.assertNotIn('noticias-rio-branco', slugs)
        municipal = self._central(titulo='Feira de Ji-Paraná', alcance=NoticiaCentral.ALCANCE_NACIONAL)
        self._post_publicar(
            municipal, modo_destino='cidade', filtro_cidade='ji parana', filtro_estado='RO',
        )
        self.assertEqual(
            set(Noticia.all_objects.filter(origem_central=municipal).values_list('portal__slug', flat=True)),
            {'noticias-vilhena', 'noticiasjiparana'},
        )
        rio = self._central(titulo='Não é Rio Branco', alcance=NoticiaCentral.ALCANCE_NACIONAL)
        self._post_publicar(rio, modo_destino='cidade', filtro_cidade='Rio', filtro_estado='AC')
        self.assertFalse(Noticia.all_objects.filter(origem_central=rio).exists())

    def test_limite_da_pagina_deixa_pendente_e_o_comando_continua(self):
        central = self._central()
        with patch('plataforma.views_rede.LIMITE_DISTRIBUICAO_WEB', 1):
            self._post_publicar(central, portais=[self.vilhena.pk, self.cacoal.pk])
        self.assertEqual(Noticia.all_objects.filter(origem_central=central).count(), 1)
        self.assertEqual(
            DistribuicaoNoticia.objects.filter(
                noticia_central=central, status=DistribuicaoNoticia.STATUS_PENDENTE,
            ).count(),
            1,
        )
        call_command('distribuir_rede_pendente')
        self.assertEqual(Noticia.all_objects.filter(origem_central=central).count(), 2)
        self.assertFalse(
            DistribuicaoNoticia.objects.filter(
                noticia_central=central, status=DistribuicaoNoticia.STATUS_PENDENTE,
            ).exists(),
        )
        call_command('distribuir_rede_pendente')
        self.assertEqual(Noticia.all_objects.filter(origem_central=central).count(), 2)


@override_settings(
    ALLOWED_HOSTS=['*'],
    TENANT_COMPAT_FALLBACK=False,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'rede-cache'}},
)
class RedeCacheTests(TestCase):
    def test_distribuicao_nao_mistura_cache_entre_portais(self):
        from django.core.cache import cache
        cache.clear()
        a = Portal.objects.create(
            nome='A', slug='cache-rede-a', cidade='Vilhena', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True,
        )
        b = Portal.objects.create(
            nome='B', slug='cache-rede-b', cidade='Cacoal', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True,
        )
        central = NoticiaCentral.objects.create(
            titulo='Manchete só de A',
            conteudo='Conteúdo exclusivo da distribuição A.',
            categoria_nome='Cidade',
            alcance=NoticiaCentral.ALCANCE_NACIONAL,
            status=NoticiaCentral.STATUS_REVISAO,
            modo_destino=NoticiaCentral.MODO_SELECIONADOS,
        )
        self.client.get('/', HTTP_HOST='cache-rede-a.test')
        self.client.get('/', HTTP_HOST='cache-rede-b.test')
        cache.set('noticias_destaques_v2', ['vazamento'], 300)
        rede_svc.distribuir_para_portal(central, a)
        self.assertEqual(cache.get('noticias_destaques_v2'), ['vazamento'])
        self.assertNotEqual(
            cache_key_portal('noticias_destaques_v2', a),
            cache_key_portal('noticias_destaques_v2', b),
        )
        pagina_a = self.client.get('/', HTTP_HOST='cache-rede-a.test')
        pagina_b = self.client.get('/', HTTP_HOST='cache-rede-b.test')
        self.assertContains(pagina_a, 'Manchete só de A')
        self.assertNotContains(pagina_b, 'Manchete só de A')
        self.assertNotContains(pagina_a, 'vazamento')
        self.assertNotContains(pagina_b, 'vazamento')
        self.assertEqual(cache.get('noticias_destaques_v2'), ['vazamento'])
