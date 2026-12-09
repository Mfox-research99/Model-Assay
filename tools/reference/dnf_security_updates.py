_RANK = {"Critical": 0, "Important": 1, "Moderate": 2, "Low": 3}


def parse_dnf_security_updates(text):
    entries = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 3:
            continue
        advisory, sev_field, package = parts
        if not sev_field.endswith("/Sec."):
            continue
        severity = sev_field[: -len("/Sec.")]
        entries.append({"advisory": advisory, "severity": severity, "package": package})
    entries.sort(key=lambda e: (_RANK.get(e["severity"], 4), e["severity"], e["advisory"]))
    return entries
