"""Espaces par rôle : parent, élève, enseignant, comptable + messagerie."""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import Absence, Affectation, Eleve, Evaluation, Message, Note, Paiement
from .permissions import role_required
from .utils import charger_notes, moyennes_eleves, moyennes_matieres


# ---------------------------------------------------------------------
# Parent / Élève : fiche de suivi d'un élève
# ---------------------------------------------------------------------
def resume_eleve(e):
    """Rassemble notes, absences et paiements d'un élève pour l'affichage."""
    info = {'eleve': e, 'annee': None, 'moyenne': None, 'matieres': [],
            'absences': 0, 'non_justifiees': 0, 'retards': 0,
            'frais': 0, 'paye': 0, 'reste': 0, 'taux_paye': 0}
    if not e.classe_id:
        return info
    annee = e.classe.annee
    info['annee'] = annee
    notes = charger_notes(e.ecole_id, annee, eleve=e)
    info['moyenne'] = moyennes_eleves(notes).get(e.id)
    info['matieres'] = sorted(moyennes_matieres(notes).items())

    abs_qs = Absence.objects.filter(eleve=e, date__range=(annee.date_debut, annee.date_fin))
    info['absences'] = abs_qs.filter(type='absence').count()
    info['non_justifiees'] = abs_qs.filter(type='absence', justifiee=False).count()
    info['retards'] = abs_qs.filter(type='retard').count()

    frais = float(e.classe.frais_annuels)
    paye = float(Paiement.objects.filter(eleve=e, annee=annee)
                 .aggregate(t=Sum('montant'))['t'] or 0)
    info.update(frais=frais, paye=paye, reste=max(frais - paye, 0),
                taux_paye=min(round(paye * 100 / frais), 100) if frais else 100)
    return info


@role_required('parent')
def mes_enfants(request):
    enfants = (request.user.enfants.filter(ecole=request.user.ecole)
               .select_related('classe__annee'))
    return render(request, 'espaces/suivi_eleve.html', {
        'titre': 'Mes enfants', 'fiches': [resume_eleve(e) for e in enfants],
        'montrer_paiements': True})


@role_required('eleve')
def mon_espace(request):
    e = (Eleve.objects.filter(utilisateur=request.user)
         .select_related('classe__annee').first())
    if e is None:
        messages.error(request, "Aucune fiche élève n'est liée à votre compte.")
        return redirect('accueil')
    return render(request, 'espaces/suivi_eleve.html', {
        'titre': 'Mon espace', 'fiches': [resume_eleve(e)], 'montrer_paiements': False})


# ---------------------------------------------------------------------
# Enseignant : mes classes et saisie des notes
# ---------------------------------------------------------------------
@role_required('enseignant')
def mes_classes(request):
    affectations = (Affectation.objects
                    .filter(ecole=request.user.ecole, enseignant=request.user)
                    .select_related('classe__annee', 'matiere')
                    .order_by('classe__id', 'matiere__id'))
    lignes = []
    for a in affectations:
        evals = Evaluation.objects.filter(classe=a.classe, matiere=a.matiere,
                                          annee=a.classe.annee).order_by('trimestre', 'date')
        moyenne = Note.objects.filter(evaluation__in=evals).aggregate(m=Avg('valeur'))['m']
        lignes.append({
            'aff': a, 'evals': evals,
            'effectif': a.classe.eleves.filter(statut='actif').count(),
            'moyenne': round(float(moyenne), 2) if moyenne is not None else None})
    return render(request, 'espaces/mes_classes.html', {'lignes': lignes})


@role_required('enseignant', 'admin')
def saisir_notes(request, pk):
    ecole = request.user.ecole
    ev = get_object_or_404(Evaluation, pk=pk, ecole=ecole)       # isolation par école
    if request.user.role == 'enseignant' and not Affectation.objects.filter(
            ecole=ecole, enseignant=request.user, classe=ev.classe, matiere=ev.matiere).exists():
        raise PermissionDenied                                   # pas SA classe / matière

    eleves = list(ev.classe.eleves.filter(statut='actif').order_by('nom', 'prenom'))
    if request.method == 'POST':
        nb = 0
        for e in eleves:
            brut = request.POST.get(f'note_{e.id}', '').strip().replace(',', '.')
            if not brut:
                continue
            try:
                valeur = Decimal(brut)
            except InvalidOperation:
                continue
            if not valeur.is_finite() or not (0 <= valeur <= ev.bareme):
                messages.error(request, f'Note invalide pour {e} (entre 0 et {ev.bareme}).')
                continue
            Note.objects.update_or_create(
                evaluation=ev, eleve=e,
                defaults={'valeur': valeur.quantize(Decimal('0.01')), 'ecole': ecole})
            nb += 1
        messages.success(request, f'{nb} note(s) enregistrée(s).')
        return redirect('saisir_notes', pk=ev.pk)

    existantes = {n.eleve_id: str(n.valeur) for n in Note.objects.filter(evaluation=ev)}
    lignes = [{'eleve': e, 'valeur': existantes.get(e.id, '')} for e in eleves]
    return render(request, 'espaces/notes_form.html', {'ev': ev, 'lignes': lignes})


# ---------------------------------------------------------------------
# Comptable : paiements (avec message automatique au parent)
# ---------------------------------------------------------------------
@role_required('admin', 'comptable', 'directeur')
def liste_paiements(request):
    ecole = request.user.ecole
    qs = Paiement.objects.filter(ecole=ecole)
    total = qs.aggregate(t=Sum('montant'))['t'] or 0
    paiements = qs.select_related('eleve', 'annee').order_by('-date', '-id')[:100]
    return render(request, 'espaces/paiements.html', {
        'paiements': paiements, 'total': total,
        'peut_modifier': request.user.role in ('admin', 'comptable')})


@role_required('admin', 'comptable')
def ajouter_paiement(request):
    ecole = request.user.ecole
    eleves = (Eleve.objects.filter(ecole=ecole, statut='actif', classe__isnull=False)
              .select_related('classe').order_by('nom', 'prenom'))
    contexte = {'eleves': eleves, 'modes': Paiement.MODES, 'today': timezone.localdate()}

    if request.method == 'POST':
        eleve = get_object_or_404(Eleve, pk=request.POST.get('eleve'), ecole=ecole,
                                  classe__isnull=False)
        try:
            montant = Decimal(request.POST.get('montant', '').replace(',', '.'))
        except InvalidOperation:
            montant = None
        if montant is None or not montant.is_finite() or not (0 < montant < 10 ** 7):
            messages.error(request, 'Montant invalide.')
            return render(request, 'espaces/paiement_form.html', contexte)
        montant = montant.quantize(Decimal('0.01'))
        mode = request.POST.get('mode')
        if mode not in dict(Paiement.MODES):
            mode = 'especes'
        date_p = parse_date(request.POST.get('date', '')) or timezone.localdate()

        paiement = Paiement.objects.create(ecole=ecole, annee=eleve.classe.annee,
                                           eleve=eleve, montant=montant, date=date_p, mode=mode)

        # Mise à jour du solde + message automatique aux parents
        total = (Paiement.objects.filter(eleve=eleve, annee=paiement.annee)
                 .aggregate(t=Sum('montant'))['t'] or Decimal('0'))
        reste = max(eleve.classe.frais_annuels - total, Decimal('0'))
        for parent in eleve.parents.filter(ecole=ecole):
            Message.objects.create(
                ecole=ecole, expediteur=request.user, destinataire=parent,
                objet=f'Paiement enregistré pour {eleve.prenom} {eleve.nom}',
                corps=(f'Bonjour,\n\nNous avons bien enregistré un paiement de {montant} DT '
                       f'le {date_p:%d/%m/%Y} (mode : {paiement.get_mode_display()}).\n'
                       f'Solde restant à payer : {reste} DT.\n\n'
                       'Le reçu est disponible auprès du secrétariat.\n\nCordialement,'))
        messages.success(request, f'Paiement de {montant} DT enregistré pour {eleve}. '
                                  f'Solde restant : {reste} DT.')
        return redirect('liste_paiements')
    return render(request, 'espaces/paiement_form.html', contexte)


@role_required('admin', 'comptable')
def supprimer_paiement(request, pk):
    paiement = get_object_or_404(Paiement, pk=pk, ecole=request.user.ecole)
    if request.method == 'POST':
        paiement.delete()
        messages.success(request, 'Paiement supprimé.')
    return redirect('liste_paiements')


# ---------------------------------------------------------------------
# Messagerie (tous les rôles)
# ---------------------------------------------------------------------
@login_required
def boite_messages(request):
    recus = (Message.objects.filter(destinataire=request.user)
             .select_related('expediteur').order_by('-date_envoi'))
    envoyes = (Message.objects.filter(expediteur=request.user)
               .select_related('destinataire').order_by('-date_envoi')[:50])
    return render(request, 'espaces/messages.html', {'recus': recus, 'envoyes': envoyes})


@login_required
def lire_message(request, pk):
    # Seuls l'expéditeur et le destinataire peuvent lire un message
    m = get_object_or_404(Message, Q(destinataire=request.user) | Q(expediteur=request.user),
                          pk=pk)
    if m.destinataire_id == request.user.id and not m.lu:
        m.lu = True
        m.save(update_fields=['lu'])
    return render(request, 'espaces/message_detail.html', {'m': m})
