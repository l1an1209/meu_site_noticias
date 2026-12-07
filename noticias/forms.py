from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError as DjangoValidationError
from .image_utils import (
    MAX_GALLERY_PHOTOS,
    validate_gallery_files,
    validate_image_file,
    validate_video_file,
)
from .models import Categoria, Comentario, Contribuicao, Perfil


class ContribuicaoForm(forms.ModelForm):
    class Meta:
        model = Contribuicao
        fields = [
            'titulo', 'conteudo', 'nome', 'email', 'telefone',
            'tipo', 'categoria', 'imagem', 'video',
        ]
        labels = {
            'titulo': 'Título da notícia ou promoção',
            'conteudo': 'Descreva com detalhes',
            'nome': 'Seu nome ou nome da loja',
            'email': 'E-mail para contato',
            'telefone': 'WhatsApp (opcional)',
            'tipo': 'Você é',
            'categoria': 'Categoria',
            'imagem': 'Foto principal (opcional)',
            'video': 'Vídeo (opcional)',
        }
        widgets = {
            'titulo': forms.TextInput(attrs={
                'class': 'form-control form-control-lg',
                'placeholder': 'Ex.: Promoção na loja X, evento no bairro Y...',
            }),
            'conteudo': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 8,
                'placeholder': 'Conte o que está acontecendo na sua cidade...',
            }),
            'nome': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Nome completo ou razão social',
            }),
            'email': forms.EmailInput(attrs={
                'class': 'form-control',
                'placeholder': 'seu@email.com',
            }),
            'telefone': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '(00) 00000-0000',
            }),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'categoria': forms.Select(attrs={'class': 'form-select'}),
            'imagem': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'video': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': 'video/mp4,video/webm,video/quicktime',
            }),
        }

    def __init__(self, *args, extra_files=None, cidade='', portal=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.extra_files = extra_files or []
        self.portal = portal
        self.fields['categoria'].required = True
        self.fields['categoria'].empty_label = 'Escolha a categoria'
        if portal is not None:
            self.fields['categoria'].queryset = Categoria.all_objects.filter(portal=portal)
        else:
            self.fields['categoria'].queryset = Categoria.objects.none()
        if cidade:
            self.fields['conteudo'].widget.attrs['placeholder'] = (
                f'Conte o que está acontecendo em {cidade}...'
            )

    def clean_categoria(self):
        categoria = self.cleaned_data.get('categoria')
        if categoria and self.portal and categoria.portal_id != self.portal.pk:
            raise forms.ValidationError('Categoria inválida para este portal.')
        return categoria

    def clean_imagem(self):
        return validate_image_file(self.cleaned_data.get('imagem'))

    def clean(self):
        cleaned = super().clean()
        try:
            validate_gallery_files(self.extra_files)
        except DjangoValidationError as exc:
            self.add_error(None, exc)
        total = len(self.extra_files) + (1 if cleaned.get('imagem') else 0)
        if total > MAX_GALLERY_PHOTOS:
            self.add_error(
                None,
                f'Envie no máximo {MAX_GALLERY_PHOTOS} fotos (principal + galeria).',
            )
        return cleaned

    def clean_video(self):
        return validate_video_file(self.cleaned_data.get('video'))


class CadastroForm(UserCreationForm):
    email = forms.EmailField(required=True, widget=forms.EmailInput(attrs={
        'class': 'form-control form-control-lg',
        'placeholder': 'seu@email.com',
        'autocomplete': 'email',
    }))
    tipo_conta = forms.ChoiceField(
        choices=Perfil.TIPO_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select form-select-lg'}),
        label='Tipo de conta',
    )
    telefone = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '(00) 00000-0000',
        }),
    )

    class Meta:
        model = User
        fields = ('username', 'email', 'password1', 'password2')
        widgets = {
            'username': forms.TextInput(attrs={
                'class': 'form-control form-control-lg',
                'placeholder': 'Nome de usuário',
                'autocomplete': 'username',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].label = 'E-mail'
        self.fields['username'].label = 'Nome de usuário'
        self.fields['password1'].widget.attrs.update({
            'class': 'form-control form-control-lg',
            'autocomplete': 'new-password',
        })
        self.fields['password2'].widget.attrs.update({
            'class': 'form-control form-control-lg',
            'autocomplete': 'new-password',
        })

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
            Perfil.objects.update_or_create(
                usuario=user,
                defaults={
                    'tipo_conta': self.cleaned_data['tipo_conta'],
                    'telefone': self.cleaned_data.get('telefone', ''),
                },
            )
        return user


class LoginForm(AuthenticationForm):
    def clean_username(self):
        valor = (self.cleaned_data.get('username') or '').strip()
        if '@' in valor and not User.objects.filter(username=valor).exists():
            # Só troca quando o e-mail pertence a uma única conta.
            nomes = list(User.objects.filter(email__iexact=valor).values_list('username', flat=True)[:2])
            if len(nomes) == 1:
                return nomes[0]
        return valor

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Aceita e-mail ou nome de usuário (ver clean_username).
        self.fields['username'].label = 'E-mail ou nome de usuário'
        self.fields['username'].widget.attrs.update({
            'class': 'form-control form-control-lg',
            'placeholder': 'Seu e-mail ou usuário',
            'autocomplete': 'username',
            'autocapitalize': 'none',
            'spellcheck': 'false',
        })
        self.fields['password'].widget.attrs.update({
            'class': 'form-control form-control-lg',
            'placeholder': 'Senha',
            'autocomplete': 'current-password',
        })


class ComentarioForm(forms.ModelForm):
    """Comentário público: visitante informa o nome; quem tem conta usa o usuário."""

    # Campo-armadilha (invisível): robôs preenchem, pessoas não.
    website = forms.CharField(
        required=False, label='',
        widget=forms.TextInput(attrs={'tabindex': '-1', 'autocomplete': 'off'}),
    )
    tempo = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Comentario
        fields = ['nome_visitante', 'texto']
        widgets = {
            'nome_visitante': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Seu nome',
                'maxlength': '60',
                'autocomplete': 'name',
            }),
            'texto': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Escreva seu comentário...',
                'maxlength': '1000',
            }),
        }
        labels = {'texto': '', 'nome_visitante': ''}

    def __init__(self, *args, autenticado=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.autenticado = autenticado
        if autenticado:
            del self.fields['nome_visitante']
        else:
            self.fields['nome_visitante'].required = True
        if not self.is_bound:
            from .services.engajamento import gerar_marca_tempo
            self.initial['tempo'] = gerar_marca_tempo()

    def clean_nome_visitante(self):
        from .services.engajamento import tem_link
        nome = ' '.join((self.cleaned_data.get('nome_visitante') or '').split())
        if len(nome) < 2:
            raise forms.ValidationError('Informe seu nome.')
        if tem_link(nome):
            raise forms.ValidationError('Use apenas o seu nome.')
        return nome

    def clean_texto(self):
        texto = (self.cleaned_data.get('texto') or '').strip()
        if len(texto) < 3:
            raise forms.ValidationError('Escreva um comentário um pouco maior.')
        return texto


class RecuperarSenhaForm(PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].label = 'E-mail da conta'
        self.fields['email'].widget.attrs.update({
            'placeholder': 'voce@exemplo.com.br',
            'autocomplete': 'email',
            'autofocus': True,
        })

    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        from django.template import loader

        from plataforma.models import Cliente, EmailLog
        from plataforma.services.email import enviar_email

        assunto = ''.join(loader.render_to_string(subject_template_name, context).splitlines())
        corpo = loader.render_to_string(email_template_name, context)
        html = None
        if html_email_template_name:
            html = loader.render_to_string(html_email_template_name, context)
        cliente = Cliente.objects.filter(email__iexact=to_email).first()
        usuario = User.objects.filter(email__iexact=to_email).first()
        enviar_email(
            to_email,
            assunto,
            corpo,
            html=html,
            tipo=EmailLog.TIPO_RECUPERACAO,
            cliente=cliente,
            usuario=usuario,
        )
