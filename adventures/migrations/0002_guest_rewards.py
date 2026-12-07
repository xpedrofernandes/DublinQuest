# Add reward ledgers and nullable visit-method evidence; do not infer historical GPS visits.
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('adventures', '0001_initial'),
        ('places', '0002_alter_park_source_alter_place_source'),
    ]

    operations = [
        migrations.CreateModel(
            name='GuestRewards',
            fields=[
                ('owner_uuid', models.UUIDField(editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.AddField(
            model_name='adventurestop', name='gps_checked_in_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='GPSDiscovery',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('category', models.CharField(choices=[('street_art', 'Street art'), ('public_art', 'Public art and memorials'), ('heritage', 'Heritage and landmarks'), ('park', 'Parks')], max_length=20)),
                ('xp', models.PositiveSmallIntegerField(default=10)),
                ('earned_at', models.DateTimeField(auto_now_add=True)),
                ('place', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='gps_discoveries', to='places.place')),
                ('guest', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='discoveries', to='adventures.guestrewards')),
            ],
            options={'constraints': [models.UniqueConstraint(fields=('guest', 'place'), name='guest_place_reward_unique')]},
        ),
        migrations.CreateModel(
            name='AchievementUnlock',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(choices=[('first_steps', 'First Steps'), ('dublin_explorer', 'Dublin Explorer'), ('art_hunter', 'Art Hunter'), ('quest_complete', 'Quest Complete')], max_length=24)),
                ('xp', models.PositiveSmallIntegerField(default=0)),
                ('unlocked_at', models.DateTimeField(auto_now_add=True)),
                ('guest', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='achievements', to='adventures.guestrewards')),
            ],
            options={'constraints': [models.UniqueConstraint(fields=('guest', 'code'), name='guest_achievement_unique')]},
        ),
    ]
