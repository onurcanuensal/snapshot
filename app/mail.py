import logging
import smtplib
from email.message import EmailMessage

from app import config

log = logging.getLogger("doneshot")


def send_login_link(email, link, subject, text):
    if not config.SMTP_HOST:
        log.info("Login link for %s: %s", email, link)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.MAIL_FROM, email, subject
    msg.set_content(f"{text}\n\n{link}\n")
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as smtp:
        smtp.starttls()
        if config.SMTP_USER:
            smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
        smtp.send_message(msg)
