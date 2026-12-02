from django import forms
from django.utils import timezone

from noticias.image_utils import optimize_image_field, validate_image_file, validate_video_file
from noticias.video_links import confirmar_disponivel, url_canonica
from plataforma.models_rede import NoticiaCentral, UFS_REDE
from plataforma.services.rede import portais_elegiveis


class NoticiaRedeForm(forms.ModelForm):
    situacao = forms.ChoiceField(
        label='Situação editorial',
        choices=(
            (NoticiaCentral.STATUS_RASCUNHO, 'Rascunho'),
            (NoticiaCentral.STATUS_REVISAO, 'Em revisão'),
        ),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = NoticiaCentral
        fields = [
            'titulo', 'resumo', 'conteudo', 'imagem', 'imagem_alt', 'video', 'video_url',
            'categoria_nome', 'cidade', 'estado', 'tags', 'fonte',
            'autoria', 'credito_imagem', 'alcance',
        ]
        widgets = {
            'titulo': forms.TextInput(attrs={'class': 'form-control cms-title'}),
            'resumo': forms.TextInput(attrs={'class': 'form-control'}),
            'conteudo': forms.Textarea(attrs={'class': 'form-control cms-body', 'rows': 14}),
            'imagem': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/jpeg,image/png,image/webp,image/gif'}),
            'imagem_alt': forms.TextInput(attrs={'class': 'form-control'}),
            'video': forms.FileInput(attrs={'class': 'form-control', 'accept': 'video/mp4,video/webm'}),
            'video_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://www.youtube.com/watch?v=...'}),
            'categoria_nome': forms.TextInput(attrs={'class': 'form-control'}),
            'cidade': forms.TextInput(attrs={'class': 'form-control'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'tags': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'cidade, política, serviço'}),
            'fonte': forms.TextInput(attrs={'class': 'form-control'}),
            'autoria': forms.TextInput(attrs={'class': 'form-control'}),
            'credito_imagem': forms.TextInput(attrs={'class': 'form-control'}),
            'alcance': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['estado'].choices = [('', '—')] + [(uf, uf) for uf in UFS_REDE]
        self.fields['estado'].required = False
        atual = self.instance.status if self.instance.pk else NoticiaCentral.STATUS_RASCUNHO
        if atual in (NoticiaCentral.STATUS_RASCUNHO, NoticiaCentral.STATUS_REVISAO):
            self.fields['situacao'].initial = atual
        else:
            self.fields['situacao'].initial = NoticiaCentral.STATUS_REVISAO

    def clean_imagem(self):
        return validate_image_file(self.cleaned_data.get('imagem'))

    def clean_video(self):
        return validate_video_file(self.cleaned_data.get('video'))

    def clean_video_url(self):
        url = (self.cleaned_data.get('video_url') or '').strip()
        if not url:
            return ''
        if url == (self.instance.video_url or ''):
            return url
        canonica = url_canonica(url)
        if not canonica:
            raise forms.ValidationError('Use um link do YouTube ou do Vimeo (youtube.com, youtu.be ou vimeo.com).')
        if not confirmar_disponivel(canonica):
            raise forms.ValidationError(
                'Não consegui confirmar este vídeo: ele pode estar apagado, privado ou com a incorporação bloqueada. '
                'Abra o link, teste e use outro vídeo.'
            )
        return canonica

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('video_url') and cleaned.get('video'):
            self.add_error('video_url', 'Use o arquivo de vídeo ou o link, não os dois.')
        alcance = cleaned.get('alcance')
        cidade = (cleaned.get('cidade') or '').strip()
        estado = (cleaned.get('estado') or '').strip()
        if alcance == NoticiaCentral.ALCANCE_MUNICIPAL and not (cidade and estado):
            self.add_error('cidade', 'Notícia municipal precisa de cidade e UF.')
        elif alcance == NoticiaCentral.ALCANCE_ESTADUAL and not estado:
            self.add_error('estado', 'Notícia estadual precisa da UF.')
        return cleaned

    def save(self, commit=True):
        obj = super().save(commit=False)
        if obj.status in (
            NoticiaCentral.STATUS_RASCUNHO,
            NoticiaCentral.STATUS_REVISAO,
            NoticiaCentral.STATUS_ARQUIVADA,
            '',
        ) or not obj.pk:
            obj.status = self.cleaned_data['situacao']
        if commit:
            obj.save()
            self.save_m2m()
            imagem = self.cleaned_data.get('imagem')
            if imagem and optimize_image_field(obj.imagem):
                obj.save(update_fields=['imagem'])
        return obj


class SelecaoDestinoForm(forms.Form):
    modo_destino = forms.ChoiceField(
        label='Destino',
        choices=NoticiaCentral.MODO_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    filtro_cidade = forms.CharField(
        label='Cidade',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    filtro_estado = forms.ChoiceField(
        label='UF',
        required=False,
        choices=[('', '—')] + [(uf, uf) for uf in UFS_REDE],
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    filtro_regiao = forms.CharField(
        label='Região',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Como está no cadastro do portal'}),
    )
    confirmar_fora = forms.BooleanField(
        label='Incluir portais fora da área desta notícia',
        required=False,
    )
    portais = forms.MultipleChoiceField(
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    agendado_para = forms.DateTimeField(
        label='Publicar em',
        required=False,
        input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M'],
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local', 'class': 'form-control'}),
    )

    def __init__(self, *args, noticia=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.noticia = noticia
        elegiveis = portais_elegiveis().order_by('nome')
        self.fields['portais'].choices = [
            (str(portal.pk), f'{portal.nome} · {portal.cidade}/{portal.estado}')
            for portal in elegiveis
        ]
        if noticia is not None and not self.is_bound:
            self.initial.update({
                'modo_destino': noticia.modo_destino,
                'filtro_cidade': noticia.filtro_cidade,
                'filtro_estado': noticia.filtro_estado,
                'filtro_regiao': noticia.filtro_regiao,
                'confirmar_fora': noticia.confirmar_fora,
                'portais': [str(pk) for pk in noticia.portais_destino.values_list('pk', flat=True)],
            })

    def clean_agendado_para(self):
        valor = self.cleaned_data.get('agendado_para')
        if self.data.get('acao') == 'agendar':
            if valor is None:
                raise forms.ValidationError('Informe a data e a hora.')
            if valor <= timezone.now():
                raise forms.ValidationError('Escolha um horário no futuro. Para sair agora, use publicar.')
        return valor

    def clean(self):
        cleaned = super().clean()
        modo = cleaned.get('modo_destino')
        acao = self.data.get('acao')
        if modo == NoticiaCentral.MODO_SELECIONADOS and not cleaned.get('portais'):
            if acao in ('publicar', 'agendar'):
                self.add_error('portais', 'Selecione ao menos um portal.')
        if modo == NoticiaCentral.MODO_ESTADO and not cleaned.get('filtro_estado'):
            self.add_error('filtro_estado', 'Informe a UF.')
        if modo == NoticiaCentral.MODO_CIDADE and not (
            cleaned.get('filtro_cidade') and cleaned.get('filtro_estado')
        ):
            self.add_error('filtro_cidade', 'Informe a cidade e a UF.')
        if modo == NoticiaCentral.MODO_REGIAO and not (cleaned.get('filtro_regiao') or '').strip():
            self.add_error('filtro_regiao', 'Informe a região.')
        return cleaned
