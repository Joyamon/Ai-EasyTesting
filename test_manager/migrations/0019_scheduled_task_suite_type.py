# ScheduledTask: add suite_type, ui_test_suite FK, make test_suite nullable

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("test_manager", "0018_add_ui_test_suite_index"),
    ]

    operations = [
        # 1. 新增 suite_type 字段（默认 'api'，保持向后兼容）
        migrations.AddField(
            model_name="scheduledtask",
            name="suite_type",
            field=models.CharField(
                choices=[('api', 'API 测试套件'), ('ui', 'UI 测试套件')],
                default='api',
                max_length=10,
                verbose_name="套件类型",
                db_comment="套件类型（api/ui）",
            ),
        ),
        # 2. test_suite 改为 nullable（UI 任务不关联 API 套件）
        migrations.AlterField(
            model_name="scheduledtask",
            name="test_suite",
            field=models.ForeignKey(
                blank=True,
                db_comment="API测试套件",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="scheduled_tasks",
                to="test_manager.testsuite",
                verbose_name="API测试套件",
            ),
        ),
        # 3. 新增 ui_test_suite FK
        migrations.AddField(
            model_name="scheduledtask",
            name="ui_test_suite",
            field=models.ForeignKey(
                blank=True,
                db_comment="UI测试套件",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="scheduled_tasks",
                to="test_manager.uitestsuite",
                verbose_name="UI测试套件",
            ),
        ),
    ]
