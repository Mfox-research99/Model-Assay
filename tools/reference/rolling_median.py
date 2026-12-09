import bisect


def rolling_median(values: list, window: int) -> list:
    if window < 1:
        raise ValueError("window must be >= 1")
    out: list = []
    ordered: list = []
    for i, v in enumerate(values):
        bisect.insort(ordered, v)
        if len(ordered) > window:
            del ordered[bisect.bisect_left(ordered, values[i - window])]
        n = len(ordered)
        out.append(ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2)
    return out
