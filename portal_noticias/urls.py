"""URL configuration for portal_noticias project."""
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from noticias.sitemaps import sitemaps
from noticias.views_seo import AdsTxtView, RobotsTxtView
from noticias.views_seo_news import NewsSitemapView
from plataforma.views_vendas import (
    PaginaCheckoutPlanoView,
    PaginaContatoView,
    PaginaPrivacidadeView,
    PaginaTermosView,
    PaginaVendasView,
)
from plataforma.views_blog import BlogArtigoView, BlogIndexView, PaginaSobreView
from plataforma import views_motor_api as motor_api
from plataforma.views_webhooks import kiwify_webhook
from plataforma.views_analytics import collect_analytics
from plataforma.views_campanha import CampanhaIrView
from plataforma.views_health import healthz
from plataforma.views_2fa import Verificar2FAView

urlpatterns = [
    path('healthz', healthz, name='healthz'),
    path('entrar/2fa/', Verificar2FAView.as_view(), name='verificar_2fa'),
    path('admin/', admin.site.urls),
    path('webhooks/kiwify/', kiwify_webhook, name='webhook_kiwify'),
    path('webhooks/motor/pauta/', motor_api.pauta, name='motor_api_pauta'),
    path('webhooks/motor/materias/', motor_api.materias, name='motor_api_materias'),
    path('a/collect/', collect_analytics, name='analytics_collect'),
    path('anuncio/<int:pk>/ir/', CampanhaIrView.as_view(), name='campanha_ir'),
    path('comece/<slug:codigo>/', PaginaCheckoutPlanoView.as_view(), name='pagina_checkout_plano'),
    path('comece/', PaginaVendasView.as_view(), name='pagina_vendas'),
    path('privacidade/', PaginaPrivacidadeView.as_view(), name='pagina_privacidade'),
    path('termos/', PaginaTermosView.as_view(), name='pagina_termos'),
    path('contato/', PaginaContatoView.as_view(), name='pagina_contato'),
    path('sobre/', PaginaSobreView.as_view(), name='pagina_sobre'),
    path('blog/', BlogIndexView.as_view(), name='blog_index'),
    path('blog/tema/<slug:tema>/', BlogIndexView.as_view(), name='blog_tema'),
    path('blog/<slug:slug>/', BlogArtigoView.as_view(), name='blog_artigo'),
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='django.contrib.sitemaps.views.sitemap'),
    path('news-sitemap.xml', NewsSitemapView.as_view(), name='news_sitemap'),
    path('robots.txt', RobotsTxtView.as_view(), name='robots_txt'),
    path('ads.txt', AdsTxtView.as_view(), name='ads_txt'),
    path('app/', include('plataforma.urls')),
    path('master/', include('plataforma.urls_master')),
    path('', include('noticias.urls')),
]

handler400 = 'plataforma.views_errors.handler400'
handler403 = 'plataforma.views_errors.handler403'
handler404 = 'plataforma.views_errors.handler404'
handler500 = 'plataforma.views_errors.handler500'

if settings.DEBUG or getattr(settings, 'SERVE_MEDIA', False):
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
