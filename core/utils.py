"""Fonctions de calcul partagées par les dashboards et les espaces utilisateurs."""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, Q, Sum

from .models import Absence, AnneeScolaire, Note, Paiement

# Seuils d'alerte : modifiables facilement
SEUIL_REUSSITE = 10      # moyenne minimale pour être "admis"
SEUIL_ABSENCES = 5       # nb d'absences à partir duquel on parle d'absences répétitives
SEUIL_IMPAYE = 0.5       # un élève ayant payé moins de 50 % des frais est "en retard"
SEUIL_BAISSE = 1.5       # baisse de moyenne (T1 -> T2) considérée comme significative


def annee_active(ecole):
    """Année scolaire active de l'école (sinon la plus récente)."""
    return (AnneeScolaire.objects.filter(ecole=ecole, active=True).first()
            or AnneeScolaire.objects.filter(ecole=ecole).first())


def _sur20(n):
    return float(n['valeur']) * 20 / (n['evaluation__bareme'] or 20)


def charger_notes(ecole, annee, eleve=None):
    """Charge toutes les notes de l'année en UNE seule requête."""
    qs = Note.objects.filter(ecole=ecole, evaluation__annee=annee)
    if eleve is not None:
        qs = qs.filter(eleve=eleve)
    return list(qs.values('eleve_id', 'valeur', 'evaluation__trimestre',
                          'evaluation__bareme', 'evaluation__matiere__nom',
                          'evaluation__matiere__coefficient'))


def moyennes_eleves(notes, trimestre=None):
    """Moyenne générale pondérée (coefficients) sur 20, par élève : {eleve_id: moyenne}."""
    cumul = defaultdict(lambda: [0.0, 0.0])
    for n in notes:
        if trimestre and n['evaluation__trimestre'] != trimestre:
            continue
        coef = float(n['evaluation__matiere__coefficient'])
        cumul[n['eleve_id']][0] += _sur20(n) * coef
        cumul[n['eleve_id']][1] += coef
    return {eid: round(s / c, 2) for eid, (s, c) in cumul.items() if c}


def moyennes_matieres(notes):
    """Moyenne par matière : {nom_matiere: moyenne}."""
    acc = defaultdict(list)
    for n in notes:
        acc[n['evaluation__matiere__nom']].append(_sur20(n))
    return {nom: round(sum(v) / len(v), 2) for nom, v in acc.items()}


def paiements_par_eleve(ecole, annee):
    """Total payé par élève : {eleve_id: montant}."""
    rows = (Paiement.objects.filter(ecole=ecole, annee=annee)
            .values('eleve_id').annotate(total=Sum('montant')))
    return {r['eleve_id']: float(r['total']) for r in rows}


def absences_par_eleve(ecole, annee):
    """{eleve_id: (nb_absences, nb_non_justifiées)} sur l'année."""
    rows = (Absence.objects
            .filter(ecole=ecole, type='absence',
                    date__range=(annee.date_debut, annee.date_fin))
            .values('eleve_id')
            .annotate(total=Count('id'), nonjust=Count('id', filter=Q(justifiee=False))))
    return {r['eleve_id']: (r['total'], r['nonjust']) for r in rows}


def jours_ouvrables(debut, fin):
    """Nombre de jours du lundi au vendredi entre deux dates (incluses)."""
    return sum(1 for i in range((fin - debut).days + 1)
               if (debut + timedelta(days=i)).weekday() < 5)


def regression(valeurs, n_futur):
    """Prévision par régression linéaire simple : renvoie n_futur valeurs futures."""
    n = len(valeurs)
    if n == 0:
        return []
    if n == 1:
        return [valeurs[0]] * n_futur
    mx, my = (n - 1) / 2, sum(valeurs) / n
    den = sum((x - mx) ** 2 for x in range(n))
    pente = sum((x - mx) * (y - my) for x, y in enumerate(valeurs)) / den
    b = my - pente * mx
    return [max(0, round(b + pente * (n + i), 2)) for i in range(n_futur)]


def pearson(xs, ys):
    """Coefficient de corrélation de Pearson (None si impossible à calculer)."""
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sx = sum((x - mx) ** 2 for x in xs)
    sy = sum((y - my) ** 2 for y in ys)
    if sx == 0 or sy == 0:
        return None
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy) ** 0.5, 2)


def mois_suivants(d, n):
    """Libellés 'MM/AAAA' des n mois qui suivent la date d."""
    y, m, res = d.year, d.month, []
    for _ in range(n):
        m += 1
        if m > 12:
            m, y = 1, y + 1
        res.append(f'{m:02d}/{y}')
    return res
