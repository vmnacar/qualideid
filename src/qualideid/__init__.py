"""QualiDeID: local de-identification and consistent pseudonymization.

QualiDeID detects identifiers in qualitative research transcripts (interviews,
focus groups, open responses), assigns a consistent pseudonym to each person,
organization, and place, and writes de-identified copies plus an audit log. The
same identifier becomes the same pseudonym across every file and every mention.

It runs fully offline with a built in detection engine. Optional backends
(Microsoft Presidio, or a local LLM via Ollama) can be enabled, but are never
required.
"""

from .config import Config, load_config
from .engine import Redactor, apply_file, scan_file, scan_text
from .models import Action, Entity, EntityType, Span, Status
from .store import Store

__version__ = "0.1.0"

__all__ = [
    "Config",
    "load_config",
    "Store",
    "Redactor",
    "scan_text",
    "scan_file",
    "apply_file",
    "Span",
    "Entity",
    "EntityType",
    "Action",
    "Status",
    "__version__",
]
