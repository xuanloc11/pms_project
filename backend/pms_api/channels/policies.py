"""Pure inventory policy used by channel adapters and their unit tests."""

from .errors import ProviderError


class AvailabilityPolicy:
    def calculate(
        self, *, capacity, booked, pause_requested, room_active, stop_sell, inventory_hold=False
    ):
        if inventory_hold:
            return 0, True
        if booked > capacity or booked < 0 or capacity < 0:
            raise ProviderError("channel_inventory_inconsistent")
        closed = pause_requested or not room_active or stop_sell
        return (0 if closed else capacity - booked), closed
