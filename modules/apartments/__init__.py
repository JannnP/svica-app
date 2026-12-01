"""Apartments: find a flat or room near your job. Same idea as Jobs: rules, not AI; hide what is ruled out, score the
rest, explain every point. Added by hand or with the bookmark; SVICA does not read housing sites by itself."""
from core.registry import Module
from modules.apartments.models import init_db
from modules.apartments.routes import bp

MODULE = Module(
    id="apartments",
    name="Apartments",
    colour="#16a34a",
    order=30,
    blueprint=bp,
    init_db=init_db,
    description="Flats and rooms near your job, scored for newcomers.",
)
