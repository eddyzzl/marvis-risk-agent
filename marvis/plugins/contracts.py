from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path

from marvis.safe_paths import assert_within

logger = logging.getLogger(__name__)

# ARCH-5: host<->worker subprocess protocol version. Bump whenever the job
# dict schema, the result protocol shape, or guard semantics (network/file/
# process guards, error_kind taxonomy, resource_limits fields) change in a
# way that an old worker paired with a new host (or vice versa) could not
# safely interpret. Lives here rather than in runner.py/subprocess_worker.py
# so both sides of the boundary import the same leaf module with zero
# internal marvis dependencies beyond safe_paths (PERF-5: worker entrypoint
# import must stay dependency-free).
# v2 framed the authoritative result as a sentinel-prefixed JSON line so
# native-library stdout cannot corrupt the protocol payload. v3 adds opaque,
# out-of-band effect execution metadata to ToolContext for governed writes.
# v5 carries a manifest-owned execution profile.  A promoted Draft must stay
# on the restricted loader even when it is invoked through the normal runner.
# v6 carries a host-issued invocation id to native atomic producers.
# v7 carries host-issued OS isolation requests. v8 additionally enforces the
# institution-mode native Plan actor from its persisted original invocation;
# an older builtin worker must not accept that DB-bearing execution unchecked.
PROTOCOL_VERSION = 8
WORKER_RESULT_SENTINEL = "@@MARVIS_PLUGIN_RESULT@@"
MAX_PROGRESS_BYTES = 64 * 1024


@dataclass(frozen=True)
class ToolContext:
    task_id: str
    seed: int | None
    datasets_root: Path
    workspace: Path
    effect_execution_id: str | None = None
    runtime_generation: str | None = None
    progress_path: Path | None = None
    invocation_id: str | None = None

    def load_dataset_path(self, dataset_id: str) -> Path:
        return assert_within(self.datasets_root, self.datasets_root / dataset_id)

    def report_progress(self, payload: dict) -> bool:
        """Atomically publish best-effort worker progress.

        This observability channel is deliberately non-throwing: invalid JSON,
        I/O failures, or a disappearing host must never change tool results.
        Only host-issued paths inside the workspace are accepted.
        """

        if self.progress_path is None or not isinstance(payload, dict):
            return False
        temporary: Path | None = None
        try:
            target = assert_within(self.workspace, self.progress_path)
            encoded = json.dumps(
                payload,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8")
            if len(encoded) > MAX_PROGRESS_BYTES:
                return False
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f"{target.name}.tmp")
            temporary.write_bytes(encoded)
            os.replace(temporary, target)
            return True
        except Exception as exc:
            # Progress is non-authoritative. Never turn an executed tool into
            # a retry merely because its optional progress file is unavailable.
            logger.debug("tool_progress_write_failed error_type=%s", type(exc).__name__)
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except Exception as cleanup_exc:
                    logger.debug("tool_progress_cleanup_failed error_type=%s", type(cleanup_exc).__name__)
            return False
