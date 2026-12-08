"""Synthetic inventory rules for the Parcel Orchard sample application."""


def available_units(on_hand, reserved):
    """Compute free inventory after existing reservations."""
    return max(0, on_hand - reserved)


def reserve_stock(on_hand, reserved, requested):
    """Reserve requested units; reject an order when free inventory is insufficient."""
    if requested < 1 or requested > available_units(on_hand, reserved):
        raise ValueError('Insufficient inventory')
    return reserved + requested


def release_stock(reserved, cancelled):
    """Return cancelled reservations to available stock without a negative count."""
    return max(0, reserved - cancelled)


def reorder_needed(on_hand, threshold):
    """Identify stock below the replenishment threshold."""
    return on_hand < threshold


class Warehouse:
    """An in-memory stock ledger used only by the synthetic sample."""

    def __init__(self):
        self.reserved = {}

    def reserve(self, sku, units):
        """Accumulate reserved units by product SKU."""
        self.reserved[sku] = self.reserved.get(sku, 0) + units
        return self.reserved[sku]

    def release(self, sku):
        """Remove one SKU reservation and return its previous amount."""
        return self.reserved.pop(sku, 0)
