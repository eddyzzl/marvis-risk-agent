"""Artifact failure and bounded replay contracts used by report selection."""

import sqlite3
from marvis.artifacts.transactional import ArtifactTransactionError
from marvis.repositories.task_artifacts import (
    TaskArtifactConflictError,
    TaskArtifactDataError,
    TaskArtifactNotFoundError,
)
from marvis.packs.strategy.request_errors import (
    _StrategyV2EvidenceSetupError as _StrategyV2EvidenceSetupError,
)

_STRATEGY_REPORT_EVIDENCE_REPLAY_LIMIT = 64

_STRATEGY_REPORT_CROSS_SEARCH_REPLAY_LIMIT = _STRATEGY_REPORT_EVIDENCE_REPLAY_LIMIT

_STRATEGY_REPORT_POOL_STABILITY_REPLAY_LIMIT = _STRATEGY_REPORT_EVIDENCE_REPLAY_LIMIT

_STRATEGY_REPORT_VOTING_SEARCH_REPLAY_LIMIT = _STRATEGY_REPORT_EVIDENCE_REPLAY_LIMIT

_STRATEGY_V2_ARTIFACT_ERRORS = (
    ArtifactTransactionError,
    TaskArtifactConflictError,
    TaskArtifactDataError,
    TaskArtifactNotFoundError,
    sqlite3.Error,
)
