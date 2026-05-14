import smtplib

from django.conf import settings
from django.core.mail.backends.smtp import DNS_NAME
from django.core.mail.backends.smtp import EmailBackend as DjangoSMTPEmailBackend


def _normalize_auth_method(method, host):
    method = (method or "auto").strip().lower()
    if method not in {"auto", "default", "login", "no_initial_response"}:
        return "auto"

    host = (host or "").strip().lower()
    if method == "auto" and host in {"smtp.qq.com", "smtp.exmail.qq.com"}:
        return "login"
    return method


def login_smtp_connection(connection, username, password, host=None, auth_method=None):
    """Log in to SMTP with a configurable auth strategy."""
    method = _normalize_auth_method(
        auth_method if auth_method is not None else getattr(settings, "EMAIL_AUTH_METHOD", "auto"),
        host,
    )

    if method == "login":
        connection.ehlo_or_helo_if_needed()
        if not connection.has_extn("auth"):
            raise smtplib.SMTPNotSupportedError("SMTP AUTH extension not supported by server.")
        advertised_authlist = connection.esmtp_features.get("auth", "").upper().split()
        if "LOGIN" not in advertised_authlist:
            return connection.login(username, password, initial_response_ok=False)

        connection.user = username
        connection.password = password
        return connection.auth("LOGIN", connection.auth_login, initial_response_ok=False)

    if method == "no_initial_response":
        return connection.login(username, password, initial_response_ok=False)

    return connection.login(username, password)


class CompatibleSMTPEmailBackend(DjangoSMTPEmailBackend):
    """SMTP backend with a QQ Mail compatible auth strategy."""

    def open(self):
        if self.connection:
            return False

        connection_params = {"local_hostname": DNS_NAME.get_fqdn()}
        if self.timeout is not None:
            connection_params["timeout"] = self.timeout
        if self.use_ssl:
            connection_params["context"] = self.ssl_context

        try:
            self.connection = self.connection_class(self.host, self.port, **connection_params)
            if not self.use_ssl and self.use_tls:
                self.connection.starttls(context=self.ssl_context)
            if self.username and self.password:
                login_smtp_connection(self.connection, self.username, self.password, self.host)
            return True
        except (OSError, smtplib.SMTPException):
            self.close()
            if not self.fail_silently:
                raise
            return None
