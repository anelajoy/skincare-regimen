"""Tell people their prescription is now in the rule table.

Run from the project folder, AFTER adding the prescription to knowledge/rules.csv:
    .venv/bin/python -m regimen.data.notify_prescriptions            (dry run: only lists who would be emailed)
    .venv/bin/python -m regimen.data.notify_prescriptions --send     (really sends, once per person)

Sending needs your own mail account. Put these in .env (never commit it):
    SMTP_HOST=smtp.example.com
    SMTP_PORT=587
    SMTP_USER=you@example.com
    SMTP_PASSWORD=...
    SMTP_FROM=you@example.com
The message only says the prescription is now covered and links nothing. It gives no medical advice.
"""
import argparse
import os
import smtplib
from email.message import EmailMessage

from regimen.data.unknown_prescriptions import PATH, due_notifications, mark_notified
from regimen.llm.parser import load_env_file
from regimen.safety.knowledge import load_rules

SUBJECT = "Your prescription is now covered by the Skincare Regimen Builder"
BODY = """Hello,

You asked to be told when we added {names} to the Allergen-Aware Skincare Regimen Builder.
It is now in our rules, so you can run the builder again and it will check your products against it.

This is a course project, not medical advice. Please keep asking your clinician or pharmacist about
your prescriptions.
"""


def build_message(sender: str, email: str, prescriptions: list) -> EmailMessage:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = sender, email, SUBJECT
    message.set_content(BODY.format(names=", ".join(prescriptions)))
    return message


def send_with_smtp(message: EmailMessage):
    host, port = os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=30) as server:
        server.starttls()
        server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        server.send_message(message)


def notify(known, send=None, path=PATH, sender: str = "") -> list:
    """Email everyone who is due. `send` is the function that really sends (None = dry run).
    Returns [(email, prescriptions)] for those handled."""
    handled = []
    for email, prescriptions in due_notifications(known, path).items():
        if send is not None:
            send(build_message(sender, email, prescriptions))
            mark_notified(email, prescriptions, path)
        handled.append((email, prescriptions))
    return handled


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--send", action="store_true", help="really send the emails (default: dry run)")
    args = parser.parse_args()
    load_env_file()
    if args.send:
        missing = [k for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM") if not os.environ.get(k)]
        if missing:
            raise SystemExit("Missing in .env: " + ", ".join(missing))
    handled = notify(set(load_rules()), send_with_smtp if args.send else None, sender=os.environ.get("SMTP_FROM", ""))
    for email, prescriptions in handled:
        print(("sent to " if args.send else "would send to ") + f"{email}: {', '.join(prescriptions)}")
    if not handled:
        print("Nobody to notify: no saved email whose prescription is now in knowledge/rules.csv.")
    elif not args.send:
        print("\nDry run. Add --send to send these emails.")


if __name__ == "__main__":
    main()
