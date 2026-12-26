"""One versioned HA store per entry."""

import logging
from dataclasses import asdict
from math import isfinite
from pathlib import Path
from homeassistant.exceptions import HomeAssistantError

from homeassistant.helpers.storage import Store

from .accounting import Ledger
from .bridge import Bridge
from .suction import SuctionLog

LOGGER = logging.getLogger(__name__)
SIDES = {"suction": SuctionLog, "bridge": Bridge}


def restore(saved, limit):
    """Refuse incomplete records and preserve the last legacy transaction."""
    try:
        if not {"stock", "total", "covered", "observed"} <= saved.keys():
            raise ValueError
        data = Ledger(**saved)
        numbers = [data.stock, data.total, data.covered, data.observed]
        if (
            not all(isfinite(x) and x >= 0 for x in numbers)
            or data.stock > limit
            or data.covered > data.observed
        ):
            raise ValueError
        for value in (data.proposal, data.calibrated):
            if value is not None and not 0 < value <= 1e6:
                raise ValueError
        if not isinstance(data.journal, list) or not all(
            isinstance(row, dict) for row in data.journal
        ):
            raise ValueError
        if not isinstance(data.transaction, dict) or not isinstance(
            data.reference, dict
        ):
            raise ValueError
        if data.reference:
            for field in (
                "time",
                "stock",
                "deliveries",
                "total",
                "covered",
                "capacity",
            ):
                if not isfinite(data.reference[field]):
                    raise ValueError
        for label, amount in data.periods.values():
            if not isinstance(label, str) or not isfinite(amount) or amount < 0:
                raise ValueError
        for amount, duration in data.daily.values():
            if not all(isfinite(x) and x >= 0 for x in (amount, duration)):
                raise ValueError
        if data.transaction and not data.journal:
            data.journal.append(data.transaction.copy())
        return data
    except (AttributeError, TypeError, KeyError, ValueError, OverflowError) as exc:
        raise HomeAssistantError(
            "Invalid Pellet Manager storage. Restore a backup before loading."
        ) from exc


def has_corrupt_copy(path):
    file = Path(path)
    return file.exists() or any(file.parent.glob(file.name + ".corrupt.*"))


class Repository:
    def __init__(self, hass, entry):
        self.hass = hass
        self.limit = entry.data["capacity"]
        self.store = Store(
            hass, 1, f"pellet_manager.{entry.entry_id}", atomic_writes=True
        )
        self.pending = False
        # Optional features live in their own stores so that a damaged or newer
        # file never blocks stock accounting, and a downgrade keeps working.
        self.sides = {
            name: Store(
                hass, 1, f"pellet_manager.{entry.entry_id}.{name}", atomic_writes=True
            )
            for name in SIDES
        }
        self.loaded = {}

    async def load_side(self, name):
        kind = SIDES[name]
        saved = await self.sides[name].async_load()
        try:
            data = kind() if saved is None else kind.load(saved)
        except (TypeError, ValueError):
            LOGGER.warning(
                "Ignoring invalid %s data in %s", name, self.sides[name].path
            )
            data = kind()
        self.loaded[name] = data
        return data

    async def load(self, initial):
        saved = await self.store.async_load()
        if saved is None and await self.hass.async_add_executor_job(
            has_corrupt_copy, self.store.path
        ):
            raise HomeAssistantError(
                f"Unreadable Pellet Manager storage {self.store.path}. Restore a "
                "backup, or remove the file and its .corrupt copies to start over."
            )
        self.data = Ledger(initial) if saved is None else restore(saved, self.limit)
        return self.data

    def schedule(self):
        if not self.pending:
            self.pending = True
            self.store.async_delay_save(self.snapshot, 60)
            for name, data in self.loaded.items():
                self.sides[name].async_delay_save(data.dump, 60)

    def snapshot(self):
        self.pending = False
        return asdict(self.data)

    async def save(self):
        await self.store.async_save(self.snapshot())
        for name, data in self.loaded.items():
            await self.sides[name].async_save(data.dump())

    async def remove(self):
        await self.store.async_remove()
        for store in self.sides.values():
            await store.async_remove()
