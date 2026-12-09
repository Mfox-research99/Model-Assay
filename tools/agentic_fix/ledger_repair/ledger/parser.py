"""Parse ledger lines of the form:  name,amount,tag|tag|tag"""


def parse_entries(lines):
    entries = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, amount, tags = line.split(",", 2)
        entries.append({
            "name": name.strip(),
            "amount": float(amount),
            "tags": [t.strip() for t in tags.split("|") if t.strip()],
        })
    return entries
