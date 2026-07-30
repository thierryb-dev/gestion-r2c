from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand
from club.models import Club, FonctionConseilAdministration, LieuSeance
from club.permissions import PERMISSIONS, ROLE_PERMISSIONS


class Command(BaseCommand):
    help = 'Crée ou met à jour les rôles et permissions club.'

    def handle(self, *args, **options):
        content_type = ContentType.objects.get_for_model(Club)
        permissions = {}
        for code, label in PERMISSIONS.items():
            perm, _ = Permission.objects.get_or_create(
                codename=f'club_{code}',
                content_type=content_type,
                defaults={'name': label},
            )
            if perm.name != label:
                perm.name = label
                perm.save(update_fields=['name'])
            permissions[code] = perm

        for role, codes in ROLE_PERMISSIONS.items():
            group, created = Group.objects.get_or_create(name=role)
            group.permissions.set([permissions[c] for c in codes if c in permissions])
            self.stdout.write(self.style.SUCCESS(f'{role} : {"créé" if created else "mis à jour"}'))
            for code in sorted(codes):
                self.stdout.write(f'  - {PERMISSIONS.get(code, code)}')
        fonctions = [
            ('Président', 1),
            ('Vice-président', 2),
            ('Trésorier', 3),
            ('Secrétaire', 4),
            ('Trésorier adjoint', 5),
            ('Secrétaire adjoint', 6),
            ('Communication', 20),
            ('Logistique', 30),
            ('Organisation course nature', 40),
            ('Membre', 100),
        ]
        for nom, ordre in fonctions:
            fonction, created = FonctionConseilAdministration.objects.get_or_create(
                nom=nom,
                defaults={'ordre_affichage': ordre, 'active': True},
            )
            if not created and fonction.ordre_affichage == 100:
                fonction.ordre_affichage = ordre
                fonction.save(update_fields=['ordre_affichage'])
        self.stdout.write(self.style.SUCCESS('Fonctions de conseil par défaut prêtes.'))

        lieux = [
            ("Château d'eau", 'rendez_vous', 'Le Croisic', "Point de rassemblement habituel du club."),
            ('Salle / local du club', 'rendez_vous', 'Le Croisic', ''),
            ("Forêt d'Escoublac", 'seance', 'La Baule', "Spot / lieu réel de séance. Exemple : rendez-vous au Château d'eau puis séance en forêt d'Escoublac."),
            ('Spot extérieur à préciser', 'seance', '', "À compléter lors de la déclaration de séance."),
        ]
        for nom, type_lieu, commune, precisions in lieux:
            LieuSeance.objects.get_or_create(
                nom=nom, commune=commune, type_lieu=type_lieu,
                defaults={'precisions': precisions, 'actif': True},
            )
        self.stdout.write(self.style.SUCCESS('Lieux de séance par défaut prêts.'))
        self.stdout.write(self.style.SUCCESS('Rôles club prêts.'))
