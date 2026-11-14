"""Driver report-download affordance (drives the /driver-report/download endpoint).

The backend endpoint + 404/200 behavior is covered in test_feature_analysis_api;
this guards the frontend wiring (button + handler). The interactive 下载报告 button
now lives in the middle-workspace driver-actions panel (planDriverActionsHtml), NOT
inline on the narrow rail step row. The rail contains steps and status icons only.
"""

from __future__ import annotations

import subprocess
import textwrap
from pathlib import Path

_STATIC = Path(__file__).resolve().parents[1] / "marvis" / "static"


def _read(name: str) -> str:
    return (_STATIC / name).read_text(encoding="utf-8")


def _slice_function(source: str, signature: str) -> str:
    start = source.index(signature)
    depth = 0
    body_started = False
    for index in range(start, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
            body_started = True
        elif char == "}":
            depth -= 1
            if body_started and depth == 0:
                return source[start : index + 1]
    return source[start:]


def test_agent_message_report_download_renders_every_report_link():
    script = r"""
      import assert from "node:assert/strict";
      import { renderReportDownloadCard } from "./marvis/static/js/report-download-card.js";
      const taskSession = { task: { task_type: "modeling" } };
      const agentMessageReportDownloadHtml = message => renderReportDownloadCard(message, {task: taskSession.task});
      const html = agentMessageReportDownloadHtml({
        metadata: {
          report_download: {
            label: "legacy primary",
            download_url: "/api/tasks/task-1/driver-report/download",
          },
          report_downloads: [
            {
              label: "下载 lgb 模型报告",
              download_url: "/api/tasks/task-1/driver-reports/id-lgb/download",
              recipe: "lgb",
              experiment_id: "exp-lgb",
              detail_label: "实验 1 · LightGBM",
            },
            {
              label: "下载 xgb 模型报告",
              download_url: "/api/tasks/task-1/driver-reports/id-xgb/download",
              recipe: "xgb",
              experiment_id: "exp-xgb",
            },
          ],
        },
      });
      assert.equal((html.match(/data-agent-report-download/g) || []).length, 2);
      assert.equal(html.includes("/driver-reports/id-lgb/download"), true);
      assert.equal(html.includes("/driver-reports/id-xgb/download"), true);
      assert.equal(html.includes("legacy primary"), false);
      assert.equal(html.includes("已生成 2 份分析报告"), true);
      // Readable detail; the experiment id is only a tooltip.
      assert.equal(html.includes(">实验 1 · LightGBM<"), true);
      assert.equal(html.includes("lgb · exp-lgb"), false);
      assert.equal(html.includes('title="实验 1 · LightGBM · exp-lgb"'), true);
      assert.equal((html.match(/ download>下载<\/a>/g) || []).length, 2);
      assert.equal(html.includes("下载 lgb 模型报告"), false);

      taskSession.task = { task_type: "portfolio" };
      const historical = agentMessageReportDownloadHtml({
        metadata: {
          report_download: {
            label: "下载模型开发报告",
            download_url: "/api/tasks/task-1/driver-report/download",
          },
        },
      });
      assert.equal(historical.includes(">组合分析报告<"), true);
      assert.equal(historical.includes("下载模型开发报告"), false);
    """
    subprocess.run(
        ["node", "--input-type=module", "-e", textwrap.dedent(script)],
        cwd=_STATIC.parent.parent,
        check=True,
        capture_output=True,
        text=True,
    )


def test_report_card_bundle_uses_only_same_task_report_handles():
    script = r'''
      import assert from "node:assert/strict";
      import { renderReportDownloadCard } from "./marvis/static/js/report-download-card.js";
      const task = {id: "task-A", model_name: "已完成", task_type: "modeling"};
      const report = (index, taskId = task.id) => {
        const id = String(index).padStart(24, "0");
        return {model_name: `用户模型 ${index}`, download_url: `/api/tasks/${taskId}/driver-reports/${id}/download`};
      };
      const render = reports => renderReportDownloadCard({id: "message", metadata: {report_downloads: reports}}, {task});
      for (const count of [1, 4, 5]) {
        const html = render(Array.from({length: count}, (_, index) => report(index + 1)));
        assert.equal((html.match(/data-agent-report-download /g) || []).length, count);
        assert.equal(html.includes("data-agent-reports-download-all"), count > 4);
        assert.equal((html.match(/ download>下载<\/a>/g) || []).length, count);
        assert.match(html, /translate="no">用户模型 1<\/span>/);
        if (count > 4) {
          const href = /data-agent-reports-download-all href="([^"]+)"/.exec(html)[1].replaceAll("&amp;", "&");
          const url = new URL(href, "https://local.test/mounted/");
          assert.equal(url.pathname, "/mounted/api/tasks/task-A/driver-reports/download");
          assert.deepEqual(url.searchParams.getAll("report_id"), [1, 2, 3, 4, 5].map(value => String(value).padStart(24, "0")));
          assert.deepEqual([...new Set(url.searchParams.keys())], ["report_id"]);
        }
      }
      const normal = Array.from({length: 5}, (_, index) => report(index + 1));
      assert.equal(render([...normal.slice(0, 4), report(5, "another-task")]).includes("data-agent-reports-download-all"), false);
      assert.equal(render([...normal.slice(0, 4), normal[0]]).includes("data-agent-reports-download-all"), false);
      assert.equal(render([...normal.slice(0, 4), {download_url: "/api/tasks/task-A/dataset/download"}]).includes("data-agent-reports-download-all"), false);
      assert.equal(render([{download_url: "https://outside.test/report.xlsx"}]), "");
      assert.equal(render([{download_url: "/api/tasks/task-A/driver-report/download", model_name: '<img onerror="bad">'}]).includes("<img"), false);
    '''
    subprocess.run(
        ["node", "--input-type=module", "-e", textwrap.dedent(script)],
        cwd=_STATIC.parent.parent, check=True, capture_output=True, text=True,
    )


def test_delivery_created_tasks_are_named_without_artifact_ids():
    app_js = _read("app.js")
    script = f"""
      import assert from "node:assert/strict";
      const isValidationBatchTask = () => false;
      {_slice_function(app_js, "function taskDisplayName")}
      {_slice_function(app_js, "function displayModelVersion")}
      const artifact = "artifact_5995" + "a".repeat(28);
      assert.equal(taskDisplayName({{ model_name: "贷前A卡 建模", model_version: artifact }}), "贷前A卡 建模 · 交付验证");
      assert.equal(
        taskDisplayName({{ model_name: "贷前A卡 建模", model_version: `${{artifact}}-challenger-backtest` }}),
        "贷前A卡 建模 · 挑战者回测",
      );
      assert.equal(taskDisplayName({{ model_name: "A卡", model_version: "v2" }}), "A卡 · v2");
    """
    subprocess.run(
        ["node", "--input-type=module", "-e", textwrap.dedent(script)],
        cwd=_STATIC.parent.parent,
        check=True,
        capture_output=True,
        text=True,
    )


def test_multi_report_download_labels_name_experiments_readably():
    from marvis.api_report_helpers import driver_report_download_metadata

    items = driver_report_download_metadata(
        plan_id="plan-1",
        task_id="task-1",
        step_id="reports",
        output={"reports": [
            {"experiment_id": "experiment_" + "a" * 32, "recipe": "lr", "report_path": "/tmp/a.xlsx"},
            {"experiment_id": "experiment_" + "b" * 32, "recipe": "lr", "report_path": "/tmp/b.xlsx"},
        ]},
        default_label="下载模型开发报告",
    )
    assert [item["label"] for item in items] == [
        "下载实验 1 · 逻辑回归模型报告",
        "下载实验 2 · 逻辑回归模型报告",
    ]
    assert [item["detail_label"] for item in items] == ["实验 1 · 逻辑回归", "实验 2 · 逻辑回归"]
    assert all(item["experiment_id"].startswith("experiment_") for item in items)
