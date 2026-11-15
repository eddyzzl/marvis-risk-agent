"""Read-only labels for conversation citations; stored audit references stay intact."""

from __future__ import annotations

from marvis.agent_memory.store import AgentMemoryStore
from marvis.repositories.tasks import TaskRepository


def enrich_message_memory_references(
    repo: TaskRepository,
    store: AgentMemoryStore,
    messages: list[dict],
) -> None:
    memories: dict[tuple[str, str], object | None] = {}
    tasks: dict[str, object | None] = {}
    for message in messages:
        metadata = message.get("metadata")
        if not isinstance(metadata, dict):
            continue
        references = metadata.get("memory_references")
        if not isinstance(references, list):
            continue
        rendered = []
        for reference in references:
            if not isinstance(reference, dict):
                continue
            kind = str(reference.get("kind") or "raw")
            memory_id = str(reference.get("id") or reference.get("memory_id") or "")
            key = (kind, memory_id)
            if key not in memories:
                try:
                    memories[key] = (
                        store.get_distillation(memory_id)
                        if kind == "distillation"
                        else store.get_entry(memory_id, audit=False)
                    ) if memory_id else None
                except (KeyError, PermissionError):
                    memories[key] = None
            memory = memories[key]
            source_id = str(reference.get("source_task_id") or getattr(memory, "source_task_id", "") or "")
            if source_id and source_id not in tasks:
                try:
                    # Use the ordinary task authorization path. A citation is
                    # not permission to reveal another task's name or date.
                    tasks[source_id] = repo.get_task(source_id)
                except (KeyError, PermissionError):
                    tasks[source_id] = None
            source = tasks.get(source_id)
            display = {
                "memory_type": str(reference.get("memory_type") or getattr(memory, "memory_type", "") or getattr(memory, "category", "")),
                "recorded_at": str(getattr(memory, "created_at", "") or ""),
                "source_available": source is not None,
                "has_source": bool(source_id),
            }
            if source is not None:
                display["source_task_name"] = source.model_name
                display["source_task_created_at"] = source.created_at
            rendered.append({**reference, "display": display})
        message["metadata"] = {**metadata, "memory_references": rendered}
