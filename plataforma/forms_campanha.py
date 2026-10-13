from django import forms
from django.utils import timezone

from noticias.image_utils import validate_image_file
from plataforma.models_campanha import CampanhaLocal, PreferenciaAnuncio


class CampanhaLocalForm(forms.ModelForm):
    class Meta:
        model = CampanhaLocal
        fields = ['anunciante', 'titulo', 'posicao', 'inicio', 'fim', 'url_destino', 'imagem']
        widgets = {
            'anunciante': forms.TextInput(attrs={'class': 'form-control'}),
            'titulo': forms.TextInput(attrs={'class': 'form-control'}),
            'posicao': forms.Select(attrs={'class': 'form-select'}),
            'inicio': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'fim': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'url_destino': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://'}),
            'imagem': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/jpeg,image/png,image/webp,image/gif'}),
        }

    def clean_imagem(self):
        return validate_image_file(self.cleaned_data.get('imagem'))

    def clean(self):
        cleaned = super().clean()
        inicio = cleaned.get('inicio')
        fim = cleaned.get('fim')
        if inicio and fim and fim < inicio:
            self.add_error('fim', 'A data final não pode ser anterior à inicial.')
        if inicio and inicio < timezone.localdate():
            self.add_error('inicio', 'Use uma data de hoje ou futura.')
        return cleaned


class PreferenciaAnuncioForm(forms.ModelForm):
    class Meta:
        model = PreferenciaAnuncio
        fields = ['top', 'sidebar', 'article', 'feed', 'mobile', 'rodape']
