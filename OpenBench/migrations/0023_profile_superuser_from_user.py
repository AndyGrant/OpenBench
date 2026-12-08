# Permissions are held by the Profile alone. Anyone whose Django User is a
# superuser, or staff, is made a superuser of their Profile.

from django.db import migrations
from django.db.models import Q


def copy_user_permissions(apps, schema_editor):
    Profile = apps.get_model('OpenBench', 'Profile')
    Profile.objects.filter(Q(user__is_superuser=True) | Q(user__is_staff=True)).update(superuser=True)


class Migration(migrations.Migration):

    dependencies = [
        ('OpenBench', '0022_presets_base_branch_master'),
    ]

    operations = [
        # Who was a superuser before is not kept, and nothing is undone on reverse
        migrations.RunPython(copy_user_permissions, migrations.RunPython.noop),
    ]
