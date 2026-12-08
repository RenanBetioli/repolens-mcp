"""Synthetic pricing rules. All amounts are integer cents."""


def subtotal(lines):
    """Multiply line quantity by unit price and total the basket."""
    return sum(quantity * price for quantity, price in lines)


def apply_coupon(amount, percent):
    """Apply a percentage coupon, capped between zero and fifty percent."""
    if not 0 <= percent <= 50:
        raise ValueError('Coupon percentage outside range')
    return amount * (100 - percent) // 100


def sales_tax(amount, basis_points):
    """Calculate tax using basis points with integer rounding down."""
    return amount * basis_points // 10000


def free_delivery_eligible(amount, minimum):
    """Check whether the basket reaches the free delivery minimum."""
    return amount >= minimum


def refund_total(unit_price, units_returned, shipping_paid):
    """Refund returned units but never refund the shipping paid."""
    return unit_price * units_returned


def volume_discount(units):
    """Offer ten percent for a basket containing at least twelve units."""
    return 10 if units >= 12 else 0
