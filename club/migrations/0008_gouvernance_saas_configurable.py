import django.core.validators
import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


def tenantiser_fonctions(apps, schema_editor):
    Fonction = apps.get_model('club', 'FonctionConseilAdministration')
    Membre = apps.get_model('club', 'MembreConseilAdministration')
    through = Membre.fonctions.through
    for fonction in Fonction.objects.all().order_by('pk'):
        clubs = list(Membre.objects.filter(fonctions=fonction).values_list('saison__club_id', flat=True).distinct())
        if not clubs:
            continue
        fonction.club_id = clubs[0]
        fonction.save(update_fields=['club'])
        for club_id in clubs[1:]:
            copie = Fonction.objects.create(club_id=club_id, nom=fonction.nom, description=fonction.description, ordre_affichage=fonction.ordre_affichage, active=fonction.active)
            membres_ids = list(Membre.objects.filter(fonctions=fonction, saison__club_id=club_id).values_list('pk', flat=True))
            for membre_id in membres_ids:
                through.objects.get_or_create(membreconseiladministration_id=membre_id, fonctionconseiladministration_id=copie.pk)
                through.objects.filter(membreconseiladministration_id=membre_id, fonctionconseiladministration_id=fonction.pk).delete()

class Migration(migrations.Migration):
    dependencies = [('club', '0007_remove_adhesionsaison_club_adhesi_saison__dc78ae_idx_and_more')]
    operations = [
        migrations.AddField(model_name='fonctionconseiladministration', name='club', field=models.ForeignKey(blank=True, help_text='Vide uniquement pour les anciennes données à reclasser.', null=True, on_delete=django.db.models.deletion.CASCADE, related_name='fonctions_gouvernance', to='club.club', verbose_name='Association')),
        migrations.AlterField(model_name='fonctionconseiladministration', name='nom', field=models.CharField(max_length=80, verbose_name='Nom de la fonction')),
        migrations.CreateModel(name='ConfigurationGouvernance', fields=[('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')), ('mode_renouvellement', models.CharField(choices=[('aucun','Aucun cycle automatique'),('integral','Renouvellement intégral'),('tiers','Renouvellement par tiers'),('moitie','Renouvellement par moitié'),('colleges','Renouvellement par collèges'),('personnalise','Règle personnalisée')], default='aucun', max_length=20, verbose_name='Mode de renouvellement')), ('duree_mandat_annees', models.PositiveSmallIntegerField(default=3, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(12)], verbose_name='Durée indicative des mandats (années)')), ('gestion_sieges', models.BooleanField(default=False, help_text='Active le suivi des sièges, vacances et reliquats de mandat.', verbose_name='Gérer des sièges distincts')), ('cooptation_autorisee', models.BooleanField(default=True, verbose_name='Cooptation autorisée')), ('ratification_cooptation_obligatoire', models.BooleanField(default=True, verbose_name='Ratification de la cooptation obligatoire en AG')), ('libelle_instance', models.CharField(default="Conseil d'administration", help_text='Exemples : Conseil d’administration, Comité directeur, Bureau.', max_length=100, verbose_name="Nom de l'instance")), ('regle_personnalisee', models.TextField(blank=True, help_text='Description libre des règles prévues par les statuts.', verbose_name='Règle personnalisée')), ('actif', models.BooleanField(default=True, verbose_name='Module de gouvernance actif')), ('club', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='configuration_gouvernance', to='club.club', verbose_name='Association'))], options={'verbose_name':'Configuration de gouvernance','verbose_name_plural':'Configurations de gouvernance'}),
        migrations.CreateModel(name='SiegeConseilAdministration', fields=[('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')), ('reference', models.CharField(max_length=50, verbose_name='Référence du siège')), ('libelle', models.CharField(blank=True, max_length=120, verbose_name='Libellé')), ('groupe_renouvellement', models.CharField(blank=True, help_text='Exemples : Tiers A, Collège membres, Groupe 2027. Facultatif.', max_length=50, verbose_name='Groupe de renouvellement')), ('date_debut_mandat', models.DateField(blank=True, null=True, verbose_name='Début du mandat du siège')), ('date_fin_mandat', models.DateField(blank=True, null=True, verbose_name='Fin du mandat du siège')), ('actif', models.BooleanField(default=True, verbose_name='Siège actif')), ('notes', models.TextField(blank=True, verbose_name='Notes')), ('club', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='sieges_gouvernance', to='club.club', verbose_name='Association'))], options={'verbose_name':'Siège de gouvernance','verbose_name_plural':'Sièges de gouvernance','ordering':['reference']}),
        migrations.AddField(model_name='membreconseiladministration', name='siege', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='occupations', to='club.siegeconseiladministration', verbose_name='Siège occupé')),
        migrations.AddField(model_name='membreconseiladministration', name='remplace_mandat', field=models.ForeignKey(blank=True, help_text='Occupation interrompue dont le reliquat de mandat est repris.', null=True, on_delete=django.db.models.deletion.PROTECT, related_name='remplacements', to='club.membreconseiladministration', verbose_name='Remplace')),
        migrations.AddField(model_name='membreconseiladministration', name='mode_sortie', field=models.CharField(blank=True, choices=[('','—'),('fin_mandat','Fin de mandat'),('demission','Démission'),('deces','Décès'),('revocation','Révocation'),('perte_qualite','Perte de la qualité requise'),('non_ratification','Cooptation non ratifiée'),('autre','Autre')], max_length=30, verbose_name='Mode de sortie')),
        migrations.AddField(model_name='membreconseiladministration', name='motif_sortie', field=models.TextField(blank=True, verbose_name='Précisions sur la sortie')),
        migrations.AddField(model_name='membreconseiladministration', name='statut_ratification', field=models.CharField(choices=[('non_concerne','Non concerné'),('provisoire','Cooptation provisoire — à ratifier'),('ratifiee','Ratifiée par l’AG'),('refusee','Non ratifiée par l’AG')], default='non_concerne', max_length=20, verbose_name='Statut de ratification')),
        migrations.AddField(model_name='membreconseiladministration', name='decision_ag', field=models.TextField(blank=True, verbose_name='Décision / référence du procès-verbal')),
        migrations.RunPython(tenantiser_fonctions, migrations.RunPython.noop),
        migrations.AddConstraint(model_name='fonctionconseiladministration', constraint=models.UniqueConstraint(condition=Q(club__isnull=False), fields=('club','nom'), name='uniq_fonction_gouv_club_nom')),
        migrations.AddConstraint(model_name='siegeconseiladministration', constraint=models.UniqueConstraint(fields=('club','reference'), name='uniq_siege_gouv_club_ref')),
        migrations.AddConstraint(model_name='siegeconseiladministration', constraint=models.CheckConstraint(condition=Q(date_fin_mandat__isnull=True)|Q(date_debut_mandat__isnull=True)|Q(date_fin_mandat__gte=models.F('date_debut_mandat')), name='siege_gouv_fin_apres_debut')),
        migrations.AddIndex(model_name='fonctionconseiladministration', index=models.Index(fields=['club','active','ordre_affichage'], name='fonct_gouv_club_act_idx')),
        migrations.AddIndex(model_name='siegeconseiladministration', index=models.Index(fields=['club','actif','groupe_renouvellement'], name='siege_gouv_club_grp_idx')),
        migrations.AddIndex(model_name='membreconseiladministration', index=models.Index(fields=['siege','actif'], name='mandat_siege_actif_idx')),
        migrations.AddIndex(model_name='membreconseiladministration', index=models.Index(fields=['statut_ratification','actif'], name='mandat_ratifi_actif_idx')),
    ]
