def merge_ledger(base: dict, incoming: dict):
    conflicts = []

    def _merge(b: dict, i: dict, path: str) -> dict:
        out = dict(b)
        for key, iv in i.items():
            p = f"{path}.{key}" if path else key
            if key not in b:
                out[key] = iv
                continue
            bv = b[key]
            if isinstance(bv, dict) and isinstance(iv, dict):
                out[key] = _merge(bv, iv, p)
            elif bv == iv:
                out[key] = bv
            elif isinstance(bv, list) and isinstance(iv, list):
                merged = list(bv)
                for item in iv:
                    if item not in merged:
                        merged.append(item)
                out[key] = merged
            else:
                out[key] = bv
                conflicts.append((p, bv, iv))
        return out

    merged = _merge(base, incoming, "")
    conflicts.sort(key=lambda c: c[0])
    return merged, conflicts
