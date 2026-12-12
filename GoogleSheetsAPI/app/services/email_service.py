"""SMTP email notification service for appointment confirmations and updates."""

from __future__ import annotations

from email.message import EmailMessage
from email.utils import formataddr
import html
import logging
import smtplib
from typing import Protocol

from app.core.config import Settings
from app.models.appointment import BookingResponse

logger = logging.getLogger(__name__)


class EmailServiceProtocol(Protocol):
    """Interface for sending appointment notification emails."""

    def send_booking_confirmation(self, *, to_email: str, booking: BookingResponse) -> bool:
        """Send a confirmation email for a newly booked appointment."""

    def send_booking_rescheduled(self, *, to_email: str, booking: BookingResponse) -> bool:
        """Send an update email when an appointment is rescheduled."""

    def send_booking_cancelled(self, *, to_email: str, booking: BookingResponse) -> bool:
        """Send a cancellation email when an appointment is cancelled."""


class EmailService:
    """SMTP-backed email service for sending appointment notifications."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def _sender_email(self) -> str:
        return (self._settings.email_from or self._settings.smtp_username).strip()

    def _render_html(
        self,
        *,
        heading: str,
        intro: str,
        booking: BookingResponse,
        footer: str,
    ) -> str:
        clinic = html.escape(self._settings.email_from_name or "Dental Clinic")
        patient_name = html.escape(booking.patient_name or "Patient")
        appointment_id = html.escape(booking.appointment_id)
        doctor = html.escape(booking.doctor)
        slot = html.escape(booking.appointment_slot)
        issue = html.escape(booking.dental_issue)
        status = html.escape(booking.status)

        return f"""\
<!DOCTYPE html>
<html>
  <body style="font-family: Arial, sans-serif; color: #1f2937; line-height: 1.5;">
    <div style="max-width: 560px; margin: 0 auto; padding: 24px; border: 1px solid #e5e7eb; border-radius: 8px;">
      <h2 style="margin-top: 0; color: #0f766e;">{html.escape(heading)}</h2>
      <p>Hello {patient_name},</p>
      <p>{html.escape(intro)}</p>
      <table style="width: 100%; border-collapse: collapse; margin: 16px 0;">
        <tr><td style="padding: 6px 0; font-weight: bold;">Appointment ID:</td><td>{appointment_id}</td></tr>
        <tr><td style="padding: 6px 0; font-weight: bold;">Doctor:</td><td>{doctor}</td></tr>
        <tr><td style="padding: 6px 0; font-weight: bold;">Date &amp; Time:</td><td>{slot}</td></tr>
        <tr><td style="padding: 6px 0; font-weight: bold;">Reason:</td><td>{issue}</td></tr>
        <tr><td style="padding: 6px 0; font-weight: bold;">Status:</td><td>{status}</td></tr>
      </table>
      <p>{html.escape(footer)}</p>
      <p style="margin-bottom: 0; color: #6b7280;">— {clinic}</p>
    </div>
  </body>
</html>
"""

    def _render_text(
        self,
        *,
        intro: str,
        booking: BookingResponse,
        footer: str,
    ) -> str:
        clinic = self._settings.email_from_name or "Dental Clinic"
        patient_name = booking.patient_name or "Patient"
        return (
            f"Hello {patient_name},\n\n"
            f"{intro}\n\n"
            f"Appointment ID: {booking.appointment_id}\n"
            f"Doctor: {booking.doctor}\n"
            f"Date & Time: {booking.appointment_slot}\n"
            f"Reason: {booking.dental_issue}\n"
            f"Status: {booking.status}\n\n"
            f"{footer}\n\n"
            f"— {clinic}\n"
        )

    def _send_email(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str,
    ) -> bool:
        recipient = (to_email or "").strip()
        if not self._settings.email_enabled:
            logger.debug("Email disabled; skipping '%s' to %s.", subject, recipient)
            return False
        if not recipient:
            logger.debug("No recipient email on file; skipping '%s'.", subject)
            return False
        if not self._settings.smtp_host or not self._sender_email:
            logger.warning(
                "Email enabled but SMTP_HOST or sender email is missing; skipping '%s'.",
                subject,
            )
            return False

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = formataddr((self._settings.email_from_name, self._sender_email))
        msg["To"] = recipient
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")

        try:
            if self._settings.smtp_use_ssl:
                with smtplib.SMTP_SSL(
                    self._settings.smtp_host,
                    self._settings.smtp_port,
                    timeout=10,
                ) as server:
                    if self._settings.smtp_username and self._settings.smtp_password:
                        server.login(self._settings.smtp_username, self._settings.smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(
                    self._settings.smtp_host,
                    self._settings.smtp_port,
                    timeout=10,
                ) as server:
                    if self._settings.smtp_use_tls:
                        server.starttls()
                    if self._settings.smtp_username and self._settings.smtp_password:
                        server.login(self._settings.smtp_username, self._settings.smtp_password)
                    server.send_message(msg)
            logger.info("Sent email '%s' to %s.", subject, recipient)
            return True
        except Exception:
            logger.exception("Failed to send email '%s' to %s.", subject, recipient)
            return False

    def send_booking_confirmation(self, *, to_email: str, booking: BookingResponse) -> bool:
        """Send a confirmation email for a newly booked appointment."""
        clinic = self._settings.email_from_name or "Dental Clinic"
        subject = f"{clinic} — Appointment Confirmed ({booking.appointment_id})"
        intro = "Your dental appointment has been confirmed. Here are your booking details:"
        footer = "If you need to reschedule or cancel, please contact our clinic."
        return self._send_email(
            to_email=to_email,
            subject=subject,
            text_body=self._render_text(intro=intro, booking=booking, footer=footer),
            html_body=self._render_html(
                heading="Appointment Confirmed",
                intro=intro,
                booking=booking,
                footer=footer,
            ),
        )

    def send_booking_rescheduled(self, *, to_email: str, booking: BookingResponse) -> bool:
        """Send an update email when an appointment is rescheduled."""
        clinic = self._settings.email_from_name or "Dental Clinic"
        subject = f"{clinic} — Appointment Rescheduled ({booking.appointment_id})"
        intro = "Your dental appointment has been rescheduled. Here are your updated details:"
        footer = "If you did not request this change, please contact our clinic."
        return self._send_email(
            to_email=to_email,
            subject=subject,
            text_body=self._render_text(intro=intro, booking=booking, footer=footer),
            html_body=self._render_html(
                heading="Appointment Rescheduled",
                intro=intro,
                booking=booking,
                footer=footer,
            ),
        )

    def send_booking_cancelled(self, *, to_email: str, booking: BookingResponse) -> bool:
        """Send a cancellation email when an appointment is cancelled."""
        clinic = self._settings.email_from_name or "Dental Clinic"
        subject = f"{clinic} — Appointment Cancelled ({booking.appointment_id})"
        intro = "Your dental appointment has been cancelled. Details are below for your records:"
        footer = "We hope to see you again soon. Please reach out whenever you'd like to rebook."
        return self._send_email(
            to_email=to_email,
            subject=subject,
            text_body=self._render_text(intro=intro, booking=booking, footer=footer),
            html_body=self._render_html(
                heading="Appointment Cancelled",
                intro=intro,
                booking=booking,
                footer=footer,
            ),
        )

