from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('web', '0022_mediaimportjob')]
    operations = [
        migrations.AddField(model_name='mediaimportjob', name='cookie_supplied', field=models.BooleanField(default=False, editable=False)),
        migrations.AddField(model_name='mediaimportjob', name='cover_uploaded', field=models.BooleanField(default=False, editable=False)),
    ]
