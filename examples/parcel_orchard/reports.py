"""Synthetic reporting: similar vocabulary, different responsibilities."""


def summarize_refunds(refunds):
    """Count refunds and total returned payment amounts for a report."""
    return {'count': len(refunds), 'amount': sum(refunds)}


def summarize_inventory(stock):
    """Count inventory product SKUs for an operational report."""
    return len(stock)


def summarize_delivery(quotes):
    """Average delivery price estimates for a dispatch report."""
    return sum(quotes) // len(quotes) if quotes else 0


def summarize_coupons(percentages):
    """Count coupon percentages without applying basket discounts."""
    return len(percentages)


def format_order_status(status):
    """Display order status in uppercase for a report."""
    return status.upper()
