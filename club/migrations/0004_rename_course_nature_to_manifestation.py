import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        (
            "club",
            "0003_remove_lieuseance_unique_lieu_seance_nom_commune_type_and_more",
        ),
    ]

    operations = [
        # 1. Renommer les modèles sans perdre les tables ni les données.
        migrations.RenameModel(
            old_name="CourseNature",
            new_name="Manifestation",
        ),
        migrations.RenameModel(
            old_name="ServiceCourseNature",
            new_name="ServiceManifestation",
        ),
        migrations.RenameModel(
            old_name="BenevoleCourseNature",
            new_name="BenevoleManifestation",
        ),

        # 2. Supprimer les contraintes et index utilisant encore "course".
        migrations.RemoveIndex(
            model_name="benevolemanifestation",
            name="club_benevo_course__36b9f1_idx",
        ),
        migrations.RemoveIndex(
            model_name="benevolemanifestation",
            name="club_benevo_source_8823f2_idx",
        ),
        migrations.RemoveConstraint(
            model_name="benevolemanifestation",
            name="unique_benevole_course_adherent",
        ),
        migrations.RemoveIndex(
            model_name="manifestation",
            name="club_course_club_id_998f23_idx",
        ),

        # 3. Renommer les clés étrangères.
        migrations.RenameField(
            model_name="servicemanifestation",
            old_name="course",
            new_name="manifestation",
        ),
        migrations.RenameField(
            model_name="benevolemanifestation",
            old_name="course",
            new_name="manifestation",
        ),

        # 4. Ajouter le type générique.
        migrations.AddField(
            model_name="manifestation",
            name="type_manifestation",
            field=models.CharField(
                choices=[
                    ("course", "Course sportive"),
                    ("trail", "Trail / course nature"),
                    ("randonnee", "Randonnée"),
                    ("marche", "Marche"),
                    ("cyclo", "Événement cycliste"),
                    ("triathlon", "Triathlon / multisport"),
                    ("tournoi", "Tournoi"),
                    ("festival", "Festival"),
                    ("kermesse", "Kermesse"),
                    ("collecte", "Collecte / action caritative"),
                    ("forum", "Forum des associations"),
                    ("salon", "Salon / exposition"),
                    ("gala", "Gala / spectacle"),
                    (
                        "journee_portes_ouvertes",
                        "Journée portes ouvertes",
                    ),
                    (
                        "organisation_interne",
                        "Organisation interne",
                    ),
                    ("autre", "Autre manifestation"),
                ],
                default="trail",
                max_length=40,
                verbose_name="Type de manifestation",
            ),
        ),

        # 5. Mettre à jour les champs du modèle principal.
        migrations.AlterField(
            model_name="manifestation",
            name="club",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="manifestations",
                to="club.club",
                verbose_name="Association",
            ),
        ),
        migrations.AlterField(
            model_name="manifestation",
            name="saison",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="manifestations",
                to="club.saisonsportive",
                verbose_name="Saison sportive",
            ),
        ),
        migrations.AlterField(
            model_name="manifestation",
            name="nom",
            field=models.CharField(
                max_length=180,
                verbose_name="Nom de la manifestation",
            ),
        ),
        migrations.AlterField(
            model_name="manifestation",
            name="date",
            field=models.DateField(
                verbose_name="Date de la manifestation",
            ),
        ),
        migrations.AlterField(
            model_name="manifestation",
            name="repas_benevoles_prevu",
            field=models.BooleanField(
                default=True,
                verbose_name="Repas des bénévoles prévu",
            ),
        ),
        migrations.AlterField(
            model_name="manifestation",
            name="demande_taille_tshirt",
            field=models.BooleanField(
                default=False,
                verbose_name="Demander la taille de tee-shirt",
            ),
        ),
        migrations.AlterField(
            model_name="manifestation",
            name="active",
            field=models.BooleanField(
                default=True,
                verbose_name="Manifestation active",
            ),
        ),

        # 6. Mettre à jour les relations des services et bénévoles.
        migrations.AlterField(
            model_name="servicemanifestation",
            name="manifestation",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="services",
                to="club.manifestation",
                verbose_name="Manifestation",
            ),
        ),
        migrations.AlterField(
            model_name="benevolemanifestation",
            name="manifestation",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="benevoles",
                to="club.manifestation",
                verbose_name="Manifestation",
            ),
        ),
        migrations.AlterField(
            model_name="benevolemanifestation",
            name="service",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="benevoles",
                to="club.servicemanifestation",
                verbose_name="Service",
            ),
        ),
        migrations.AlterField(
            model_name="benevolemanifestation",
            name="adherent",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="benevolats_manifestations",
                to="club.adherent",
                verbose_name="Adhérent",
            ),
        ),
        migrations.AlterField(
            model_name="benevolemanifestation",
            name="source",
            field=models.CharField(
                choices=[
                    ("adherent", "Adhérent"),
                    ("externe", "Externe à l'association"),
                ],
                default="adherent",
                max_length=20,
                verbose_name="Origine",
            ),
        ),

        # 7. Mettre à jour les libellés et tris.
        migrations.AlterModelOptions(
            name="manifestation",
            options={
                "ordering": ["-date", "nom"],
                "verbose_name": "Manifestation",
                "verbose_name_plural": "Manifestations",
            },
        ),
        migrations.AlterModelOptions(
            name="servicemanifestation",
            options={
                "ordering": [
                    "ordre_affichage",
                    "type_service",
                    "nom",
                ],
                "verbose_name": "Service de manifestation",
                "verbose_name_plural": "Services de manifestation",
            },
        ),
        migrations.AlterModelOptions(
            name="benevolemanifestation",
            options={
                "ordering": [
                    "manifestation",
                    "service__ordre_affichage",
                    "nom",
                    "prenom",
                ],
                "verbose_name": "Bénévole de manifestation",
                "verbose_name_plural": "Bénévoles de manifestation",
            },
        ),

        # 8. Recréer les index avec les nouveaux champs.
        migrations.AddIndex(
            model_name="manifestation",
            index=models.Index(
                fields=["club", "saison", "date"],
                name="club_manife_club_id_dc1493_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="manifestation",
            index=models.Index(
                fields=["club", "type_manifestation", "active"],
                name="club_manife_club_id_ebf6c4_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="servicemanifestation",
            index=models.Index(
                fields=[
                    "manifestation",
                    "ordre_affichage",
                    "type_service",
                ],
                name="club_servic_manifes_16c2a9_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="benevolemanifestation",
            index=models.Index(
                fields=["manifestation", "disponibilite"],
                name="club_benevo_manifes_9095da_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="benevolemanifestation",
            index=models.Index(
                fields=["source", "nom", "prenom"],
                name="club_benevo_source_bb47cf_idx",
            ),
        ),

        # 9. Recréer la contrainte avec le nouveau champ.
        migrations.AddConstraint(
            model_name="benevolemanifestation",
            constraint=models.UniqueConstraint(
                condition=models.Q(adherent__isnull=False),
                fields=("manifestation", "adherent"),
                name="unique_benevole_manifestation_adherent",
            ),
        ),
    ]