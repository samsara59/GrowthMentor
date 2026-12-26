"""Bounded IPC for locally confirmed goal definitions and proposal-only planning."""
from app.desktop.gateway_protocol import json_entrypoint
from app.superagent.goal_planner import GoalPlanner

MARKER = "GM_GOAL_PLANNER_JSON:"


def dispatch(request, planner=None):
    if not isinstance(request, dict):
        raise ValueError("非法请求")
    action = request.get("operation")
    if action not in ("plan", "status", "add", "pause", "resume"):
        raise ValueError("禁止的操作")
    planner = planner if planner is not None else GoalPlanner()
    if action == "plan":
        return planner.plan()
    if action == "status":
        return planner.status()
    if action == "add":
        if request.get("confirmed") is not True:
            raise PermissionError("新目标必须经过用户确认")
        return planner.add_goal(request.get("project_id"), request.get("title"),
                                request.get("importance"), "CONFIRM GOAL")
    return planner.set_state(request.get("goal_id"),
                             "paused" if action == "pause" else "active")


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=8192, oversize_message='输入过大', error_limit=280, json_default=None,
)


if __name__ == "__main__":
    main()