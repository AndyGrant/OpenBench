# Set the base_branch of every existing test and datagen preset to master.
# Tune presets have no base side, and so are left alone.

from django.db import migrations

PRESET_TYPES = [ 'test_presets', 'datagen_presets' ]


def set_base_branch(apps, schema_editor):

    EngineConfig = apps.get_model('OpenBench', 'EngineConfig')

    for config in EngineConfig.objects.all():

        for preset_type in PRESET_TYPES:
            for preset in (config.presets or {}).get(preset_type, {}).values():
                preset['base_branch'] = 'master'

        config.save(update_fields=['presets'])


class Migration(migrations.Migration):

    dependencies = [
        ('OpenBench', '0021_engineconfig_owner'),
    ]

    operations = [
        # The previous values are not kept, and nothing is undone on reverse
        migrations.RunPython(set_base_branch, migrations.RunPython.noop),
    ]
