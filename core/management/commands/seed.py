import random
from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import (Absence, Affectation, AnneeScolaire, Classe, Creneau, Ecole,
                         Eleve, Evaluation, Matiere, Message, Note, Paiement, Salle,
                         Utilisateur)

MOT_DE_PASSE = 'Demo@2026'

PRENOMS = ['Mohamed', 'Ahmed', 'Youssef', 'Aymen', 'Amine', 'Yassine', 'Omar', 'Rayan',
           'Sarra', 'Yasmine', 'Mariem', 'Nour', 'Ines', 'Rania', 'Eya', 'Salma',
           'Khalil', 'Hamza', 'Lina', 'Cyrine', 'Wassim', 'Maya', 'Ali', 'Ghada']
NOMS = ['Ben Salah', 'Trabelsi', 'Gharbi', 'Jebali', 'Mansouri', 'Chebbi', 'Hamdi',
        'Bouazizi', 'Mejri', 'Karray', 'Saidi', 'Ben Ali', 'Dridi', 'Zouari', 'Ayari']
VILLES = ['Sousse', 'Monastir', 'Mahdia', 'Kairouan', 'Msaken', 'Hammam Sousse',
          'Akouda', 'Sfax']

ECOLES = [
    {'nom': 'École Al Amal', 'ville': 'Sousse', 'prefix': 'alamal',
     'effectifs': [22, 26, 18, 8, 24, 20]},      # CE1 surchargée, CM1 sous-remplie
    {'nom': 'École Ibn Khaldoun', 'ville': 'Monastir', 'prefix': 'ibn',
     'effectifs': [20, 18, 27, 21, 10, 23]},     # CE2 surchargée, CM2 sous-remplie
]

MATIERES = [('Arabe', '3'), ('Français', '3'), ('Mathématiques', '3'),
            ('Sciences', '2'), ('Histoire-Géographie', '1'), ('Anglais', '1.5')]
NIVEAUX = [('CP', 900), ('CE1', 950), ('CE2', 1000), ('CM1', 1050), ('CM2', 1100),
           ('6ème', 1200)]

MOYENNE_PROFIL = {'bon': 15, 'moyen': 11, 'difficulte': 7}

# Emploi du temps : 7 plages horaires par jour, du lundi au vendredi
PLAGES = [(time(8, 0), time(9, 0)), (time(9, 0), time(10, 0)), (time(10, 15), time(11, 15)),
          (time(11, 15), time(12, 15)), (time(13, 30), time(14, 30)),
          (time(14, 30), time(15, 30)), (time(15, 30), time(16, 30))]
HEURES_MATIERE = {'Arabe': 3, 'Français': 2, 'Mathématiques': 3, 'Sciences': 2,
                  'Histoire-Géographie': 1, 'Anglais': 1}


def alea_date(debut, fin):
    return debut + timedelta(days=random.randint(0, (fin - debut).days))


def jour_ouvrable(d):
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


class Command(BaseCommand):
    help = "Crée 2 écoles de démonstration avec des données fictives"

    @transaction.atomic
    def handle(self, *args, **options):
        random.seed(42)  # mêmes données à chaque exécution
        self.hashed = make_password(MOT_DE_PASSE)  # on hashe une seule fois (rapide)
        Ecole.objects.all().delete()

        # Compte super administrateur (n'appartient à aucune école)
        if not Utilisateur.objects.filter(username='superadmin').exists():
            Utilisateur.objects.create(
                username='superadmin', password=self.hashed, role='superadmin',
                is_staff=True, is_superuser=True, first_name='Super',
                last_name='Admin', email='superadmin@demo.tn')

        for cfg in ECOLES:
            self.creer_ecole(cfg)
        self.stdout.write(self.style.SUCCESS('\nDonnées de démonstration créées.'))
        self.stdout.write(f'Mot de passe de tous les comptes : {MOT_DE_PASSE}')
        self.stdout.write('Comptes par école : admin_X, directeur_X, comptable_X, '
                          'enseignant1_X, parent1_X, eleve1_X')
        self.stdout.write('avec X = alamal ou ibn  |  super admin : superadmin')

    def user(self, username, role, ecole, prenom, nom):
        return Utilisateur.objects.create(
            username=username, password=self.hashed, role=role, ecole=ecole,
            first_name=prenom, last_name=nom, email=f'{username}@demo.tn')

    def creer_ecole(self, cfg):
        p = cfg['prefix']
        ecole = Ecole.objects.create(nom=cfg['nom'], ville=cfg['ville'], capacite_max=200)

        # --- Années scolaires
        annee = None
        for lib, d1, d2, active in [
                ('2024-2025', date(2024, 9, 15), date(2025, 6, 30), False),
                ('2025-2026', date(2025, 9, 15), date(2026, 6, 30), False),
                ('2026-2027', date(2026, 9, 15), date(2027, 6, 30), True)]:
            a = AnneeScolaire.objects.create(ecole=ecole, libelle=lib, date_debut=d1,
                                             date_fin=d2, active=active)
            if active:
                annee = a

        # --- Personnel
        self.user(f'admin_{p}', 'admin', ecole, 'Admin', cfg['nom'])
        directeur = self.user(f'directeur_{p}', 'directeur', ecole, 'Karim', 'Directeur')
        self.user(f'comptable_{p}', 'comptable', ecole, 'Sami', 'Comptable')
        enseignants = [
            self.user(f'enseignant{i}_{p}', 'enseignant', ecole,
                      random.choice(PRENOMS), random.choice(NOMS))
            for i in (1, 2, 3)]

        # --- Matières
        matieres = [Matiere.objects.create(ecole=ecole, nom=n, coefficient=Decimal(c))
                    for n, c in MATIERES]

        # --- Salles
        for i in range(1, 7):
            Salle.objects.create(ecole=ecole, nom=f'Salle {i}', capacite=25)
        Salle.objects.create(ecole=ecole, nom='Salle informatique', capacite=20)
        Salle.objects.create(ecole=ecole, nom='Bibliothèque', capacite=30)

        # --- Classes + affectations des enseignants
        classes = []
        for (niveau, frais), effectif in zip(NIVEAUX, cfg['effectifs']):
            c = Classe.objects.create(
                ecole=ecole, annee=annee, niveau=niveau, section='A', capacite=25,
                frais_annuels=Decimal(frais), titulaire=enseignants[len(classes) % 3])
            classes.append((c, effectif))
            for i, m in enumerate(matieres):
                Affectation.objects.create(
                    ecole=ecole, enseignant=enseignants[i % 3], matiere=m, classe=c,
                    heures_par_semaine=random.randint(2, 5))

        # --- Élèves
        eleves = []  # (eleve, profil, classe)
        n = 0
        for classe, effectif in classes:
            for _ in range(effectif):
                n += 1
                profil = random.choices(['bon', 'moyen', 'difficulte'], [35, 45, 20])[0]
                if n == 1:
                    profil = 'bon'
                if n == 2:
                    profil = 'difficulte'
                reinscrit = random.random() < 0.7
                if reinscrit:
                    d_insc = alea_date(date(2023, 9, 1), date(2025, 9, 30))
                else:
                    d_insc = alea_date(date(2026, 9, 1), date(2026, 9, 30))
                e = Eleve.objects.create(
                    ecole=ecole, classe=classe, nom=random.choice(NOMS),
                    prenom=random.choice(PRENOMS),
                    date_naissance=alea_date(date(2015, 1, 1), date(2020, 12, 31)),
                    origine=random.choice(VILLES), statut='actif',
                    date_inscription=d_insc, reinscription=reinscrit)
                eleves.append((e, profil, classe))

        # Anciens élèves partis (pour les stats de fidélisation)
        for _ in range(8):
            Eleve.objects.create(
                ecole=ecole, nom=random.choice(NOMS), prenom=random.choice(PRENOMS),
                origine=random.choice(VILLES), statut=random.choice(['parti', 'abandon']),
                date_inscription=alea_date(date(2023, 9, 1), date(2025, 9, 30)))

        # --- Parents (12 comptes) et élèves avec compte
        parents = []
        for k in range(12):
            e = eleves[k][0]
            par = self.user(f'parent{k + 1}_{p}', 'parent', ecole,
                            random.choice(PRENOMS), e.nom)
            e.parents.add(par)
            parents.append(par)
        parents[0].enfants.add(eleves[1][0])  # parent1 a 2 enfants
        for k in (0, 1):
            e = eleves[k][0]
            e.utilisateur = self.user(f'eleve{k + 1}_{p}', 'eleve', ecole, e.prenom, e.nom)
            e.save()

        # --- Évaluations et notes (trimestres 1 et 2)
        notes = []
        for classe, _ in classes:
            membres = [x for x in eleves if x[2] == classe]
            for m in matieres:
                for tri, debut in [(1, date(2026, 10, 1)), (2, date(2027, 1, 10))]:
                    ev = Evaluation.objects.create(
                        ecole=ecole, annee=annee, classe=classe, matiere=m,
                        titre=f'Devoir de synthèse T{tri}', trimestre=tri,
                        date=debut + timedelta(days=random.randint(0, 30)), bareme=20)
                    for e, profil, _c in membres:
                        base = MOYENNE_PROFIL[profil]
                        if tri == 2 and profil == 'difficulte':
                            base -= 2      # baisse pour les élèves en difficulté
                        if tri == 2 and profil == 'bon':
                            base += 0.5
                        v = round(min(20, max(0, random.gauss(base, 2.5))), 2)
                        notes.append(Note(ecole=ecole, evaluation=ev, eleve=e,
                                          valeur=Decimal(str(v))))
        Note.objects.bulk_create(notes)

        # --- Absences (plus nombreuses pour les élèves en difficulté)
        absences = []
        for e, profil, _c in eleves:
            nb = random.randint(4, 12) if profil == 'difficulte' else random.randint(0, 3)
            p_justif = 0.25 if profil == 'difficulte' else 0.7
            for _ in range(nb):
                absences.append(Absence(
                    ecole=ecole, eleve=e,
                    date=jour_ouvrable(alea_date(date(2026, 9, 15), date(2026, 11, 20))),
                    type='retard' if random.random() < 0.2 else 'absence',
                    justifiee=random.random() < p_justif))
        Absence.objects.bulk_create(absences)

        # --- Paiements (certains parents en retard)
        paiements = []
        for e, profil, classe in eleves:
            poids = [20, 30, 50] if profil == 'difficulte' else [55, 30, 15]
            schema = random.choices(['complet', 'partiel', 'retard'], poids)[0]
            if schema == 'complet':
                part = Decimal('1')
            elif schema == 'partiel':
                part = Decimal(str(round(random.uniform(0.3, 0.6), 2)))
            else:
                part = random.choice([Decimal('0'), Decimal('0.1')])
            total = (classe.frais_annuels * part).quantize(Decimal('1'))
            if total <= 0:
                continue
            tranches = random.randint(1, 3)
            montant = (total / tranches).quantize(Decimal('1'))
            for _ in range(tranches):
                paiements.append(Paiement(
                    ecole=ecole, annee=annee, eleve=e, montant=montant,
                    date=alea_date(date(2026, 9, 5), date(2026, 11, 20)),
                    mode=random.choice(['especes', 'virement', 'cheque', 'mobile'])))
        Paiement.objects.bulk_create(paiements)

        # --- Messages
        Message.objects.create(ecole=ecole, expediteur=directeur, destinataire=parents[0],
                               objet='Réunion parents-professeurs',
                               corps='Une réunion aura lieu le samedi 5 décembre à 10h.')
        Message.objects.create(ecole=ecole, expediteur=enseignants[0],
                               destinataire=parents[0], objet='Suivi de votre enfant',
                               corps='Merci de prendre rendez-vous pour discuter des résultats.')
        for i, par in enumerate(parents[:6]):
            Message.objects.create(
                ecole=ecole, expediteur=directeur, destinataire=par,
                objet=f'Information n°{i + 1}',
                corps='Bonjour, merci de consulter le suivi de votre enfant.',
                lu=(i % 2 == 0))

        nb_creneaux = self.creer_emploi_du_temps(ecole, classes)
        self.stdout.write(f'  {cfg["nom"]} : {len(eleves)} élèves, {len(notes)} notes, '
                          f'{len(absences)} absences, {len(paiements)} paiements, '
                          f'{nb_creneaux} créneaux')

    def creer_emploi_du_temps(self, ecole, classes):
        """Génère un emploi du temps sans conflit (aucun aléatoire : données stables)."""
        salles = list(Salle.objects.filter(ecole=ecole).order_by('id'))
        salle_info = next(x for x in salles if x.nom == 'Salle informatique')
        salle_de_classe = {c.id: salles[i] for i, (c, _eff) in enumerate(classes)}

        affectations = list(Affectation.objects.filter(ecole=ecole)
                            .select_related('matiere', 'classe')
                            .order_by('enseignant_id', 'classe_id', 'matiere_id'))
        for a in affectations:                       # heures hebdomadaires réalistes
            a.heures_par_semaine = HEURES_MATIERE[a.matiere.nom]
            a.save(update_fields=['heures_par_semaine'])

        pris_classe, pris_ens, pris_salle, matiere_jour = set(), set(), set(), set()
        creneaux = []
        for k, a in enumerate(affectations):
            salle = salle_info if a.matiere.nom == 'Anglais' else salle_de_classe[a.classe_id]
            ordre = [(j, p) for p in range(len(PLAGES)) for j in range(5)]
            decalage = (k * 3) % len(ordre)
            ordre = ordre[decalage:] + ordre[:decalage]
            places = 0
            for j, p in ordre:
                if places >= a.heures_par_semaine:
                    break
                if ((a.classe_id, j, p) in pris_classe or (a.enseignant_id, j, p) in pris_ens
                        or (salle.id, j, p) in pris_salle
                        or (a.classe_id, a.matiere_id, j) in matiere_jour):
                    continue
                pris_classe.add((a.classe_id, j, p))
                pris_ens.add((a.enseignant_id, j, p))
                pris_salle.add((salle.id, j, p))
                matiere_jour.add((a.classe_id, a.matiere_id, j))
                creneaux.append(Creneau(
                    ecole=ecole, classe_id=a.classe_id, matiere_id=a.matiere_id,
                    enseignant_id=a.enseignant_id, salle=salle, jour=j,
                    heure_debut=PLAGES[p][0], heure_fin=PLAGES[p][1]))
                places += 1
        Creneau.objects.bulk_create(creneaux)
        return len(creneaux)
