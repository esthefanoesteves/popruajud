from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from mutirao import perfis

Usuario = get_user_model()


class EquipeAdmin(UserAdmin):
    """Quem entra num perfil da equipe passa a poder entrar no painel (RF-01).

    O login da equipe é o do painel, que exige "Membro da equipe". Para tirar
    alguém do mutirão, desmarque "Ativo".
    """

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        usuario = form.instance
        if not usuario.is_staff and usuario.groups.filter(name__in=perfis.TODOS).exists():
            usuario.is_staff = True
            usuario.save(update_fields=["is_staff"])
            messages.info(request, f"{usuario} foi marcado como membro da equipe e já pode entrar.")


admin.site.unregister(Usuario)
admin.site.register(Usuario, EquipeAdmin)
