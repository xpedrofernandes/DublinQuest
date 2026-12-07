"""Repair the physical default where the unpublished 0003 was already applied locally.

Fresh releases also get this default in 0003, so older serving code can keep
inserting quests throughout deployment. Keep it when rolling migration 0004 back.
"""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('adventures', '0003_adventure_planning')]

    operations = [migrations.RunSQL(
        sql="ALTER TABLE adventures_adventure ALTER COLUMN planning SET DEFAULT '{}'::jsonb",
        reverse_sql=migrations.RunSQL.noop,
    )]
