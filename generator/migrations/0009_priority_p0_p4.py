from django.db import migrations, models

LEGACY_TO_P = {
    'High': 'P1',
    'Medium': 'P2',
    'Low': 'P3',
}
P_TO_LEGACY = {
    'P0': 'High',
    'P1': 'High',
    'P2': 'Medium',
    'P3': 'Low',
    'P4': 'Low',
}


def forwards(apps, schema_editor):
    TestCase = apps.get_model('generator', 'TestCase')
    for legacy, target in LEGACY_TO_P.items():
        TestCase.objects.filter(priority=legacy).update(priority=target)


def backwards(apps, schema_editor):
    TestCase = apps.get_model('generator', 'TestCase')
    for target, legacy in P_TO_LEGACY.items():
        TestCase.objects.filter(priority=target).update(priority=legacy)


class Migration(migrations.Migration):

    dependencies = [
        ('generator', '0008_generationtask'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name='testcase',
            name='priority',
            field=models.CharField(
                choices=[
                    ('P0', 'P0'),
                    ('P1', 'P1'),
                    ('P2', 'P2'),
                    ('P3', 'P3'),
                    ('P4', 'P4'),
                ],
                default='P2',
                max_length=10,
                verbose_name='优先级',
            ),
        ),
    ]
