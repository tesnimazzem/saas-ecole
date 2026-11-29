"""Module Business Intelligence : 5 tableaux de bord pour la direction."""
from collections import defaultdict

from django.contrib import messages
from django.db.models import Count, Max, Q, Sum
from django.db.models.functions import TruncMonth
from django.shortcuts import get_object_or_404, redirect, render

from .models import Absence, Classe, Eleve, Message, Paiement, Utilisateur
from .permissions import role_required
from .utils import (SEUIL_ABSENCES, SEUIL_BAISSE, SEUIL_IMPAYE, SEUIL_REUSSITE,
                    absences_par_eleve, annee_active, charger_notes, jours_ouvrables,
                    mois_suivants, moyennes_eleves, moyennes_matieres,
                    paiements_par_eleve, pearson, regression)


def eleves_actifs(ecole, annee):
    """Élèves actifs inscrits dans une classe de l'année donnée (ISOLATION par école)."""
    return list(Eleve.objects.filter(ecole=ecole, statut='actif', classe__annee=annee)
                .select_related('classe').prefetch_related('parents'))


def _contexte(request):
    ecole = request.user.ecole
    return ecole, annee_active(ecole)


def _sans_annee(request):
    messages.error(request, "Aucune année scolaire n'est définie pour cet établissement.")
    return redirect('accueil')


# =====================================================================
# 1. DASHBOARD GÉNÉRAL
# =====================================================================
@role_required('admin', 'directeur')
def dashboard_general(request):
    ecole, annee = _contexte(request)
    if annee is None:
        return _sans_annee(request)

    classes = (Classe.objects.filter(ecole=ecole, annee=annee)
               .annotate(effectif=Count('eleves', filter=Q(eleves__statut='actif')))
               .order_by('id'))
    lignes, alertes = [], []
    for c in classes:
        taux = round(c.effectif * 100 / c.capacite) if c.capacite else 0
        if c.effectif > c.capacite:
            etat, couleur = 'Surchargée', 'danger'
            alertes.append(f'{c} est surchargée : {c.effectif} élèves pour {c.capacite} places.')
        elif taux < 50:
            etat, couleur = 'Sous-remplie', 'warning'
            alertes.append(f'{c} est sous-remplie : {c.effectif} élèves pour {c.capacite} places.')
        else:
            etat, couleur = 'Normale', 'success'
        lignes.append({'classe': str(c), 'effectif': c.effectif, 'capacite': c.capacite,
                       'taux': taux, 'etat': etat, 'couleur': couleur})

    nb_eleves = sum(l['effectif'] for l in lignes)
    nb_enseignants = Utilisateur.objects.filter(ecole=ecole, role='enseignant').count()
    taux_occupation = round(nb_eleves * 100 / ecole.capacite_max, 1) if ecole.capacite_max else 0

    # Évolution des inscriptions par année scolaire (rentrée de septembre)
    evol = defaultdict(int)
    for d in (Eleve.objects.filter(ecole=ecole, date_inscription__isnull=False)
              .values_list('date_inscription', flat=True)):
        evol[d.year if d.month >= 7 else d.year - 1] += 1
    annees = sorted(evol)

    data = {
        'classes': [l['classe'] for l in lignes],
        'effectifs': [l['effectif'] for l in lignes],
        'capacites': [l['capacite'] for l in lignes],
        'evol_labels': [f'{y}-{y + 1}' for y in annees],
        'evol_values': [evol[y] for y in annees],
    }
    return render(request, 'dashboards/general.html', {
        'ecole': ecole, 'annee': annee, 'lignes': lignes, 'alertes': alertes,
        'nb_eleves': nb_eleves, 'nb_enseignants': nb_enseignants,
        'nb_classes': len(lignes), 'taux_occupation': taux_occupation, 'data': data})


# =====================================================================
# 2. DASHBOARD FINANCIER
# =====================================================================
@role_required('admin', 'directeur', 'comptable')
def dashboard_financier(request):
    ecole, annee = _contexte(request)
    if annee is None:
        return _sans_annee(request)

    eleves = eleves_actifs(ecole, annee)
    payes = paiements_par_eleve(ecole, annee)

    attendu = sum(float(e.classe.frais_annuels) for e in eleves)
    encaisse = float(Paiement.objects.filter(ecole=ecole, annee=annee)
                     .aggregate(t=Sum('montant'))['t'] or 0)
    reste = max(attendu - encaisse, 0)
    taux = round(encaisse * 100 / attendu, 1) if attendu else 0

    par_classe, noms, retards = defaultdict(lambda: [0.0, 0.0]), {}, []
    for e in eleves:
        frais = float(e.classe.frais_annuels)
        paye = payes.get(e.id, 0.0)
        par_classe[e.classe_id][0] += frais
        par_classe[e.classe_id][1] += paye
        noms[e.classe_id] = str(e.classe)
        if frais and paye / frais < SEUIL_IMPAYE:
            retards.append({
                'eleve': e, 'classe': e.classe,
                'parents': ', '.join(p.get_full_name() or p.username
                                     for p in e.parents.all()) or '—',
                'frais': frais, 'paye': paye, 'reste': frais - paye,
                'taux': round(paye * 100 / frais)})
    retards.sort(key=lambda r: r['reste'], reverse=True)

    ids = sorted(par_classe)
    mensuel = list(Paiement.objects.filter(ecole=ecole, annee=annee)
                   .annotate(mois=TruncMonth('date')).values('mois')
                   .annotate(total=Sum('montant')).order_by('mois'))
    valeurs = [float(m['total']) for m in mensuel]
    prev = regression(valeurs, 3) if valeurs else []
    futurs = mois_suivants(mensuel[-1]['mois'], 3) if mensuel else []

    data = {
        'cl_labels': [noms[i] for i in ids],
        'cl_taux': [round(par_classe[i][1] * 100 / par_classe[i][0], 1)
                    if par_classe[i][0] else 0 for i in ids],
        'mois_labels': [m['mois'].strftime('%m/%Y') for m in mensuel] + futurs,
        'reel': valeurs + [None] * len(prev),
        'prevu': ([None] * (len(valeurs) - 1) + [valeurs[-1]] + prev) if valeurs else [],
    }
    return render(request, 'dashboards/financier.html', {
        'ecole': ecole, 'annee': annee, 'attendu': attendu, 'encaisse': encaisse,
        'reste': reste, 'taux': taux, 'nb_retards': len(retards),
        'retards': retards[:20], 'prevision_total': round(sum(prev)), 'data': data})


# =====================================================================
# 3. DASHBOARD PÉDAGOGIQUE
# =====================================================================
@role_required('admin', 'directeur')
def dashboard_pedagogique(request):
    ecole, annee = _contexte(request)
    if annee is None:
        return _sans_annee(request)

    eleves = eleves_actifs(ecole, annee)
    notes = charger_notes(ecole, annee)
    moy = moyennes_eleves(notes)
    moy1, moy2 = moyennes_eleves(notes, 1), moyennes_eleves(notes, 2)

    valeurs = [moy[e.id] for e in eleves if e.id in moy]
    moyenne_generale = round(sum(valeurs) / len(valeurs), 2) if valeurs else 0
    taux_reussite = (round(sum(1 for v in valeurs if v >= SEUIL_REUSSITE) * 100
                           / len(valeurs), 1) if valeurs else 0)
    taux_echec = round(100 - taux_reussite, 1) if valeurs else 0

    par_classe, noms = defaultdict(list), {}
    for e in eleves:
        noms[e.classe_id] = str(e.classe)
        if e.id in moy:
            par_classe[e.classe_id].append(moy[e.id])
    ids = sorted(par_classe)

    matieres = sorted(moyennes_matieres(notes).items(), key=lambda x: x[1], reverse=True)

    def moyenne_de(d):
        return round(sum(d.values()) / len(d), 2) if d else 0

    difficultes = []
    for e in eleves:
        m = moy.get(e.id)
        if m is not None and m < SEUIL_REUSSITE:
            m1, m2 = moy1.get(e.id), moy2.get(e.id)
            evolution = round(m2 - m1, 2) if m1 is not None and m2 is not None else None
            difficultes.append({
                'eleve': e, 'classe': e.classe, 'moyenne': m, 'evolution': evolution,
                'accompagnement': m < 8 or (evolution is not None and evolution <= -SEUIL_BAISSE)})
    difficultes.sort(key=lambda x: x['moyenne'])

    data = {
        'cl_labels': [noms[i] for i in ids],
        'cl_moy': [round(sum(par_classe[i]) / len(par_classe[i]), 2) for i in ids],
        'mat_labels': [m[0] for m in matieres],
        'mat_moy': [m[1] for m in matieres],
        'tri_labels': ['Trimestre 1', 'Trimestre 2'],
        'tri_moy': [moyenne_de(moy1), moyenne_de(moy2)],
    }
    return render(request, 'dashboards/pedagogique.html', {
        'ecole': ecole, 'annee': annee, 'moyenne_generale': moyenne_generale,
        'taux_reussite': taux_reussite, 'taux_echec': taux_echec,
        'nb_difficulte': len(difficultes),
        'nb_accompagnement': sum(1 for d in difficultes if d['accompagnement']),
        'difficultes': difficultes[:20], 'seuil': SEUIL_REUSSITE, 'data': data})


# =====================================================================
# 4. DASHBOARD ABSENCES ET RETARDS
# =====================================================================
@role_required('admin', 'directeur')
def dashboard_absences(request):
    ecole, annee = _contexte(request)
    if annee is None:
        return _sans_annee(request)

    eleves = eleves_actifs(ecole, annee)
    abs_qs = Absence.objects.filter(ecole=ecole, eleve__statut='actif',
                                    date__range=(annee.date_debut, annee.date_fin))
    nb_abs = abs_qs.filter(type='absence').count()
    nb_retards = abs_qs.filter(type='retard').count()
    nb_justifiees = abs_qs.filter(type='absence', justifiee=True).count()

    derniere = abs_qs.aggregate(m=Max('date'))['m']
    jours = jours_ouvrables(annee.date_debut, derniere) if derniere else 0
    abs_d = absences_par_eleve(ecole, annee)

    # Taux d'absentéisme par classe = absences / (élèves x jours de classe)
    cumul, effectif, noms = defaultdict(int), defaultdict(int), {}
    for e in eleves:
        effectif[e.classe_id] += 1
        noms[e.classe_id] = str(e.classe)
        cumul[e.classe_id] += abs_d.get(e.id, (0, 0))[0]
    ids = sorted(effectif)
    taux_classes = [round(cumul[i] * 100 / (effectif[i] * jours), 2) if jours else 0
                    for i in ids]

    repetitifs = []
    for e in eleves:
        tot, nonj = abs_d.get(e.id, (0, 0))
        if tot >= SEUIL_ABSENCES:
            repetitifs.append({'eleve': e, 'classe': e.classe, 'total': tot,
                               'non_justifiees': nonj,
                               'taux': round(tot * 100 / jours, 1) if jours else 0})
    repetitifs.sort(key=lambda r: r['total'], reverse=True)

    mensuel = list(abs_qs.annotate(mois=TruncMonth('date')).values('mois')
                   .annotate(absences=Count('id', filter=Q(type='absence')),
                             retards=Count('id', filter=Q(type='retard')))
                   .order_by('mois'))

    # Relation absentéisme <-> résultats
    moy = moyennes_eleves(charger_notes(ecole, annee))
    points = [{'x': abs_d.get(e.id, (0, 0))[0], 'y': moy[e.id]} for e in eleves if e.id in moy]
    r = pearson([p['x'] for p in points], [p['y'] for p in points])
    if r is None:
        interpretation = "Données insuffisantes pour calculer une corrélation."
    elif r <= -0.3:
        interpretation = ("Corrélation négative : plus un élève s'absente, "
                          "plus sa moyenne a tendance à baisser.")
    elif r >= 0.3:
        interpretation = "Corrélation positive (inhabituelle) : à vérifier."
    else:
        interpretation = "Pas de lien net entre absences et résultats."

    data = {
        'cl_labels': [noms[i] for i in ids], 'cl_taux': taux_classes,
        'mois_labels': [m['mois'].strftime('%m/%Y') for m in mensuel],
        'mois_abs': [m['absences'] for m in mensuel],
        'mois_ret': [m['retards'] for m in mensuel],
        'points': points,
    }
    return render(request, 'dashboards/absences.html', {
        'ecole': ecole, 'annee': annee, 'nb_abs': nb_abs, 'nb_retards': nb_retards,
        'nb_justifiees': nb_justifiees, 'nb_non_justifiees': nb_abs - nb_justifiees,
        'repetitifs': repetitifs[:20], 'seuil': SEUIL_ABSENCES,
        'correlation': r, 'interpretation': interpretation, 'data': data})


# =====================================================================
# 9. DASHBOARD DE DÉTECTION DES RISQUES (Early Warning System)
# =====================================================================
@role_required('admin', 'directeur')
def dashboard_risques(request):
    ecole, annee = _contexte(request)
    if annee is None:
        return _sans_annee(request)

    eleves = eleves_actifs(ecole, annee)
    notes = charger_notes(ecole, annee)
    moy = moyennes_eleves(notes)
    moy1, moy2 = moyennes_eleves(notes, 1), moyennes_eleves(notes, 2)
    abs_d = absences_par_eleve(ecole, annee)
    payes = paiements_par_eleve(ecole, annee)

    lignes = []
    nb_echec = nb_abandon = nb_double = nb_impaye = 0
    for e in eleves:
        m, m1, m2 = moy.get(e.id), moy1.get(e.id), moy2.get(e.id)
        baisse = round(m1 - m2, 2) if m1 is not None and m2 is not None else 0
        tot, _nonj = abs_d.get(e.id, (0, 0))
        frais = float(e.classe.frais_annuels)
        taux_paye = payes.get(e.id, 0.0) / frais if frais else 1

        r_echec = m is not None and m < SEUIL_REUSSITE
        r_baisse = baisse >= SEUIL_BAISSE
        r_abs = tot >= SEUIL_ABSENCES
        r_impaye = taux_paye < SEUIL_IMPAYE
        r_abandon = r_abs and (r_echec or r_impaye)
        r_double = r_abs and r_baisse

        score = ((3 if (m is not None and m < 8) else 2 if r_echec else 0)
                 + (1 if r_baisse else 0) + (2 if r_abs else 0)
                 + (1 if r_impaye else 0) + (1 if r_abandon else 0))

        nb_echec += r_echec
        nb_abandon += r_abandon
        nb_double += r_double
        nb_impaye += r_impaye

        if r_double:
            action = 'Convoquer les parents et mettre en place un suivi individuel'
        elif r_echec:
            action = 'Proposer un soutien scolaire / accompagnement pédagogique'
        elif r_abs:
            action = 'Contacter la famille au sujet des absences'
        else:
            action = 'Relance de paiement ou proposition d\'échéancier'

        if score >= 3:
            lignes.append({
                'eleve': e, 'classe': e.classe, 'moyenne': m, 'baisse': baisse,
                'absences': tot, 'taux_paye': round(taux_paye * 100),
                'echec': r_echec, 'abandon': r_abandon, 'double': r_double,
                'impaye': r_impaye, 'score': score,
                'niveau': 'Élevé' if score >= 5 else 'Moyen',
                'couleur': 'danger' if score >= 5 else 'warning',
                'action': action, 'a_parent': len(e.parents.all()) > 0})
    lignes.sort(key=lambda l: (-l['score'], l['moyenne'] if l['moyenne'] is not None else 99))

    return render(request, 'dashboards/risques.html', {
        'ecole': ecole, 'annee': annee, 'nb_echec': nb_echec, 'nb_abandon': nb_abandon,
        'nb_double': nb_double, 'nb_impaye': nb_impaye,
        'nb_a_risque': len(lignes), 'nb_eleve': sum(1 for l in lignes if l['score'] >= 5),
        'lignes': lignes[:30],
        'data': {'labels': ['Risque d\'échec', 'Risque d\'abandon', 'Absences + baisse',
                            'Risque d\'impayé'],
                 'valeurs': [nb_echec, nb_abandon, nb_double, nb_impaye]}})


@role_required('admin', 'directeur')
def envoyer_alerte(request, eleve_id):
    """Envoie un message d'alerte aux parents d'un élève à risque (intervention précoce)."""
    ecole = request.user.ecole
    eleve = get_object_or_404(Eleve, pk=eleve_id, ecole=ecole)
    if request.method == 'POST':
        parents = eleve.parents.filter(ecole=ecole)
        if not parents.exists():
            messages.warning(request, f"{eleve} n'a pas de compte parent : alerte non envoyée.")
        else:
            for p in parents:
                Message.objects.create(
                    ecole=ecole, expediteur=request.user, destinataire=p,
                    objet=f'Suivi de {eleve.prenom} {eleve.nom}',
                    corps=("Bonjour,\n\nNous avons constaté des difficultés concernant votre "
                           f"enfant {eleve.prenom} {eleve.nom} (résultats, assiduité ou "
                           "paiement). Nous vous invitons à prendre contact avec la direction "
                           "afin de définir ensemble un suivi adapté.\n\nCordialement,\n"
                           "La direction"))
            messages.success(request, f'Alerte envoyée aux parents de {eleve}.')
    return redirect('dashboard_risques')
