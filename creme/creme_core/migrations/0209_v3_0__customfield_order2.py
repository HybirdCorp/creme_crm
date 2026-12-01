from django.db import migrations

ENUM = 100
MULTI_ENUM = 101


def fix_orders(apps, schema_editor):
    CustomFieldEnumValue = apps.get_model('creme_core', 'CustomFieldEnumValue')

    for cf in apps.get_model('creme_core', 'CustomField').objects.filter(
        field_type__in=[ENUM, MULTI_ENUM],
    ):
        for order, evalue in enumerate(
            CustomFieldEnumValue.objects.filter(custom_field=cf).order_by('id'),
            start=1,
        ):
            evalue.order = order
            evalue.save()


class Migration(migrations.Migration):
    dependencies = [
        ('creme_core', '0208_v3_0__customfield_order1'),
    ]

    operations = [
        migrations.RunPython(fix_orders),

    ]
