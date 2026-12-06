from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('OpenBench', '0020_wipe_engine_presets'),
    ]

    operations = [
        migrations.AddField(
            model_name='engineconfig',
            name='owner',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='owned_engines', to=settings.AUTH_USER_MODEL),
        ),
    ]
