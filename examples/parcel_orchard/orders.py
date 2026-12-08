"""Synthetic orchestration functions, never import or execute during indexing."""
from inventory import reserve_stock, release_stock
from payments import charge_balance
from pricing import subtotal, apply_coupon
from shipping import quote_delivery


def checkout(lines, percent, balance):
    """Price a basket with a coupon and debit the customer balance."""
    amount = apply_coupon(subtotal(lines), percent)
    return charge_balance(balance, amount)


def place_order(on_hand, reserved, requested):
    """Create a stock reservation for the requested order quantity."""
    return reserve_stock(on_hand, reserved, requested)


def cancel_order(reserved, requested):
    """Release stock reservations for a cancelled order."""
    return release_stock(reserved, requested)


def estimate_order(weight, distance):
    """Estimate the delivery price without making a reservation."""
    return quote_delivery(weight, distance)


def order_status(paid, dispatched, cancelled):
    """Cancelled status takes precedence over dispatched and paid flags."""
    if cancelled:
        return 'cancelled'
    if dispatched:
        return 'dispatched'
    return 'paid' if paid else 'pending'
