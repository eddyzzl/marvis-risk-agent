import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def _module(script):
    result = subprocess.run(["node", "--input-type=module", "-e", "import {renderAgentMemoryReferences, memoryCitationContent} from './marvis/static/js/agent-memory-references.js';\n" + script], cwd=ROOT, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def test_reference_summary_is_folded_and_audit_identifiers_stay_out_of_visible_text():
    result = _module("""
const references = [{id:'mem-1',memory_type:'field_profile',source_task_id:'task-secret',confidence:0.86,
  use_reason:'workflow_insight',display:{source_available:true,source_task_name:'用户<自己的>模型',source_task_created_at:'2026-11-01T00:00:00Z'}},
  {id:'dist-1',kind:'distillation',memory_type:'field_convention',confidence:'high',support_count:4,source_memory_ids:['m1','m2']}];
const before=JSON.stringify(references);
const html=renderAgentMemoryReferences(references);
process.stdout.write(JSON.stringify({html,unchanged:before===JSON.stringify(references)}));
""")
    html = result["html"]
    assert '<details class="agent-memory-references">' in html
    assert " open" not in html
    assert "引用记忆 2" in html
    assert "用户&lt;自己的&gt;模型" in html and "2026-11-01" in html
    assert "字段口径" in html and "置信度 86%" in html and "置信度 高" in html
    assert "辅助任务解读" in html
    assert "进化沉淀" in html and "来源记忆 2" in html and "支持 4" in html
    assert 'data-agent-memory-inline-inspect="mem-1"' in html
    assert 'data-agent-memory-inline-kind="distillation"' in html
    assert "field_profile" not in html and "task-secret" not in html
    assert result["unchanged"]


def test_legacy_reference_appendix_requires_exact_structured_evidence():
    result = _module("""
const block='\\n\\n**本次参考的历史记忆**\\n- feature:target=y, medium\\n- 同口径历史任务 abc123';
const metadata={memory_references:[{id:'memory'}],memory_context:{lines:['feature:target=y, medium','同口径历史任务 abc123']}};
const original='结论。'+block+'\\n\\n后续建议。';
const before=JSON.stringify(metadata);
process.stdout.write(JSON.stringify({
  stripped:memoryCitationContent(original,metadata),
  noMetadata:memoryCitationContent(original,{}),
  changedLine:memoryCitationContent(original.replace('abc123','another'),metadata),
  prefixOnly:memoryCitationContent('结论。'+block+'有其他内容',metadata),
  titleOnly:memoryCitationContent('我想了解**本次参考的历史记忆**',metadata),
  unchanged:JSON.stringify(metadata)===before, original,
}));
""")
    assert result["stripped"] == "结论。\n\n后续建议。"
    assert result["noMetadata"] == result["original"]
    assert "another" in result["changedLine"]
    assert "feature:target=y" in result["prefixOnly"]
    assert result["titleOnly"] == "我想了解**本次参考的历史记忆**"
    assert result["unchanged"]
