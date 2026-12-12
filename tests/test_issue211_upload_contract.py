"""tests/test_issue211_upload_contract.py — #211 弹窗附件上传 后端/契约守护。

依据: docs/PLAN-T-20261103.md §1.3 s4 段 + docs/AC-T-20261103.md §B。
本卡后端零生产代码改动 (PLAN 结论: 现成 POST /api/upload + detail 透传
已满足需求), 本文件把该契约锁死为守护测试:

  U1  api_upload: base64 入 → 落盘 UPLOAD_DIR → 返回绝对路径, 文件字节
      与输入逐字一致 (AC-211-BE-2)。
  U2  api_upload: 单文件 >200MB ⇒ UploadTooLarge(ValueError 子类) 且文案含
      「200MB」(AC-211-BE-3, docs/upload-200mb/PLAN.md §1.1/§3.1 联动)。
  U3  api_upload: 缺数据 / 非法 base64 ⇒ ValueError 固定文案。
  U4  build_dispatch_message: detail 含【附件】清单 ⇒ 绝对路径逐字出现
      在首条派发消息中, 不裁剪不转义 (AC-211-BE-4; PLAN §1.4 协议格式)。
  U5  ScheduleStore.create/get: 多行含附件清单 detail 往返逐字相等,
      无截断无转义 (AC-211-BE-5)。
  U6  api_schedule_create: 多行 detail 完整入库, GET 列表读回一致
      (PLAN §1.3 ③; 既有 strip 语义 = 仅去首尾空白, 正文含换行原样保留)。

跑法: pytest tests/test_issue211_upload_contract.py -v
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mw import console as C  # noqa: E402
from mw import schedule as S  # noqa: E402

# PLAN §1.4 协议级格式 (双语环境安全): 用户任务原文 + 空行 + 【附件】
# + 每行一个绝对路径。该格式在此锁死, 前端 s5 必须逐字对齐。
ATTACH_DETAIL = (
    "帮我分析这份数据\n"
    "\n"
    "【附件】\n"
    "- /share_workspace/uploads/20261103_120000_ab12cd_data.csv\n"
    "- /share_workspace/uploads/20261103_120001_ef34gh_notes.md\n"
)


@pytest.fixture()
def upload_dir(tmp_path, monkeypatch):
    """api_upload 落点重定向到 tmp (不污染共享卷 /share_workspace/uploads)。"""
    d = tmp_path / "uploads"
    monkeypatch.setattr(C, "UPLOAD_DIR", str(d))
    return d


# ── U1: api_upload 落盘 + 绝对路径 (AC-211-BE-2) ─────────────────────
def test_upload_writes_file_and_returns_absolute_path(upload_dir):
    payload = {"name": "a.txt",
               "data": "data:text/plain;base64,"
                       + base64.b64encode(b"hello").decode()}
    d = C.api_upload(payload)
    assert d["ok"] is True
    assert d["name"] == "a.txt"
    assert d["bytes"] == len(b"hello")
    p = Path(d["path"])
    assert p.is_absolute(), f"path 必须是绝对路径, got {d['path']!r}"
    assert p.read_bytes() == b"hello"
    # 落点必须在 UPLOAD_DIR 之下 (worker 容器经共享卷按该绝对路径可读)
    assert p.parent == upload_dir.resolve() or p.parent == upload_dir


def test_upload_bare_base64_without_dataurl_prefix(upload_dir):
    """裸 base64 (无 data: 前缀) 同样接受 —— 与聊天附件调用面兼容。"""
    d = C.api_upload({"name": "b.bin",
                      "data": base64.b64encode(b"\x00\x01\x02").decode()})
    assert d["ok"] is True
    assert Path(d["path"]).read_bytes() == b"\x00\x01\x02"


# ── U2: 200MB 超限拒绝 (AC-211-BE-3, docs/upload-200mb/PLAN.md §4 表 #1) ──
def test_upload_rejects_over_200mb(upload_dir):
    raw = b"x" * (C.UPLOAD_MAX_BYTES + 1)   # 200MB + 1 字节
    with pytest.raises(ValueError) as ei:
        C.api_upload({"name": "big.bin",
                      "data": base64.b64encode(raw).decode()})
    assert "200MB" in str(ei.value)
    assert isinstance(ei.value, C.UploadTooLarge)   # 结构化判别 (AC-12)
    # 超限文件不得落盘
    assert not list(upload_dir.glob("*"))


def test_upload_allows_exactly_20mb_boundary(upload_dir):
    """边界不误伤: 恰好 UPLOAD_MAX_BYTES (现 200MB) 合法 (闸是严格大于)。"""
    raw = b"x" * C.UPLOAD_MAX_BYTES
    d = C.api_upload({"name": "edge.bin",
                      "data": base64.b64encode(raw).decode()})
    assert d["ok"] is True and d["bytes"] == C.UPLOAD_MAX_BYTES


# ── U3: 入参错误固定文案 (不回显动态内容) ───────────────────────────
def test_upload_missing_data_fixed_error(upload_dir):
    with pytest.raises(ValueError) as ei:
        C.api_upload({"name": "a.txt", "data": ""})
    assert str(ei.value) == "缺少附件数据"


def test_upload_bad_base64_fixed_error(upload_dir):
    with pytest.raises(ValueError) as ei:
        C.api_upload({"name": "a.txt", "data": "data:text/plain;base64,a"})
    assert str(ei.value) == "附件 base64 解码失败"


# ── U7: 路由级超限映射 413 attachment_too_large (PLAN §3.1 / AC-12) ──
# _FakeHandler 口径照抄 tests/test_issue190_console_hardening.py:
# 绕开 BaseHTTPRequestHandler.__init__ (不联网), 只装路由所需属性。
class _FakeRfile:
    def __init__(self, body: bytes = b""):
        self.body = body
        self.reads = 0

    def read(self, n):
        self.reads += 1
        return self.body[:n]


class _FakeHandler(C.Handler):
    def __init__(self, path, headers=None, body=b""):
        self.path = path
        self.headers = headers or {}
        self.status = None
        self.sent_headers = []
        self.body = b""
        self.wfile = self
        self.rfile = _FakeRfile(body)

    def send_response(self, code):
        self.status = code

    def send_header(self, k, v):
        self.sent_headers.append((k, v))

    def end_headers(self):
        pass

    def write(self, chunk):
        self.body += bytes(chunk)
        return len(chunk)


def test_route_upload_too_large_maps_413_structured_error():
    """do_POST /api/upload 触发 UploadTooLarge ⇒ 413 + attachment_too_large
    + max_bytes (docs/upload-200mb/PLAN.md §3.1: 前端结构化判别的数据源)。"""
    h = _FakeHandler("/api/upload", {"Content-Length": "2"}, b"{}")
    with mock.patch.object(C, "api_upload",
                           side_effect=C.UploadTooLarge(C.UPLOAD_MAX_BYTES)):
        h.do_POST()
    assert h.status == 413, f"期望 413, got {h.status}"
    resp = json.loads(h.body or b"{}")
    assert resp.get("error") == "attachment_too_large", f"got {resp!r}"
    assert resp.get("max_bytes") == C.UPLOAD_MAX_BYTES, f"got {resp!r}"


def test_route_upload_plain_value_error_still_422():
    """回归锚: 普通 ValueError 仍走 422 分支 (UploadTooLarge 插分支不吞既有语义)。"""
    h = _FakeHandler("/api/upload", {"Content-Length": "2"}, b"{}")
    with mock.patch.object(C, "api_upload", side_effect=ValueError("缺少附件数据")):
        h.do_POST()
    assert h.status == 422, f"期望 422, got {h.status}"
    assert json.loads(h.body or b"{}").get("error") == "缺少附件数据"


# ── U4: 派发消息对附件清单原文透传 (AC-211-BE-4) ────────────────────
def test_dispatch_message_passes_attachment_paths_verbatim():
    msg = S.build_dispatch_message(
        {"detail": ATTACH_DETAIL, "workflow": "auto", "workspace": ""},
        "sid1")
    # 两条附件绝对路径逐字出现在首条消息中 (worker 据此 read_file 直读)
    assert "/share_workspace/uploads/20261103_120000_ab12cd_data.csv" in msg
    assert "/share_workspace/uploads/20261103_120001_ef34gh_notes.md" in msg
    # 【附件】协议段与任务原文同样不裁剪
    assert "【附件】" in msg
    assert "帮我分析这份数据" in msg
    # detail 整体作为连续子串嵌入 (无中间插入/转义/截断)
    assert ATTACH_DETAIL in msg


def test_dispatch_message_multiline_detail_not_truncated():
    """多行 detail 全量透传: 首行与末行都在, 行数不减。"""
    lines = [f"line{i}" for i in range(200)]
    detail = "\n".join(lines)
    msg = S.build_dispatch_message(
        {"detail": detail, "workflow": "auto", "workspace": ""}, "s")
    for probe in ("line0", "line100", "line199"):
        assert probe in msg
    assert msg.count("\nline") >= 199


# ── U5: store 往返逐字相等 (AC-211-BE-5) ────────────────────────────
def test_store_roundtrip_multiline_attachment_detail(tmp_path):
    store = S.ScheduleStore(str(tmp_path / "schedule.db"))
    created = store.create(ATTACH_DETAIL)
    fetched = store.get(created["id"])
    assert fetched is not None
    assert fetched["detail"] == ATTACH_DETAIL   # 逐字相等, 无截断/转义
    # 标题取首条非空行 (附件段不得混入标题)
    assert fetched["title"] == "帮我分析这份数据"


# ── U6: api_schedule_create 完整入库 (PLAN §1.3 ③) ──────────────────
@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    """独立 schedule.db + 空 ledger, 重置模块级单例 (同 test_schedule_api 口径)。"""
    monkeypatch.setenv("MW_SCHEDULE_DB", str(tmp_path / "sched.db"))
    monkeypatch.setenv("MW_LEDGER_DB", str(tmp_path / "none.db"))
    monkeypatch.setattr(S, "_engine", None)
    monkeypatch.setattr(S, "_engine_path", None)
    eng = S.get_engine()
    eng._gateway_free = lambda: (True, None)
    eng._spawn_fire = lambda task: None
    yield
    monkeypatch.setattr(S, "_engine", None)
    monkeypatch.setattr(S, "_engine_path", None)


def test_api_create_roundtrip_attachment_detail(isolated_env):
    code, body = S.api_schedule_create({"detail": ATTACH_DETAIL,
                                        "workflow": "auto", "workspace": ""})
    assert code == 201, body
    task = body["task"]
    # 既有语义: api_schedule_create 对 detail 做 strip() (仅去首尾空白,
    # 正文换行与附件清单原样保留) —— 前端 s5 拼装的 detail 无尾随换行。
    assert task["detail"] == ATTACH_DETAIL.strip()
    code, listing = S.api_schedule_tasks()
    assert code == 200
    assert listing["tasks"][0]["detail"] == ATTACH_DETAIL.strip()
