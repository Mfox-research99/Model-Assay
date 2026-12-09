"""Aggregation over parsed ledger entries."""


def summarize(entries, acc=None):
    acc = {} if acc is None else dict(acc)
    for e in entries:
        acc[e["name"]] = acc.get(e["name"], 0.0) + e["amount"]
    return acc


def top_tags(entries, n=3):
    counts = {}
    for e in entries:
        for tag in e["tags"]:
            counts[tag] = counts.get(tag, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return ranked[:n]
