"""Pure estimation and accounting. All timestamps are UTC epoch seconds."""

from dataclasses import dataclass, field
from math import isfinite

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
class Ledger:
    stock: float
    total: float = 0
    observed: float = 0
    covered: float = 0
    transaction: dict = field(default_factory=dict)
    periods: dict = field(default_factory=dict)

    def allocate(self, kg, start, end, local):
        """Split short intervals at local midnight, including month/year changes."""
        date = local(end).date()
        midnight = (
            local(end).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        )
        fraction = (
            min(1, max(0, (end - midnight) / (end - start))) if end > start else 1
        )
        for key, length in (("day", 10), ("month", 7), ("year", 4)):
            label = date.isoformat()[:length]
            old, value = self.periods.get(key, (None, 0))
            amount = (
                kg
                if local(start).date().isoformat()[:length] == label
                else kg * fraction
            )
            self.periods[key] = (label, (value if old == label else 0) + amount)

    def adjust(self, action, kg, limit, now):
        result = self.stock + kg if action == "add_delivery" else kg
        if not 0 <= result <= limit or kg < 0 or (action == "add_delivery" and not kg):
            raise ValueError
        self.transaction = dict(
            action=action, kg=kg, before=self.stock, after=result, time=now
        )
        self.stock = result


@dataclass
class Meter:
    ledger: Ledger
    last: float | None = None
    rate: float | None = None
    expires: float = 0

    def sample(self, now, rate, expires):
        data = self.ledger
        if self.last is not None and now > self.last:
            elapsed = now - self.last
            data.observed += elapsed
            if (
                elapsed <= MAX_GAP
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
