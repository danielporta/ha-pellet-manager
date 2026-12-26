"""Bridge data gaps with the boiler's cumulative burner hours. Pure, no HA.

While source data is valid, the estimate and the counter run side by side and
teach a ratio: kg per counter hour. When a gap of at least MIN_GAP ends, the
counter increase across the gap times that ratio is booked as one visible
estimate. The last rate is never extrapolated, and nothing is booked without a
learned ratio, a plausible counter increase or across a counter reset.

For the auger model the ratio is learned per unit of auger capacity, so a
calibration change applies to later bridges as it does to live estimates.
"""

from dataclasses import dataclass
from math import isfinite

MIN_GAP = 600  # s; shorter gaps stay uncounted, as before
MIN_LEARN = 20  # counter hours before the first bridge
SLACK = 1  # counter hours; the ÖkoFEN counter only reports whole hours


@dataclass
class Booking:
    kg: float
    start: float
    end: float
    hours: float
    ratio: float


@dataclass
class Bridge:
    time: float | None = None  # last valid sample
    hours: float | None = None  # counter at that sample
    learn_kg: float = 0  # kg (or kg per capacity unit) in covered intervals
    learn_h: float = 0  # counter hours in the same intervals
    key: list | None = None
    booked_kg: float = 0
    booked_s: float = 0
    rejected: int = 0

    def ratio(self, scale=1):
        if self.learn_h < MIN_LEARN:
            return None
        return scale * self.learn_kg / self.learn_h

    def sample(self, now, counter, valid, covered, kg, scale, key):
        """Process one refresh.

        valid: the estimate has a fresh reading now. covered: the interval
        since the previous refresh was counted, adding kg. Returns a Booking
        for a closed gap or None.
        """
        changed = key != self.key
        if changed:
            # The interval just ended still ran under the old settings.
            self.key, self.learn_kg, self.learn_h = key, 0, 0
        if counter is None or not valid:
            return None
        previous, since = self.hours, self.time
        self.time, self.hours = now, counter
        if previous is None:
            return None
        increase = counter - previous
        if covered:
            if increase >= 0 and scale > 0 and not changed:
                self.learn_h += increase
                self.learn_kg += kg / scale
            return None
        gap = now - since
        ratio = self.ratio(scale)
        if gap < MIN_GAP or increase == 0:
            return None
        if increase < 0 or increase > gap / 3600 + SLACK or ratio is None:
            self.rejected += 1
            return None
        booking = Booking(increase * ratio, since, now, increase, ratio)
        self.booked_kg += booking.kg
        self.booked_s += gap
        return booking

    def dump(self):
        return dict(
            time=self.time,
            hours=self.hours,
            learn_kg=self.learn_kg,
            learn_h=self.learn_h,
            key=self.key,
            booked_kg=self.booked_kg,
            booked_s=self.booked_s,
            rejected=self.rejected,
        )

    @classmethod
    def load(cls, saved):
        if not isinstance(saved, dict):
            raise ValueError
        data = cls(**saved)
        for value in (data.time, data.hours):
            if value is not None and not (
                isinstance(value, (int, float)) and isfinite(value)
            ):
                raise ValueError
        numbers = (data.learn_kg, data.learn_h, data.booked_kg, data.booked_s)
        if not all(
            isinstance(x, (int, float)) and isfinite(x) and x >= 0 for x in numbers
        ):
            raise ValueError
        if not isinstance(data.rejected, int) or data.rejected < 0:
            raise ValueError
        if data.key is not None and not isinstance(data.key, list):
            raise ValueError
        return data
