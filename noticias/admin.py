from django.contrib import admin
from django.contrib import messages
from django.utils.html import format_html
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django import forms
from django.db.models import Count
from .models import (
    Noticia, Categoria, Contribuicao, Anuncio, Perfil, Comentario, Curtida,
    NoticiaImagem, ContribuicaoImagem,
)
from .utils_noticia import criar_noticia_de_contribuicao
from plataforma.admin_mixins import SuperuserOnlyAdminMixin, TenantAdminMixin
from plataforma.permissions import is_platform_master


class PerfilInline(admin.StackedInline):
    model = Perfil
    can_delete = False
    fields = ('tipo_conta', 'telefone', 'is_assinante', 'bio')


class UserAdmin(SuperuserOnlyAdminMixin, BaseUserAdmin):
    inlines = (PerfilInline,)


admin.site.unregister(User)
admin.site.register(User, UserAdmin)


class ContribuicaoImagemInline(admin.TabularInline):
    model = ContribuicaoImagem
    extra = 1
    fields = ('preview', 'imagem', 'ordem')
    readonly_fields = ('preview',)

    def preview(self, obj):
        if obj.pk and obj.imagem:
            return format_html(
                '<img src="{}" style="width:80px;height:60px;object-fit:cover;border-radius:6px"/>',
                obj.imagem.url,
            )
        return '—'
    preview.short_description = 'Prévia'


class NoticiaImagemForm(forms.ModelForm):
    usar_como_principal = forms.BooleanField(
        required=False,
        label='Definir como foto principal',
        help_text='Copia esta foto para a capa da notícia.',
    )

    class Meta:
        model = NoticiaImagem
        fields = ('imagem', 'legenda', 'ordem')


class NoticiaImagemInline(admin.TabularInline):
    model = NoticiaImagem
    form = NoticiaImagemForm
    extra = 1
    fields = ('preview', 'imagem', 'legenda', 'ordem', 'usar_como_principal')
    readonly_fields = ('preview',)

    def preview(self, obj):
        if obj.pk and obj.imagem:
            return format_html(
                '<img src="{}" style="width:90px;height:64px;object-fit:cover;border-radius:6px"/>',
                obj.imagem.url,
            )
        return '—'
    preview.short_description = 'Prévia'


@admin.register(Comentario)
class ComentarioAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ('noticia', 'autor_nome', 'texto_resumo', 'ativo', 'data_criacao')
    list_filter = ('ativo', 'data_criacao')
    search_fields = ('texto', 'nome_visitante', 'usuario__username', 'noticia__titulo')
    list_editable = ('ativo',)
    actions = ['aprovar', 'ocultar']

    def aprovar(self, request, queryset):
        self.message_user(request, f'{queryset.update(ativo=True)} comentário(s) aprovado(s).')
    aprovar.short_description = 'Aprovar comentários selecionados'

    def ocultar(self, request, queryset):
        self.message_user(request, f'{queryset.update(ativo=False)} comentário(s) ocultado(s).')
    ocultar.short_description = 'Ocultar comentários selecionados'

    def texto_resumo(self, obj):
        return obj.texto[:60] + ('...' if len(obj.texto) > 60 else '')
    texto_resumo.short_description = 'Comentário'


@admin.register(Curtida)
class CurtidaAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ('noticia', 'quem', 'data_criacao')
    list_filter = ('data_criacao',)

    def quem(self, obj):
        return obj.usuario or 'Visitante'
    quem.short_description = 'Quem curtiu'


@admin.register(Contribuicao)
class ContribuicaoAdmin(TenantAdminMixin, admin.ModelAdmin):
    """Onde você vê o que moradores e lojas enviaram — NÃO fica em Categorias."""
    list_display = (
        'status_badge', 'titulo', 'nome', 'tipo', 'categoria',
        'portal', 'email', 'telefone', 'qtd_fotos', 'data_envio',
    )
    list_filter = ('status', 'tipo', 'categoria', 'portal', 'data_envio')
    search_fields = ('titulo', 'conteudo', 'nome', 'email', 'telefone')
    readonly_fields = ('data_envio', 'preview_imagem', 'preview_video')
    list_per_page = 25
    inlines = (ContribuicaoImagemInline,)
    actions = ['aprovar_publicacoes', 'rejeitar_publicacoes']
    fieldsets = (
        ('📥 Envio da comunidade', {
            'fields': (
                'status', 'titulo', 'conteudo', 'categoria', 'tipo',
                'imagem', 'video', 'preview_imagem', 'preview_video',
            ),
        }),
        ('Contato de quem enviou', {
            'fields': ('nome', 'email', 'telefone'),
        }),
        ('Sua análise', {
            'fields': ('observacao_admin', 'data_envio'),
        }),
    )

    def get_queryset(self, request):
        return super().get_queryset(request)

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        if is_platform_master(request.user):
            pendentes = Contribuicao.all_objects.filter(status='pendente').count()
        else:
            pendentes = Contribuicao.objects.filter(status='pendente').count()
        extra_context['subtitle'] = (
            f'⚠️ {pendentes} envio(s) aguardando sua análise — '
            'marque na lista e use a ação "Aprovar e publicar"'
        )
        return super().changelist_view(request, extra_context=extra_context)

    def status_badge(self, obj):
        cores = {
            'pendente': '#f59e0b',
            'aprovado': '#10b981',
            'rejeitado': '#ef4444',
        }
        cor = cores.get(obj.status, '#64748b')
        return format_html(
            '<span style="background:{};color:#fff;padding:4px 10px;border-radius:20px;'
            'font-size:11px;font-weight:700">{}</span>',
            cor,
            obj.get_status_display(),
        )
    status_badge.short_description = 'Status'
    status_badge.admin_order_field = 'status'

    def preview_imagem(self, obj):
        if obj.imagem:
            return format_html('<img src="{}" width="200" style="border-radius:8px"/>', obj.imagem.url)
        return '—'
    preview_imagem.short_description = 'Prévia da imagem'

    def preview_video(self, obj):
        if obj.video:
            return format_html(
                '<video src="{}" width="280" controls style="border-radius:8px"></video>',
                obj.video.url,
            )
        return '—'
    preview_video.short_description = 'Prévia do vídeo'

    def qtd_fotos(self, obj):
        extra = obj.fotos.count()
        return extra + (1 if obj.imagem else 0)
    qtd_fotos.short_description = 'Fotos'

    @admin.action(description='✅ Aprovar e publicar no site')
    def aprovar_publicacoes(self, request, queryset):
        aprovadas = 0
        for contrib in queryset.filter(status='pendente'):
            criar_noticia_de_contribuicao(contrib)
            contrib.status = 'aprovado'
            contrib.save(update_fields=['status'])
            aprovadas += 1
        self.message_user(
            request,
            f'{aprovadas} envio(s) publicado(s) no portal.',
            messages.SUCCESS,
        )

    @admin.action(description='❌ Rejeitar envios selecionados')
    def rejeitar_publicacoes(self, request, queryset):
        count = queryset.filter(status='pendente').update(status='rejeitado')
        self.message_user(request, f'{count} envio(s) marcado(s) como não publicado.', messages.WARNING)


@admin.register(Anuncio)
class AnuncioAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ('slot', 'portal', 'titulo_interno', 'ativo', 'tem_preview')
    list_filter = ('portal', 'ativo')
    list_editable = ('ativo',)
    fieldsets = (
        (None, {
            'fields': ('slot', 'titulo_interno', 'ativo'),
            'description': (
                'O anúncio só aparece no site se estiver ATIVO e tiver código HTML ou imagem. '
                'Cada posição é única (topo, lateral, artigo, feed ou celular).'
            ),
        }),
        ('Conteúdo do anúncio', {
            'fields': ('codigo_html', 'imagem', 'link'),
        }),
    )

    def tem_preview(self, obj):
        return 'Sim' if obj.tem_conteudo else 'Vazio'
    tem_preview.short_description = 'Visível no site'


@admin.register(Categoria)
class CategoriaAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ('nome', 'slug', 'portal', 'num_noticias')
    list_filter = ('portal',)
    prepopulated_fields = {'slug': ('nome',)}
    search_fields = ('nome',)

    def num_noticias(self, obj):
        return obj.noticias.count()
    num_noticias.short_description = 'Notícias publicadas'


@admin.register(Noticia)
class NoticiaAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = (
        'titulo', 'portal', 'categoria', 'autor', 'data_publicacao', 'status_pub',
        'qtd_fotos', 'visualizacoes', 'exclusivo_assinantes', 'destaque',
    )
    list_filter = ('portal', 'categoria', 'exclusivo_assinantes', 'destaque', 'data_publicacao')
    fieldsets = (
        (None, {
            'fields': ('titulo', 'resumo', 'conteudo', 'categoria', 'autor', 'destaque', 'exclusivo_assinantes', 'portal'),
        }),
        ('Mídia', {
            'fields': ('imagem', 'video'),
            'description': 'A foto principal é a capa. Use a galeria abaixo para fotos 2, 3, 4...',
        }),
        ('Estatísticas', {'fields': ('visualizacoes',)}),
    )
    search_fields = ('titulo', 'conteudo', 'resumo')
    list_editable = ('destaque',)
    date_hierarchy = 'data_publicacao'
    readonly_fields = ('visualizacoes',)
    inlines = (NoticiaImagemInline,)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_fotos=Count('fotos'))

    def qtd_fotos(self, obj):
        extra = getattr(obj, '_fotos', 0)
        return extra + (1 if obj.imagem else 0)
    qtd_fotos.short_description = 'Fotos'
    qtd_fotos.admin_order_field = '_fotos'

    def status_pub(self, obj):
        return 'Publicada'
    status_pub.short_description = 'Status'

    def save_formset(self, request, form, formset, change):
        if formset.model is NoticiaImagem:
            instances = formset.save(commit=False)
            for obj in formset.deleted_objects:
                obj.delete()
            for inst in instances:
                inst.save()
            for subform in formset.forms:
                data = getattr(subform, 'cleaned_data', None) or {}
                if data.get('DELETE') or not data.get('usar_como_principal'):
                    continue
                inst = subform.instance
                if inst.pk and inst.imagem:
                    inst.noticia.imagem.save(inst.imagem.name, inst.imagem, save=True)
            formset.save_m2m()
            return
        super().save_formset(request, form, formset, change)

    def imagem_preview(self, obj):
        if obj.imagem:
            return format_html(
                '<img src="{}" width="80" style="object-fit:cover;border-radius:8px"/>',
                obj.imagem.url,
            )
        return '-'
    imagem_preview.short_description = 'Imagem'
