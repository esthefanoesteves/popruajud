from django import forms

from entregas.regras import saldo_roupas

from .models import Instituicao, TipoServico

SEPARADOR = "||"


class AtendimentoForm(forms.Form):
    """RF-09: atendimento por instituição e tipo de serviço."""

    instituicao = forms.ModelChoiceField(
        Instituicao.objects.all(), label="Instituição", empty_label="Escolha a instituição"
    )
    tipo_servico = forms.ModelChoiceField(
        TipoServico.objects.all(), label="Serviço", empty_label="Escolha o serviço"
    )


class RoupaForm(forms.Form):
    """RF-12: a peça sai do estoque doado (RF-13) ou é digitada pelo operador."""

    peca = forms.ChoiceField(label="Peça do estoque", required=False)
    tipo_peca = forms.CharField(label="Tipo de peça", max_length=60, required=False)
    tamanho = forms.CharField(label="Tamanho", max_length=20, required=False)
    quantidade = forms.IntegerField(label="Quantidade", min_value=1, max_value=20, initial=1)

    def __init__(self, *args, mutirao, **kwargs):
        super().__init__(*args, **kwargs)
        estoque = sorted(
            (tipo, tamanho, quantidade)
            for (tipo, tamanho), quantidade in saldo_roupas(mutirao).items()
            if quantidade > 0
        )
        self.fields["peca"].choices = [("", "Outra peça: digitar abaixo")] + [
            (f"{tipo}{SEPARADOR}{tamanho}", f"{tipo} · {tamanho} ({quantidade} no estoque)")
            for tipo, tamanho, quantidade in estoque
        ]

    def clean(self):
        dados = super().clean()
        if dados.get("peca"):
            dados["tipo_peca"], dados["tamanho"] = dados["peca"].split(SEPARADOR, 1)
        elif not (dados.get("tipo_peca") and dados.get("tamanho")):
            raise forms.ValidationError("Escolha uma peça do estoque ou digite o tipo e o tamanho.")
        return dados
