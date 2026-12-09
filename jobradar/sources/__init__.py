"""One module per job source. Importing this package registers them all."""
from . import (ashby, bamboohr, breezy, careers_page, comeet, eightfold, gem, greenhouse, hibob,  # noqa: F401
               lever, personio, pinpoint, recruitee, rippling, smartrecruiters, workable, workday)
from .base import REGISTRY, Source

__all__ = ["REGISTRY", "Source"]
