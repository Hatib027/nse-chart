"""Email the result of a bot run. Needs the repo secret MAIL_PASSWORD (a Gmail app password)."""
import json, os, smtplib, ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

TO = "hatibshaikh@gmail.com"      # sender and receiver
password = os.environ.get("MAIL_PASSWORD", "").replace(" ", "")
if not password:
    raise SystemExit("MAIL_PASSWORD secret not set, so no email sent.")

now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
ok = os.environ.get("JOB_STATUS") == "success"
try:
    data = json.load(open("public/latest.json"))
    meta = data["meta"]
except Exception:
    data, meta = {}, {}
fresh = meta.get("run_date") == f"{now:%Y-%m-%d}"     # written by a scan today

status = {"published": "Today's NSE data retrieved", "not_published": "NSE data not published yet (or holiday)",
          "download_failed": "NSE download failed", "no_session": "Weekend, no session"}
nse = status.get(meta.get("today_status"), "Unknown") if fresh else "Unknown (scan did not finish)"

lines = [f"Bot run: {'SUCCESS' if ok else 'FAILED'}", f"Time: {now:%d-%b-%Y %H:%M} IST", f"NSE data: {nse}"]
if meta:
    lines.append(f"Data as of: {meta.get('asof')}")
if ok and fresh:
    lines.append(f"Market: {meta.get('regime')} ({meta.get('pct_above_ema50')}% above 50-EMA)")
    picks = data.get("top5_overall") or []
    lines += ["", "Top 5 overall:"] + ([f"  {p['symbol']}: buy near {p['entry']}, stop {p['stop']}, T2 {p['t2']}, qty {int(p['qty'])}"
                                       for p in picks] or ["  No picks today."])
lines += ["", f"Run log: {os.environ.get('RUN_URL', '')}", "Not investment advice."]

msg = EmailMessage()
msg["Subject"] = f"NSE bot {'OK' if ok else 'FAILED'}: {nse}"
msg["From"] = msg["To"] = TO
msg.set_content("\n".join(lines))
with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as s:
    s.login(TO, password)
    s.send_message(msg)
print("Email sent.")
