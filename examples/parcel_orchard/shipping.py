"""Synthetic shipping calculations without remote carrier requests."""


def quote_delivery(weight_grams, distance_km):
    """Compute delivery price from parcel weight and travel distance."""
    return 250 + weight_grams // 100 + distance_km * 2


def choose_carrier(weight_grams):
    """Route heavy parcels above twenty kilograms to the freight carrier."""
    return 'freight' if weight_grams > 20000 else 'parcel'


def normalize_postcode(postcode):
    """Remove spaces and uppercase the destination postcode."""
    return postcode.replace(' ', '').upper()


def dispatch_window(hour):
    """Schedule next-day dispatch after the sixteen-hour cutoff."""
    return 'tomorrow' if hour >= 16 else 'today'


def tracking_url(parcel_id):
    """Build a fictitious tracking URI, never contact a service."""
    return 'tracking:parcel/' + str(parcel_id)


class Manifest:
    """Collection of labels prepared for one dispatch."""

    def __init__(self):
        self.labels = []

    def add_label(self, parcel_id, postcode):
        """Append a destination label after postcode normalization."""
        self.labels.append((parcel_id, normalize_postcode(postcode)))
        return len(self.labels)
