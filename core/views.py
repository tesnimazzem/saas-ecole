from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Count

from .models import Classe, AnneeScolaire, Message
from .permissions import role_required


@login_required
def accueil(request):
    """Page d'accueil : affiche le menu selon le rôle."""
    non_lus = Message.objects.filter(destinataire=request.user, lu=False).count()
    return render(request, 'accueil.html', {'non_lus': non_lus})


# ---------- CRUD des classes (admin seulement pour modifier) ----------

@role_required('admin', 'directeur')
def liste_classes(request):
    # ISOLATION : on filtre TOUJOURS par l'école de l'utilisateur connecté
    classes = (Classe.objects
               .filter(ecole=request.user.ecole)
               .annotate(effectif=Count('eleves'))
               .order_by('niveau', 'section'))
    return render(request, 'classes/liste.html', {'classes': classes})


@role_required('admin')
def ajouter_classe(request):
    ecole = request.user.ecole
    annees = AnneeScolaire.objects.filter(ecole=ecole)
    if request.method == 'POST':
        Classe.objects.create(
            ecole=ecole,  # l'école vient de l'utilisateur, jamais du formulaire
            annee=get_object_or_404(AnneeScolaire, pk=request.POST['annee'], ecole=ecole),
            niveau=request.POST['niveau'],
            section=request.POST.get('section', ''),
            capacite=request.POST.get('capacite') or 30,
            frais_annuels=request.POST.get('frais') or 0,
        )
        messages.success(request, 'Classe ajoutée.')
        return redirect('liste_classes')
    return render(request, 'classes/formulaire.html', {'annees': annees})


@role_required('admin')
def modifier_classe(request, pk):
    ecole = request.user.ecole
    classe = get_object_or_404(Classe, pk=pk, ecole=ecole)  # ecole=ecole = isolation
    annees = AnneeScolaire.objects.filter(ecole=ecole)
    if request.method == 'POST':
        classe.annee = get_object_or_404(AnneeScolaire, pk=request.POST['annee'], ecole=ecole)
        classe.niveau = request.POST['niveau']
        classe.section = request.POST.get('section', '')
        classe.capacite = request.POST.get('capacite') or 30
        classe.frais_annuels = request.POST.get('frais') or 0
        classe.save()
        messages.success(request, 'Classe modifiée.')
        return redirect('liste_classes')
    return render(request, 'classes/formulaire.html', {'annees': annees, 'classe': classe})


@role_required('admin')
def supprimer_classe(request, pk):
    classe = get_object_or_404(Classe, pk=pk, ecole=request.user.ecole)
    if request.method == 'POST':
        if classe.eleves.exists():
            messages.error(request, 'Impossible : cette classe contient des élèves.')
        else:
            classe.delete()
            messages.success(request, 'Classe supprimée.')
    return redirect('liste_classes')
