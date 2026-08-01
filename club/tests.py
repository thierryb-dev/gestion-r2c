from datetime import date

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from organizations.models import Organization, OrganizationMembership

from club.models import (
    Activite,
    Adherent,
    AdhesionSaison,
    Club,
    ConfigurationGouvernance,
    FonctionConseilAdministration,
    MembreConseilAdministration,
    SiegeConseilAdministration,
    InscriptionActivite,
    Presence,
    SaisonSportive,
    Seance,
)
from club.statistics import statistiques_individuelles


User = get_user_model()


class BaseClubTest(TestCase):
    """Jeu de données commun conforme à l'architecture multi-tenant."""

    @classmethod
    def setUpTestData(cls):
        call_command("creer_roles_club", verbosity=0)

        cls.organization = Organization.objects.create(
            name="Association sportive de test",
            slug="association-sportive-test",
            organization_type=Organization.OrganizationType.SPORT,
            city="Le Croisic",
            is_active=True,
        )

        cls.club = Club.objects.create(
            organization=cls.organization,
            nom="Association sportive de test",
            ville="Le Croisic",
        )

        cls.saison = SaisonSportive.objects.create(
            club=cls.club,
            nom="2025-2026",
            date_debut=date(2025, 9, 1),
            date_fin=date(2026, 8, 31),
            active=True,
        )

        cls.course = Activite.objects.create(
            club=cls.club,
            nom="Course à pied",
        )
        cls.marche = Activite.objects.create(
            club=cls.club,
            nom="Marche",
        )

        cls.adherent = Adherent.objects.create(
            club=cls.club,
            prenom="Marie",
            nom="Durand",
            email="marie@example.fr",
        )
        cls.adhesion = AdhesionSaison.objects.create(
            adherent=cls.adherent,
            saison=cls.saison,
            date_adhesion=cls.saison.date_debut,
            statut="actif",
        )

        cls.user = User.objects.create_user(
            username="admin",
            password="admin-test-password",
        )
        cls.user.is_staff = True
        cls.user.save(update_fields=["is_staff"])
        cls.user.groups.add(
            Group.objects.get(name="Club - Administrateur")
        )

        cls.membership = OrganizationMembership.objects.create(
            organization=cls.organization,
            user=cls.user,
            role=OrganizationMembership.Role.OWNER,
            is_active=True,
        )

    def setUp(self):
        self.client.force_login(self.user)


class ContraintesMetierTests(BaseClubTest):
    def test_date_debut_inscription_par_defaut_debut_saison(self):
        inscription = InscriptionActivite.objects.create(
            adherent=self.adherent,
            activite=self.course,
            saison=self.saison,
        )
        self.assertEqual(inscription.date_debut, self.saison.date_debut)

    def test_multi_activites_meme_adherent(self):
        InscriptionActivite.objects.create(
            adherent=self.adherent,
            activite=self.course,
            saison=self.saison,
        )
        InscriptionActivite.objects.create(
            adherent=self.adherent,
            activite=self.marche,
            saison=self.saison,
        )
        self.assertEqual(self.adherent.inscriptions_activites.count(), 2)

    def test_pointage_filtre_par_activite_et_date(self):
        InscriptionActivite.objects.create(
            adherent=self.adherent,
            activite=self.course,
            saison=self.saison,
            date_debut=date(2025, 10, 1),
        )
        avant = Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 9, 20),
        )
        apres = Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 10, 20),
        )

        self.assertNotIn(self.adherent, avant.adherents_a_pointer())
        self.assertIn(self.adherent, apres.adherents_a_pointer())

    def test_presence_refuse_adherent_non_inscrit(self):
        seance = Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 10, 10),
        )

        with self.assertRaises(ValidationError):
            Presence.objects.create(
                seance=seance,
                adherent=self.adherent,
                statut="present",
            )

    def test_statistiques_individuelles_score(self):
        InscriptionActivite.objects.create(
            adherent=self.adherent,
            activite=self.course,
            saison=self.saison,
        )
        seance_presente = Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 10, 10),
        )
        seance_excusee = Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 10, 17),
        )
        Presence.objects.create(
            seance=seance_presente,
            adherent=self.adherent,
            statut="present",
        )
        Presence.objects.create(
            seance=seance_excusee,
            adherent=self.adherent,
            statut="excuse",
        )

        stats = statistiques_individuelles(
            self.adherent,
            saison=self.saison,
        )

        self.assertEqual(stats["score"], 1.5)
        self.assertEqual(stats["score_moyen"], 75.0)

    def test_seance_annulee_exclue_statistiques(self):
        InscriptionActivite.objects.create(
            adherent=self.adherent,
            activite=self.course,
            saison=self.saison,
        )
        seance_active = Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 10, 10),
        )
        Presence.objects.create(
            seance=seance_active,
            adherent=self.adherent,
            statut="present",
        )
        Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 10, 17),
            annulee=True,
            motif_annulation="meteo",
        )

        stats = statistiques_individuelles(
            self.adherent,
            saison=self.saison,
        )

        self.assertEqual(stats["total"], 1)


class InterfaceTests(BaseClubTest):
    def test_pages_saisons_activites_pointage_accessibles(self):
        for route_name in (
            "club:liste_saisons",
            "club:liste_activites",
            "club:liste_pointage",
        ):
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)

    def test_pointage_cree_uniquement_adherents_eligibles(self):
        InscriptionActivite.objects.create(
            adherent=self.adherent,
            activite=self.course,
            saison=self.saison,
        )
        seance = Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 10, 10),
        )

        response = self.client.get(
            reverse("club:pointer_seance", args=[seance.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            Presence.objects.filter(seance=seance).count(),
            1,
        )

    def test_inscription_groupe_activite(self):
        autre = Adherent.objects.create(
            club=self.club,
            prenom="Jean",
            nom="Martin",
            email="jean@example.fr",
        )
        AdhesionSaison.objects.create(
            adherent=autre,
            saison=self.saison,
            date_adhesion=self.saison.date_debut,
            statut="actif",
        )

        response = self.client.post(
            reverse("club:inscription_groupe_activite"),
            {
                "action": "enregistrer",
                "saison": self.saison.pk,
                "activite": self.course.pk,
                "date_debut_defaut": "2025-09-01",
                "adherents": [str(self.adherent.pk)],
                f"date_debut_{self.adherent.pk}": "2025-10-01",
                f"date_debut_{autre.pk}": "2025-09-01",
            },
        )

        self.assertEqual(response.status_code, 302)

        inscription = InscriptionActivite.objects.get(
            adherent=self.adherent,
            activite=self.course,
            saison=self.saison,
        )
        self.assertEqual(inscription.date_debut, date(2025, 10, 1))
        self.assertFalse(
            InscriptionActivite.objects.filter(
                adherent=autre,
                activite=self.course,
                saison=self.saison,
                active=True,
            ).exists()
        )

    def test_retrait_inscription_sans_presence_supprime(self):
        inscription = InscriptionActivite.objects.create(
            adherent=self.adherent,
            activite=self.course,
            saison=self.saison,
        )

        response = self.client.post(
            reverse("club:retirer_inscription", args=[inscription.pk])
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            InscriptionActivite.objects.filter(pk=inscription.pk).exists()
        )

    def test_retrait_inscription_avec_presence_cloture_sans_supprimer(self):
        inscription = InscriptionActivite.objects.create(
            adherent=self.adherent,
            activite=self.course,
            saison=self.saison,
        )
        seance = Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 10, 10),
        )
        Presence.objects.create(
            seance=seance,
            adherent=self.adherent,
            statut="present",
        )

        response = self.client.post(
            reverse("club:retirer_inscription", args=[inscription.pk]),
            {"date_retrait": "2025-10-10"},
        )

        self.assertEqual(response.status_code, 302)
        inscription.refresh_from_db()
        self.assertFalse(inscription.active)
        self.assertEqual(inscription.date_fin, date(2025, 10, 10))

    def test_import_google_contacts_selection(self):
        csv_data = (
            "Name,Given Name,Family Name,E-mail 1 - Value,"
            "Phone 1 - Value\n"
            "Jean Martin,Jean,Martin,jean@example.fr,0600000000\n"
            "Paul Test,Paul,Test,paul@example.fr,0611111111\n"
        )
        uploaded = SimpleUploadedFile(
            "contacts.csv",
            csv_data.encode("utf-8"),
            content_type="text/csv",
        )

        preview_response = self.client.post(
            reverse("club:import_google_contacts"),
            {
                "phase": "preview",
                "club": self.club.pk,
                "statut": "actif",
                "fichier": uploaded,
            },
        )
        self.assertEqual(preview_response.status_code, 200)

        confirm_response = self.client.post(
            reverse("club:import_google_contacts"),
            {
                "phase": "confirm",
                "contacts": ["1"],
            },
        )
        self.assertEqual(confirm_response.status_code, 302)
        self.assertTrue(
            Adherent.objects.filter(email="jean@example.fr").exists()
        )
        self.assertFalse(
            Adherent.objects.filter(email="paul@example.fr").exists()
        )


class SondageWhatsAppTests(BaseClubTest):
    def test_message_whatsapp_seance_contient_lieux_et_pique_nique(self):
        seance = Seance.objects.create(
            club=self.club,
            saison=self.saison,
            activite=self.course,
            date=date(2025, 10, 12),
            heure_debut="09:30",
            lieu_rendez_vous="Château d'eau, Le Croisic",
            lieu_seance="Parcours côtier au Croisic",
            pique_nique_possible=True,
            precisions_sondage="Prévoir eau et coupe-vent.",
        )

        message = seance.message_whatsapp_sondage()

        self.assertIn("Château d'eau", message)
        self.assertIn("Parcours côtier", message)
        self.assertIn("pique-nique", message.lower())
        self.assertIn("Prévoir eau", message)

    def test_page_sondages_accessible(self):
        response = self.client.get(reverse("club:liste_sondages"))
        self.assertEqual(response.status_code, 200)

class AdhesionSaasGeneriqueTests(BaseClubTest):
    def test_membre_sans_activite_reste_adherent(self):
        personne = Adherent.objects.create(
            club=self.club, prenom='Alex', nom='Soutien', email='alex@example.fr'
        )
        adhesion = AdhesionSaison.objects.create(
            adherent=personne, saison=self.saison,
            profil='soutien', statut='actif',
        )
        self.assertEqual(adhesion.date_adhesion, self.saison.date_debut)
        self.assertFalse(adhesion.inclure_statistiques)
        self.assertFalse(personne.inscriptions_activites.exists())

    def test_participant_ponctuel_exclu_du_pointage_regulier(self):
        personne = Adherent.objects.create(
            club=self.club, prenom='Pat', nom='Ponctuel', email='pat@example.fr'
        )
        AdhesionSaison.objects.create(
            adherent=personne, saison=self.saison,
            profil='ponctuel', statut='actif',
        )
        InscriptionActivite.objects.create(
            adherent=personne, activite=self.course, saison=self.saison,
        )
        seance = Seance.objects.create(
            club=self.club, saison=self.saison, activite=self.course,
            date=date(2025, 10, 10),
        )
        self.assertNotIn(personne, seance.adherents_a_pointer())

    def test_renouvellement_date_debut_saison(self):
        saison_suivante = SaisonSportive.objects.create(
            club=self.club, nom='2026-2027',
            date_debut=date(2026, 9, 1), date_fin=date(2027, 8, 31),
            active=False,
        )
        adhesion = AdhesionSaison.objects.create(
            adherent=self.adherent, saison=saison_suivante,
            profil='pratiquant', statut='actif',
        )
        self.assertEqual(adhesion.type_adhesion, 'renouvellement')
        self.assertEqual(adhesion.date_adhesion, saison_suivante.date_debut)

    def test_readhesion_apres_saison_sans_adhesion(self):
        SaisonSportive.objects.create(
            club=self.club, nom='2026-2027',
            date_debut=date(2026, 9, 1), date_fin=date(2027, 8, 31),
            active=False,
        )
        saison_retour = SaisonSportive.objects.create(
            club=self.club, nom='2027-2028',
            date_debut=date(2027, 9, 1), date_fin=date(2028, 8, 31),
            active=False,
        )
        adhesion = AdhesionSaison.objects.create(
            adherent=self.adherent, saison=saison_retour,
            profil='pratiquant', statut='actif',
        )
        self.assertEqual(adhesion.type_adhesion, 'readhesion')


class GouvernanceSaasTests(BaseClubTest):
    def test_fonctions_conservees_apres_modification(self):
        fonction = FonctionConseilAdministration.objects.create(
            club=self.club, nom='Trésorier', ordre_affichage=3,
        )
        membre = MembreConseilAdministration.objects.create(
            adherent=self.adherent, saison=self.saison,
            date_debut=self.saison.date_debut, date_fin=self.saison.date_fin,
        )
        membre.fonctions.set([fonction])
        membre.refresh_from_db()
        self.assertEqual(list(membre.fonctions.values_list('nom', flat=True)), ['Trésorier'])

    def test_configuration_sans_tiers_par_defaut(self):
        config = ConfigurationGouvernance.objects.create(club=self.club)
        self.assertEqual(config.mode_renouvellement, 'aucun')
        self.assertFalse(config.gestion_sieges)

    def test_cooptation_reprend_fin_du_mandat_sans_copier_fonction(self):
        ConfigurationGouvernance.objects.create(
            club=self.club, gestion_sieges=True,
            cooptation_autorisee=True,
            ratification_cooptation_obligatoire=True,
        )
        siege = SiegeConseilAdministration.objects.create(
            club=self.club, reference='S1',
            date_debut_mandat=self.saison.date_debut,
            date_fin_mandat=self.saison.date_fin,
        )
        fonction = FonctionConseilAdministration.objects.create(club=self.club, nom='Président')
        sortant = MembreConseilAdministration.objects.create(
            adherent=self.adherent, saison=self.saison, siege=siege,
            date_debut=self.saison.date_debut, date_fin=self.saison.date_fin,
            date_fin_reelle=date(2026, 1, 10), mode_sortie='demission', actif=False,
        )
        sortant.fonctions.add(fonction)
        remplacant = Adherent.objects.create(club=self.club, prenom='Paul', nom='Martin', email='paul.ca@example.fr')
        coopte = MembreConseilAdministration.objects.create(
            adherent=remplacant, saison=self.saison,
            remplace_mandat=sortant, mode_entree='coopte',
            date_debut=date(2026, 1, 11), date_cooptation=date(2026, 1, 11),
        )
        self.assertEqual(coopte.siege, siege)
        self.assertEqual(coopte.date_fin, sortant.date_fin)
        self.assertEqual(coopte.statut_ratification, 'provisoire')
        self.assertFalse(coopte.fonctions.exists())

    def test_fonctions_isolees_par_association(self):
        autre_organisation = Organization.objects.create(
            name="Autre association",
            slug="autre-association-gouvernance",
            organization_type=Organization.OrganizationType.SPORT,
            city="Gu?rande",
            is_active=True,
        )

        autre_club = Club.objects.create(
            organization=autre_organisation,
            nom="Autre association",
            ville="Gu?rande",
        )

        fonction_club_principal = (
            FonctionConseilAdministration.objects.create(
                club=self.club,
                nom="Pr?sident",
                ordre_affichage=1,
            )
        )

        fonction_autre_club = (
            FonctionConseilAdministration.objects.create(
                club=autre_club,
                nom="Pr?sident",
                ordre_affichage=1,
            )
        )

        self.assertNotEqual(
            fonction_club_principal.pk,
            fonction_autre_club.pk,
        )

        self.assertEqual(
            FonctionConseilAdministration.objects.filter(
                club=self.club,
                nom="Pr?sident",
            ).count(),
            1,
        )

        self.assertEqual(
            FonctionConseilAdministration.objects.filter(
                club=autre_club,
                nom="Pr?sident",
            ).count(),
            1,
        )

        self.assertFalse(
            FonctionConseilAdministration.objects.filter(
                club=self.club,
                pk=fonction_autre_club.pk,
            ).exists()
        )

