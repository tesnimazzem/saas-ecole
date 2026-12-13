"""CRUD des élèves : liste avec recherche, ajout, modification, suppression contrôlée."""
from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import Classe, Eleve
from .permissions import role_required
from .utils import annee_active


def _date(texte):
    try:
        return parse_date((texte or '').strip())
    except ValueError:
        return None


@role_required('admin', 'directeur')
def liste_eleves(request):
    ecole = request.user.ecole                      # ISOLATION : toujours filtrer par école
    qs = (Eleve.objects.filter(ecole=ecole).select_related('classe')
          .order_by('nom', 'prenom', 'id'))
    q = request.GET.get('q', '').strip()
    classe_id = request.GET.get('classe', '')
    statut = request.GET.get('statut', '')
    if q:
        qs = qs.filter(Q(nom__icontains=q) | Q(prenom__icontains=q))
    if classe_id.isdigit():
        qs = qs.filter(classe_id=int(classe_id))
    if statut in dict(Eleve.STATUTS):
        qs = qs.filter(statut=statut)

    page = Paginator(qs, 25).get_page(request.GET.get('page'))
    params = {k: v for k, v in (('q', q), ('classe', classe_id), ('statut', statut)) if v}
    return render(request, 'eleves/liste.html', {
        'page': page, 'q': q, 'classe_id': classe_id, 'statut': statut,
        'querystring': urlencode(params), 'statuts': Eleve.STATUTS,
        'classes': Classe.objects.filter(ecole=ecole, annee=annee_active(ecole)).order_by('id'),
        'peut_modifier': request.user.role == 'admin'})


def _formulaire_eleve(request, eleve=None):
    ecole = request.user.ecole
    classes = (Classe.objects.filter(ecole=ecole, annee=annee_active(ecole))
               .annotate(nb=Count('eleves', filter=Q(eleves__statut='actif'))).order_by('id'))
    contexte = {'classes': classes, 'statuts': Eleve.STATUTS, 'eleve': eleve}

    if request.method == 'POST':
        P = request.POST
        contexte['v'] = P.dict()
        nom, prenom = P.get('nom', '').strip(), P.get('prenom', '').strip()
        statut = P.get('statut') if P.get('statut') in dict(Eleve.STATUTS) else 'actif'
        erreurs = []
        if not nom or not prenom:
            erreurs.append('Le nom et le prénom sont obligatoires.')

        classe = None
        if P.get('classe'):
            classe = classes.filter(pk=int(P['classe'])).first() if P['classe'].isdigit() else None
            if classe is None:
                erreurs.append('Classe invalide.')
        # Contrôle des effectifs : on ne peut pas dépasser la capacité de la classe
        if classe is not None and statut == 'actif':
            deja_dedans = (eleve is not None and eleve.classe_id == classe.id
                           and eleve.statut == 'actif')
            if not deja_dedans and classe.nb >= classe.capacite:
                erreurs.append(f'La classe {classe} est complète ({classe.nb}/{classe.capacite}).')

        if erreurs:
            for e in erreurs:
                messages.error(request, e)
            return render(request, 'eleves/formulaire.html', contexte)

        obj = eleve or Eleve(ecole=ecole)
        obj.nom, obj.prenom, obj.statut, obj.classe = nom, prenom, statut, classe
        obj.origine = P.get('origine', '').strip()
        obj.date_naissance = _date(P.get('date_naissance'))
        obj.date_inscription = _date(P.get('date_inscription'))
        obj.reinscription = P.get('reinscription') == 'on'
        obj.save()
        messages.success(request, f'Élève « {obj} » enregistré.')
        return redirect('liste_eleves')

    if eleve:
        contexte['v'] = {
            'nom': eleve.nom, 'prenom': eleve.prenom, 'origine': eleve.origine,
            'date_naissance': eleve.date_naissance.isoformat() if eleve.date_naissance else '',
            'date_inscription': eleve.date_inscription.isoformat() if eleve.date_inscription else '',
            'classe': str(eleve.classe_id or ''), 'statut': eleve.statut,
            'reinscription': 'on' if eleve.reinscription else ''}
    else:
        contexte['v'] = {'statut': 'actif', 'date_inscription': timezone.localdate().isoformat()}
    return render(request, 'eleves/formulaire.html', contexte)


@role_required('admin')
def ajouter_eleve(request):
    return _formulaire_eleve(request)


@role_required('admin')
def modifier_eleve(request, pk):
    eleve = get_object_or_404(Eleve, pk=pk, ecole=request.user.ecole)
    return _formulaire_eleve(request, eleve)


@role_required('admin')
def supprimer_eleve(request, pk):
    eleve = get_object_or_404(Eleve, pk=pk, ecole=request.user.ecole)
    if request.method == 'POST':
        if eleve.notes.exists() or eleve.paiements.exists() or eleve.absences.exists():
            messages.error(request, "Suppression impossible : cet élève a des notes, des "
                                    "paiements ou des absences. Changez plutôt son statut "
                                    "(« Parti » ou « Abandon ») pour conserver l'historique.")
        else:
            nom = str(eleve)
            eleve.delete()
            messages.success(request, f'Élève « {nom} » supprimé.')
    return redirect('liste_eleves')
