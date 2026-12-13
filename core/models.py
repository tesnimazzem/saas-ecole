from datetime import date, datetime

from django.contrib.auth.models import AbstractUser
from django.db import models


class Ecole(models.Model):
    nom = models.CharField(max_length=150)
    ville = models.CharField(max_length=100, blank=True)
    adresse = models.CharField(max_length=255, blank=True)
    capacite_max = models.PositiveIntegerField(default=500)
    active = models.BooleanField(default=True)
    date_creation = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nom


class AnneeScolaire(models.Model):
    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE, related_name='annees')
    libelle = models.CharField(max_length=20)  # ex : 2025-2026
    date_debut = models.DateField()
    date_fin = models.DateField()
    active = models.BooleanField(default=False)

    class Meta:
        unique_together = ('ecole', 'libelle')
        ordering = ['-date_debut']

    def __str__(self):
        return f'{self.libelle} ({self.ecole})'


class Utilisateur(AbstractUser):
    SUPERADMIN = 'superadmin'
    ADMIN = 'admin'
    DIRECTEUR = 'directeur'
    ENSEIGNANT = 'enseignant'
    COMPTABLE = 'comptable'
    PARENT = 'parent'
    ELEVE = 'eleve'
    ROLES = [
        (SUPERADMIN, 'Super administrateur'),
        (ADMIN, "Administrateur de l'établissement"),
        (DIRECTEUR, 'Directeur'),
        (ENSEIGNANT, 'Enseignant'),
        (COMPTABLE, 'Comptable'),
        (PARENT, 'Parent'),
        (ELEVE, 'Élève'),
    ]

    # Le super admin n'appartient à aucune école (ecole = vide)
    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE,
                              null=True, blank=True, related_name='utilisateurs')
    role = models.CharField(max_length=20, choices=ROLES, default=ELEVE)
    telephone = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f'{self.get_full_name() or self.username} ({self.role})'


class Classe(models.Model):
    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    annee = models.ForeignKey(AnneeScolaire, on_delete=models.CASCADE)
    niveau = models.CharField(max_length=30)   # CP, CE1, 6ème...
    section = models.CharField(max_length=10, blank=True)  # A, B...
    capacite = models.PositiveIntegerField(default=30)
    frais_annuels = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    titulaire = models.ForeignKey(Utilisateur, on_delete=models.SET_NULL,
                                  null=True, blank=True, related_name='classes_titulaire')

    def __str__(self):
        return f'{self.niveau} {self.section}'.strip()


class Matiere(models.Model):
    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    nom = models.CharField(max_length=100)
    coefficient = models.DecimalField(max_digits=4, decimal_places=1, default=1)
    niveau = models.CharField(max_length=30, blank=True)

    def __str__(self):
        return self.nom


class Salle(models.Model):
    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    nom = models.CharField(max_length=50)
    capacite = models.PositiveIntegerField(default=30)

    def __str__(self):
        return self.nom


class Eleve(models.Model):
    STATUTS = [('actif', 'Actif'), ('parti', 'Parti'), ('abandon', 'Abandon')]

    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    utilisateur = models.OneToOneField(Utilisateur, on_delete=models.SET_NULL,
                                       null=True, blank=True, related_name='fiche_eleve')
    parents = models.ManyToManyField(Utilisateur, blank=True, related_name='enfants')
    classe = models.ForeignKey(Classe, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='eleves')
    nom = models.CharField(max_length=100)
    prenom = models.CharField(max_length=100)
    date_naissance = models.DateField(null=True, blank=True)
    origine = models.CharField(max_length=100, blank=True)  # ville / gouvernorat
    statut = models.CharField(max_length=10, choices=STATUTS, default='actif')
    date_inscription = models.DateField(null=True, blank=True)
    reinscription = models.BooleanField(default=False)  # False = nouvelle inscription

    def __str__(self):
        return f'{self.prenom} {self.nom}'


class Affectation(models.Model):
    """Un enseignant enseigne une matière à une classe."""
    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    enseignant = models.ForeignKey(Utilisateur, on_delete=models.CASCADE,
                                   related_name='affectations')
    matiere = models.ForeignKey(Matiere, on_delete=models.CASCADE)
    classe = models.ForeignKey(Classe, on_delete=models.CASCADE)
    heures_par_semaine = models.PositiveIntegerField(default=2)


class Evaluation(models.Model):
    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    annee = models.ForeignKey(AnneeScolaire, on_delete=models.CASCADE)
    classe = models.ForeignKey(Classe, on_delete=models.CASCADE)
    matiere = models.ForeignKey(Matiere, on_delete=models.CASCADE)
    titre = models.CharField(max_length=100)
    trimestre = models.PositiveSmallIntegerField(default=1)  # 1, 2 ou 3
    date = models.DateField()
    bareme = models.PositiveIntegerField(default=20)

    def __str__(self):
        return f'{self.titre} - {self.matiere}'


class Note(models.Model):
    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name='notes')
    eleve = models.ForeignKey(Eleve, on_delete=models.CASCADE, related_name='notes')
    valeur = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        unique_together = ('evaluation', 'eleve')


class Absence(models.Model):
    TYPES = [('absence', 'Absence'), ('retard', 'Retard')]

    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    eleve = models.ForeignKey(Eleve, on_delete=models.CASCADE, related_name='absences')
    date = models.DateField()
    type = models.CharField(max_length=10, choices=TYPES, default='absence')
    justifiee = models.BooleanField(default=False)
    motif = models.CharField(max_length=200, blank=True)


class Paiement(models.Model):
    MODES = [('especes', 'Espèces'), ('virement', 'Virement'),
             ('cheque', 'Chèque'), ('mobile', 'Mobile money')]

    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    annee = models.ForeignKey(AnneeScolaire, on_delete=models.CASCADE)
    eleve = models.ForeignKey(Eleve, on_delete=models.CASCADE, related_name='paiements')
    montant = models.DecimalField(max_digits=10, decimal_places=2)
    date = models.DateField()
    mode = models.CharField(max_length=10, choices=MODES, default='especes')


class Message(models.Model):
    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    expediteur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE,
                                   related_name='messages_envoyes')
    destinataire = models.ForeignKey(Utilisateur, on_delete=models.CASCADE,
                                     related_name='messages_recus')
    objet = models.CharField(max_length=200)
    corps = models.TextField()
    lu = models.BooleanField(default=False)
    date_envoi = models.DateTimeField(auto_now_add=True)


class Creneau(models.Model):
    """Un cours de l'emploi du temps : une classe, une matière, un enseignant, une salle."""
    JOURS = [(0, 'Lundi'), (1, 'Mardi'), (2, 'Mercredi'), (3, 'Jeudi'),
             (4, 'Vendredi'), (5, 'Samedi')]

    ecole = models.ForeignKey(Ecole, on_delete=models.CASCADE)
    classe = models.ForeignKey(Classe, on_delete=models.CASCADE, related_name='creneaux')
    matiere = models.ForeignKey(Matiere, on_delete=models.CASCADE)
    enseignant = models.ForeignKey(Utilisateur, on_delete=models.CASCADE,
                                   related_name='creneaux')
    salle = models.ForeignKey(Salle, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='creneaux')
    jour = models.PositiveSmallIntegerField(choices=JOURS)
    heure_debut = models.TimeField()
    heure_fin = models.TimeField()

    class Meta:
        ordering = ['jour', 'heure_debut']

    def duree(self):
        """Durée du cours en heures (nombre décimal)."""
        d = datetime.combine(date.min, self.heure_debut)
        f = datetime.combine(date.min, self.heure_fin)
        return (f - d).total_seconds() / 3600
