from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from . import models

@admin.register(models.Utilisateur)
class UtilisateurAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('École et rôle', {'fields': ('ecole', 'role', 'telephone')}),
    )
    list_display = ('username', 'role', 'ecole', 'is_active')
    list_filter = ('role', 'ecole')

for m in [models.Ecole, models.AnneeScolaire, models.Classe, models.Matiere,
          models.Salle, models.Eleve, models.Affectation, models.Evaluation,
          models.Note, models.Absence, models.Paiement, models.Message]:
    admin.site.register(m)