from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        (
            "club",
            "0005_alter_benevolemanifestation_participe_repas_and_more",
        ),
    ]

    operations = [
        migrations.AddField(
            model_name="adhesionsaison",
            name="profil",
            field=models.CharField(
                choices=[
                    ("membre", "Membre / adhérent"),
                    ("pratiquant", "Membre pratiquant"),
                    ("soutien", "Membre de soutien"),
                    ("benevole", "Bénévole"),
                    ("dirigeant", "Dirigeant / responsable"),
                    ("ponctuel", "Participant ponctuel"),
                    ("invite", "Invité / séance découverte"),
                    ("autre", "Autre profil"),
                ],
                default="membre",
                help_text=(
                    "Le profil décrit le lien avec l’association, "
                    "indépendamment des activités éventuellement pratiquées."
                ),
                max_length=30,
                verbose_name="Profil dans l’association",
            ),
        ),
        migrations.AddField(
            model_name="adhesionsaison",
            name="inclure_statistiques",
            field=models.BooleanField(
                default=True,
                help_text=(
                    "Décochez pour les participants ponctuels, invités, "
                    "membres de soutien ou toute personne à exclure des "
                    "indicateurs réguliers."
                ),
                verbose_name="Inclure dans les statistiques régulières",
            ),
        ),
        migrations.AlterField(
            model_name="adherent",
            name="date_inscription",
            field=models.DateField(
                blank=True,
                null=True,
                verbose_name="Date de première adhésion connue",
            ),
        ),
        migrations.AlterField(
            model_name="adhesionsaison",
            name="date_adhesion",
            field=models.DateField(
                verbose_name="Date d'adhésion, renouvellement ou réadhésion",
            ),
        ),
        migrations.AlterField(
            model_name="adhesionsaison",
            name="statut",
            field=models.CharField(
                choices=[
                    ("actif", "Adhésion active"),
                    ("non_renouvele", "Non renouvelé"),
                    ("suspendu", "Suspendu"),
                    ("termine", "Adhésion terminée"),
                ],
                default="actif",
                max_length=30,
                verbose_name="Statut administratif",
            ),
        ),
        migrations.AddIndex(
            model_name="adhesionsaison",
            index=models.Index(
                fields=["saison", "statut", "profil"],
                name="adh_sais_stat_prof_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="adhesionsaison",
            index=models.Index(
                fields=["saison", "inclure_statistiques"],
                name="club_adh_saison_stats_idx",
            ),
        ),
    ]
