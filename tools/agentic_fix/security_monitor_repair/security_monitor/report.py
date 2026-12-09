"""Combine update + service checks into the cron job's summary dict."""
from .updates import parse_security_updates
from .services import missing_services


def build_report(update_text, running_services):
    updates = parse_security_updates(update_text)
    counts = {}
    for u in updates:
        counts[u["severity"]] = counts.get(u["severity"], 0) + 1
    reboot_needed = any("kernel" in u["package"] for u in updates)
    return {
        "counts": counts,
        "missing_services": missing_services(running_services),
        "reboot_needed": reboot_needed,
        "critical_count": counts.get("Critical", 0),
    }
