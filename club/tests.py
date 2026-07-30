from datetime import date
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.core.management import call_command

from club.models import Activite, Adherent, Club, InscriptionActivite, Presence, SaisonSportive, Seance
from club.statistics import statistiques_individuelles


class BaseClubTest(TestCase):
    def setUp(self):
        self.club = Club.objects.create(nom='Running Club Croisicais', ville='Le Croisic')
        self.saison = SaisonSportive.objects.create(club=self.club, nom='2025-2026', date_debut=date(2025, 9, 1), date_fin=date(2026, 8, 31), active=True)
        self.course = Activite.objects.create(nom='Course à pied')
        self.marche = Activite.objects.create(nom='Marche')
        self.adherent = Adherent.objects.create(club=self.club, prenom='Marie', nom='Durand', email='marie@example.fr')
        call_command('creer_roles_club', verbosity=0)
        self.user = User.objects.create_user('admin', password='admin')
        self.user.is_staff = True
        self.user.save()
        self.user.groups.add(Group.objects.get(name='Club - Administrateur'))
        self.client.force_login(self.user)


class ContraintesMetierTests(BaseClubTest):
    def test_date_debut_inscription_par_defaut_debut_saison(self):
        inscription = InscriptionActivite.objects.create(adherent=self.adherent, activite=self.course, saison=self.saison)
        self.assertEqual(inscription.date_debut, self.saison.date_debut)

    def test_multi_activites_meme_adherent(self):
        InscriptionActivite.objects.create(adherent=self.adherent, activite=self.course, saison=self.saison)
        InscriptionActivite.objects.create(adherent=self.adherent, activite=self.marche, saison=self.saison)
        self.assertEqual(self.adherent.inscriptions_activites.count(), 2)

    def test_pointage_filtre_par_activite_et_date(self):
        InscriptionActivite.objects.create(adherent=self.adherent, activite=self.course, saison=self.saison, date_debut=date(2025, 10, 1))
        avant = Seance.objects.create(club=self.club, saison=self.saison, activite=self.course, date=date(2025, 9, 20))
        apres = Seance.objects.create(club=self.club, saison=self.saison, activite=self.course, date=date(2025, 10, 20))
        self.assertNotIn(self.adherent, avant.adherents_a_pointer())
        self.assertIn(self.adherent, apres.adherents_a_pointer())

    def test_presence_refuse_adherent_non_inscrit(self):
        seance = Seance.objects.create(club=self.club, saison=self.saison, activite=self.course, date=date(2025, 10, 10))
        with self.assertRaises(ValidationError):
            Presence.objects.create(seance=seance, adherent=self.adherent, statut='present')

    def test_statistiques_individuelles_score(self):
        InscriptionActivite.objects.create(adherent=self.adherent, activite=self.course, saison=self.saison)
        s1 = Seance.objects.create(club=self.club, saison=self.saison, activite=self.course, date=date(2025, 10, 10))
        s2 = Seance.objects.create(club=self.club, saison=self.saison, activite=self.course, date=date(2025, 10, 17))
        Presence.objects.create(seance=s1, adherent=self.adherent, statut='present')
        Presence.objects.create(seance=s2, adherent=self.adherent, statut='excuse')
        stats = statistiques_individuelles(self.adherent, saison=self.saison)
        self.assertEqual(stats['score'], 1.5)
        self.assertEqual(stats['score_moyen'], 75.0)

    def test_seance_annulee_exclue_statistiques(self):
        InscriptionActivite.objects.create(adherent=self.adherent, activite=self.course, saison=self.saison)
        s1 = Seance.objects.create(club=self.club, saison=self.saison, activite=self.course, date=date(2025, 10, 10))
        Presence.objects.create(seance=s1, adherent=self.adherent, statut='present')
        s2 = Seance.objects.create(club=self.club, saison=self.saison, activite=self.course, date=date(2025, 10, 17), annulee=True, motif_annulation='meteo')
        stats = statistiques_individuelles(self.adherent, saison=self.saison)
        self.assertEqual(stats['total'], 1)


class InterfaceTests(BaseClubTest):
    def test_pages_saisons_activites_pointage_accessibles(self):
        for name in ['club:liste_saisons', 'club:liste_activites', 'club:liste_pointage']:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200)

    def test_pointage_cree_uniquement_adherents_eligibles(self):
        InscriptionActivite.objects.create(adherent=self.adherent, activite=self.course, saison=self.saison)
        seance = Seance.objects.create(club=self.club, saison=self.saison, activite=self.course, date=date(2025, 10, 10))
        response = self.client.get(reverse('club:pointer_seance', args=[seance.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Presence.objects.filter(seance=seance).count(), 1)

    def test_inscription_groupe_activite(self):
        autre = Adherent.objects.create(club=self.club, prenom='Jean', nom='Martin', email='jean@example.fr')
        response = self.client.post(reverse('club:inscription_groupe_activite'), {
            'action': 'enregistrer',
            'saison': self.saison.id,
            'activite': self.course.id,
            'date_debut_defaut': '2025-09-01',
            'adherents': [str(self.adherent.id)],
            f'date_debut_{self.adherent.id}': '2025-10-01',
            f'date_debut_{autre.id}': '2025-09-01',
        })
        self.assertEqual(response.status_code, 302)
        inscription = InscriptionActivite.objects.get(adherent=self.adherent, activite=self.course, saison=self.saison)
        self.assertEqual(inscription.date_debut, date(2025, 10, 1))
        self.assertFalse(InscriptionActivite.objects.filter(adherent=autre, activite=self.course, saison=self.saison, active=True).exists())


    def test_retrait_inscription_sans_presence_supprime(self):
        inscription = InscriptionActivite.objects.create(adherent=self.adherent, activite=self.course, saison=self.saison)
        response = self.client.post(reverse('club:retirer_inscription', args=[inscription.id]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(InscriptionActivite.objects.filter(pk=inscription.id).exists())

    def test_retrait_inscription_avec_presence_cloture_sans_supprimer(self):
        inscription = InscriptionActivite.objects.create(adherent=self.adherent, activite=self.course, saison=self.saison)
        seance = Seance.objects.create(club=self.club, saison=self.saison, activite=self.course, date=date(2025, 10, 10))
        Presence.objects.create(seance=seance, adherent=self.adherent, statut='present')
        response = self.client.post(reverse('club:retirer_inscription', args=[inscription.id]), {'date_retrait': '2025-10-10'})
        self.assertEqual(response.status_code, 302)
        inscription.refresh_from_db()
        self.assertFalse(inscription.active)
        self.assertEqual(inscription.date_fin, date(2025, 10, 10))

    def test_import_google_contacts_selection(self):
        csv_data = 'Name,Given Name,Family Name,E-mail 1 - Value,Phone 1 - Value\nJean Martin,Jean,Martin,jean@example.fr,0600000000\nPaul Test,Paul,Test,paul@example.fr,0611111111\n'
        uploaded = SimpleUploadedFile('contacts.csv', csv_data.encode('utf-8'), content_type='text/csv')
        response = self.client.post(reverse('club:import_google_contacts'), {'phase':'preview','club': self.club.id, 'statut':'actif', 'fichier': uploaded})
        self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse('club:import_google_contacts'), {'phase':'confirm', 'contacts': ['1']})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Adherent.objects.filter(email='jean@example.fr').exists())
        self.assertFalse(Adherent.objects.filter(email='paul@example.fr').exists())

class SondageWhatsAppTests(BaseClubTest):
    def test_message_whatsapp_seance_contient_lieux_et_pique_nique(self):
        seance = Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 10, 12),
            heure_debut='09:30',
            lieu_rendez_vous="Château d'eau, Le Croisic",
            lieu_seance='Parcours côtier au Croisic',
            pique_nique_possible=True,
            precisions_sondage='Prévoir eau et coupe-vent.',
        )
        message = seance.message_whatsapp_sondage()
        self.assertIn("Château d'eau", message)
        self.assertIn('Parcours côtier', message)
        self.assertIn('pique-nique', message.lower())
        self.assertIn('Prévoir eau', message)

    def test_page_sondages_accessible(self):
        response = self.client.get(reverse('club:liste_sondages'))
        self.assertEqual(response.status_code, 200)
