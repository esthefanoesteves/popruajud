from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils import timezone

from acesso.models import OfertaServico
from acesso.regras import copiar_ofertas
from auditoria.models import diferencas, registrar

from . import perfis
from .models import Mutirao, Posto


class PostoInline(admin.TabularInline):
    model = Posto
    extra = 0


def _encerrado(mutirao) -> bool:
    return mutirao is not None and mutirao.encerrado_em is not None


class OfertaInline(admin.TabularInline):
    """UC-05: serviços oferecidos no mutirão (RF-19).

    RN-03: o admin já bloqueia excluir oferta com atendimento (proteção da chave); resta desativar.
    """

    model = OfertaServico
    extra = 0
    fields = ["servico", "instituicao", "ativo"]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        campo = super().formfield_for_foreignkey(db_field, request, **kwargs)
        if db_field.name in ("servico", "instituicao"):
            campo.label_from_instance = lambda o: str(o) if o.ativo else f"{o} (desativado)"
        return campo

    # RN-07: mutirão encerrado mostra as ofertas só para leitura.
    def has_add_permission(self, request, obj=None):
        return not _encerrado(obj) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return not _encerrado(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not _encerrado(obj) and super().has_delete_permission(request, obj)


class CopiarServicosForm(forms.Form):
    origem = forms.ModelChoiceField(queryset=Mutirao.objects.none(), label="Copiar de")

    def __init__(self, *args, destino, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["origem"].queryset = Mutirao.objects.exclude(pk=destino.pk)


@admin.register(Mutirao)
class MutiraoAdmin(admin.ModelAdmin):
    list_display = ["nome", "local", "data_inicio", "data_fim", "encerrado_em"]
    inlines = [PostoInline, OfertaInline]
    readonly_fields = ["encerrado_em"]

    # UC-18: depois do encerramento, o mutirão fica só para leitura.
    def has_change_permission(self, request, obj=None):
        return not _encerrado(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not _encerrado(obj) and super().has_delete_permission(request, obj)

    # RN-08: inclusão, alteração e exclusão de ofertas vão para a auditoria.
    def save_formset(self, request, form, formset, change):
        if formset.model is not OfertaServico:
            return super().save_formset(request, form, formset, change)
        formset.save(commit=False)
        antes = OfertaServico.objects.in_bulk([obj.pk for obj, _ in formset.changed_objects])
        mutirao = str(form.instance)
        for obj in formset.deleted_objects:
            obj.delete()
            registrar(request.user, "exclusao_oferta", obj, mutirao=mutirao)
        for obj in formset.new_objects:
            obj.save()
            registrar(request.user, "inclusao_oferta", obj, mutirao=mutirao)
        for obj, campos in formset.changed_objects:
            obj.save()
            if mudancas := diferencas(antes[obj.pk], obj, campos):
                registrar(request.user, "alteracao_oferta", obj, mutirao=mutirao, mudancas=mudancas)
        formset.save_m2m()

    def save_model(self, request, obj, form, change):
        antes = Mutirao.objects.get(pk=obj.pk) if change else None
        super().save_model(request, obj, form, change)
        if not change:
            registrar(request.user, "inclusao_mutirao", obj)
        elif mudancas := diferencas(antes, obj, form.changed_data):
            registrar(request.user, "alteracao_mutirao", obj, mudancas=mudancas)

    def get_urls(self):
        return [
            path(
                "<path:object_id>/copiar-servicos/",
                self.admin_site.admin_view(self.copiar_servicos),
                name="mutirao_mutirao_copiar_servicos",
            ),
            path(
                "<path:object_id>/encerrar/",
                self.admin_site.admin_view(self.encerrar),
                name="mutirao_mutirao_encerrar",
            ),
        ] + super().get_urls()

    def copiar_servicos(self, request, object_id):
        """UC-05 A1: copia as ofertas de outro mutirão; a coordenação revisa na tela do mutirão."""
        destino = get_object_or_404(Mutirao, pk=object_id)
        if not self.has_change_permission(request, destino) or not request.user.has_perm("acesso.add_ofertaservico"):
            raise PermissionDenied
        form = CopiarServicosForm(request.POST or None, destino=destino)
        if request.method == "POST" and form.is_valid():
            origem = form.cleaned_data["origem"]
            try:
                copiadas = copiar_ofertas(origem, destino, request.user)
            except ValidationError as erro:
                self.message_user(request, erro.messages[0], messages.ERROR)
            else:
                if copiadas:
                    self.message_user(request, f"Serviços copiados de {origem}: {len(copiadas)}. Revise abaixo.")
                else:
                    self.message_user(request, f"Nenhum serviço novo para copiar de {origem}.", messages.WARNING)
            return redirect(reverse("admin:mutirao_mutirao_change", args=[destino.pk]))
        contexto = {
            **self.admin_site.each_context(request),
            "title": "Copiar serviços de outro mutirão",
            "opts": self.opts,
            "original": destino,
            "form": form,
        }
        return render(request, "admin/mutirao/mutirao/copiar_servicos.html", contexto)

    def encerrar(self, request, object_id):
        """UC-18: envia o retrato final à nuvem e fecha o mutirão para alterações.

        Os postos deixam de valer e as ofertas ficam só para leitura (RN-07). Os dados pessoais e
        faciais continuam guardados no servidor local (decisão de 21/10/2026).
        """
        mutirao = get_object_or_404(Mutirao, pk=object_id)
        if not self.has_change_permission(request, mutirao):
            raise PermissionDenied
        if request.method == "POST":
            mutirao.encerrado_em = timezone.now()
            mutirao.save(update_fields=["encerrado_em"])
            registrar(request.user, "encerramento_mutirao", mutirao)
            from painel.nuvem import enviar_retrato, nuvem_configurada

            if nuvem_configurada():
                ok, mensagem = enviar_retrato(mutirao)
                self.message_user(
                    request, f"Retrato final: {mensagem}", messages.SUCCESS if ok else messages.WARNING
                )
            self.message_user(request, f"Mutirão “{mutirao}” encerrado. Os postos não aceitam mais registros.")
            return redirect(reverse("admin:mutirao_mutirao_change", args=[mutirao.pk]))
        contexto = {
            **self.admin_site.each_context(request),
            "title": "Encerrar o mutirão",
            "opts": self.opts,
            "original": mutirao,
            "postos": mutirao.postos.filter(ativo=True).count(),
        }
        return render(request, "admin/mutirao/mutirao/encerrar.html", contexto)


@admin.register(Posto)
class PostoAdmin(admin.ModelAdmin):
    list_display = ["nome", "setor", "mutirao", "ativo"]
    list_filter = ["mutirao", "setor", "ativo"]


# ---------- UC-02: operadores e perfis ----------

Usuario = get_user_model()
admin.site.unregister(Usuario)


@admin.register(Usuario)
class OperadorAdmin(UserAdmin):
    """A coordenação cadastra operadores e escolhe o perfil (RF-01). Só o superusuário mexe em
    superusuários e em permissões avulsas: a coordenação não consegue se dar mais poderes."""

    list_display = ["username", "first_name", "last_name", "perfis", "is_active", "is_staff"]
    list_filter = ["groups", "is_active", "is_staff"]

    @admin.display(description="perfis")
    def perfis(self, obj):
        return ", ".join(obj.groups.values_list("name", flat=True)) or "—"

    def get_queryset(self, request):
        consulta = super().get_queryset(request)
        if not request.user.is_superuser:
            consulta = consulta.filter(is_superuser=False)
        return consulta

    def get_fieldsets(self, request, obj=None):
        if request.user.is_superuser or obj is None:
            return super().get_fieldsets(request, obj)
        return [
            (None, {"fields": ["username", "password"]}),
            ("Dados", {"fields": ["first_name", "last_name", "email"]}),
            ("Perfil", {
                "fields": ["is_active", "is_staff", "groups"],
                "description": "Coordenação usa o painel administrativo (marque “membro da equipe”). "
                               "Credenciador e operador de posto usam só as telas do celular.",
            }),
        ]

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "groups" and not request.user.is_superuser:
            kwargs["queryset"] = Group.objects.filter(name__in=perfis.TODOS)
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        registrar(
            request.user, "alteracao_operador" if change else "inclusao_operador", obj.username,
            campos=sorted(form.changed_data),
        )

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if "groups" in form.changed_data:
            registrar(
                request.user, "perfis_operador", form.instance.username,
                perfis=list(form.instance.groups.values_list("name", flat=True)),
            )
