from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.text import slugify

from noticias.image_utils import (
    MAX_GALLERY_PHOTOS,
    validate_gallery_files,
    validate_image_file,
    validate_video_file,
)
from noticias.models import Anuncio, Categoria, Noticia
from plataforma.models import Membership, Plano, Portal
from plataforma.slugs import SLUGS_RESERVADOS, slug_disponivel
from plataforma.validacao_nome import MENSAGEM_NOME_INVALIDO, nome_portal_valido

User = get_user_model()

UFS = (
    'AC', 'AL', 'AP', 'AM', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MT', 'MS',
    'MG', 'PA', 'PB', 'PR', 'PE', 'PI', 'RJ', 'RN', 'RS', 'RO', 'RR', 'SC',
    'SP', 'SE', 'TO',
)


def nome_sugerido_portal(cidade):
    cidade = (cidade or '').strip()
    if not cidade:
        return ''
    return f'Notícias de {cidade}'[:120]


class NoticiaForm(forms.ModelForm):
    class Meta:
        model = Noticia
        fields = [
            'titulo', 'resumo', 'conteudo', 'categoria', 'autor',
            'imagem', 'video', 'publicada', 'destaque', 'urgente', 'exclusivo_assinantes',
            'fonte_nome', 'fonte_url',
        ]
        widgets = {
            'titulo': forms.TextInput(attrs={'class': 'form-control cms-title', 'placeholder': 'Título da matéria'}),
            'resumo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Resumo para listagens e redes'}),
            'conteudo': forms.Textarea(attrs={'class': 'form-control cms-body', 'rows': 16, 'placeholder': 'Escreva a matéria…'}),
            'categoria': forms.Select(attrs={'class': 'form-select'}),
            'autor': forms.TextInput(attrs={'class': 'form-control'}),
            'imagem': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'video': forms.FileInput(attrs={'class': 'form-control', 'accept': 'video/*'}),
            'destaque': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'urgente': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'publicada': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'fonte_nome': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex.: Agência Brasil'}),
            'fonte_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://'}),
            'exclusivo_assinantes': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, portal=None, extra_files=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.portal = portal
        self.extra_files = extra_files or []
        if portal is not None:
            self.fields['categoria'].queryset = Categoria.all_objects.filter(portal=portal)
        else:
            self.fields['categoria'].queryset = Categoria.objects.none()

    def clean_categoria(self):
        categoria = self.cleaned_data.get('categoria')
        if categoria and self.portal and categoria.portal_id != self.portal.pk:
            raise forms.ValidationError('Categoria inválida para este portal.')
        return categoria

    def clean_publicada(self):
        # Checkbox desmarcado não é enviado. Só vale quando veio da tela que tem o campo
        # (marcador "publicada_campo"); envios antigos ou integrações mantêm o padrão: publicada.
        if self.is_bound and 'publicada_campo' not in self.data:
            return self.instance.publicada if self.instance.pk else True
        return self.cleaned_data.get('publicada')

    def clean_imagem(self):
        return validate_image_file(self.cleaned_data.get('imagem'))

    def clean_video(self):
        return validate_video_file(self.cleaned_data.get('video'))

    def clean(self):
        cleaned = super().clean()
        try:
            validate_gallery_files(self.extra_files)
        except DjangoValidationError as exc:
            self.add_error(None, exc)
        extras = len(self.extra_files)
        capa = 1 if cleaned.get('imagem') or (self.instance.pk and self.instance.imagem) else 0
        atuais = self.instance.fotos.count() if self.instance.pk else 0
        if capa + atuais + extras > MAX_GALLERY_PHOTOS:
            self.add_error(
                None,
                f'Envie no máximo {MAX_GALLERY_PHOTOS} fotos (capa + galeria).',
            )
        return cleaned


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ['nome', 'slug']
        widgets = {
            'nome': forms.TextInput(attrs={'class': 'form-control'}),
            'slug': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'gerado automaticamente se vazio'}),
        }


class AnuncioForm(forms.ModelForm):
    class Meta:
        model = Anuncio
        fields = ['slot', 'titulo_interno', 'ativo', 'codigo_html', 'imagem', 'link']
        widgets = {
            'slot': forms.Select(attrs={'class': 'form-select'}),
            'titulo_interno': forms.TextInput(attrs={'class': 'form-control'}),
            'ativo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'codigo_html': forms.Textarea(attrs={'class': 'form-control', 'rows': 5}),
            'imagem': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'link': forms.URLInput(attrs={'class': 'form-control'}),
        }

    def clean_imagem(self):
        return validate_image_file(self.cleaned_data.get('imagem'))


class AparenciaForm(forms.ModelForm):
    class Meta:
        model = Portal
        fields = [
            'nome', 'cidade', 'estado', 'regiao', 'slogan', 'tagline', 'descricao',
            'logo', 'favicon', 'imagem_compartilhamento',
            'cor_primaria', 'cor_secundaria', 'cor_destaque',
            'email', 'telefone', 'whatsapp', 'endereco',
            'facebook', 'instagram', 'youtube', 'twitter', 'tiktok',
            'texto_rodape', 'tema', 'faixa_noticias',
        ]
        widgets = {
            'tema': forms.RadioSelect,
            'faixa_noticias': forms.CheckboxInput(attrs={'class': 'form-check-input', 'role': 'switch'}),
            'nome': forms.TextInput(attrs={'class': 'form-control'}),
            'cidade': forms.TextInput(attrs={'class': 'form-control'}),
            'estado': forms.TextInput(attrs={'class': 'form-control'}),
            'regiao': forms.TextInput(attrs={'class': 'form-control'}),
            'slogan': forms.TextInput(attrs={'class': 'form-control'}),
            'tagline': forms.TextInput(attrs={'class': 'form-control'}),
            'descricao': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'logo': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'favicon': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'imagem_compartilhamento': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'cor_primaria': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
            'cor_secundaria': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
            'cor_destaque': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'telefone': forms.TextInput(attrs={'class': 'form-control'}),
            'whatsapp': forms.TextInput(attrs={'class': 'form-control'}),
            'endereco': forms.TextInput(attrs={'class': 'form-control'}),
            'facebook': forms.URLInput(attrs={'class': 'form-control'}),
            'instagram': forms.URLInput(attrs={'class': 'form-control'}),
            'youtube': forms.URLInput(attrs={'class': 'form-control'}),
            'twitter': forms.URLInput(attrs={'class': 'form-control'}),
            'tiktok': forms.URLInput(attrs={'class': 'form-control'}),
            'texto_rodape': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
        # Só apresentação: rótulos com acento e ajuda. Campos e validação não mudam.
        labels = {
            'nome': 'Nome do portal',
            'cidade': 'Cidade',
            'estado': 'UF',
            'regiao': 'Região',
            'slogan': 'Slogan',
            'tagline': 'Frase de apoio',
            'descricao': 'Descrição',
            'logo': 'Logo',
            'favicon': 'Ícone da aba (favicon)',
            'imagem_compartilhamento': 'Imagem de compartilhamento',
            'cor_primaria': 'Cor principal',
            'cor_secundaria': 'Cor secundária',
            'cor_destaque': 'Cor de destaque',
            'email': 'E-mail de contato',
            'telefone': 'Telefone',
            'whatsapp': 'WhatsApp',
            'endereco': 'Endereço',
            'facebook': 'Facebook',
            'instagram': 'Instagram',
            'youtube': 'YouTube',
            'twitter': 'X (Twitter)',
            'tiktok': 'TikTok',
            'texto_rodape': 'Texto do rodapé',
        }
        help_texts = {
            'nome': 'Aparece no topo do site, na aba do navegador e nos resultados de busca.',
            'slogan': 'Frase curta exibida junto ao nome do portal.',
            'descricao': 'Resumo do portal para buscadores e redes sociais.',
            'logo': 'PNG ou SVG com fundo transparente funciona melhor.',
            'favicon': 'Imagem quadrada, de preferência 512 × 512 px.',
            'imagem_compartilhamento': 'Usada quando um link do portal é compartilhado. Ideal: 1200 × 630 px.',
            'cor_primaria': 'Botões, links e destaques do site.',
            'cor_secundaria': 'Topo, rodapé e fundos escuros.',
            'cor_destaque': 'Selos e chamadas de atenção.',
            'texto_rodape': 'Ex.: expediente, CNPJ ou aviso legal.',
        }

    _PLACEHOLDERS = {
        'nome': 'Ex.: Notícias de Ji-Paraná',
        'cidade': 'Ex.: Ji-Paraná',
        'estado': 'Ex.: RO',
        'regiao': 'Ex.: Norte',
        'slogan': 'Ex.: Informação que move a cidade',
        'tagline': 'Ex.: Desde 2020 com você',
        'email': 'contato@seuportal.com.br',
        'telefone': '(00) 0000-0000',
        'whatsapp': '(00) 00000-0000',
        'endereco': 'Rua, número, bairro',
        'facebook': 'https://facebook.com/seuportal',
        'instagram': 'https://instagram.com/seuportal',
        'youtube': 'https://youtube.com/@seuportal',
        'twitter': 'https://x.com/seuportal',
        'tiktok': 'https://tiktok.com/@seuportal',
    }

    def __init__(self, *args, **kwargs):
        from plataforma.temas import TEMAS
        super().__init__(*args, **kwargs)
        for nome, texto in self._PLACEHOLDERS.items():
            if nome in self.fields:
                self.fields[nome].widget.attrs.setdefault('placeholder', texto)
        self.fields['tema'] = forms.ChoiceField(
            label='Layout do site',
            required=False,
            choices=[(t.codigo, t.nome) for t in TEMAS],
            widget=forms.RadioSelect,
            initial=getattr(self.instance, 'tema', '') or 'classico',
        )

    def clean_tema(self):
        from plataforma.temas import PADRAO, pode_usar_tema, tema_valido
        valor = self.cleaned_data.get('tema') or getattr(self.instance, 'tema', '') or PADRAO
        valor = tema_valido(valor)
        if not pode_usar_tema(self.instance, valor):
            raise forms.ValidationError('Este layout faz parte dos temas premium. Faça upgrade para usá-lo.')
        return valor

    def clean_logo(self):
        return validate_image_file(self.cleaned_data.get('logo'))

    def clean_favicon(self):
        from noticias.image_utils import validate_favicon_file
        return validate_favicon_file(self.cleaned_data.get('favicon'))

    def clean_imagem_compartilhamento(self):
        return validate_image_file(self.cleaned_data.get('imagem_compartilhamento'))


class SeoForm(forms.ModelForm):
    class Meta:
        model = Portal
        fields = ['seo_title', 'seo_description', 'imagem_compartilhamento', 'adsense_client_id']
        widgets = {
            'seo_title': forms.TextInput(attrs={'class': 'form-control', 'maxlength': 70}),
            'seo_description': forms.TextInput(attrs={'class': 'form-control', 'maxlength': 180}),
            'imagem_compartilhamento': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'adsense_client_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ca-pub-…'}),
        }

    def clean_imagem_compartilhamento(self):
        return validate_image_file(self.cleaned_data.get('imagem_compartilhamento'))


class ConfigForm(forms.ModelForm):
    class Meta:
        model = Portal
        fields = ['endereco', 'latitude', 'longitude', 'telefone', 'whatsapp', 'email']
        widgets = {
            'endereco': forms.TextInput(attrs={'class': 'form-control'}),
            'latitude': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any'}),
            'longitude': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any'}),
            'telefone': forms.TextInput(attrs={'class': 'form-control'}),
            'whatsapp': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
        }


class PlanoMasterForm(forms.ModelForm):
    """Edição de plano no Master, com os recursos como caixas de seleção."""

    recursos_habilitados = forms.MultipleChoiceField(
        label='Recursos incluídos neste plano',
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text='O que o plano libera no painel e no site do cliente. Planos inferiores não acessam o que não estiver marcado.',
    )

    class Meta:
        model = Plano
        fields = [
            'nome', 'descricao', 'recursos', 'preco_mensal', 'ativo', 'ordem',
            'max_storage_mb', 'max_usuarios', 'max_noticias_mes', 'recursos_habilitados',
            'kiwify_product_id', 'kiwify_plan_id', 'checkout_url', 'exibir_na_vitrine',
        ]
        labels = {
            'recursos': 'Texto de vitrine (um item por linha)',
            'max_storage_mb': 'Armazenamento (MB)',
            'max_usuarios': 'Pessoas na equipe',
            'max_noticias_mes': 'Notícias por mês (vazio = ilimitado)',
        }

    def __init__(self, *args, **kwargs):
        from plataforma.recursos import CATALOGO
        super().__init__(*args, **kwargs)
        self.fields['recursos_habilitados'].choices = [(r.codigo, f'{r.nome} — {r.descricao}') for r in CATALOGO]
        for nome, campo in self.fields.items():
            if nome == 'recursos_habilitados':
                continue
            if isinstance(campo.widget, forms.CheckboxInput):
                campo.widget.attrs.setdefault('class', 'form-check-input')
            else:
                campo.widget.attrs.setdefault('class', 'form-control')

    def clean_recursos_habilitados(self):
        from plataforma.recursos import recursos_validos
        return recursos_validos(self.cleaned_data.get('recursos_habilitados'))


class EquipeForm(forms.Form):
    username = forms.CharField(widget=forms.TextInput(attrs={'class': 'form-control'}))
    email = forms.EmailField(required=False, widget=forms.EmailInput(attrs={'class': 'form-control'}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    papel = forms.ChoiceField(
        choices=Membership.PAPEL_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, papeis=None, **kwargs):
        """`papeis`: papéis que o plano do portal permite. None = todos."""
        super().__init__(*args, **kwargs)
        if papeis is not None:
            self.fields['papel'].choices = [
                (valor, rotulo) for valor, rotulo in Membership.PAPEL_CHOICES if valor in papeis
            ]
            if len(papeis) == 1:
                self.fields['papel'].help_text = (
                    'Editor, autor e moderador fazem parte da equipe editorial, disponível em planos superiores.'
                )

    def clean_username(self):
        username = self.cleaned_data['username']
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError('Este usuário já existe. Use outro nome ou convide pelo admin.')
        return username

    def clean_password(self):
        password = self.cleaned_data['password']
        validate_password(password)
        return password

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('papel') not in dict(self.fields['papel'].choices):
            self.add_error('papel', 'Papel inválido para o plano deste portal.')
        return cleaned


class PortalOnboardingForm(forms.Form):
    nome = forms.CharField(
        label='Nome do portal',
        max_length=120,
        widget=forms.TextInput(attrs={
            'class': 'form-control form-control-lg',
            'placeholder': 'Ex.: Notícias de Campinas',
            'autocomplete': 'organization',
        }),
    )
    slug = forms.CharField(
        label='Subdomínio',
        max_length=50,
        help_text='Somente letras, números e hífens. Este será o endereço público do portal.',
        widget=forms.TextInput(attrs={
            'class': 'form-control form-control-lg',
            'placeholder': 'noticias-campinas',
            'autocomplete': 'off',
            'spellcheck': 'false',
        }),
    )

    def __init__(self, *args, portal=None, exigir_local=False, **kwargs):
        self.portal = portal
        self.exigir_local = exigir_local
        super().__init__(*args, **kwargs)
        if not exigir_local:
            return
        self.fields['cidade'] = forms.CharField(
            label='Cidade',
            max_length=80,
            widget=forms.TextInput(attrs={'class': 'form-control form-control-lg'}),
        )
        self.fields['estado'] = forms.ChoiceField(
            label='UF',
            choices=[('', 'Selecione a UF')] + [(uf, uf) for uf in UFS],
            widget=forms.Select(attrs={'class': 'form-select form-select-lg'}),
        )
        self.fields['confirmar_local'] = forms.BooleanField(
            label='Confirmo a cidade e a UF deste portal',
            required=True,
        )

    def clean(self):
        cleaned = super().clean()
        if not self.exigir_local:
            return cleaned
        if not cleaned.get('confirmar_local'):
            self.add_error('confirmar_local', 'Confirme a cidade e a UF antes de continuar.')
        cidade = (cleaned.get('cidade') or '').strip()
        if cidade and not (cleaned.get('nome') or '').strip():
            cleaned['nome'] = nome_sugerido_portal(cidade)
        elif self.exigir_local and not (cleaned.get('nome') or '').strip():
            self.add_error('nome', 'Informe o nome do portal.')
        return cleaned

    def clean_nome(self):
        nome = (self.cleaned_data.get('nome') or '').strip()
        if not nome and self.exigir_local:
            return ''
        if not nome:
            raise forms.ValidationError('Informe o nome do portal.')
        return nome

    def clean_slug(self):
        bruto = (self.cleaned_data.get('slug') or '').strip()
        slug = slugify(bruto)[:50].strip('-')
        if not slug:
            raise forms.ValidationError('Informe um subdomínio válido.')
        ignore_pk = self.portal.pk if self.portal is not None else None
        if slug in SLUGS_RESERVADOS:
            raise forms.ValidationError('Este subdomínio não está disponível.')
        if not slug_disponivel(slug, ignore_pk=ignore_pk):
            raise forms.ValidationError('Este subdomínio já está em uso. Escolha outro.')
        return slug


class CadastroPortalForm(forms.Form):
    """Entrada gratuita em /app/comecar/ no host da plataforma."""

    nome_pessoa = forms.CharField(
        label='Seu nome', max_length=80,
        widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'name'}),
    )
    email = forms.EmailField(
        label='E-mail',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'email'}),
    )
    senha = forms.CharField(
        label='Senha', required=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}),
    )
    nome = forms.CharField(
        label='Nome do portal', max_length=120, required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex.: Notícias de Campinas'}),
    )
    slug = forms.CharField(
        label='Subdomínio', max_length=50, required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'noticias-campinas'}),
    )
    cidade = forms.CharField(
        label='Cidade', max_length=80, required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    estado = forms.ChoiceField(
        label='UF',
        required=False,
        choices=[('', 'Selecione a UF')] + [(uf, uf) for uf in UFS],
        widget=forms.Select(attrs={'class': 'form-control'}),
    )
    confirmar_local = forms.BooleanField(
        label='Confirmo a cidade e a UF',
        required=False,
    )
    plano = forms.ChoiceField(
        label='Plano',
        widget=forms.RadioSelect,
        error_messages={
            'invalid_choice': 'Este plano não está disponível no cadastro. Escolha um dos planos da página.',
        },
    )

    def __init__(self, *args, usuario=None, **kwargs):
        self.usuario = usuario if getattr(usuario, 'is_authenticated', False) else None
        super().__init__(*args, **kwargs)
        # Só o que está na vitrine. Plano oculto (ex.: gratuito fora da oferta
        # pública) não pode ser escolhido aqui, mas segue valendo para quem já tem.
        planos = list(
            Plano.objects.filter(ativo=True, exibir_na_vitrine=True)
            .exclude(codigo='inicial')
            .order_by('ordem', 'preco_mensal', 'nome')
        )
        self.planos = {p.codigo: p for p in planos}
        self.fields['plano'].choices = [(p.codigo, p.nome) for p in planos]
        if self.usuario:
            self.fields['nome_pessoa'].initial = self.usuario.get_full_name() or self.usuario.username
            self.fields['email'].initial = self.usuario.email
            self.fields['senha'].required = False
        gratuito = next((p.codigo for p in planos if p.e_gratuito), '')
        if gratuito and not self.initial.get('plano'):
            self.fields['plano'].initial = gratuito

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if self.usuario and (self.usuario.email or '').lower() != email:
            raise forms.ValidationError('Use o e-mail da conta em que você entrou.')
        if self.usuario is None and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Este e-mail já tem conta. Entre para criar o portal.')
        return email

    def clean_slug(self):
        bruto = (self.cleaned_data.get('slug') or '').strip()
        if not bruto:
            return ''
        slug = slugify(bruto)[:50].strip('-')
        if not slug or slug in SLUGS_RESERVADOS or not slug_disponivel(slug):
            raise forms.ValidationError('Este subdomínio não está disponível.')
        return slug

    def clean(self):
        cleaned = super().clean()
        plano = self.planos.get(cleaned.get('plano') or '')
        self.plano_escolhido = plano
        if plano is None:
            self.add_error('plano', 'Escolha um plano.')
            return cleaned
        if not plano.e_gratuito:
            return cleaned
        if not cleaned.get('slug'):
            self.add_error('slug', 'Informe o subdomínio do portal.')
        cidade = (cleaned.get('cidade') or '').strip()
        if not cidade:
            self.add_error('cidade', 'Informe a cidade.')
        if not (cleaned.get('estado') or '').strip():
            self.add_error('estado', 'Informe a UF.')
        if not cleaned.get('confirmar_local'):
            self.add_error('confirmar_local', 'Confirme a cidade e a UF antes de criar o portal.')
        nome = (cleaned.get('nome') or '').strip()
        if not nome and cidade:
            nome = nome_sugerido_portal(cidade)
        if not nome_portal_valido(nome):
            self.add_error('nome', MENSAGEM_NOME_INVALIDO)
        else:
            cleaned['nome'] = nome
        if self.usuario is None:
            senha = cleaned.get('senha') or ''
            if not senha:
                self.add_error('senha', 'Crie uma senha para entrar no painel.')
            else:
                try:
                    validate_password(senha)
                except DjangoValidationError as exc:
                    self.add_error('senha', exc)
        return cleaned
