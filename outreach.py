"""
Outreach sending. Dry-run by default; sends for real via SendGrid only if
SENDGRID_API_KEY and FROM_EMAIL are set in the environment. This split is
deliberate: it forces you to explicitly opt in to live sending rather than
accidentally emailing a curator while testing.

Setup for real sending:
    pip install sendgrid
    export SENDGRID_API_KEY=your_key
    export FROM_EMAIL=you@yourdomain.com   # must be a verified sender in SendGrid

Keep volume low (a handful a day) -- high volume from a new domain reads as
spam and can tank deliverability for everything else you send from it.
"""
import os


def _send_via_sendgrid(to_email: str, subject: str, body: str) -> bool:
    from sendgrid import SendGridAPIClient
    from sendgrid.helpers.mail import Mail

    from_email = os.environ["FROM_EMAIL"]
    message = Mail(
        from_email=from_email,
        to_emails=to_email,
        subject=subject,
        plain_text_content=body,
    )
    sg = SendGridAPIClient(os.environ["SENDGRID_API_KEY"])
    response = sg.send(message)
    ok = response.status_code in (200, 201, 202)
    if not ok:
        print(f"SendGrid returned status {response.status_code}: {response.body}")
    return ok


def build_pitch_email(curator_name: str, playlist_name: str, artist_name: str,
                       track_name: str, track_url: str, why_it_fits: str) -> str:
    """
    Generate a short, personalized pitch. Deliberately short -- curators get
    dozens of these; a 3-line email that shows you actually looked at their
    playlist beats a long generic one.
    """
    return (
        f"Subject: Track submission for {playlist_name}\n\n"
        f"Hi {curator_name},\n\n"
        f"I'm {artist_name}. I think \"{track_name}\" could be a fit for "
        f"{playlist_name} -- {why_it_fits}\n\n"
        f"Listen here: {track_url}\n\n"
        f"No worries at all if it's not the right fit -- appreciate you "
        f"taking a listen either way.\n\n"
        f"Thanks,\n{artist_name}"
    )


def send_pitch(to_email: str, subject: str, body: str, dry_run: bool = None) -> bool:
    """
    Sends via SendGrid if SENDGRID_API_KEY + FROM_EMAIL are set in the
    environment; otherwise (or if dry_run=True is explicitly passed) prints
    what would be sent instead of sending anything.
    """
    configured = bool(os.environ.get("SENDGRID_API_KEY") and os.environ.get("FROM_EMAIL"))
    if dry_run is None:
        dry_run = not configured

    if dry_run:
        print("--- DRY RUN: would send email"
              + ("" if configured else " (set SENDGRID_API_KEY + FROM_EMAIL to send for real)")
              + " ---")
        print(f"To: {to_email}")
        print(f"Subject: {subject}")
        print(body)
        print("--- end ---")
        return True

    return _send_via_sendgrid(to_email, subject, body)
