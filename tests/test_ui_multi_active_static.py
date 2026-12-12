# test_ui_multi_active_static.py — issue#272-C7r UI 消费静态断言测试
#
# Grep 式静态断言 (不引入浏览器测试):
#   1. 视图文件消费 team_work_actives (TasksBoardView / DashboardView)
#   2. parallel_limit / workspace_busy 文案键存在 (i18n 双语对称)
#   3. 轻量端点扩容后列表语义 (mw/console.py _api_tasks_active 返回全列表)
#   4. i18n 键集双语对称 (机械 diff)
#   5. ScheduleView busyReason 显式区分 parallel_limit / workspace_busy

from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parent.parent
UI_SRC = ROOT / "ui" / "src"
VIEWS = UI_SRC / "views"
LOCALES = UI_SRC / "i18n" / "locales"
CONSOLE = ROOT / "mw" / "console.py"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# ── 1. TasksBoardView 消费 team_work_actives ──────────────────────────
def test_tasksboard_consumes_team_work_actives():
    src = _read(VIEWS / "TasksBoardView.jsx")
    assert "team_work_actives" in src, (
        "TasksBoardView 未消费 team_work_actives — 多 run 展示缺失")
    assert "setActives" in src, (
        "TasksBoardView 未设置 actives state — 多 run 列表未落地")
    assert "actives.length > 0" in src or "actives.length > 1" in src, (
        "TasksBoardView 未基于 actives.length 条件渲染")


# ── 2. DashboardView 消费 team_work_actives ───────────────────────────
def test_dashboard_consumes_team_work_actives():
    src = _read(VIEWS / "DashboardView.jsx")
    assert "team_work_actives" in src, (
        "DashboardView 未消费 team_work_actives — 多 run 展示缺失")
    assert "twaList" in src, (
        "DashboardView 未构建 twaList — 多 run 列表未落地")


# ── 3. ScheduleView busyReason 显式区分 parallel_limit / workspace_busy ──
def test_schedule_busy_reason_distinction():
    src = _read(VIEWS / "ScheduleView.jsx")
    assert "parallel_limit" in src, (
        "ScheduleView 未区分 parallel_limit — Q6 排队原因缺失")
    assert "workspace_busy" in src, (
        "ScheduleView 未区分 workspace_busy — Q6 排队原因缺失")
    assert "busy_hint_parallel_limit" in src, (
        "ScheduleView 未引用 busy_hint_parallel_limit 文案键")
    assert "busy_hint_workspace_busy" in src, (
        "ScheduleView 未引用 busy_hint_workspace_busy 文案键")


# ── 4. i18n 双语键集对称 (机械 diff) ──────────────────────────────────
def test_i18n_key_set_symmetric():
    zh = json.loads(_read(LOCALES / "zh-cn.json"))
    en = json.loads(_read(LOCALES / "en.json"))

    def flat(d, p=""):
        out = {}
        for k, v in d.items():
            kk = f"{p}.{k}" if p else k
            if isinstance(v, dict):
                out.update(flat(v, kk))
            else:
                out[kk] = v
        return out

    fz, fe = flat(zh), flat(en)
    only_zh = set(fz) - set(fe)
    only_en = set(fe) - set(fz)
    assert not only_zh, f"zh-cn.json 独有键: {only_zh}"
    assert not only_en, f"en.json 独有键: {only_en}"


# ── 5. 新增文案键存在且非空 ───────────────────────────────────────────
def test_new_i18n_keys_exist():
    zh = json.loads(_read(LOCALES / "zh-cn.json"))
    en = json.loads(_read(LOCALES / "en.json"))

    required = [
        ("schedule", "busy_hint_parallel_limit"),
        ("schedule", "busy_hint_workspace_busy"),
        ("tboard", "multi_active_title"),
        ("tboard", "multi_active_count"),
        ("dashboard", "multi_run_active"),
    ]
    for section, key in required:
        assert key in zh.get(section, {}), f"zh-cn.json 缺 {section}.{key}"
        assert key in en.get(section, {}), f"en.json 缺 {section}.{key}"
        assert zh[section][key], f"zh-cn.json {section}.{key} 为空"
        assert en[section][key], f"en.json {section}.{key} 为空"


# ── 6. 轻量端点扩容: _api_tasks_active 返回全列表 ────────────────────
def test_lightweight_endpoint_returns_full_list():
    src = _read(CONSOLE)
    # _api_tasks_active 应调用 _build_team_work_actives 并返回全列表
    assert "_build_team_work_actives" in src, (
        "console.py 未调用 _build_team_work_actives — 轻量端点未扩容")
    # 返回值应包含 team_work_actives (列表)
    assert '"team_work_actives": actives' in src or \
           "'team_work_actives': actives" in src, (
        "console.py _api_tasks_active 未返回 team_work_actives 列表")
    # team_work_active_count 应为 len(actives) 而非硬编码
    assert "len(actives)" in src, (
        "console.py team_work_active_count 未使用 len(actives)")


# ── 7. api_tasks bug fix: actives_list 在 close 之前构建 ─────────────
def test_api_tasks_actives_built_before_close():
    src = _read(CONSOLE)
    # 找到 api_tasks 函数体
    m = re.search(r"def api_tasks\(.*?\):\n(.*?)(?=\ndef |\Z)", src, re.DOTALL)
    assert m, "未找到 api_tasks 函数"
    body = m.group(1)
    # actives_list 构建应在 led_obj.close() 之前 (排除注释行中的文本匹配)
    lines = body.split('\n')
    build_line = None
    close_line = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith('#'):
            continue  # skip comment lines
        if '_build_team_work_actives(led_obj)' in line and build_line is None:
            build_line = i
        if 'led_obj.close()' in line and close_line is None:
            close_line = i
    assert build_line is not None, "api_tasks 未调用 _build_team_work_actives"
    assert close_line is not None, "api_tasks 未关闭 ledger 连接"
    assert build_line < close_line, (
        "api_tasks: _build_team_work_actives 应在 led_obj.close() 之前调用 "
        "(C7r bug fix — close 后连接已关, fail-open 返回空列表)")


# ── 8. DashboardView runNowHint 区分 parallel_limit / workspace_busy ──
def test_dashboard_runnow_hint_distinction():
    src = _read(VIEWS / "DashboardView.jsx")
    assert "parallel_limit" in src, (
        "DashboardView runNowHint 未区分 parallel_limit")
    assert "workspace_busy" in src, (
        "DashboardView runNowHint 未区分 workspace_busy")
    assert "busy_hint_parallel_limit" in src, (
        "DashboardView 未引用 busy_hint_parallel_limit")
    assert "busy_hint_workspace_busy" in src, (
        "DashboardView 未引用 busy_hint_workspace_busy")


# ── 9. 回落语义: team_work_actives 缺失时回落旧单键 ───────────────────
def test_fallback_to_single_key():
    tb = _read(VIEWS / "TasksBoardView.jsx")
    db = _read(VIEWS / "DashboardView.jsx")
    # TasksBoardView: team_work_active 回落
    assert "team_work_active" in tb, (
        "TasksBoardView 未保留 team_work_active 回落")
    # DashboardView: team_work_active 回落
    assert "team_work_active" in db, (
        "DashboardView 未保留 team_work_active 回落")