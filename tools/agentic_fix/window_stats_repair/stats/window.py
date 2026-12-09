"""Windowed statistics over a stream of readings."""


def mean_of(values):
    if not values:
        return 0.0
    return sum(values) / len(values)


def windows(values, size):
    """Yield every contiguous window of exactly `size` items."""
    return [values[i:i + size] for i in range(len(values) - size + 1)]


def flag_outliers(values, size, threshold):
    """Indices whose value differs by more than `threshold` from the mean
    of the up-to-`size` readings PRECEDING it."""
    flagged = []
    for i in range(len(values)):
        window = values[max(0, i - size):i]
        if not window:
            continue
        if abs(values[i] - mean_of(window)) > threshold:
            flagged.append(i)
    return flagged
