from __future__ import annotations

from pathlib import Path
import json
import subprocess
import textwrap

from tests.static_stylesheets import read_browser_stylesheets
from tests.javascript_source import slice_function


ROOT = Path(__file__).resolve().parents[1]


def run_node(script: str) -> None:
    subprocess.run(
        ["node", "--input-type=module", "-e", textwrap.dedent(script)],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    )


def test_workflow_error_card_is_structured_accessible_and_escaped() -> None:
    run_node(
        """
        import assert from "node:assert/strict";
        import {
          workflowErrorDiagnosticHtml,
        } from "./marvis/static/js/v2/workflow_error_card.js";

        const html = workflowErrorDiagnosticHtml({
          code: 'csv<code>"',
          workflow: "数据处理<script>",
          title: "数据拼接<img src=x onerror=1>",
          summary: "第 10 行字段数不一致</p><script>",
          cause: "分隔符混用 & 引号未闭合",
          location: "sample.csv:10<11",
          evidence: [{ label: "预期列数<th>", value: "1 & 实际 2<td>" }],
          actions: ["检查第 10 行<li>", "统一分隔符 & 保存"],
          agent_prompt: "是否由 Agent 继续？",
          recovery_actions: [{ label: "由 Agent 重试", command: "重试当前步骤" }],
          technical_detail: "Error tokenizing data\\n<trace>",
          retryable: true,
        });

        assert.ok(html.includes('class="workflow-error-card"'));
        assert.ok(html.includes('role="alert"'));
        assert.ok(html.includes('data-retryable="true"'));
        assert.ok(html.includes("workflow-error-card__summary"));
        assert.ok(html.includes("问题原因"));
        assert.ok(html.includes("出错位置"));
        assert.ok(html.includes("workflow-error-card__facts"));
        assert.ok(html.includes('<ol class="workflow-error-card__actions">'));
        assert.ok(html.includes('data-workflow-recovery-command="重试当前步骤"'));
        assert.ok(html.includes("是否由 Agent 继续？"));
        assert.ok(html.includes('<details class="workflow-error-card__technical">'));
        assert.ok(html.includes("技术信息"));
        assert.ok(html.includes("csv&lt;code&gt;&quot;"));
        assert.ok(html.includes("数据拼接&lt;img src=x onerror=1&gt;"));
        assert.ok(html.includes("sample.csv:10&lt;11"));
        assert.ok(html.includes("1 &amp; 实际 2&lt;td&gt;"));
        assert.ok(html.includes("Error tokenizing data\\n&lt;trace&gt;"));
        assert.equal(html.includes("<script>"), false);
        assert.equal(html.includes("<img"), false);
        assert.equal(html.includes("<trace>"), false);
        """
    )


def test_ingest_notice_is_yellow_status_metadata_and_preserves_body() -> None:
    run_node(
        """
        import assert from "node:assert/strict";
        import {
          workflowMessageContentHtml,
        } from "./marvis/static/js/v2/workflow_error_card.js";

        const html = workflowMessageContentHtml({
          content: "已识别目标列 y，继续分析。",
          metadata: {
            ingest_notices: [{
              code: 'extension<code>"',
              severity: "warning<svg>",
              file: "sample<bad>.csv",
              declared_format: "csv<script>",
              detected_format: "xlsx<img>",
              message: "扩展名不匹配，已按 Excel 读取</p><script>",
            }],
          },
        });

        assert.ok(html.includes('class="workflow-ingest-notice"'));
        assert.ok(html.includes('role="status"'));
        assert.ok(html.includes("已自动处理"));
        assert.ok(html.includes("已识别目标列 y，继续分析。"));
        assert.ok(html.includes("sample&lt;bad&gt;.csv"));
        assert.ok(html.includes("csv&lt;script&gt;"));
        assert.ok(html.includes("xlsx&lt;img&gt;"));
        assert.ok(html.includes("extension&lt;code&gt;&quot;"));
        assert.ok(html.includes("warning&lt;svg&gt;"));
        assert.equal(html.includes("<script>"), false);
        assert.equal(html.includes("<svg>"), false);
        assert.equal(html.includes("<img>"), false);
        """
    )


def test_workflow_message_legacy_fallback_is_unchanged() -> None:
    run_node(
        """
        import assert from "node:assert/strict";
        import {
          hasWorkflowErrorDiagnostic,
          ingestNoticesHtml,
          workflowErrorDiagnosticHtml,
          workflowMessageContentHtml,
        } from "./marvis/static/js/v2/workflow_error_card.js";

        const renderLegacy = (value) => `<div class="legacy">${value}</div>`;
        const html = workflowMessageContentHtml(
          { content: "原有消息正文", metadata: { error: true } },
          renderLegacy,
        );

        assert.equal(html, '<div class="legacy">原有消息正文</div>');
        assert.equal(hasWorkflowErrorDiagnostic({ error: true }), false);
        assert.equal(workflowErrorDiagnosticHtml(null), "");
        assert.equal(ingestNoticesHtml([]), "");
        """
    )


def test_manual_driver_reuses_structured_cards_and_agent_mode_is_wired() -> None:
    run_node(
        """
        import assert from "node:assert/strict";
        import {
          driverManualAnalysisHtml,
        } from "./marvis/static/js/v2/driver_manual_analysis.js";

        const html = driverManualAnalysisHtml([{
          id: "error-1",
          role: "assistant",
          content: "RAW_EXCEPTION_SHOULD_NOT_RENDER",
          metadata: {
            error: true,
            error_diagnostic: {
              code: "csv_parse_error",
              workflow: "feature_analysis",
              title: "材料解析失败",
              summary: "第 10 行多出一列",
              cause: "分隔符不一致",
              location: "sample.csv:10",
              evidence: [{ label: "实际列数", value: "2" }],
              actions: ["修正第 10 行"],
              technical_detail: "parser trace",
              retryable: true,
            },
          },
        }], {
          renderAgentMarkdown: (value) => `<p>${value}</p>`,
        });

        assert.ok(html.includes("driver-analysis-section is-error has-workflow-error"));
        assert.ok(html.includes('role="alert"'));
        assert.ok(html.includes("材料解析失败"));
        assert.equal(html.includes("RAW_EXCEPTION_SHOULD_NOT_RENDER"), false);

        const noticeOnlyHtml = driverManualAnalysisHtml([{
          id: "notice-1",
          role: "assistant",
          content: "",
          metadata: { ingest_notices: [{
            code: "extension_content_mismatch",
            severity: "warning",
            file: "sample.csv",
            declared_format: "csv",
            detected_format: "xlsx",
            message: "已自动恢复读取",
          }] },
        }], {
          renderAgentMarkdown: (value) => `<p>${value}</p>`,
        });
        assert.ok(noticeOnlyHtml.includes("workflow-ingest-notice"));
        assert.ok(noticeOnlyHtml.includes("已自动恢复读取"));
        """
    )

    app_js = (ROOT / "marvis/static/app.js").read_text(encoding="utf-8")
    # The Agent consumer must render the same structured diagnostic as manual
    # mode. Receipt revisions cover metadata changes; no private cache-key name
    # is part of this rendering contract.
    run_node(
        r'''
        import assert from "node:assert/strict";
        import { escapeHtml } from "./marvis/static/js/ui-utils.js";
        import { createTaskSession } from "./marvis/static/js/task-session.js";
        import { createAgentMessageDisplay } from "./marvis/static/js/agent-message-display.js";
        import { memoryCitationContent } from "./marvis/static/js/agent-memory-references.js";
        import { hasWorkflowErrorDiagnostic, workflowMessageContentHtml }
          from "./marvis/static/js/v2/workflow_error_card.js";
        const taskSession = createTaskSession();
        const agentMessageDisplay = createAgentMessageDisplay();
        const gateMessageForCurrentTool = message => message;
        const isStrategyClarificationMessageController = () => false;
        const agentGateUsesConversationOnly = () => false;
        const agentMessageIsStreaming = () => false, agentMessageIsThinking = () => false;
        const hasReportDraftValues = () => false, agentVisibleContent = message => message.content;
        const formatAgentMessageContent = escapeHtml, agentMessageIsResult = () => false;
        const empty = () => "";
        const agentMemoryReferencesHtml = empty, planStepMessageAttrs = empty;
        const renderModelTuningMessageProgress = empty, agentMessageModelDeliveryHtml = empty;
        const agentMessageTablesHtml = empty, agentMessageResultDatasetHtml = empty;
        const conversationActionCardHtml = empty, agentMessageReportDownloadHtml = empty;
        const agentMessageValidationArtifactsHtml = empty, agentMessageGateButtonHtml = empty;
        const agentFaceHtml = empty, agentStageLabel = empty;
        const agentMessageMetaHtml = empty, agentMessageMetaLabel = empty;
        '''
        + slice_function(app_js, "function agentMessageHtml(")
        + r'''
        const message = {id:"agent-error", role:"assistant", content:"RAW_EXCEPTION_SHOULD_NOT_RENDER",
          metadata:{error:true,error_diagnostic:{code:"csv_parse_error",workflow:"feature_analysis",
            title:"材料解析失败",summary:"第 10 行多出一列",cause:"分隔符不一致",location:"sample.csv:10",
            evidence:[{label:"实际列数",value:"2"}],actions:["修正第 10 行"],retryable:true}}};
        const agentHtml = agentMessageHtml(message);
        assert.match(agentHtml, /agent-message assistant has-workflow-error/);
        assert.match(agentHtml, /role="alert"/);
        assert.match(agentHtml, /材料解析失败/);
        assert.doesNotMatch(agentHtml, /RAW_EXCEPTION_SHOULD_NOT_RENDER/);
        const legacyHtml = agentMessageHtml({...message,metadata:{error:true}});
        assert.match(legacyHtml, /RAW_EXCEPTION_SHOULD_NOT_RENDER/);
        assert.doesNotMatch(legacyHtml, /workflow-error-card/);
        '''
    )


def test_manual_driver_current_plan_gate_supersedes_recovered_failure_history() -> None:
    run_node(
        """
        import assert from "node:assert/strict";
        import {
          driverManualAnalysisHtml,
        } from "./marvis/static/js/v2/driver_manual_analysis.js";

        const failure = (id, stepId) => ({
          id,
          role: "assistant",
          content: "OLD_FAILURE_SHOULD_NOT_RENDER",
          metadata: {
            kind: "gate",
            error: true,
            step_id: stepId,
            error_diagnostic: {
              code: "workflow_step_failed",
              workflow: "driver",
              title: "步骤执行失败",
              summary: "历史失败",
              cause: "旧环境缺少依赖",
              retryable: true,
            },
          },
        });
        const featureGate = {
          id: "feature-binning-gate",
          role: "assistant",
          content: "确认可选分箱",
          metadata: {
            kind: "gate",
            step_id: "feature-binning",
            feature_binning: {},
          },
        };
        const modelingGate = {
          id: "feature-screen-gate",
          role: "assistant",
          content: "确认特征筛选",
          metadata: {
            kind: "gate",
            step_id: "feature-screen",
            screen: {},
          },
        };
        const statusByStep = {
          "feature-metrics": "done",
          "feature-binning": "awaiting_confirm",
          "data-split": "done",
          "feature-screen": "awaiting_confirm",
        };
        const renderers = {
          renderAgentMarkdown: (value) => `<p>${value}</p>`,
          stepStatus: (message) => statusByStep[message?.metadata?.step_id] || "",
          renderFeatureBinning: (_message, { interactive }) => (
            `<button data-feature-gate="${interactive}">确认分箱</button>`
          ),
          renderModelingSetup: () => "",
          renderScreenTable: (_message, { interactive }) => (
            `<button data-model-gate="${interactive}">确认筛选</button>`
          ),
        };

        // Persisted failure messages can sort after the newly-opened gate. The
        // authoritative current plan says the failed step recovered and the next
        // gate is open, so history must not steal the interactive slot.
        const featureHtml = driverManualAnalysisHtml([
          featureGate,
          failure("feature-old-failure", "feature-metrics"),
        ], renderers);
        const modelingHtml = driverManualAnalysisHtml([
          modelingGate,
          failure("model-old-failure", "data-split"),
        ], renderers);

        assert.ok(featureHtml.includes('data-feature-gate="true"'));
        assert.ok(modelingHtml.includes('data-model-gate="true"'));
        assert.equal(featureHtml.includes("OLD_FAILURE_SHOULD_NOT_RENDER"), false);
        assert.equal(modelingHtml.includes("OLD_FAILURE_SHOULD_NOT_RENDER"), false);
        assert.equal(featureHtml.includes("workflow-error-card"), false);
        assert.equal(modelingHtml.includes("workflow-error-card"), false);
        """
    )


def test_manual_driver_keeps_unrecovered_previous_plan_failure_as_read_only_history() -> None:
    run_node(
        """
        import assert from "node:assert/strict";
        import {
          driverManualAnalysisHtml,
        } from "./marvis/static/js/v2/driver_manual_analysis.js";

        const currentGate = {
          id: "current-gate",
          role: "assistant",
          content: "确认当前计划的特征分箱",
          metadata: {
            kind: "gate",
            plan_id: "plan-B",
            step_id: "feature-binning",
            feature_binning: {},
          },
        };
        const historicalFailure = {
          id: "old-failure",
          role: "assistant",
          content: "OLD_FAILURE_RAW",
          metadata: {
            error: true,
            plan_id: "plan-A",
            step_id: "feature-metrics",
            error_diagnostic: {
              code: "workflow_step_failed",
              workflow: "feature",
              title: "步骤执行失败",
              summary: "历史计划仍有未恢复失败",
              cause: "旧环境缺少依赖",
              retryable: true,
            },
          },
        };
        const html = driverManualAnalysisHtml([
          currentGate,
          historicalFailure,
        ], {
          renderAgentMarkdown: (value) => `<p>${value}</p>`,
          stepStatus: (message) => (
            message?.metadata?.plan_id === "plan-A"
              ? "historical"
              : "awaiting_confirm"
          ),
          renderFeatureBinning: (_message, { interactive }) => (
            `<button data-feature-gate="${interactive}">确认分箱</button>`
          ),
        });

        assert.ok(html.includes('data-feature-gate="true"'));
        assert.ok(html.includes("历史计划失败（只读）"));
        assert.ok(html.includes("计划 plan-A · 步骤 feature-metrics"));
        assert.ok(html.includes("历史计划仍有未恢复失败"));
        assert.ok(html.includes('class="driver-analysis-history is-error"'));
        assert.ok(html.includes('class="driver-analysis-section is-error has-workflow-error is-historical"'));
        assert.equal(html.includes("OLD_FAILURE_RAW"), false);
        """
    )


def test_workflow_cards_use_border_first_responsive_theme_styles() -> None:
    styles = read_browser_stylesheets(ROOT / "marvis/static")
    start = styles.index(".workflow-error-card,")
    end = styles.index("/* Historical input-confirmation", start)
    card_styles = styles[start:end]

    # D4/D14 (batch 6b): flat cards like every other result; no coloured
    # stripe or tint, only the small status mark carries colour. Dark mode
    # follows the shared tokens.
    assert "border-radius: var(--radius)" in card_styles
    assert "background: var(--card);" in card_styles
    assert "border-left" not in card_styles
    assert "color-mix(in srgb, var(--danger)" not in card_styles
    assert "color-mix(in srgb, var(--warning)" not in card_styles
    assert "box-shadow: none" in card_styles
    assert "background: var(--danger);" in card_styles
    assert "@media (max-width: 640px)" in card_styles
    assert ".workflow-error-card__chain > div" in card_styles


def test_failure_card_reads_as_a_chain_and_promotes_the_first_actionable_option() -> None:
    script = """
        import { workflowErrorDiagnosticHtml } from "./marvis/static/js/v2/workflow_error_card.js";
        const html = workflowErrorDiagnosticHtml({
          title: "切分样本需要重新执行", summary: "列裁剪中断", cause: "空列名", location: "切分样本",
          evidence: [{ label: "规范列名", value: "C0" }], impact: "后续建模步骤尚未执行。",
          agent_prompt: "是否重试？",
          recovery_actions: [{ label: "无命令" }, { label: "由 Agent 重试", command: "请帮我解决并重试" }, { label: "跳过", command: "跳过", consequence: "报告注明未复现" }],
          actions: ["无需重新上传材料。"], retryable: true,
        });
        process.stdout.write(JSON.stringify(html));
    """
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    html = json.loads(result.stdout)
    order = [html.index(label) for label in ("<dt>报错</dt>", "<dt>问题原因</dt>", "<dt>我查了</dt>", "<dt>影响</dt>")]
    assert order == sorted(order)
    assert "后续建模步骤尚未执行。" in html
    # The first action with a command is the primary one; a consequence shows only when given.
    assert 'class="button compact primary" data-workflow-recovery-command="请帮我解决并重试"' in html
    assert 'class="button compact" data-workflow-recovery-command="跳过"' in html
    assert "<small>报告注明未复现</small>" in html and html.count("<small>") == 1
    assert "无命令" not in html
