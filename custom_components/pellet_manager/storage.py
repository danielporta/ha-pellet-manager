"""One versioned HA store per entry."""

from dataclasses import asdict

from homeassistant.helpers.storage import Store

from .model import Ledger


class Repository:
    def __init__(self, hass, entry):
        self.store = Store(
            hass, 1, f"pellet_manager.{entry.entry_id}", atomic_writes=True
        )
        self.pending = False

    async def load(self, initial):
        saved = await self.store.async_load()
        self.data = Ledger(initial) if saved is None else Ledger(**saved)
        return self.data

    def schedule(self):
        if not self.pending:
            self.pending = True
            self.store.async_delay_save(self.snapshot, 60)

    def snapshot(self):
        self.pending = False
        return asdict(self.data)

    async def save(self):
        await self.store.async_save(self.snapshot())
