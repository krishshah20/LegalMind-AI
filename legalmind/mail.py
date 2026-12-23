"""Sends email over SMTP. Optional: without it, an operator can create password reset links."""

import logging
import smtplib
import ssl
from email.message import EmailMessage

from legalmind.config import Settings

logger = logging.getLogger(__name__)


class Mailer:
    def __init__(self, settings: Settings):
        self._settings = settings

    @property
    def available(self) -> bool:
        return bool(self._settings.smtp_host and self._settings.smtp_from)

    def send(self, to: str, subject: str, text: str) -> None:
        """Never raises. It runs after the reply, so that timing does not reveal who has an account."""
        settings, message = self._settings, EmailMessage()
        message["From"], message["To"], message["Subject"] = settings.smtp_from, to, subject
        message.set_content(text)
        context = ssl.create_default_context()
        try:
            if settings.smtp_port == 465:
                server: smtplib.SMTP = smtplib.SMTP_SSL(
                    settings.smtp_host, settings.smtp_port, timeout=20, context=context
                )
            else:
                server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
            with server:
                if settings.smtp_port != 465:
                    server.starttls(context=context)
                if settings.smtp_username:
                    server.login(settings.smtp_username, settings.smtp_password.get_secret_value())
                server.send_message(message)
        except (OSError, smtplib.SMTPException):
            # The address and the text stay out of the log.
            logger.exception("An email could not be sent")
