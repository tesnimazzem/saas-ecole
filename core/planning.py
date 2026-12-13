"""Emploi du temps (avec détection de conflits) et dashboard des ressources."""
from collections import defaultdict
from datetime import datetime
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .models import Affectation, Classe, Creneau, Eleve, Matiere, Salle, Utilisateur
from .permissions import role_required
from .utils import annee_active

JOURS = dict(Creneau.JOURS)
HEURES_OUVERTURE = 35      # heures disponibles par salle et par semaine (5 jours x 7 h)
SEUIL_SURCHARGE = 26       # heures hebdomadaires au-delà desquelles un enseignant est en surcharge
SEUIL_SOUSCHARGE = 20      # en dessous : sous-charge
SEUIL_SALLE_SOUS_UTILISEE = 30   # taux d'occupation (%) en dessous duquel une salle est sous-utilisée


# ---------------------------------------------------------------------
# Fonctions utilitaires
# ---------------------------------------------------------------------
def _objet(modele, valeur, ecole, **filtres):
    """Récupère un objet de CETTE école (isolation) à partir d'un identifiant de formulaire."""
    if not str(valeur).isdigit():
        raise Http404
    return get_object_or_404(modele, pk=int(valeur), ecole=ecole, **filtres)


def conflits_creneau(ecole, classe, enseignant, salle, jour, debut, fin, exclure_pk=None):
    """Liste des conflits qu'un nouveau créneau créerait (classe, enseignant ou salle déjà pris)."""
    chevauche = Creneau.objects.filter(ecole=ecole, jour=jour,
                                       heure_debut__lt=fin, heure_fin__gt=debut)
    if exclure_pk:
        chevauche = chevauche.exclude(pk=exclure_pk)
    erreurs = []
    if chevauche.filter(classe=classe).exists():
        erreurs.append(f'Conflit : la classe {classe} a déjà un cours sur ce créneau.')
    if chevauche.filter(enseignant=enseignant).exists():
        erreurs.append(f'Conflit : {enseignant.get_full_name() or enseignant.username} '
                       'enseigne déjà ailleurs sur ce créneau.')
    if salle and chevauche.filter(salle=salle).exists():
        erreurs.append(f'Conflit : la salle « {salle.nom} » est déjà occupée sur ce créneau.')
    return erreurs


def detecter_conflits(creneaux):
    """Repère les conflits déjà présents dans les données (pour le dashboard)."""
    par_jour = defaultdict(list)
    for c in creneaux:
        par_jour[c.jour].append(c)
    resultat = []
    for jour, liste in par_jour.items():
        for i in range(len(liste)):
            for k in range(i + 1, len(liste)):
                a, b = liste[i], liste[k]
                if not (a.heure_debut < b.heure_fin and b.heure_debut < a.heure_fin):
                    continue
                quand = f'{JOURS[jour]} {a.heure_debut:%H:%M}-{a.heure_fin:%H:%M}'
                if a.enseignant_id == b.enseignant_id:
                    resultat.append(('Enseignant', quand, a.enseignant.get_full_name() or a.enseignant.username))
                if a.salle_id and a.salle_id == b.salle_id:
                    resultat.append(('Salle', quand, a.salle.nom))
                if a.classe_id == b.classe_id:
                    resultat.append(('Classe', quand, str(a.classe)))
    return resultat


def construire_grille(creneaux):
    """Transforme une liste de créneaux en tableau : lignes = horaires, colonnes = jours."""
    nb_jours = 6 if any(c.jour == 5 for c in creneaux) else 5
    horaires = sorted({(c.heure_debut, c.heure_fin) for c in creneaux})
    index = {h: i for i, h in enumerate(horaires)}
    lignes = [{'horaire': f'{d:%H:%M} - {f:%H:%M}', 'cases': [[] for _ in range(nb_jours)]}
              for d, f in horaires]
    for c in creneaux:
        if c.jour < nb_jours:
            lignes[index[(c.heure_debut, c.heure_fin)]]['cases'][c.jour].append(c)
    return [JOURS[i] for i in range(nb_jours)], lignes


# ---------------------------------------------------------------------
# Consultation de l'emploi du temps (tous les rôles concernés)
# ---------------------------------------------------------------------
@login_required
def emploi_du_temps(request):
    u = request.user
    ecole = u.ecole
    if ecole is None or u.role not in ('admin', 'directeur', 'enseignant', 'parent', 'eleve'):
        raise PermissionDenied

    annee = annee_active(ecole)
    classe = enseignant = None
    classes_choix = enseignants_choix = enfants_choix = eleve_choisi = None

    if u.role in ('admin', 'directeur'):
        classes_choix = Classe.objects.filter(ecole=ecole, annee=annee).order_by('id')
        enseignants_choix = Utilisateur.objects.filter(
            ecole=ecole, role='enseignant').order_by('last_name', 'first_name', 'id')
        ens_id = request.GET.get('enseignant', '')
        cl_id = request.GET.get('classe', '')
        if ens_id.isdigit():
            enseignant = enseignants_choix.filter(pk=int(ens_id)).first()
        if enseignant is None:
            classe = (classes_choix.filter(pk=int(cl_id)).first() if cl_id.isdigit() else None) \
                or classes_choix.first()
    elif u.role == 'enseignant':
        enseignant = u
    elif u.role == 'parent':
        enfants_choix = list(u.enfants.filter(ecole=ecole, classe__isnull=False)
                             .select_related('classe'))
        eleve_choisi = next((e for e in enfants_choix
                             if str(e.id) == request.GET.get('eleve')),
                            enfants_choix[0] if enfants_choix else None)
        classe = eleve_choisi.classe if eleve_choisi else None
    else:  # élève
        fiche = Eleve.objects.filter(utilisateur=u, classe__isnull=False).select_related('classe').first()
        classe = fiche.classe if fiche else None

    creneaux = []
    if enseignant is not None:
        creneaux = list(Creneau.objects.filter(ecole=ecole, enseignant=enseignant,
                                               classe__annee=annee)
                        .select_related('classe', 'matiere', 'enseignant', 'salle'))
        titre = enseignant.get_full_name() or enseignant.username
        vue = 'enseignant'
    elif classe is not None:
        creneaux = list(Creneau.objects.filter(ecole=ecole, classe=classe)
                        .select_related('classe', 'matiere', 'enseignant', 'salle'))
        titre = str(classe)
        vue = 'classe'
    else:
        titre, vue = '', 'classe'

    jours, lignes = construire_grille(creneaux)
    heures = round(sum(c.duree() for c in creneaux), 1)
    return render(request, 'planning/grille.html', {
        'titre': titre, 'vue': vue, 'jours': jours, 'lignes': lignes, 'heures': heures,
        'classe': classe, 'enseignant': enseignant,
        'classes_choix': classes_choix, 'enseignants_choix': enseignants_choix,
        'enfants_choix': enfants_choix, 'eleve_choisi': eleve_choisi,
        'peut_modifier': u.role == 'admin'})


# ---------------------------------------------------------------------
# CRUD des créneaux (administrateur) avec détection de conflits
# ---------------------------------------------------------------------
def _heure(texte):
    try:
        return datetime.strptime(texte.strip(), '%H:%M').time()
    except (ValueError, AttributeError):
        return None


def _formulaire_creneau(request, creneau=None):
    ecole = request.user.ecole
    annee = annee_active(ecole)
    contexte = {
        'classes': Classe.objects.filter(ecole=ecole, annee=annee).order_by('id'),
        'matieres': Matiere.objects.filter(ecole=ecole).order_by('nom'),
        'enseignants': Utilisateur.objects.filter(ecole=ecole, role='enseignant')
                       .order_by('last_name', 'first_name', 'id'),
        'salles': Salle.objects.filter(ecole=ecole).order_by('id'),
        'jours': Creneau.JOURS, 'creneau': creneau}

    if request.method == 'POST':
        P = request.POST
        contexte['v'] = P.dict()
        classe = _objet(Classe, P.get('classe'), ecole)
        matiere = _objet(Matiere, P.get('matiere'), ecole)
        enseignant = _objet(Utilisateur, P.get('enseignant'), ecole, role='enseignant')
        salle = _objet(Salle, P.get('salle'), ecole) if P.get('salle') else None
        debut, fin = _heure(P.get('debut', '')), _heure(P.get('fin', ''))
        jour = int(P['jour']) if P.get('jour', '').isdigit() and int(P['jour']) in JOURS else None

        erreurs = []
        if jour is None:
            erreurs.append('Jour invalide.')
        if debut is None or fin is None:
            erreurs.append('Horaires invalides (format HH:MM).')
        elif fin <= debut:
            erreurs.append("L'heure de fin doit être après l'heure de début.")
        if not erreurs:
            erreurs = conflits_creneau(ecole, classe, enseignant, salle, jour, debut, fin,
                                       exclure_pk=creneau.pk if creneau else None)
        if erreurs:
            for e in erreurs:
                messages.error(request, e)
            return render(request, 'planning/creneau_form.html', contexte)

        c = creneau or Creneau(ecole=ecole)
        c.classe, c.matiere, c.enseignant, c.salle = classe, matiere, enseignant, salle
        c.jour, c.heure_debut, c.heure_fin = jour, debut, fin
        c.save()
        messages.success(request, 'Créneau enregistré.')
        return redirect(f"{reverse('emploi_du_temps')}?{urlencode({'classe': classe.id})}")

    if creneau:
        contexte['v'] = {
            'classe': str(creneau.classe_id), 'matiere': str(creneau.matiere_id),
            'enseignant': str(creneau.enseignant_id),
            'salle': str(creneau.salle_id or ''), 'jour': str(creneau.jour),
            'debut': creneau.heure_debut.strftime('%H:%M'),
            'fin': creneau.heure_fin.strftime('%H:%M')}
    else:
        contexte['v'] = {'classe': request.GET.get('classe', ''), 'debut': '08:00', 'fin': '09:00'}
    return render(request, 'planning/creneau_form.html', contexte)


@role_required('admin')
def ajouter_creneau(request):
    return _formulaire_creneau(request)


@role_required('admin')
def modifier_creneau(request, pk):
    creneau = get_object_or_404(Creneau, pk=pk, ecole=request.user.ecole)
    return _formulaire_creneau(request, creneau)


@role_required('admin')
def supprimer_creneau(request, pk):
    creneau = get_object_or_404(Creneau, pk=pk, ecole=request.user.ecole)
    classe_id = creneau.classe_id
    if request.method == 'POST':
        creneau.delete()
        messages.success(request, 'Créneau supprimé.')
    return redirect(f"{reverse('emploi_du_temps')}?{urlencode({'classe': classe_id})}")


# ---------------------------------------------------------------------
# Dashboard enseignants et ressources (charge horaire, salles, conflits)
# ---------------------------------------------------------------------
@role_required('admin', 'directeur')
def dashboard_ressources(request):
    ecole = request.user.ecole
    annee = annee_active(ecole)
    if annee is None:
        messages.error(request, "Aucune année scolaire n'est définie pour cet établissement.")
        return redirect('accueil')

    creneaux = list(Creneau.objects.filter(ecole=ecole, classe__annee=annee)
                    .select_related('classe', 'matiere', 'enseignant', 'salle'))
    heures_aff = {r['enseignant_id']: r['h'] for r in
                  Affectation.objects.filter(ecole=ecole, classe__annee=annee)
                  .values('enseignant_id').annotate(h=Sum('heures_par_semaine'))}

    plan_ens, plan_salle = defaultdict(float), defaultdict(float)
    plan_matiere, plan_jour = defaultdict(float), defaultdict(float)
    for c in creneaux:
        d = c.duree()
        plan_ens[c.enseignant_id] += d
        if c.salle_id:
            plan_salle[c.salle_id] += d
        plan_matiere[c.matiere.nom] += d
        plan_jour[c.jour] += d

    enseignants = []
    for u in Utilisateur.objects.filter(ecole=ecole, role='enseignant').order_by('last_name', 'first_name', 'id'):
        charge = heures_aff.get(u.id, 0)
        if charge > SEUIL_SURCHARGE:
            etat, couleur = 'Surcharge', 'danger'
        elif charge < SEUIL_SOUSCHARGE:
            etat, couleur = 'Sous-charge', 'warning'
        else:
            etat, couleur = 'Équilibrée', 'success'
        enseignants.append({'nom': u.get_full_name() or u.username, 'login': u.username,
                            'charge': charge, 'planifiees': round(plan_ens.get(u.id, 0), 1),
                            'etat': etat, 'couleur': couleur})

    salles = []
    for s in Salle.objects.filter(ecole=ecole).order_by('id'):
        h = plan_salle.get(s.id, 0)
        taux = round(h * 100 / HEURES_OUVERTURE, 1)
        sous = taux < SEUIL_SALLE_SOUS_UTILISEE
        salles.append({'nom': s.nom, 'heures': round(h, 1), 'taux': taux, 'sous': sous})

    conflits = detecter_conflits(creneaux)
    matieres = sorted(plan_matiere.items(), key=lambda x: x[1], reverse=True)
    data = {
        'ens_labels': [e['login'].split('_')[0] + ' – ' + e['nom'] for e in enseignants],
        'ens_charge': [e['charge'] for e in enseignants],
        'ens_plan': [e['planifiees'] for e in enseignants],
        'salle_labels': [s['nom'] for s in salles], 'salle_taux': [s['taux'] for s in salles],
        'mat_labels': [m[0] for m in matieres], 'mat_heures': [round(m[1], 1) for m in matieres],
        'jour_labels': [JOURS[i] for i in range(5)],
        'jour_heures': [round(plan_jour.get(i, 0), 1) for i in range(5)],
    }
    return render(request, 'dashboards/ressources.html', {
        'ecole': ecole, 'annee': annee, 'enseignants': enseignants, 'salles': salles,
        'nb_surcharge': sum(1 for e in enseignants if e['etat'] == 'Surcharge'),
        'nb_souscharge': sum(1 for e in enseignants if e['etat'] == 'Sous-charge'),
        'nb_salles_sous': sum(1 for s in salles if s['sous']),
        'nb_conflits': len(conflits), 'conflits': conflits[:10],
        'nb_creneaux': len(creneaux), 'sur': SEUIL_SURCHARGE, 'sous': SEUIL_SOUSCHARGE,
        'seuil_salle': SEUIL_SALLE_SOUS_UTILISEE, 'data': data})
