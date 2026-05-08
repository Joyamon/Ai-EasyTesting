# Generated manually on 2026-05-08
from django.db import migrations, models


def _report_pdf_upload_path(instance, filename):
    import os, time
    safe_name = "".join(c if c.isalnum() or c in ('_', '-') else '_' for c in instance.name)
    return os.path.join(
        'reports/pdf',
        str(instance.project_id) if instance.project_id else 'unknown',
        f"{int(time.time())}_{safe_name[:40]}.pdf",
    )


class Migration(migrations.Migration):
    dependencies = [
        ("test_manager", "0022_db_connections"),
    ]

    operations = [
        migrations.AddField(
            model_name="testreport",
            name="pdf_file",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to=_report_pdf_upload_path,
                verbose_name="PDF文件",
                db_comment="PDF格式报告文件",
            ),
        ),
    ]
