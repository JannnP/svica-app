"""Jobs module: scan Swiss job sites and sort ads by how well they fit."""
from core.registry import Module
from modules.jobs.models import init_db
from modules.jobs.routes import bp

MODULE = Module(
    id="jobs",
    name="Jobs",
    colour="#2563eb",
    order=10,
    blueprint=bp,
    init_db=init_db,
    description="Scan Swiss job sites for English-only, no-experience jobs.",
)
