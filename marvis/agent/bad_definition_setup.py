"""Narrow explicit intake: saved output identity and user-owned MOB semantics."""

import re

from marvis.packs.labeling.suggestion_contracts import BadDefinitionRequest
from marvis.repositories.data_workspace import DataWorkspaceRepository


BAD_DEFINITION_TASK_TYPES = frozenset({"data_join", "feature_analysis", "modeling", "strategy", "vintage"})


class BadDefinitionSetupError(ValueError):
    pass


def is_bad_definition_text(text):
    return bool(re.search(r"(?:坏定义|定坏口径)建议", str(text or "")))


def is_bad_definition_start(text):
    first = re.split(r"[；;\n]", str(text or ""))[0].strip().rstrip("。")
    return bool(re.fullmatch(r"(?:请)?(?:帮我)?(?:发起|执行|运行|生成|准备)\s*(?:坏定义|定坏口径)建议", first))


FIELDS = {"来源计划": "source_plan_id", "来源步骤": "source_step_id", "输出版本": "source_output_ref",
          "账龄列": "mob_col", "候选账龄": "at_mob", "回滚阈值": "roll_back_threshold",
          "最小转移样本量": "min_transitions", "账龄来源": "mob_source", "状态语义": "state_semantics",
          "用途声明": "use_acknowledgement"}


def compile_bad_definition_request(settings, task_id, text):
    clauses = [p.strip() for p in re.split(r"[；;\n]", str(text or "")) if p.strip()]
    if not clauses or not is_bad_definition_start(clauses[0]) or re.search(r"[?？]|假如|例如|比如", str(text)):
        raise BadDefinitionSetupError("请明确发起坏定义建议并声明来源与账龄口径；讨论、否定和提问不会创建计划。")
    values = {}
    for clause in clauses[1:]:
        match = re.fullmatch(r"([^：:=]+)\s*[：:=]\s*(.+)", clause)
        key = FIELDS.get(match[1].strip()) if match else None
        if not key or key in values:
            raise BadDefinitionSetupError("坏定义建议含未知或重复字段，请为每项明确一个值。")
        values[key] = match[2].strip()
    aliases = {"state_semantics": {"首桶为好，其余为逾期且从轻到重": "first_good_remaining_delinquent_best_to_worst"},
               "use_acknowledgement": {"仅供建议，采用另行确认": "candidate_only_adoption_requires_confirmation"}}
    for key, options in aliases.items():
        if key in values:
            values[key] = options.get(values[key], values[key])
    try:
        for key in ("at_mob", "min_transitions"):
            if key in values:
                values[key] = int(values[key])
        if "roll_back_threshold" in values:
            values["roll_back_threshold"] = float(values["roll_back_threshold"])
        return BadDefinitionRequest.model_validate({"workspace_revision":
            DataWorkspaceRepository(settings.db_path).get_or_default(task_id).revision, **values})
    except (ValueError, TypeError):
        raise BadDefinitionSetupError("请明确来源计划、步骤、输出版本、账龄字段与来源、候选账龄、回滚阈值、最小样本量及两项声明。") from None
