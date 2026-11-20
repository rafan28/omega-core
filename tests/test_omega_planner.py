"""Tests for the Omega action planner and permission tiers."""

import pytest

from omega.ai.planner import (
    ActionPlan, PlanStep, build_plan, validate_plan, plan_risk,
    classify_risk, RISK_LEVEL_1, RISK_LEVEL_2, RISK_LEVEL_3,
    _try_deterministic,
)


class TestRiskClassification:
    def test_safe_tools_are_level_1(self):
        assert classify_risk("open_application") == RISK_LEVEL_1
        assert classify_risk("open_settings") == RISK_LEVEL_1
        assert classify_risk("take_screenshot") == RISK_LEVEL_1

    def test_disruptive_tools_are_level_2(self):
        assert classify_risk("close_application") == RISK_LEVEL_2
        assert classify_risk("rename_path") == RISK_LEVEL_2
        assert classify_risk("type_text") == RISK_LEVEL_2

    def test_forbidden_tools_are_level_3(self):
        assert classify_risk("delete_file") == RISK_LEVEL_3
        assert classify_risk("run_shell") == RISK_LEVEL_3

    def test_unknown_tool_defaults_to_forbidden(self):
        assert classify_risk("nuke_everything") == RISK_LEVEL_3

    def test_plan_risk_is_max_of_steps(self):
        plan = ActionPlan(steps=[
            PlanStep(tool="open_application", args={"app_name": "code"}),
            PlanStep(tool="rename_path", args={"old_path": "a", "new_name": "b"}),
        ])
        assert plan_risk(plan) == RISK_LEVEL_2


class TestPlanValidation:
    def test_unknown_tool_rejected(self):
        # Pydantic validator rejects unknown tools at construction time —
        # an even stricter guarantee than post-validation.
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            ActionPlan(steps=[PlanStep(tool="run_shell", args={"command": "rm -rf"})])

    def test_forbidden_arg_rejected(self):
        plan = ActionPlan(steps=[
            PlanStep(tool="open_application", args={"app_name": "x", "command": "evil"})
        ])
        ok, err = validate_plan(plan)
        assert not ok

    def test_extra_args_rejected(self):
        plan = ActionPlan(steps=[
            PlanStep(tool="open_application", args={"app_name": "x", "admin": True})
        ])
        ok, err = validate_plan(plan)
        assert not ok

    def test_valid_plan_passes(self):
        plan = ActionPlan(steps=[
            PlanStep(tool="open_application", args={"app_name": "code"})
        ])
        ok, err = validate_plan(plan)
        assert ok


class TestDeterministicPlanning:
    def test_open_single_app(self):
        plan = _try_deterministic("open vscode")
        assert plan is not None
        assert plan.intent == "open_apps"
        assert plan.steps[0].tool == "open_application"

    def test_open_multiple_apps(self):
        plan = _try_deterministic("open vscode and terminal and spotify")
        assert plan is not None
        assert len(plan.steps) == 3
        assert all(s.tool == "open_application" for s in plan.steps)

    def test_settings_page(self):
        plan = _try_deterministic("open bluetooth settings")
        assert plan is not None
        assert plan.steps[0].tool == "open_settings"
        assert plan.steps[0].args["page"] == "bluetooth"

    def test_task_manager(self):
        plan = _try_deterministic("open the task manager")
        assert plan is not None
        assert plan.steps[0].args["page"] == "task_manager"

    def test_mute(self):
        plan = _try_deterministic("mute my computer")
        assert plan is not None
        assert plan.steps[0].tool == "set_muted"
        assert plan.steps[0].args["muted"] is True

    def test_volume(self):
        plan = _try_deterministic("set volume 40")
        assert plan is not None
        assert plan.steps[0].tool == "set_volume_level"
        assert plan.steps[0].args["level"] == 40

    def test_screenshot(self):
        plan = _try_deterministic("take a screenshot")
        assert plan is not None
        assert plan.steps[0].tool == "take_screenshot"

    def test_open_downloads(self):
        plan = _try_deterministic("open my downloads folder")
        assert plan is not None
        assert plan.steps[0].tool == "open_path"
        assert "Downloads" in plan.steps[0].args["path"]

    def test_workspace(self):
        plan = _try_deterministic("launch my coding workspace")
        assert plan is not None
        assert plan.intent == "launch_workspace"

    def test_productivity_study_mode(self):
        plan = _try_deterministic("activate study mode")
        assert plan is not None
        assert plan.intent == "productivity_mode"
        assert plan.steps[0].args["app_name"] == "__mode__:study"

        plan2 = _try_deterministic("study mode")
        assert plan2 is not None
        assert plan2.steps[0].args["app_name"] == "__mode__:study"

    def test_productivity_gaming_mode(self):
        plan = _try_deterministic("activate gaming mode")
        assert plan is not None
        assert plan.intent == "productivity_mode"
        assert plan.steps[0].args["app_name"] == "__mode__:gaming"

        plan2 = _try_deterministic("gaming mode")
        assert plan2 is not None
        assert plan2.steps[0].args["app_name"] == "__mode__:gaming"

    def test_restore_workspace(self):
        plan = _try_deterministic("restore my coding workspace")
        assert plan is not None
        assert plan.intent == "restore_workspace"
        assert plan.steps[0].args["app_name"] == "__restore__:coding"

    def test_close_application(self):
        plan = _try_deterministic("close spotify")
        assert plan is not None
        assert plan.intent == "close_app"
        assert plan.steps[0].tool == "close_application"
        assert plan.steps[0].args["app_name"] == "spotify"

    def test_execute_productivity_mode_dispatch(self):
        from omega.ai.planner import execute_plan
        plan = _try_deterministic("activate study mode")
        assert plan is not None
        mock_launcher = lambda target: {"success": True, "message": f"Ran {target}"}
        p, outcomes, all_ok = execute_plan(plan, workspace_launcher=mock_launcher)
        assert all_ok is True
        assert len(outcomes) == 1
        assert outcomes[0].status == "executed"
        assert outcomes[0].args["target"] == "__mode__:study"

    def test_question_returns_none(self):
        assert _try_deterministic("what was I working on yesterday?") is None
        assert _try_deterministic("how does photosynthesis work") is None


class TestBuildPlan:
    def test_build_plan_always_returns_plan(self):
        plan = build_plan("open vscode")
        assert isinstance(plan, ActionPlan)

    def test_chat_fallback_for_questions(self):
        plan = build_plan("what is the meaning of life")
        assert plan.intent == "chat"
        assert plan.steps == []

    def test_max_five_steps_enforced_by_schema(self):
        with pytest.raises(Exception):
            ActionPlan(steps=[
                PlanStep(tool="open_application", args={"app_name": str(i)})
                for i in range(6)
            ])
