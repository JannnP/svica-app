"""Hidden jobs: employers in watchmaking and hotels who may not post on job boards."""
from core.registry import Module
from modules.hidden_jobs.home import summary
from modules.hidden_jobs.routes import bp
from modules.hidden_jobs.store import init_db

MODULE = Module(
    id="hidden_jobs",
    name="Hidden jobs",
    colour="#d97706",
    order=20,
    blueprint=bp,
    init_db=init_db,
    home_summary=summary,
    description="Watch brands, hotels and agencies to watch and apply to directly.",
)
