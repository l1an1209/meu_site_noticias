from django.urls import path

from plataforma.views_app import (
    AppAnuncioCreateView, AppAnuncioUpdateView, AppAparenciaView, AppAudienciaView,
    AppAprovarEnvioView, AppAssinaturaView, AppAutoresView,
    AppCategoriaCreateView, AppCategoriaDeleteView, AppCategoriaListView,
    AppCategoriaUpdateView, AppComentarioAcaoView, AppComentariosView, AppComecarView, AppConfigView, AppEnviosView,
    AppFotosView,     AppGaleriaView, AppHomeView, AppNoticiaCreateView,
    AppNoticiaDeleteView, AppNoticiaListView, AppNoticiaPublicacaoView, AppNoticiaUpdateView,
    AppPublicidadeView, AppRejeitarEnvioView, AppSeoView,
    AppUsuarioCreateView, AppUsuariosView, AppVideosView, AppAtivarView,
)
from plataforma.views_ajuda import (
    AppAjudaConversaView, AppAjudaListView, AppAjudaPollView,
)

from plataforma.views_entrada import AppEntradaView

urlpatterns = [
    path('', AppHomeView.as_view(), name='app_home'),
    path('comecar/', AppComecarView.as_view(), name='app_comecar'),
    path('entrada/', AppEntradaView.as_view(), name='app_entrada'),
    path('ativar/', AppAtivarView.as_view(), name='app_ativar'),
    path('noticias/', AppNoticiaListView.as_view(), name='app_noticias'),
    path('noticias/nova/', AppNoticiaCreateView.as_view(), name='app_noticia_nova'),
    path('noticias/<int:pk>/editar/', AppNoticiaUpdateView.as_view(), name='app_noticia_editar'),
    path('noticias/<int:pk>/excluir/', AppNoticiaDeleteView.as_view(), name='app_noticia_excluir'),
    path('noticias/<int:pk>/publicacao/', AppNoticiaPublicacaoView.as_view(), name='app_noticia_publicacao'),
    path('categorias/', AppCategoriaListView.as_view(), name='app_categorias'),
    path('categorias/nova/', AppCategoriaCreateView.as_view(), name='app_categoria_nova'),
    path('categorias/<int:pk>/editar/', AppCategoriaUpdateView.as_view(), name='app_categoria_editar'),
    path('categorias/<int:pk>/excluir/', AppCategoriaDeleteView.as_view(), name='app_categoria_excluir'),
    path('fotos/', AppFotosView.as_view(), name='app_fotos'),
    path('videos/', AppVideosView.as_view(), name='app_videos'),
    path('galeria/', AppGaleriaView.as_view(), name='app_galeria'),
    path('envios/', AppEnviosView.as_view(), name='app_envios'),
    path('envios/<int:pk>/aprovar/', AppAprovarEnvioView.as_view(), name='app_aprovar_envio'),
    path('envios/<int:pk>/rejeitar/', AppRejeitarEnvioView.as_view(), name='app_rejeitar_envio'),
    path('comentarios/', AppComentariosView.as_view(), name='app_comentarios'),
    path('comentarios/<int:pk>/<str:acao>/', AppComentarioAcaoView.as_view(), name='app_comentario_acao'),
    path('autores/', AppAutoresView.as_view(), name='app_autores'),
    path('usuarios/', AppUsuariosView.as_view(), name='app_usuarios'),
    path('usuarios/novo/', AppUsuarioCreateView.as_view(), name='app_usuario_novo'),
    path('publicidade/', AppPublicidadeView.as_view(), name='app_publicidade'),
    path('publicidade/nova/', AppAnuncioCreateView.as_view(), name='app_anuncio_novo'),
    path('publicidade/<int:pk>/editar/', AppAnuncioUpdateView.as_view(), name='app_anuncio_editar'),
    path('assinatura/', AppAssinaturaView.as_view(), name='app_assinatura'),
    path('audiencia/', AppAudienciaView.as_view(), name='app_audiencia'),
    path('seo/', AppSeoView.as_view(), name='app_seo'),
    path('aparencia/', AppAparenciaView.as_view(), name='app_aparencia'),
    path('configuracoes/', AppConfigView.as_view(), name='app_config'),
    path('ajuda/', AppAjudaListView.as_view(), name='app_ajuda'),
    path('ajuda/<int:pk>/', AppAjudaConversaView.as_view(), name='app_ajuda_conversa'),
    path('ajuda/<int:pk>/mensagens/', AppAjudaPollView.as_view(), name='app_ajuda_poll'),
]
