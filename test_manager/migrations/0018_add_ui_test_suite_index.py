# Add indexes for new ui_test_suite field

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("test_manager", "0017_uitestresult_suite_fields"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="uitestresult",
            index=models.Index(fields=["ui_test_suite", "-created_at"], name="test_manager_ui_test_suite_created_idx"),
        ),
    ]
