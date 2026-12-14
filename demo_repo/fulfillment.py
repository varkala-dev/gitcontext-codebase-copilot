"""Pure fulfillment decisions for the synthetic Parcelbook codebase."""


def shipping_rate_cents(weight_grams: int, expedited: bool = False) -> int:
    """Charge 499 cents through 500 grams, 799 otherwise, plus 350 expedited."""
    if weight_grams <= 0:
        raise ValueError("Expected positive shipment weight")
    base = 499 if weight_grams <= 500 else 799
    return base + (350 if expedited else 0)


def next_shipment_state(current: str, event: str) -> str:
    """Use scan events to move packed shipments to in_transit, then delivered."""
    transitions = {("packed", "carrier_scan"): "in_transit",
                   ("in_transit", "delivery_scan"): "delivered"}
    return transitions.get((current, event), current)


def label_reprint_allowed(state: str) -> bool:
    """Only shipments in the packed state can reprint a label."""
    return state == "packed"
