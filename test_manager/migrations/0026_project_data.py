# Generated manually on 2026-05-11
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("test_manager", "0025_remove_project_data_alter_testreport_pdf_file"),
    ]

    operations = [
        migrations.AddField(
            model_name="project",
            name="data",
            field=models.JSONField(
                blank=True,
                default=dict,
                verbose_name="推送数据",
                db_comment="任务管理系统推送的原始数据",
            ),
        ),
    ]
