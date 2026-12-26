# GM_RSI_GUI_TEXT_V2_ASCII_SAFE
# GM_RSI_HISTORY_WIDGET_V3
"""Read-only RSI history visualization."""
from app.core.sqlite_utils import readonly_sqlite
import json
import math
import sqlite3
from collections import deque
from pathlib import Path

from PySide6.QtGui import QColor, QPen, QBrush
from PySide6.QtWidgets import (
    QWidget, QLabel, QComboBox, QHBoxLayout,
    QVBoxLayout, QGraphicsView, QGraphicsScene
)


def read_history(root):
    root = Path(root)
    path = root / "data" / "superagent_rsi.db"

    if not path.is_file():
        raise FileNotFoundError(str(path))

    result = {
        "total": 0,
        "failed": 0,
        "unfinished": 0,
        "points": [],
        "watch_checks": 0,
        "watch_failures": 0,
    }

    with readonly_sqlite(path, timeout=5, query_only=True) as db:

        rows = db.execute(
            "SELECT experiment_id,status,case_count,"
            "created_at,completed_at,result_json "
            "FROM rsi_experiments_v1 ORDER BY rowid"
        ).fetchall()

        result["total"] = len(rows)

        for row in rows:

            if row["status"] == "failed":
                result["failed"] += 1
                continue

            if row["status"] != "completed":
                result["unfinished"] += 1
                continue

            try:
                data = json.loads(
                    row["result_json"] or "{}"
                )

                if data.get("status") not in (
                    "evaluated_pass",
                    "evaluated_fail",
                ):
                    continue

                keys = (
                    "baseline_mean",
                    "candidate_mean",
                    "gain",
                )

                if any(
                    type(data.get(key)) not in (int, float)
                    for key in keys
                ):
                    continue

                baseline = float(data["baseline_mean"])
                candidate = float(data["candidate_mean"])
                gain = float(data["gain"])
                count = int(row["case_count"])

                if not all(
                    math.isfinite(x)
                    for x in (baseline, candidate, gain)
                ):
                    continue

                if not (
                    0 <= baseline <= 5
                    and 0 <= candidate <= 5
                    and count >= 3
                ):
                    continue

                if abs(
                    candidate - baseline - gain
                ) > 0.035:
                    continue

                scored = db.execute(
                    "SELECT COUNT(*), "
                    "SUM(CASE WHEN reviewed_at IS NOT NULL "
                    "THEN 1 ELSE 0 END) "
                    "FROM rsi_blind_outputs_v1 "
                    "WHERE experiment_id=?",
                    (row["experiment_id"],),
                ).fetchone()

                if (
                    scored[0] != count
                    or (scored[1] or 0) != count
                ):
                    continue

                result["points"].append({
                    "id": row["experiment_id"],
                    "date": str(
                        row["completed_at"]
                        or row["created_at"]
                        or ""
                    ),
                    "baseline": baseline,
                    "candidate": candidate,
                    "gain": gain,
                    "cases": count,
                })

            except (
                KeyError,
                TypeError,
                ValueError,
                sqlite3.Error,
            ):
                continue

    log_path = (
        root / "reports"
        / "rsi_auto_watch"
        / "monitor.jsonl"
    )

    if log_path.is_file():
        with log_path.open(
            "r", encoding="utf-8"
        ) as handle:
            for line in deque(handle, maxlen=500):
                try:
                    entry = json.loads(line)
                except (TypeError, ValueError):
                    continue

                if (
                    entry.get("event") == "watch_started"
                    and not entry.get("check_only")
                ):
                    result["watch_checks"] += 1

                if entry.get("event") == "run_failed":
                    result["watch_failures"] += 1

    return result


class RSIHistoryWidget(QWidget):

    def __init__(self, root, parent=None):
        super().__init__(parent)

        self.root = Path(root)
        self.points = []

        self.setMinimumHeight(245)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)

        head = QHBoxLayout()

        head.addWidget(
            QLabel(
                "RSI \u5386\u53f2\u6307\u6807"
                " (\u53ea\u8bfb)"
            )
        )

        head.addStretch(1)

        self.selector = QComboBox()

        self.selector.addItem(
            "\u8d28\u91cf\u8bc4\u5206",
            "score",
        )

        self.selector.addItem(
            "\u589e\u76ca",
            "gain",
        )

        self.selector.currentIndexChanged.connect(
            self._redraw
        )

        head.addWidget(self.selector)
        layout.addLayout(head)

        self.summary = QLabel()
        layout.addWidget(self.summary)
        # GM_RSI_HISTORY_EXPLAIN_V1
        self._gm_legend = QLabel()
        self._gm_legend.setWordWrap(True)
        self._gm_legend.setStyleSheet('color: #526B5D; font-size: 12px; padding: 4px 0;')
        layout.addWidget(self._gm_legend)
        self.selector.currentIndexChanged.connect(self._gm_update_legend)
        self._gm_update_legend()

        self.scene = QGraphicsScene(self)

        self.graph = QGraphicsView(
            self.scene,
            self,
        )

        self.graph.setMinimumHeight(165)
        layout.addWidget(self.graph, 1)

        self.caption = QLabel()
        layout.addWidget(self.caption)


    def reload(self):
        try:
            data = read_history(self.root)
            self.points = data["points"][-24:]

            self.summary.setText(
                f"\u5b9e\u9a8c {data['total']} | "
                f"\u6709\u6548 {len(data['points'])} | "
                f"\u5931\u8d25 {data['failed']} | "
                f"\u5b9a\u65f6\u68c0\u67e5 "
                f"{data['watch_checks']} | "
                f"\u8fd1\u671f\u5f02\u5e38 "
                f"{data['watch_failures']}"
            )
            # GM_RSI_STAGE5_ROUTING_AST_V2
            route_info = read_route_evidence(self.root)
            self.summary.setWordWrap(True)

            if route_info["available"]:
                rc = route_info["counts"]

                route_text = (
                    "\u6545\u969c\u5f52\u56e0\uff1a"
                    f" P5={rc.get('p5_strategy', 0)}"
                    f"  RAG={rc.get('rag_source_review', 0)}"
                    f"  Memory={rc.get('sql_memory_review', 0)}"
                    f"  P6={rc.get('p6_parameter_candidate', 0)}"
                    f"  P7={rc.get('p7_architecture_review', 0)}"
                    f"  Outcomes={route_info['outcomes']}"
                )
            else:
                route_text = (
                    "\u6545\u969c\u5f52\u56e0\u672a\u5c31\u7eea\uff1a"
                    + route_info["error"]
                )

            self.summary.setText(
                self.summary.text() + "\n" + route_text
            )

            if self.points:
                latest = self.points[-1]

                self.caption.setText(self._gm_explain_latest(latest))
            else:
                self.caption.setText(
                    "\u6682\u65e0\u5b8c\u6210\u5168\u90e8\u76f2\u8bc4\u7684\u5b9e\u9a8c"
                )

            # GM_V2_HISTORY_STATUS_BRIDGE_V1
            # Read V2 development statuses only; preserve all chart points.
            import json as _gm_json

            _gm_dir = self.root / "data" / "historical_rsi" / "history_v2"
            _gm_total = 0
            _gm_failed = 0
            _gm_complete = 0
            _gm_rounds = 0

            if _gm_dir.is_dir():
                for _gm_file in _gm_dir.glob("cycle_*/run_manifest.json"):
                    try:
                        _gm_data = _gm_json.loads(
                            _gm_file.read_text(encoding="utf-8-sig")
                        )
                        if not isinstance(_gm_data, dict):
                            continue

                        _gm_total += 1
                        _gm_status = _gm_data.get("status")

                        if _gm_status == "CYCLE_FAILED":
                            _gm_failed += 1

                        if _gm_status == "COMPLETE_DEV_ONLY":
                            _gm_complete += 1

                        _gm_n = _gm_data.get("rounds_completed", 0)
                        if type(_gm_n) is int and _gm_n > 0:
                            _gm_rounds += _gm_n

                    except (OSError, ValueError, UnicodeError):
                        continue

            self.summary.setText(
                self.summary.text()
                + "\nV2 \u5f00\u53d1\u8bb0\u5f55: "
                + f"{_gm_total} cycles | {_gm_failed} failed | "
                + f"{_gm_complete} dev complete | "
                + f"{_gm_rounds} evaluated rounds"
            )

            self._redraw()

        except Exception as exc:
            self.points = []

            self.summary.setText(
                "History error: "
                f"{type(exc).__name__}: {exc}"
            )

            self._redraw()

    def _redraw(self, *_args):
        self.scene.clear()

        self.scene.setSceneRect(
            0, 0, 850, 165
        )

        mode = self.selector.currentData()
        points = self.points

        gain_max = max(
            0.5,
            max(
                (abs(p["gain"]) for p in points),
                default=0,
            ) * 1.25,
        )

        if mode == "gain":
            low, high = -gain_max, gain_max
            streams = [
                ("gain", "#dd7826")
            ]
        else:
            low, high = 0, 5
            streams = [
                ("baseline", "#64748b"),
                ("candidate", "#dd7826"),
            ]

        left = 42
        right = 830
        top = 12
        bottom = 130

        def yy(value):
            return (
                bottom
                - (value - low)
                * (bottom - top)
                / (high - low)
            )

        ticks = (
            (low, 0, high)
            if mode == "gain"
            else (0, 1, 2, 3, 4, 5)
        )

        for tick in ticks:
            y = yy(tick)

            self.scene.addLine(
                left, y, right, y,
                QPen(QColor("#b4b4b4")),
            )

            text = (
                f"{tick:+.1f}"
                if mode == "gain"
                else str(tick)
            )

            item = self.scene.addText(text)
            item.setPos(0, y - 12)

        if not points:
            self.scene.addText(
                "No valid experiments"
            ).setPos(200, 50)
            return

        for key, color in streams:

            pen = QPen(QColor(color), 2)
            brush = QBrush(QColor(color))

            previous = None

            for i, point in enumerate(points):
                if len(points) == 1:
                    x = (left + right) / 2
                else:
                    x = (
                        left
                        + i * (right - left)
                        / (len(points) - 1)
                    )

                y = yy(point[key])

                if previous is not None:
                    self.scene.addLine(
                        previous[0],
                        previous[1],
                        x, y, pen,
                    )

                self.scene.addEllipse(
                    x - 3,
                    y - 3,
                    6, 6,
                    pen, brush,
                )

                previous = (x, y)

        if len(points) == 1:
            self.scene.addText(
                "One completed experiment (no trend line)"
            ).setPos(460, 10)

        self.scene.addText(
            points[0]["date"][:10]
        ).setPos(left, 138)

        if len(points) > 1:
            self.scene.addText(
                points[-1]["date"][:10]
            ).setPos(right - 100, 138)

    def _gm_update_legend(self, *_args):
        mode = self.selector.currentData()
        if mode == 'gain':
            self._gm_legend.setText(
                '<b>增益曲线：衡量新策略相对旧策略的质量改变</b>。'
                '纵轴 = 新候选评分 − 原策略评分。'
                '正数代表新策略更好；负数代表退步。'
                '经测试的增益需达到 +0.20，还需通过安全性和可执行性检查。'
                '横轴每点 = 一次完成的 A/B 对照实验，不是一次调度周期。'
            )
        else:
            self._gm_legend.setText(
                '<b>评分曲线：检查候选策略是否提高回答质量</b>。'
                '<span style="color:#94a3b8">●</span> <b>蓝灰线 = 原策略 Baseline</b>。'
                '<span style="color:#fb923c">●</span> <b>橙线 = 新候选 Candidate</b>。'
                '纵轴 = 独立盲评平均质量分（1–5 分，越高越好），'
                '包括证据依据、相关性、可执行性、校准性、安全性。'
                '横轴每点 = 一次完成的策略 A/B 实验。'
            )
        # Evaluation is not the same as rollout or long-term model improvement.
        self._gm_legend.setToolTip(
            '有效实验：所有盲评案例完成。'
            '运行失败不等于候选策略质量不达标。'
            '曲线反映实验比较，不代表生效策略的长期质量趋势。'
        )

    @staticmethod
    def _gm_explain_latest(latest):
        base = float(latest['baseline'])
        candidate = float(latest['candidate'])
        gain = float(latest['gain'])
        cases = int(latest['cases'])
        verdict = latest.get('decision') or latest.get('status')
        if verdict == 'evaluated_pass':
            note = '评价通过；是否已发布需查版本记录'
        elif verdict == 'evaluated_fail':
            note = '评价未通过'
        elif gain < 0.2:
            note = '未达 +0.20 增益门槛'
        else:
            note = '已达增益门槛；还须核查安全性及可执行性'
        return (
            f'最近已完成实验：原策略 {base:.3f} / '
            f'新候选 {candidate:.3f} / 质量增益 {gain:+.3f} / '
            f'{cases} 组盲评。结果：{note}。'
            '本图表反映实验中的策略质量差异，'
            '不代表生效版本的长期进化趋势。'
        )


def read_route_evidence(root):
    """Read actual routing evidence without writing production data."""
    from pathlib import Path
    import sqlite3

    result = {
        "available": False,
        "counts": {},
        "total": 0,
        "outcomes": 0,
        "error": "",
    }

    path = Path(root) / "data" / "superagent_engine.db"

    if not path.is_file():
        result["error"] = "Database missing"
        return result

    try:
        with readonly_sqlite(path, timeout=5, query_only=True, row_factory=None) as db:

            tables = {
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='table'"
                )
            }

            if "adaptive_learning_routes_v1" not in tables:
                result["error"] = "Routing table not found"
                return result

            rows = db.execute(
                "SELECT route,COUNT(*) "
                "FROM adaptive_learning_routes_v1 "
                "GROUP BY route"
            ).fetchall()

            result["counts"] = {
                str(name): int(count)
                for name, count in rows
            }

            result["total"] = sum(
                result["counts"].values()
            )

            if "adaptive_learning_outcomes_v1" in tables:
                result["outcomes"] = int(
                    db.execute(
                        "SELECT COUNT(*) "
                        "FROM adaptive_learning_outcomes_v1"
                    ).fetchone()[0]
                )

            result["available"] = True

    except (sqlite3.Error, OSError) as exc:
        result["error"] = (
            type(exc).__name__ + ": " + str(exc)
        )

    return result
