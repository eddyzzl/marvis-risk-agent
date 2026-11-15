"""Presentation contracts keep source evidence intact and links task-bound."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def node(body):
    result = subprocess.run(
        ["node", "--input-type=module", "-e", "\n".join([
            'import * as c from "./marvis/static/js/typed-result-cells.js";',
            'import {renderWorkflowDataWidget} from "./marvis/static/js/v2/workflow_widgets.js";',
            'import {renderEnhancedTable} from "./marvis/static/js/metric-tables.js";',
            body,
        ])], cwd=ROOT, capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)


def test_six_types_keep_raw_values_and_bound_links():
    result = node("""
      const raw = {alpha:0.123456789123,beta:'<img src=x onerror=alert(1)>'};
      const before=JSON.stringify(raw);
      const kv=c.typedResultCell(raw,{type:'key_values',entries:[
        {label:'参数',value:raw.alpha,spec:{type:'number'}},
        {label:'高',raw_label:true,value:raw.beta,spec:{type:'text'}}]});
      const file=url=>c.typedResultCell('/workspace/tasks/task-a/report.csv',
        {type:'file',download_url:url},{taskId:'task-a'}).html;
      console.log(JSON.stringify({same:before===JSON.stringify(raw),kv,
        valid:file('/api/artifacts/tasks/task-a/report.csv'),
        invalid:['https://evil.test/a','//evil.test/a','javascript:alert(1)',
          '/api/artifacts/tasks/task-b/a','/api/artifacts/tasks/task-a/%2e%2e/a',
          '/api/artifacts/tasks/task-a/%2fetc/passwd','/api/artifacts/tasks/task-a/a?x=1'].map(file),
        identifier:c.typedResultCell('a'.repeat(32),{type:'identifier'}),
        status:c.typedResultCell('succeeded',{type:'status',label:'已完成',tone:'evil'}),
        numbers:[c.resultNumberText(0.123456789,99),c.resultNumberText('0.123456789%',4),c.resultNumberText('1.75',0)],
        raw:c.typedResultCell('0.123456789',{type:'text'}),
      }));
    """)
    assert result["same"]
    assert "0.1235" in result["kv"]["html"] and "<img" not in result["kv"]["html"]
    assert '<dt translate="no">高</dt>' in result["kv"]["html"]
    assert 'href="api/artifacts/tasks/task-a/report.csv"' in result["valid"]
    assert all("href=" not in html and "/workspace" not in html for html in result["invalid"])
    assert "aaaaaaaa…" in result["identifier"]["html"] and 'data-result-copy="' + "a" * 32 in result["identifier"]["html"]
    assert 'data-tone="muted"' in result["status"]["html"]
    assert result["numbers"] == ["0.123457", "0.1235%", "2"]
    assert "0.123456789" in result["raw"]["html"]


def test_legacy_structured_values_and_truncated_groups_keep_full_details():
    result = node("""
      const values=[{a:1},"{'max_iter': 1000, 'x': 0.123456789}","{'incomplete': 1",'[1, 2'];
      const table={columns:['参数','值'],headers:['参数','值'],rows:values.map((v,i)=>['p'+i,v])};
      const many=Object.fromEntries(Array.from({length:101},(_,i)=>['key_'+i,i]));
      const entries=Object.entries(many).map(([label,value])=>({label,value,spec:{type:'number'}}));
      console.log(JSON.stringify({
        workflow:renderWorkflowDataWidget({table}),metrics:renderEnhancedTable(table),
        bounded:c.typedResultCell(many,{type:'key_values',entries}),
        truncated:c.typedResultCell(many,{type:'key_values',entries:entries.slice(0,40),truncated:true}),
        windows:c.typedResultCell('C:/reports/report.csv'),
      }));
    """)
    for key in ("workflow", "metrics"):
        assert result[key].count("<summary>查看明细</summary>") == 4
        assert "[object Object]" not in result[key]
        assert "<details" in result[key] and " open" not in result[key]
    for key in ("bounded", "truncated"):
        assert "<summary>查看明细</summary>" in result[key]["html"]
        assert "key_100" in result[key]["html"]
    assert "C:/" not in result["windows"]["html"] and "report.csv" in result["windows"]["html"]


def test_raw_header_contract_is_shared_by_both_table_renderers():
    result = node("""
      const table={columns:['status','高'],headers:['status','高'],rows:[['failed','低']],
        presentation:{version:1,columns:['status','高'],raw_headers:[0,1],
          cells:[[{type:'text'},{type:'text'}]],summary:[]}};
      console.log(JSON.stringify([renderWorkflowDataWidget({table}),renderEnhancedTable(table)]));
    """)
    for html in result:
        assert '<th translate="no">status</th>' in html and '<th translate="no">高</th>' in html
        assert '<span translate="no">failed</span>' in html and "result-tag" not in html


def test_display_rounding_never_changes_psi_tiers_or_raw_interval_names():
    result = node("""
      const rows=[[0.0199999],[0.0999999],[0.1000001]];
      const table={headers:['PSI'],rows,column_specs:[{kind:'psi',thresholds:[0.02,0.1]}]};
      const interval={headers:['Train(按照train分箱)'],rows:[['[0,0.012]'],['(0.012,inf]']]};
      const names={columns:['特征A','特征B'],rows:[['[field]','0.123456789123']]};
      console.log(JSON.stringify({psi:renderEnhancedTable(table),interval:renderEnhancedTable(interval),
        names:renderWorkflowDataWidget({table:names})}));
    """)
    import re

    assert re.findall(r'data-tier="([^"]+)"', result["psi"]) == ["stable", "warn", "critical"]
    assert "0.0200" in result["psi"] and "0.1000" in result["psi"]
    assert "[0,0.012]" in result["interval"] and "(0.012,inf]" in result["interval"]
    assert "result-cell-detail" not in result["interval"]
    assert "[field]" in result["names"] and "0.123456789123" in result["names"]
    assert "result-cell-detail" not in result["names"]
