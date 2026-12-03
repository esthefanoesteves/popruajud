from django import forms
from django.utils import timezone

from acesso.models import TipoServico
from mutirao.models import Mutirao

from .models import UF, Pessoa, Prioridade

TAMANHO_MAXIMO_FOTO = 12 * 1024 * 1024


class CredenciamentoForm(forms.ModelForm):
    """RF-03, RF-05 a RF-07. Obrigatórios: o nome e a foto do rosto."""

    foto = forms.FileField(label="Foto do rosto", error_messages={"required": "Tire a foto do rosto da pessoa."})
    aceitar_parecida = forms.BooleanField(
        label="Conferi os documentos: é outra pessoa, pode credenciar.", required=False
    )

    class Meta:
        model = Pessoa
        fields = [
            "mutirao", "nome", "nome_social", "apelido", "data_nascimento", "documento",
            "nome_mae", "nome_pai", "cidade_nascimento", "uf_nascimento",
            "prioridade", "servicos_desejados",
        ]
        labels = {
            "mutirao": "Mutirão",
            "nome": "Nome",
            "nome_social": "Nome social",
            "apelido": "Apelido",
            "data_nascimento": "Data de nascimento",
            "documento": "Documento",
            "nome_mae": "Nome da mãe",
            "nome_pai": "Nome do pai",
            "cidade_nascimento": "Cidade onde nasceu",
            "uf_nascimento": "Estado onde nasceu",
            "prioridade": "Atendimento prioritário",
            "servicos_desejados": "Serviços que a pessoa procura",
        }
        help_texts = {
            "nome_social": "Se a pessoa usa outro nome, ele aparece nas telas e na credencial.",
            "apelido": "Como a pessoa é conhecida.",
            "data_nascimento": "Só se a pessoa souber.",
            "documento": "Só se a pessoa tiver: RG, CPF ou outro.",
            "cidade_nascimento": "Se nasceu fora do Brasil, escreva a cidade e o país.",
        }
        widgets = {
            "nome": forms.TextInput(attrs={"autocomplete": "off", "autofocus": True}),
            "nome_social": forms.TextInput(attrs={"autocomplete": "off"}),
            "apelido": forms.TextInput(attrs={"autocomplete": "off"}),
            "documento": forms.TextInput(attrs={"autocomplete": "off"}),
            "nome_mae": forms.TextInput(attrs={"autocomplete": "off"}),
            "nome_pai": forms.TextInput(attrs={"autocomplete": "off"}),
            "cidade_nascimento": forms.TextInput(attrs={"autocomplete": "off"}),
            "data_nascimento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "prioridade": forms.RadioSelect,
            "servicos_desejados": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        abertos = Mutirao.objects.abertos().order_by("data_inicio")
        campo = self.fields["mutirao"]
        campo.queryset = abertos
        campo.empty_label = None
        if len(abertos) == 1:
            campo.initial = abertos[0].pk
            campo.widget = forms.HiddenInput()
        self.fields["prioridade"].choices = [("", "Nenhuma"), *Prioridade.choices]
        self.fields["uf_nascimento"].choices = [("", "Não sabe"), *UF.choices]
        self.fields["servicos_desejados"].queryset = TipoServico.objects.all()

    def clean_data_nascimento(self):
        data = self.cleaned_data.get("data_nascimento")
        if data and data > timezone.localdate():
            raise forms.ValidationError("A data de nascimento não pode ser no futuro.")
        return data

    def clean_foto(self):
        foto = self.cleaned_data.get("foto")
        if foto and foto.size > TAMANHO_MAXIMO_FOTO:
            raise forms.ValidationError("A foto passou de 12 MB. Tire outra.")
        return foto
