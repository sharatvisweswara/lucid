"""Registered semantic builders; the engine knows no source or domain names."""

from hermione.associations.registry import Builder

BUILDERS = (
    Builder(
        id="order-correspondence",
        revision="1",
        class_id="commerce.order",
        predicate="same_order",
        label="Same order",
        scope_field="merchant",
        reference_field="order_id",
        child_field="items",
        child_identity_fields=("name", "sku"),
        time_fields=("order_date",),
        event_field="status",
        incompatible_events=(("delivered", "cancelled"), ("delivered", "canceled")),
    ),
    Builder(
        id="reservation-correspondence",
        revision="1",
        class_id="travel.reservation",
        predicate="same_reservation",
        label="Same travel reservation",
        scope_field="provider",
        reference_field="booking_id",
        child_field="segments",
        child_identity_fields=("kind", "origin", "destination"),
        time_fields=("start_date", "end_date"),
        event_field="status",
        incompatible_events=(("confirmed", "cancelled"), ("confirmed", "canceled")),
    ),
)


def definitions():
    return {builder.id: builder for builder in BUILDERS}
