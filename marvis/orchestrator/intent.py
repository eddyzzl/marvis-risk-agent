from __future__ import annotations

from dataclasses import dataclass

from marvis.intent_contracts import SemanticRoutingProtocol
from marvis.intent_routing import route_independent_passes

from marvis.llm_client import LLMClientError, LLMClientErrorKind
from marvis.llm_prompts import CLASSIFY_SYS as _CLASSIFY_SYS_SPEC
from marvis.llm_prompts import WORKFLOW_INTENT_REVIEW_SYS
from marvis.orchestrator.templates import WorkflowTemplate, routable_templates


# LLM-10: text/version now live in marvis.llm_prompts; kept as a module-level
# constant so existing imports of CLASSIFY_SYS from here keep working unchanged.
CLASSIFY_SYS = _CLASSIFY_SYS_SPEC.text


@dataclass(frozen=True)
class IntentResult:
    kind: str
    template_id: str | None
    slots: dict
    confidence: float
    rationale: str


class IntentRouter:
    def __init__(
        self,
        llm_factory,
        tool_registry,
        *,
        propagate_llm_errors: bool = False,
    ):
        self._llm_factory = llm_factory
        self._tools = tool_registry
        self._propagate_llm_errors = propagate_llm_errors

    def route(self, goal: str, task_context: dict) -> IntentResult:
        templates = routable_templates()
        # An empty pattern list marks reviewed, domain-entry-only templates.
        # Compare whole literal aliases so a mention inside prose cannot plan.
        command = goal.strip().casefold()
        aliases = {command}
        for prefix in ("请", "开始"):
            if command.startswith(prefix):
                aliases.add(command[len(prefix):].strip())
        hits = [template for template in templates if command and any(
            alias.strip().casefold() in aliases for alias in template.goal_patterns
        )]
        if len(hits) == 1:
            template = hits[0]
            return IntentResult("template", template.id, self._extract_slots(template, goal, task_context),
                                1.0, "registered exact command")
        candidates = [template.id for template in templates] + ["novel", "none"]
        choice = self._llm_classify(goal, task_context, candidates)
        if choice == "novel":
            return IntentResult("novel", None, {}, 1.0, "reviewed new workflow")
        template = next((item for item in templates if item.id == choice), None)
        if template is None or template not in routable_templates():
            return IntentResult("abstain", None, {}, 0.0, "workflow intent requires clarification")
        return IntentResult("template", template.id, self._extract_slots(template, goal, task_context),
                            1.0, "reviewed workflow")

    def _llm_classify(self, goal: str, task_context: dict, candidates: list[str]) -> str:
        from marvis.llm_outbound import OutboundContextError, application_schema

        try:
            try:
                prompt = build_classify_prompt(goal, task_context, candidates)
                schema = application_schema("workflow_intent", candidates=candidates)
            except OutboundContextError:
                raise LLMClientError(
                    "此工作流指令含禁止外发内容或无效结构，未发送请求。",
                    error_kind=LLMClientErrorKind.OUTBOUND_POLICY,
                ) from None
            decision = route_independent_passes(
                self._llm_factory(), instruction=goal, user_prompt=prompt, schema=schema,
                allowed=candidates, is_safe=_safe_workflow,
                protocol=SemanticRoutingProtocol(
                    scope="workflow_intent", router_prompt=_CLASSIFY_SYS_SPEC,
                    reviewer_prompt=WORKFLOW_INTENT_REVIEW_SYS, repair_prompt=None,
                    repair_builder=None, max_completion_tokens=2048, router_caller="router_intent",
                    reviewer_caller="router_intent_review",
                    propagated_errors=(LLMClientError,) if self._propagate_llm_errors else (),
                ),
            )
        except LLMClientError:
            if self._propagate_llm_errors:
                raise
            return "none"
        except Exception:
            return "none"
        return decision.first.result.intent if decision.status == "accepted" else "none"

    def _extract_slots(
        self,
        template: WorkflowTemplate,
        _goal: str,
        task_context: dict,
    ) -> dict:
        slots = {}
        for slot in template.slots:
            if slot.source in {"task_context", "infer", "user"}:
                value = task_context.get(slot.name)
            else:
                value = None
            if value is None and not slot.required:
                continue
            slots[slot.name] = value
        return slots


def build_classify_prompt(goal: str, task_context: dict, candidates: list[str]) -> str:
    from marvis.llm_outbound_intent import workflow_intent_prompt

    return workflow_intent_prompt(goal, task_context, candidates)


def _safe_workflow(result) -> bool:
    return not (result.is_question or result.is_conditional or result.requests_change or result.withholds_action)
