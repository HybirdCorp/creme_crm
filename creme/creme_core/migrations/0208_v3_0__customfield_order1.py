from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('creme_core', '0207_v3_0__role_deactivation_reason2'),
    ]

    operations = [
        migrations.AddField(
            model_name='customfield',
            name='enum_order',
            field=models.PositiveSmallIntegerField(
                verbose_name='Order of choices',
                choices=[
                    (1, 'Creation order'), (2, 'Alphabetical order'), (3, 'Manual order'),
                ],
                default=1,
            ),
        ),
        migrations.AddField(
            model_name='customfieldenumvalue',
            name='order',
            field=models.PositiveIntegerField(default=1, editable=False),
        ),
    ]
