# Presets used to be hand written json. They are now saved from the workload
# creation page, so every EngineConfig starts over with empty presets.

from django.db import migrations

PRESET_TYPES = [ 'test_presets', 'tune_presets', 'datagen_presets' ]


def wipe_presets(apps, schema_editor):
    EngineConfig = apps.get_model('OpenBench', 'EngineConfig')
    EngineConfig.objects.update(presets={ x : {} for x in PRESET_TYPES })


class Migration(migrations.Migration):

    dependencies = [
        ('OpenBench', '0019_test_isa_uarch_regex'),
    ]

    operations = [
        # The old presets are not recoverable, and nothing is undone on reverse
        migrations.RunPython(wipe_presets, migrations.RunPython.noop),
    ]
