from django.db import migrations


def backfill_browser_type(apps, schema_editor):
    TestCase = apps.get_model('test_manager', 'TestCase')
    TestCase.objects.filter(browser_type='chrome').update(browser_type='chromium')


class Migration(migrations.Migration):

    dependencies = [
        ('test_manager', '0031_testrun_test_suite_run_alter_testcase_browser_type'),
    ]

    operations = [
        migrations.RunPython(backfill_browser_type, migrations.RunPython.noop),
    ]
