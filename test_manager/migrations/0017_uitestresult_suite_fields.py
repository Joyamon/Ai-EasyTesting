# Generated manually for UITestResult model changes

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("test_manager", "0016_ui_test_suite"),
    ]

    operations = [
        # 1. test_run 改为 nullable（已有数据不再强制要求）
        migrations.AlterField(
            model_name="uitestresult",
            name="test_run",
            field=models.ForeignKey(
                blank=True,
                db_comment="所属测试运行（单个用例执行时关联）",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="ui_results",
                to="test_manager.testrun",
                verbose_name="测试运行",
            ),
        ),
        # 2. 新增 ui_test_suite 外键
        migrations.AddField(
            model_name="uitestresult",
            name="ui_test_suite",
            field=models.ForeignKey(
                blank=True,
                db_comment="所属UI测试套件（套件执行时关联）",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="ui_results",
                to="test_manager.uitestsuite",
                verbose_name="UI测试套件",
            ),
        ),
        # 3. 新增套件执行汇总字段
        migrations.AddField(
            model_name="uitestresult",
            name="suite_start_time",
            field=models.DateTimeField(
                blank=True,
                db_comment="套件执行的开始时间（仅在套件执行时使用）",
                null=True,
                verbose_name="套件执行开始时间",
            ),
        ),
        migrations.AddField(
            model_name="uitestresult",
            name="suite_end_time",
            field=models.DateTimeField(
                blank=True,
                db_comment="套件执行的结束时间（仅在套件执行时使用）",
                null=True,
                verbose_name="套件执行结束时间",
            ),
        ),
        migrations.AddField(
            model_name="uitestresult",
            name="suite_total_cases",
            field=models.IntegerField(
                db_comment="套件执行时的总用例数",
                default=0,
                verbose_name="套件总用例数",
            ),
        ),
        migrations.AddField(
            model_name="uitestresult",
            name="suite_passed_cases",
            field=models.IntegerField(
                db_comment="套件执行时通过的用例数",
                default=0,
                verbose_name="套件通过用例数",
            ),
        ),
        migrations.AddField(
            model_name="uitestresult",
            name="suite_failed_cases",
            field=models.IntegerField(
                db_comment="套件执行时失败的用例数",
                default=0,
                verbose_name="套件失败用例数",
            ),
        ),
    ]
