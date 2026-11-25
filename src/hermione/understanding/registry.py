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
    extraction_instructions: str = ""
    field_descriptions: tuple[tuple[str, str], ...] = ()
    validator: str | None = None
    summary_validator: str | None = None
    cutoff: float = 0.5
    revision: str = "1"

    @property
    def extractable(self) -> bool:
        return bool(self.fields)

    def template(self) -> dict:
        descriptions = dict(self.field_descriptions)
        result = {name: descriptions.get(name, "verbatim-string or null") for name in self.fields}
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
        "Explain the financial event, amounts/status and any requested action. Preserve who "
        "pays whom: a payment sent by the reader is not money received. Preserve conditional "
        "and pending states; do not turn an instruction or possible refund "
        "into a completed event.",
        summary_validator="financial-direction-v1",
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
        "Keep each total with its own order. Do not call the first order's total the message "
        "total. Distinguish estimated totals and temporary holds from final charges. "
        "A hold is not another order; do not sum amounts unless the source supplies that sum.",
        fields=(
            "merchant",
            "order_id",
            "status",
            "order_date",
            "total",
            "currency",
            "estimated_total",
            "authorization_hold",
        ),
        children="items",
        child_fields=("name", "sku", "quantity", "unit_price", "line_total"),
        identity=("merchant", "order_id"),
        numeric_fields=(
            "quantity",
            "unit_price",
            "line_total",
            "total",
            "estimated_total",
            "authorization_hold",
        ),
        extraction_instructions=(
            "An order placement date must be explicitly identified as such; the message date, "
            "pickup-ready time and delivery estimate are not order_date. Put an Estimated Total "
            "only in estimated_total, and a temporary/authorization hold "
            "only in authorization_hold "
            "of its associated order, never in total or a separate order. Preserve amounts and "
            "currency verbatim; $ alone is not USD. Progress navigation listing Ordered, Shipped, "
            "Delivered does not establish current status; use the actual message assertion. "
            "Do not turn a placeholder such as 'six others' into an item or invent its details."
        ),
        field_descriptions=(
            ("order_date", "verbatim explicitly stated order placement date, otherwise null"),
            ("total", "verbatim order total, not an estimated total, hold or item price, or null"),
            ("estimated_total", "verbatim estimated order total or null"),
            (
                "authorization_hold",
                "verbatim temporary or authorization hold for this order or null",
            ),
        ),
        validator="order-v1",
        summary_validator="order-totals-v1",
        revision="2",
    ),
    ClassSpec(
        "travel.reservation",
        "Reports an actual travel reservation for passenger transport or accommodation, "
        "a travel itinerary, or an update to that travel booking. "
        "Medical, counseling, salon, haircut, school and other non-travel appointments "
        "are not travel reservations, even when scheduled at an address. "
        "A travel advertisement or general discussion without a booking is not a reservation. "
        "Immigration, visa or entry-permit applications alone are not reservations.",
        "Identify provider, booking reference, itinerary/dates and status. "
        "Keep different bookings separate; a booking reference is not an order ID.",
        fields=("provider", "booking_id", "status", "traveler", "start_date", "end_date"),
        children="segments",
        child_fields=("kind", "origin", "destination", "start", "end"),
        identity=("provider", "booking_id"),
        extraction_instructions=(
            "Extract only passenger-transport or accommodation bookings. Non-travel appointments "
            "produce an empty array. Copy date/time strings verbatim, without converting formats "
            "or supplying a timezone. The message date is not a travel start or end date."
        ),
        validator="reservation-v1",
        revision="3",
    ),
)


def definitions() -> dict[str, ClassSpec]:
    return {spec.id: spec for spec in REGISTRY}
