"""Pure estimation and accounting. All timestamps are UTC epoch seconds."""

from dataclasses import dataclass
from math import isfinite

from .accounting import Ledger

MAX_GAP = 300
UNITS = {"ms": 0.001, "s": 1, "min": 60, "h": 3600}


def seconds(value, unit):
    result = float(value) * UNITS[unit]
    if not isfinite(result) or result < 0:
        raise ValueError
    return result


def estimate(state, feed, pause, capacity):
    if state not in range(13) or not all(
        isfinite(n) and n >= 0 for n in (feed, pause, feed + pause, capacity)
    ):
        return None
    if state != 4:
        return 0.0
    return capacity * (feed / (feed + pause)) if feed + pause else None


@dataclass
class Meter:
    ledger: Ledger
    last: float | None = None
    rate: float | None = None
    expires: float = 0
    quality: str = "missing"
    comparison: float | None = None

    counter: float | None = None
    changed: float | None = None

    def sample(self, now, rate, expires, max_gap=MAX_GAP):
        data = self.ledger
        if self.last is not None and now > self.last:
            elapsed = now - self.last
            data.observed += elapsed
            if (
                elapsed <= max_gap
                and self.rate is not None
                and rate is not None
                and now <= min(self.expires, expires)
            ):
                kg = self.rate * elapsed / 3600
                data.total += kg
                data.stock = max(0, data.stock - kg)
                data.covered += elapsed
        self.last = now
        self.rate = rate if now <= expires else None
        self.expires = expires

    def native(self, now, value, expires, gap):
        """Use measured increments only. Never extrapolate the last slope."""
        if value is not None:
            self.quality = "ok"
        previous = self.counter
        elapsed = now - self.last if self.last is not None else 0
        valid = value is not None and expires >= now
        continuous = (
            valid
            and previous is not None
            and self.expires >= now
            and 0 <= elapsed <= gap
        )
        if elapsed > 0:
            self.ledger.observed += elapsed
        if continuous and value >= previous:
            delta = value - previous
            self.ledger.covered += elapsed
            self.ledger.total += delta
            self.ledger.stock = max(0, self.ledger.stock - delta)
            if delta and now > self.changed:
                self.rate = 3600 * delta / (now - self.changed)
                self.changed = now
            elif now - self.changed >= gap:
                self.rate = 0
        else:
            if valid:
                self.quality = "reset" if continuous else "baseline"
            self.changed = now
            self.rate = None
        self.counter = value if valid else None
        self.expires = expires
        self.last = now
