"""Registered checks live here.

Session A shipped ``version_signal``. Session B adds ``broken_refs``,
``required_refs``, and ``stale_counts``. ``required_workflows`` was added
in v1.10.0. Deployed-service archetype support landed in v1.11.0.
``workflow_content`` is opt-in (CLI ``--workflow-content``, #207), and so is
``placeholders`` (CLI ``--placeholders``, #195).
"""
from .broken_refs import BrokenRefsCheck
from .placeholders import PlaceholdersCheck
from .required_refs import RequiredRefsCheck
from .required_workflows import RequiredWorkflowsCheck
from .stale_counts import StaleCountsCheck
from .version_signal import VersionSignalCheck
from .workflow_content import WorkflowContentCheck

__all__ = [
    "PlaceholdersCheck",
    "VersionSignalCheck",
    "BrokenRefsCheck",
    "RequiredRefsCheck",
    "RequiredWorkflowsCheck",
    "StaleCountsCheck",
    "WorkflowContentCheck",
]
