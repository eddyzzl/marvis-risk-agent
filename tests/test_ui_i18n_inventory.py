"""Translation guard: real AST parsing, markup boundaries and failure exits."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.ui_i18n_inventory import build_inventory, canonical_template


ROOT = Path(__file__).resolve().parents[1]


def fixture(tmp_path, *, javascript="", markup="", translations=None):
    (tmp_path / "js").mkdir(exist_ok=True)
    (tmp_path / "package.json").write_text('{"type":"module"}')
    (tmp_path / "index.html").write_text(markup)
    (tmp_path / "js/example.js").write_text(javascript)
    (tmp_path / "js/i18n-en.js").write_text(
        "export const EN_UI = " + json.dumps(translations or {}, ensure_ascii=False) + ";"
    )
    return tmp_path


def check(static):
    return subprocess.run([
        sys.executable, str(ROOT / "scripts/ui_i18n_inventory.py"),
        "--static-dir", str(static), "--check",
    ], capture_output=True, text=True)


def test_new_platform_copy_fails_until_its_real_translation_exists(tmp_path):
    static = fixture(tmp_path, javascript='node.textContent = "新增操作";', translations={"其他操作": "Other action"})
    result = check(static)
    assert result.returncode == 1
    assert "新增操作\tjs/example.js:1" in result.stdout
    dictionary = static / "js/i18n-en.js"
    dictionary.write_text('export const EN_UI = {"新增操作":""};')
    assert check(static).returncode == 1
    dictionary.write_text('export const EN_UI = {"新增操作":"New action"};')
    assert check(static).returncode == 0


def test_ast_preserves_templates_and_does_not_invent_regex_or_comment_copy(tmp_path):
    static = fixture(tmp_path, javascript=r'''
// 注释不是文案 "不要收集"
const matcher = /["'`]/;
const expression = new RegExp("匹配而不显示");
const fragment = "(?:输入词)";
const another = new RegExp(`${fragment}.*`);
const label = `待处理 ${items.filter(item => /[,，]/.test(item.name)).length} 项`;
const html = `<section title="已选择 ${count} 项"><b>查看结果</b>${renderRows(items)}</section>`;
if (name === "用于比较") node.textContent = "找到了";
items.filter(item => item.name.includes("输入匹配"));
''')
    keys = set(build_inventory(static).entries)
    assert keys == {"待处理 {0} 项", "已选择 {0} 项", "查看结果", "找到了"}
    assert canonical_template("已选择 {count|t} 项") == canonical_template("已选择 {0} 项")


def test_shared_regex_and_display_value_is_still_a_translation_candidate(tmp_path):
    static = fixture(tmp_path, javascript='const shared = "待处理"; new RegExp(shared); node.textContent = shared;')
    assert set(build_inventory(static).entries) == {"待处理"}


def test_html_attributes_translate_but_user_values_and_agent_prose_do_not(tmp_path):
    static = fixture(tmp_path, markup='''
<div translate="no"><span title="用户自己的标签">用户名称</span></div>
<div data-i18n-skip>保留原文</div><code>字段代码</code>
<div class="agent-markdown"><p>模型写的文字</p></div>
<textarea placeholder="填写内容">尚未发送的内容</textarea>
<div contenteditable="true" aria-label="输入区"><span>用户输入</span></div>
<input value="原始字段" title="字段名称"><input type="submit" value="提交">
<span data-tooltip="提示说明">平台文本</span>
<script>const inline = "内联提示";</script>
''')
    assert set(build_inventory(static).entries) == {
        "填写内容", "输入区", "字段名称", "提交", "提示说明", "平台文本", "内联提示",
    }


ALTERNATIVES = '''
const HOME = {modeling: ["训练", {file:"sample"}, {slot:"目标列",key:"target"}]};
const HOME_EN = {modeling: ["Train", {file:"sample"}, {slot:"target",key:"target"}]};
const selected = locale === "en" ? HOME_EN : HOME;
'''


def test_explicit_bilingual_token_pair_is_checked_without_skipping_the_module(tmp_path):
    static = fixture(tmp_path, javascript=ALTERNATIVES + 'node.title = "额外提示";', translations={"额外提示": "Extra hint"})
    inventory = build_inventory(static)
    assert inventory.locale_alternatives[0]["keys"] == ["modeling"]
    assert not inventory.issues
    assert set(inventory.entries) == {"额外提示"}
    assert check(static).returncode == 0


def test_attachment_role_stays_bound_to_original_name_while_label_translates(tmp_path):
    source = ALTERNATIVES.replace('{file:"sample"}', '{file:"sample",label:"样本"}', 1)
    source = source.replace('{file:"sample"}', '{file:"sample",label:"Sample",role:"样本"}', 1)
    static = fixture(tmp_path, javascript=source)
    assert not build_inventory(static).issues
    (static / "js/example.js").write_text(source.replace('role:"样本"', 'role:"错误绑定"'))
    assert build_inventory(static).issues


def test_css_generated_chinese_requires_a_translatable_dom_attribute(tmp_path):
    static = fixture(tmp_path, markup='<div data-i18n-content="说明"></div>', translations={"说明": "Description"})
    stylesheet = static / "example.css"
    stylesheet.write_text('/* content: "注释"; */ .empty::after {content: attr(data-i18n-content);}')
    assert check(static).returncode == 0
    for value in ['"说明"', r'"\8bf4\660e"']:
        stylesheet.write_text('.empty::after {content:' + value + ';}')
        result = check(static)
        assert result.returncode == 1
        assert "untranslated CSS content: example.css:1" in result.stdout


@pytest.mark.parametrize("replacement", [
    '["Train", {file:"wrong-file"}, {slot:"target",key:"target"}]',
    '["Train", {file:"sample"}, {slot:"未翻译的字段",key:"target"}]',
    '["Train", {file:"sample"}]',
    '[]',
])
def test_incomplete_locale_alternatives_fail_instead_of_becoming_a_baseline(tmp_path, replacement):
    source = ALTERNATIVES.replace('["Train", {file:"sample"}, {slot:"target",key:"target"}]', replacement)
    static = fixture(tmp_path, javascript=source)
    result = check(static)
    assert result.returncode == 1
    assert "locale alternative:" in result.stdout


def test_invalid_javascript_is_a_failed_check_not_an_empty_inventory(tmp_path):
    static = fixture(tmp_path, javascript='const label = `未闭合字符串;')
    result = check(static)
    assert result.returncode == 2
    assert "js/example.js:" in result.stderr


def test_added_runtime_templates_translate_labels_and_keep_names_verbatim():
    script = r'''
import assert from 'node:assert/strict';
import {translateText} from './marvis/static/js/i18n.js';
import { __setI18nStateForTests } from "./marvis/static/js/i18n.js";
import { EN_UI } from "./marvis/static/js/i18n-en.js";
__setI18nStateForTests({entries: EN_UI});
import {ivTooltipText} from './marvis/static/js/v2/screen_gate_controller.js';
assert.equal(translateText('每 2 天'), 'Every 2 days');
assert.equal(translateText('确认验证字段 · 用户自己的模型_2026'), 'Confirm validation fields · 用户自己的模型_2026');
assert.equal(translateText('移除 申请样本_2026.csv'), 'Remove 申请样本_2026.csv');
for (const value of [null,0.1,0.6]) {
  const english=translateText(ivTooltipText(value));
  assert.ok(english, String(value));
  assert.equal(/[㐀-䶿一-鿿豈-﫿]/u.test(english),false,english);
  if(value!==null)assert.ok(english.includes(value.toFixed(4)));
}
for(const count of ['3','3 / 10']) {
  assert.equal(translateText(`已显示 ${count} 条，剩余内容已由服务端截断。`),`Showing ${count} entries. The server truncated the remaining content.`);
}
'''
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
