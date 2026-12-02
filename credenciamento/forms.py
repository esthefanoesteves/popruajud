"""Formulário do credenciamento pelo celular (UC-06)."""

from datetime import date

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from acesso.models import Servico

from .models import Prioridade

# Em qual etapa da tela cada campo aparece, para a tela voltar à etapa do erro (E4).
ETAPA_DO_CAMPO = {
    "consentiu": "termo",
    "foto": "foto",
    "nome": "dados",
    "nome_social": "dados",
    "data_nascimento": "dados",
    "documento": "dados",
    "prioridade": "triagem",
    "servicos": "triagem",
}
ORDEM_DAS_ETAPAS = ["termo", "foto", "dados", "triagem"]


class CredenciamentoForm(forms.Form):
    consentiu = forms.TypedChoiceField(
        choices=[("sim", "Aceitou a foto"), ("nao", "Não quer foto")],
        coerce=lambda valor: valor == "sim",
        error_messages={"required": "Registre se a pessoa aceitou ou não a foto."},
    )
    foto = forms.FileField(required=False)
    # RNF-10 / RD-01: só o nome é obrigatório.
    nome = forms.CharField(max_length=150, error_messages={"required": "Informe o nome."})
    nome_social = forms.CharField(max_length=150, required=False)
    data_nascimento = forms.DateField(required=False, error_messages={"invalid": "Data inválida."})
    documento = forms.CharField(max_length=30, required=False)
    prioridade = forms.ChoiceField(choices=[("", "Nenhuma"), *Prioridade.choices], required=False)
    servicos = forms.ModelMultipleChoiceField(
        queryset=Servico.objects.none(),
        required=False,
        error_messages={"invalid_choice": "Esse serviço não é oferecido neste mutirão."},
    )
    codigo_envio = forms.CharField(max_length=64)

    def __init__(self, *args, mutirao, **kwargs):
        super().__init__(*args, **kwargs)
        # RN-06: a triagem mostra e aceita só os serviços oferecidos no mutirão.
        self.fields["servicos"].queryset = Servico.objects.oferecidos_em(mutirao)

    def clean_data_nascimento(self):
        nascimento = self.cleaned_data.get("data_nascimento")
        if nascimento and nascimento > timezone.localdate():
            raise ValidationError("A data de nascimento não pode estar no futuro.")
        if nascimento and nascimento < date(1900, 1, 1):
            raise ValidationError("Confira o ano de nascimento.")
        return nascimento

    def clean_foto(self):
        foto = self.cleaned_data.get("foto")
        if foto and foto.size > settings.FOTO_TAMANHO_MAXIMO:
            raise ValidationError("A foto passou de 5 MB. Tire outra.")
        return foto

    def clean(self):
        dados = super().clean()
        # RD-02: foto só de quem aceitou o termo.
        if dados.get("foto") and dados.get("consentiu") is False:
            self.add_error("foto", "A foto só pode ser guardada com o aceite do termo.")
        return dados

    def etapa_do_primeiro_erro(self) -> str:
        etapas = {ETAPA_DO_CAMPO.get(campo, "termo") for campo in self.errors}
        return next((etapa for etapa in ORDEM_DAS_ETAPAS if etapa in etapas), "termo")
