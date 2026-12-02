from django import forms
from django.utils import timezone

from acesso.models import TipoServico
from mutirao.models import Mutirao

from .models import Pessoa, Prioridade

TAMANHO_MAXIMO_FOTO = 12 * 1024 * 1024


class CredenciamentoForm(forms.ModelForm):
    """RF-03 a RF-07. RNF-10: só o nome é obrigatório."""

    consentimento = forms.TypedChoiceField(
        label="A pessoa aceita tirar a foto para o reconhecimento facial?",
        choices=[("sim", "Sim, aceita a foto"), ("nao", "Não aceita")],
        coerce=lambda valor: valor == "sim",
        widget=forms.RadioSelect,
        help_text="Explique que a foto serve só para reconhecer a pessoa nos postos deste mutirão "
        "e que ela é apagada quando o mutirão termina. Sem foto, ela entra pelo QR da credencial.",
    )
    foto = forms.FileField(label="Foto do rosto", required=False)
    aceitar_parecida = forms.BooleanField(
        label="Conferi os documentos: é outra pessoa, pode credenciar.", required=False
    )

    class Meta:
        model = Pessoa
        fields = [
            "mutirao", "nome", "nome_social", "data_nascimento", "documento",
            "prioridade", "servicos_desejados",
        ]
        labels = {
            "mutirao": "Mutirão",
            "nome": "Nome",
            "nome_social": "Nome social",
            "data_nascimento": "Data de nascimento",
            "documento": "Documento",
            "prioridade": "Atendimento prioritário",
            "servicos_desejados": "Serviços que a pessoa procura",
        }
        help_texts = {
            "nome_social": "Se a pessoa usa outro nome, ele aparece nas telas e na credencial.",
            "data_nascimento": "Só se a pessoa souber.",
            "documento": "Só se a pessoa tiver: RG, CPF ou outro.",
        }
        widgets = {
            "nome": forms.TextInput(attrs={"autocomplete": "off", "autofocus": True}),
            "nome_social": forms.TextInput(attrs={"autocomplete": "off"}),
            "documento": forms.TextInput(attrs={"autocomplete": "off"}),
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

    def clean(self):
        dados = super().clean()
        if dados.get("consentimento") is True and not dados.get("foto"):
            self.add_error("foto", "Tire a foto do rosto ou marque que a pessoa não aceita.")
        return dados
