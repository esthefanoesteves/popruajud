"""Formulários dos postos de Alimentos e Roupas: recebimento de refeições (UC-13) e doação de roupas (UC-14)."""

from django import forms
from django.utils import timezone

from .models import TipoRefeicao

PECAS_COMUNS = [
    "Agasalho", "Bermuda", "Blusa", "Calça", "Calcinha", "Camiseta", "Casaco", "Cobertor",
    "Cueca", "Meia", "Sapato", "Sutiã", "Tênis", "Toalha",
]
TAMANHOS_COMUNS = ["PP", "P", "M", "G", "GG", "XG", "ÚNICO", "36", "38", "40", "42", "44", "46", "48"]


class RecebimentoForm(forms.Form):
    fornecedor = forms.CharField(max_length=150, error_messages={"required": "Informe o fornecedor."})
    tipo = forms.ChoiceField(choices=TipoRefeicao.choices, widget=forms.RadioSelect, initial=TipoRefeicao.ALMOCO)
    quantidade = forms.IntegerField(
        min_value=1, max_value=100_000,
        error_messages={"required": "Informe a quantidade.", "min_value": "A quantidade mínima é 1."},
    )
    data = forms.DateField(error_messages={"required": "Informe a data.", "invalid": "Data inválida."})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["data"].initial = timezone.localdate()


class DoacaoForm(forms.Form):
    doador = forms.CharField(max_length=150, error_messages={"required": "Informe o doador."})
    tipo_peca = forms.CharField(max_length=60, label="Tipo de peça", error_messages={"required": "Informe a peça."})
    tamanho = forms.CharField(max_length=20, error_messages={"required": "Informe o tamanho."})
    quantidade = forms.IntegerField(
        min_value=1, max_value=100_000,
        error_messages={"required": "Informe a quantidade.", "min_value": "A quantidade mínima é 1."},
    )
