from django.urls import path
from . import views, dashboards, espaces, planning, eleves

urlpatterns = [
    path('', views.accueil, name='accueil'),

    # CRUD classes
    path('classes/', views.liste_classes, name='liste_classes'),
    path('classes/ajouter/', views.ajouter_classe, name='ajouter_classe'),
    path('classes/<int:pk>/modifier/', views.modifier_classe, name='modifier_classe'),
    path('classes/<int:pk>/supprimer/', views.supprimer_classe, name='supprimer_classe'),

    # CRUD élèves
    path('eleves/', eleves.liste_eleves, name='liste_eleves'),
    path('eleves/ajouter/', eleves.ajouter_eleve, name='ajouter_eleve'),
    path('eleves/<int:pk>/modifier/', eleves.modifier_eleve, name='modifier_eleve'),
    path('eleves/<int:pk>/supprimer/', eleves.supprimer_eleve, name='supprimer_eleve'),

    # Emploi du temps
    path('emploi-du-temps/', planning.emploi_du_temps, name='emploi_du_temps'),
    path('emploi-du-temps/ajouter/', planning.ajouter_creneau, name='ajouter_creneau'),
    path('emploi-du-temps/<int:pk>/modifier/', planning.modifier_creneau, name='modifier_creneau'),
    path('emploi-du-temps/<int:pk>/supprimer/', planning.supprimer_creneau, name='supprimer_creneau'),

    # Business Intelligence
    path('bi/general/', dashboards.dashboard_general, name='dashboard_general'),
    path('bi/financier/', dashboards.dashboard_financier, name='dashboard_financier'),
    path('bi/pedagogique/', dashboards.dashboard_pedagogique, name='dashboard_pedagogique'),
    path('bi/absences/', dashboards.dashboard_absences, name='dashboard_absences'),
    path('bi/risques/', dashboards.dashboard_risques, name='dashboard_risques'),
    path('bi/risques/alerte/<int:eleve_id>/', dashboards.envoyer_alerte, name='envoyer_alerte'),
    path('bi/ressources/', planning.dashboard_ressources, name='dashboard_ressources'),

    # Espaces par rôle
    path('parent/', espaces.mes_enfants, name='mes_enfants'),
    path('eleve/', espaces.mon_espace, name='mon_espace'),
    path('enseignant/', espaces.mes_classes, name='mes_classes'),
    path('notes/<int:pk>/', espaces.saisir_notes, name='saisir_notes'),

    # Paiements
    path('paiements/', espaces.liste_paiements, name='liste_paiements'),
    path('paiements/ajouter/', espaces.ajouter_paiement, name='ajouter_paiement'),
    path('paiements/<int:pk>/supprimer/', espaces.supprimer_paiement, name='supprimer_paiement'),

    # Messagerie
    path('messages/', espaces.boite_messages, name='boite_messages'),
    path('messages/<int:pk>/', espaces.lire_message, name='lire_message'),
]
