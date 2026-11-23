"""Action feedback keeps task ownership across selection and recovery events."""

from tests.test_frontend_scroll_signature_behaviour import run_node


FIXTURE = """
const {createActionFeedbackFixture}=await import('./tests/js/action-feedback-fixture.mjs');
const {controller,status,rendered,writes}=await createActionFeedbackFixture(taskSession);
"""


def test_action_override_follows_its_task_and_cannot_be_cleared_by_another_task():
    run_node(FIXTURE + """
taskSession.selectTask({id:'a',task_type:'validation',status:'created'});
controller.setActionStatusOverride('只属于 A','error','A detail');
assert.deepEqual(controller.currentOverride(),{taskId:'a',message:'只属于 A',kind:'error',detail:'A detail'});
taskSession.selectTask({id:'b',task_type:'validation',status:'created'});
assert.equal(controller.currentOverride(),null);
controller.clearActionStatusOverride();
taskSession.selectTask({id:'a',task_type:'validation',status:'created'});
assert.equal(controller.currentOverride().message,'只属于 A');
controller.clearActionStatusOverride();assert.equal(controller.currentOverride(),null);
taskSession.selectTask(null);controller.setActionStatusOverride('首页提示','info');
assert.equal(controller.currentOverride(),null);assert.match(rendered().detailHtml,/首页提示/);
""")


def test_workspace_feedback_keeps_authoritative_detail_unless_explicitly_replaced():
    run_node(FIXTURE + """
taskSession.selectTask({id:'a',task_type:'validation',status:'scanned',validation_workflow_version:2});
const snapshot=status.taskActionStatusSnapshot(taskSession.task);
controller.setWorkspaceActionStatus(snapshot.message,snapshot.kind);
assert.match(rendered().detailHtml,/下一步：PMML打分测试/);
controller.setWorkspaceActionStatus(snapshot.message,snapshot.kind,'');
assert.doesNotMatch(rendered().detailHtml,/下一步：PMML打分测试/);
controller.setWorkspaceActionStatus('用户当前操作','info');
assert.equal(rendered().detailHtml,'<span>用户当前操作</span>');
""")


def test_batch_recovery_replaces_only_the_matching_task_and_error_signature():
    run_node(FIXTURE + """
const {validationBatchErrorTitle}=await import('./marvis/static/js/action-feedback.js');
taskSession.selectTask({id:'a',task_type:'validation_batch',status:'running',active_job_kind:'validation_batch'});
controller.setActionStatus(validationBatchErrorTitle,'error','read failed');
assert.equal(controller.restoreValidationBatchActionStatusAfterRecovery({parentTaskId:'b',message:'read failed'}),false);
assert.equal(controller.restoreValidationBatchActionStatusAfterRecovery({parentTaskId:'a',message:'another failure'}),false);
assert.match(rendered().detailHtml,/read failed/);
assert.equal(controller.restoreValidationBatchActionStatusAfterRecovery({parentTaskId:'a',message:'read failed'}),true);
assert.doesNotMatch(rendered().detailHtml,/read failed/);
controller.setActionStatus('报告错误','error','a different error');
assert.equal(controller.restoreValidationBatchActionStatusAfterRecovery({parentTaskId:'a',message:'read failed'}),false);
assert.match(rendered().detailHtml,/a different error/);
""")
