"""Inorah AI Engineering Workbench core package.

Anchors all seven workbench capabilities around one project, one versioned
workflow, one execution target, and one durable run dossier.
"""

from app.workbench.store import WorkbenchStore

__all__ = ["WorkbenchStore"]
