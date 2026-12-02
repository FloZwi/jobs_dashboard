#!/usr/bin/env python3
"""Schickt nach dem täglichen Lauf eine Mail mit neuen Stellen, neuen Erkenntnissen und Link zum Dashboard."""
import json, os, smtplib, ssl
from datetime import date
from email.message import EmailMessage
from pathlib import Path

DATA = Path(__file__).parent / "data"
TODAY = date.today().isoformat()


def build(jobs, insights, url):
    neu = [j for j in jobs.values() if j.get("aktiv") and j.get("first_seen") == TODAY]
    erk = [i for i in insights.values() if i["seit"] == TODAY and i["status"] != "überholt"]
    zeilen = [f"Heute neu: {len(neu)} Stelle(n)."]
    for j in neu[:15]:
        zeilen.append(f"- {j['titel']}, {j['arbeitgeber']}, {j['ort']}\n  {j['url']}")
    if erk:
        zeilen += ["", "Neue Erkenntnisse zu deinen Kriterien:"] + [f"- {i['text']} {i['empfehlung']}" for i in erk]
    zeilen += ["", f"Zum Dashboard: {url}"]
    return f"{len(neu)} neue Stellen im Job-Dashboard", "\n".join(zeilen)


def main():
    host = os.environ.get("MAIL_HOST")
    if not host:
        print("MAIL_HOST nicht gesetzt, keine Mail.")
        return
    owner, _, repo = os.environ.get("GITHUB_REPOSITORY", "name/repo").partition("/")
    url = f"https://{owner}.github.io/{repo}/"
    jobs = json.loads((DATA / "jobs.json").read_text(encoding="utf-8"))
    insights = json.loads((DATA / "insights.json").read_text(encoding="utf-8"))
    betreff, text = build(jobs, insights, url)
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = betreff, os.environ["MAIL_USER"], os.environ["MAIL_TO"]
    msg.set_content(text)
    with smtplib.SMTP_SSL(host, int(os.environ.get("MAIL_PORT", "465")), context=ssl.create_default_context()) as s:
        s.login(os.environ["MAIL_USER"], os.environ["MAIL_PASS"])
        s.send_message(msg)
    print("Mail gesendet.")


if __name__ == "__main__":
    main()
