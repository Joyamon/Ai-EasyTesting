from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, modify_settings, override_settings
from rest_framework.test import APIClient

from test_manager.model.models import Notification, Project
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog
from test_manager.email_backends import login_smtp_connection
from test_manager.tasks import send_task_notification_email


class SettingsTests(TestCase):
    def test_csrf_middleware_is_enabled(self):
        self.assertIn(
            "django.middleware.csrf.CsrfViewMiddleware",
            settings.MIDDLEWARE,
        )

    def test_default_email_transport_uses_ssl_port(self):
        self.assertEqual(
            settings.EMAIL_BACKEND,
            "test_manager.email_backends.CompatibleSMTPEmailBackend",
        )
        self.assertEqual(settings.EMAIL_PORT, 465)
        self.assertTrue(settings.EMAIL_USE_SSL)
        self.assertFalse(settings.EMAIL_USE_TLS)
        self.assertEqual(settings.EMAIL_AUTH_METHOD, "auto")


class SMTPAuthStrategyTests(TestCase):
    class FakeQQConnection:
        esmtp_features = {"auth": "LOGIN PLAIN"}

        def __init__(self):
            self.auth_calls = []
            self.ehlo_called = False

        def ehlo_or_helo_if_needed(self):
            self.ehlo_called = True

        def has_extn(self, name):
            return name == "auth"

        def auth_login(self, challenge=None):
            return self.user if challenge is None else self.password

        def auth(self, mechanism, authobject, initial_response_ok=True):
            self.auth_calls.append((mechanism, initial_response_ok))
            return 235, b"ok"

    class FakeDefaultConnection:
        def __init__(self):
            self.login_calls = []

        def login(self, username, password, initial_response_ok=True):
            self.login_calls.append((username, password, initial_response_ok))
            return 235, b"ok"

    def test_auto_uses_auth_login_for_qq_mail(self):
        connection = self.FakeQQConnection()

        login_smtp_connection(connection, "user@qq.com", "auth-code", "smtp.qq.com")

        self.assertTrue(connection.ehlo_called)
        self.assertEqual(connection.user, "user@qq.com")
        self.assertEqual(connection.password, "auth-code")
        self.assertEqual(connection.auth_calls, [("LOGIN", False)])

    def test_auto_keeps_django_default_for_non_qq_hosts(self):
        connection = self.FakeDefaultConnection()

        login_smtp_connection(connection, "user@example.com", "password", "smtp.example.com")

        self.assertEqual(
            connection.login_calls,
            [("user@example.com", "password", True)],
        )


class ProjectModelTests(TestCase):
    def test_project_counts_generator_requirements_and_cases(self):
        from generator.models import Requirement, TestCase as GeneratedTestCase

        user = get_user_model().objects.create_user(username="tester")
        project = Project.objects.create(name="Demo", created_by=user)
        requirement = Requirement.objects.create(project=project, title="Login")
        GeneratedTestCase.objects.create(
            requirement=requirement,
            title="Valid login",
            steps=["open login page"],
            expected_result="login succeeds",
        )

        self.assertEqual(project.requirement_count(), 1)
        self.assertEqual(project.case_count(), 1)


@modify_settings(
    MIDDLEWARE={"remove": "test_manager.middleware.VisitorTrackingMiddleware"}
)
class NotificationApiTests(TestCase):
    def test_notification_queryset_is_limited_to_current_user(self):
        User = get_user_model()
        owner = User.objects.create_user(username="owner", password="pwd")
        other = User.objects.create_user(username="other", password="pwd")
        Notification.objects.create(user=owner, title="mine", message="visible")
        Notification.objects.create(user=other, title="theirs", message="hidden")

        client = APIClient()
        client.force_authenticate(owner)
        response = client.get("/api/notifications/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["title"], "mine")


class ScheduledTaskEmailTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="scheduler")
        self.task = ScheduledTask.objects.create(
            name="Nightly",
            suite_type="api",
            schedule_type="daily",
            send_email_notification=True,
            notification_emails="owner@example.com",
            created_by=self.user,
        )
        self.execution_log = TaskExecutionLog.objects.create(
            scheduled_task=self.task,
            status="success",
        )

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="",
        EMAIL_HOST_USER="",
    )
    def test_notification_email_skips_when_sender_is_empty(self):
        send_task_notification_email(self.execution_log.id)
        self.execution_log.refresh_from_db()

        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(self.execution_log.email_sent)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="",
        EMAIL_HOST_USER="sender@example.com",
    )
    def test_notification_email_uses_email_host_user_as_sender_fallback(self):
        send_task_notification_email(self.execution_log.id)
        self.execution_log.refresh_from_db()

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].from_email, "sender@example.com")
        self.assertEqual(mail.outbox[0].to, ["owner@example.com"])
        self.assertTrue(self.execution_log.email_sent)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="EasyTesting <sender@example.com>",
        EMAIL_HOST_USER="",
    )
    def test_notification_email_accepts_display_name_sender(self):
        send_task_notification_email(self.execution_log.id)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].from_email, "EasyTesting <sender@example.com>")
