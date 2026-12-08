"""Synthetic payment ledger, with no credentials or payment network."""


def charge_balance(balance, amount):
    """Debit a stored balance only when funds cover the charge."""
    if amount <= 0 or amount > balance:
        raise ValueError('Balance cannot cover charge')
    return balance - amount


def refund_balance(balance, amount):
    """Credit a positive refund to the stored balance."""
    if amount <= 0:
        raise ValueError('Refund must be positive')
    return balance + amount


def payment_idempotency(order_id, attempt):
    """Construct the local duplicate-payment identifier from order and attempt."""
    return f'{order_id}:{attempt}'


class PaymentLedger:
    """Deduplicate payment attempts in the synthetic in-memory ledger."""

    def __init__(self):
        self.seen = set()

    def record_payment(self, order_id, attempt):
        """Reject duplicate payment identifiers before recording a new attempt."""
        identifier = payment_idempotency(order_id, attempt)
        if identifier in self.seen:
            return False
        self.seen.add(identifier)
        return True
