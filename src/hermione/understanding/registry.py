"""Reviewed class definitions. The orchestrator contains no domain branches."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ClassSpec:
    id: str
    definition: str
    summary_focus: str
    fields: tuple[str, ...] = ()
    children: str | None = None
    child_fields: tuple[str, ...] = ()
    identity: tuple[str, ...] = ()
    numeric_fields: tuple[str, ...] = ()
    cutoff: float = 0.5
    revision: str = "1"

    @property
    def extractable(self) -> bool:
        return bool(self.fields)

    def template(self) -> dict:
        result = {name: "verbatim-string or null" for name in self.fields}
        if self.children:
            result[self.children] = [
                {name: "verbatim-string or null" for name in self.child_fields}
            ]
        result["evidence"] = "short verbatim passage or null"
        return {self.id: [result]}


REGISTRY = (
    ClassSpec(
        "finance",
        "Contains financial information about money, payments, billing or "
        "financial-account activity.",
        "Explain the financial event, amounts/status and any requested action.",
        revision="2",
    ),
    ClassSpec(
        "travel",
        "Contains travel, immigration or visa information. Includes visa, passport and "
        "entry-permit applications, requirements and status updates, as well as passenger "
        "transport, accommodation and itineraries. "
        "Delivery of purchased goods alone is not travel.",
        "Highlight travel or immigration purpose, application status, requirements, deadlines "
        "and next steps; include itinerary, dates and locations when present.",
        revision="2",
    ),
    ClassSpec(
        "commerce.order",
        "Reports an actual merchant order or its update with ordered goods or services. "
        "A payment, bank statement, advertisement, hotel or transport booking alone "
        "is not an order.",
        "Identify merchant, order references/status and important items/totals. "
        "Keep distinct orders and their items separate.",
        fields=("merchant", "order_id", "status", "order_date", "total", "currency"),
        children="items",
        child_fields=("name", "sku", "quantity", "unit_price", "line_total"),
        identity=("merchant", "order_id"),
        numeric_fields=("quantity", "unit_price", "line_total", "total"),
    ),
    ClassSpec(
        "travel.reservation",
        "Reports an actual reservation, booking, itinerary or its update. "
        "A travel advertisement or general discussion without a booking is not a reservation. "
        "Immigration, visa or entry-permit applications alone are not reservations.",
        "Identify provider, booking reference, itinerary/dates and status. "
        "Keep different bookings separate; a booking reference is not an order ID.",
        fields=("provider", "booking_id", "status", "traveler", "start_date", "end_date"),
        children="segments",
        child_fields=("kind", "origin", "destination", "start", "end"),
        identity=("provider", "booking_id"),
        revision="2",
    ),
)


def definitions() -> dict[str, ClassSpec]:
    return {spec.id: spec for spec in REGISTRY}
