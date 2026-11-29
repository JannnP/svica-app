"""Apartment search: next module. Shown in the menu as 'soon' until built."""
from core.registry import Module

MODULE = Module(
    id="apartments",
    name="Apartments",
    colour="#16a34a",
    order=30,
    soon=True,
    description="All Swiss apartment listings for a city in one place.",
)
