"""PLUGIN-ARCH §4.5 console 插件配置面 API 守护 (s2c, R1 用户裁决 2026-12-11)。

覆盖 (§10 E14 清单 G1-G14, 函数级直调, 注入 = tmp_path + monkeypatch
MW_PLUGINS_DIR [plugins_root 调用时读 env, mw/plugins.py:38-42], 不碰真实
plugins/ 与 /mw_data; 顶部 os.environ.setdefault 模式沿用 test_issue237/238):
  G1  GET 正常发现 (两 fake 插件 + enabled.json ⇒ 字典序 / enabled 标志 /
      config 原样投影)
  G2  GET plugins 目录缺失 ⇒ 空列表不抛
  G3  GET 坏 plugin.json / name≠目录名 / config 非对象 ⇒ 进 skipped 带
      reason 且好插件不受累
  G4  GET enabled.json 坏/非数组 ⇒ enabled 全 false 不抛
  G5  PUT happy path ⇒ 写回成功、name/depends/start 及未知顶层字段原样保留、
      响应含新 config 段
  G6  PUT 未知键 ⇒ ValueError
  G7  PUT 类型族闸 (str 键收 123 拒 / int 键收 "60"、2.5、True 拒 /
      bool 键收 1 拒 / float 键收 "0.7" 拒)
  G8  PUT 复合值键 ⇒ ValueError (只读)
  G9  PUT 名字穿透 ("../x"、"a/b"、"."、"..") ⇒ ValueError
  G10 PUT 插件不存在 / plugin.json 坏 ⇒ ValueError
  G11 float 键收 int ⇒ 落盘 1.0 (coerce)
  G12 并发 N 线程保存同一插件不同键 ⇒ JSON 无撕裂、无丢写
  G13 保存后目录无 plugin.*.tmp 残留
  G14 console.note.plugins_get 两语表在场非空
"""
from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("API_SERVER_KEY", "test-key")
os.environ.setdefault("MW_GATEWAY_URL", "http://127.0.0.1:1")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import mw.console as console  # noqa: E402


def _mk_plugin(root: Path, name: str, cfg: dict | None = None,
               *, bad_json: str | None = None, wrong_name: bool = False,
               extra_top: dict | None = None) -> Path:
    """造一个插件目录 (plugin.json; config 缺省 {}); 返回插件目录。"""
    pdir = root / name
    pdir.mkdir(parents=True, exist_ok=True)
    if bad_json is not None:
        (pdir / "plugin.json").write_text(bad_json, encoding="utf-8")
        return pdir
    doc = {"name": "other" if wrong_name else name,
           "config": {} if cfg is None else cfg,
           "depends": [],
           "start": "start.sh"}
    if extra_top:
        doc.update(extra_top)
    (pdir / "plugin.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return pdir


def _env_plugins(tmp_path, monkeypatch) -> Path:
    """注入隔离 plugins 根 (MW_PLUGINS_DIR), 返回该目录。"""
    proot = tmp_path / "plugins"
    proot.mkdir(exist_ok=True)
    monkeypatch.setenv("MW_PLUGINS_DIR", str(proot))
    return proot


def _write_manifest(proot: Path, names) -> None:
    (proot / "enabled.json").write_text(
        json.dumps(list(names)), encoding="utf-8")


# ── G1: GET 正常发现 ────────────────────────────────────────────────
def test_g1_get_discovers_plugins_sorted_with_enabled_flag(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "zeta", cfg={"interval": 5, "name_str": "x"})
    _mk_plugin(proot, "alpha", cfg={"on": True, "ratio": 0.5})
    _write_manifest(proot, ["zeta"])
    r = console.api_plugins_get()
    assert [p["name"] for p in r["plugins"]] == ["alpha", "zeta"], "应字典序"
    assert r["plugins"][0]["enabled"] is False
    assert r["plugins"][1]["enabled"] is True
    assert r["plugins"][0]["config"] == {"on": True, "ratio": 0.5}
    assert r["skipped"] == []
    assert r["note"], "note 必须非空 (i18n console.note.plugins_get)"


# ── G2: GET plugins 目录缺失 ⇒ 空列表不抛 ──────────────────────────
def test_g2_get_missing_plugins_dir_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("MW_PLUGINS_DIR", str(tmp_path / "nope"))
    r = console.api_plugins_get()
    assert r["plugins"] == [] and r["skipped"] == []
    assert r["note"]


# ── G3: GET 坏插件进 skipped, 好插件不受累 ─────────────────────────
def test_g3_get_bad_plugins_skipped_individually(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "badjson", bad_json="{not json")
    _mk_plugin(proot, "wrongname", cfg={"a": 1}, wrong_name=True)
    _mk_plugin(proot, "badcfg", bad_json=json.dumps(
        {"name": "badcfg", "config": [1, 2]}))
    _mk_plugin(proot, "good", cfg={"k": "v"})
    r = console.api_plugins_get()
    assert [p["name"] for p in r["plugins"]] == ["good"]
    skipped_names = {s["name"] for s in r["skipped"]}
    assert skipped_names == {"badjson", "wrongname", "badcfg"}
    for s in r["skipped"]:
        assert s["reason"], "skipped 必须带 reason"


# ── G4: GET enabled.json 坏/非数组 ⇒ enabled 全 false ──────────────
def test_g4_get_bad_manifest_all_disabled(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "a", cfg={"x": 1})
    _write_manifest(proot, ["a"])
    # 坏 JSON
    (proot / "enabled.json").write_text("{broken", encoding="utf-8")
    r = console.api_plugins_get()
    assert r["plugins"][0]["enabled"] is False
    # 非数组
    (proot / "enabled.json").write_text(json.dumps({"a": True}), encoding="utf-8")
    r = console.api_plugins_get()
    assert r["plugins"][0]["enabled"] is False
    # 缺失
    (proot / "enabled.json").unlink()
    r = console.api_plugins_get()
    assert r["plugins"][0]["enabled"] is False


# ── G5: PUT happy path — 仅 config 段变, 其余顶层字段保留 ──────────
def test_g5_put_happy_path_preserves_other_fields(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    pdir = _mk_plugin(proot, "plug", cfg={"s": "old", "n": 1, "f": 0.5, "b": False},
                      extra_top={"future_field": {"keep": True}})
    r = console.api_plugins_save("plug", {"config": {"s": "new", "n": 42}})
    assert r["ok"] is True and r["plugin"] == "plug"
    assert r["config"] == {"s": "new", "n": 42, "f": 0.5, "b": False}
    doc = json.loads((pdir / "plugin.json").read_text())
    assert doc["name"] == "plug"
    assert doc["start"] == "start.sh"
    assert doc["depends"] == []
    assert doc["future_field"] == {"keep": True}, "未知顶层字段必须原样保留"
    assert doc["config"]["s"] == "new"


# ── G6: PUT 未知键 ⇒ ValueError ─────────────────────────────────────
def test_g6_put_unknown_key_rejected(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "plug", cfg={"known": 1})
    try:
        console.api_plugins_save("plug", {"config": {"known": 1, "new_key": 2}})
    except ValueError as e:
        assert "未知配置项" in str(e)
        return
    raise AssertionError("未知键应抛 ValueError")


# ── G7: PUT 类型族闸 ────────────────────────────────────────────────
def test_g7_put_type_gates(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "plug", cfg={"s": "", "i": 1, "b": True, "f": 0.5})

    def rejects(key, val):
        try:
            console.api_plugins_save("plug", {"config": {key: val}})
        except ValueError:
            return True
        return False

    assert rejects("s", 123), "str 键收 int 应拒"
    assert rejects("i", "60"), "int 键收字符串应拒 (类型污染入口拒)"
    assert rejects("i", 2.5), "int 键收 float 应拒"
    assert rejects("i", True), "int 键收 bool 应拒 (bool 是 int 子类)"
    assert rejects("b", 1), "bool 键收 int 应拒"
    assert rejects("f", "0.7"), "float 键收字符串应拒"
    # 合法提交不回归
    r = console.api_plugins_save("plug", {"config": {"s": "ok", "i": 7,
                                                      "b": False, "f": 1.5}})
    assert r["config"] == {"s": "ok", "i": 7, "b": False, "f": 1.5}


# ── G8: PUT 复合值键 ⇒ ValueError (只读, 纵深防御) ─────────────────
def test_g8_put_composite_value_rejected(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "plug", cfg={"obj": {"a": 1}})
    try:
        console.api_plugins_save("plug", {"config": {"obj": {"a": 2}}})
    except ValueError as e:
        assert "只读" in str(e)
        return
    raise AssertionError("复合值键应抛 ValueError")


# ── G9: PUT 名字穿透 ⇒ ValueError ───────────────────────────────────
def test_g9_put_name_traversal_rejected(tmp_path, monkeypatch):
    _env_plugins(tmp_path, monkeypatch)
    for bad in ("../x", "a/b", ".", "..", "a b", "", "插件名", "/abs"):
        try:
            console.api_plugins_save(bad, {"config": {}})
        except ValueError:
            continue
        raise AssertionError(f"名字 {bad!r} 应抛 ValueError")


# ── G10: PUT 插件不存在 / plugin.json 坏 ⇒ ValueError ──────────────
def test_g10_put_missing_plugin_rejected(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    try:
        console.api_plugins_save("ghost", {"config": {}})
    except ValueError:
        pass
    else:
        raise AssertionError("不存在插件应抛 ValueError")
    _mk_plugin(proot, "badjson", bad_json="{broken")
    try:
        console.api_plugins_save("badjson", {"config": {}})
    except ValueError:
        pass
    else:
        raise AssertionError("坏 plugin.json 应抛 ValueError")
    # config 非对象 (loader 侧宽容, 但写回面拒绝)
    _mk_plugin(proot, "badcfg", bad_json=json.dumps(
        {"name": "badcfg", "config": [1]}))
    try:
        console.api_plugins_save("badcfg", {"config": {}})
    except ValueError:
        pass
    else:
        raise AssertionError("config 非对象应抛 ValueError")


# ── G11: float 键收 int ⇒ 落盘 coerce 为 float ─────────────────────
def test_g11_put_int_to_float_key_coerced(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    pdir = _mk_plugin(proot, "plug", cfg={"ratio": 0.6})
    r = console.api_plugins_save("plug", {"config": {"ratio": 1}})
    assert r["config"]["ratio"] == 1.0
    doc = json.loads((pdir / "plugin.json").read_text())
    assert doc["config"]["ratio"] == 1.0
    assert isinstance(doc["config"]["ratio"], float), "落盘必须是 float (类型稳定)"


# ── G12: 并发保存不同键 ⇒ 无撕裂、无丢写 ───────────────────────────
def test_g12_concurrent_saves_no_torn_json_no_lost_writes(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    keys = [f"k{i}" for i in range(8)]
    _mk_plugin(proot, "plug", cfg={k: "" for k in keys})

    def one(i):
        console.api_plugins_save("plug", {"config": {keys[i]: f"v{i}"}})

    with ThreadPoolExecutor(max_workers=8) as ex:
        errs = list(ex.map(one, range(8)))
    assert errs == [None] * 8
    doc = json.loads((proot / "plug" / "plugin.json").read_text())
    for i, k in enumerate(keys):
        assert doc["config"][k] == f"v{i}", f"丢写: {k}"


# ── G13: 保存后目录无 plugin.*.tmp 残留 ────────────────────────────
def test_g13_no_tmp_residue_after_save(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    pdir = _mk_plugin(proot, "plug", cfg={"a": 1})
    console.api_plugins_save("plug", {"config": {"a": 2}})
    residue = [p.name for p in pdir.iterdir() if p.name.startswith("plugin.")
               and p.name.endswith(".tmp")]
    assert residue == [], f"tmp 残留: {residue}"


# ── G14: console.note.plugins_get 两语表在场非空 ───────────────────
def test_g14_note_key_present_in_both_locales():
    import mw.i18n as i18n_mod
    for lang in ("en", "zh-cn"):
        tbl = i18n_mod._load(lang)
        val = tbl.get("console.note.plugins_get")
        assert val, f"{lang} 缺 console.note.plugins_get 或值为空"


# ══ PLUGIN-UI s3 §3: PUT /api/plugins/<name>/enabled 写通道 (G15-G22) ══

# ── G15: 启用 happy — 追加队尾 + 响应形状 + 投影 enabled=true ──────
def test_g15_set_enabled_append_and_projection(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "alpha", cfg={"a": 1})
    _mk_plugin(proot, "beta", cfg={"b": 2})
    _write_manifest(proot, ["beta"])
    r = console.api_plugins_set_enabled("alpha", {"enabled": True})
    assert r["ok"] is True
    assert r["name"] == "alpha"
    assert r["enabled"] is True
    # W3: 响应携带写后全量投影 (零二次 GET)
    assert any(p["name"] == "alpha" and p["enabled"] is True for p in r["plugins"])
    assert any(p["name"] == "beta" and p["enabled"] is True for p in r["plugins"])
    assert "note" in r and r["note"]
    # 盘上真相: enabled.json = ["beta", "alpha"] (追加队尾, 顺序=启动顺序)
    on_disk = json.loads((proot / "enabled.json").read_text(encoding="utf-8"))
    assert on_disk == ["beta", "alpha"], f"启用应追加队尾: {on_disk}"


# ── G16: 禁用 happy — 移除 + plugin.json 字节不变 (W5) ─────────────
def test_g16_set_disabled_removes_and_preserves_plugin_json(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    pdir = _mk_plugin(proot, "alpha", cfg={"a": 1})
    _write_manifest(proot, ["alpha"])
    pj_before = (pdir / "plugin.json").read_bytes()
    r = console.api_plugins_set_enabled("alpha", {"enabled": False})
    assert r["ok"] is True
    assert r["enabled"] is False
    assert all(p["name"] != "alpha" or p["enabled"] is False for p in r["plugins"])
    on_disk = json.loads((proot / "enabled.json").read_text(encoding="utf-8"))
    assert on_disk == [], f"禁用应移除: {on_disk}"
    # W5: plugin.json 零触碰 (禁用不丢已保存配置)
    assert (pdir / "plugin.json").read_bytes() == pj_before, "W5 违例: plugin.json 被触碰"


# ── G17: 幂等双向 (W1) — 重复启用/禁用恒 200, 清单终态一致 ─────────
def test_g17_set_enabled_idempotent_both_directions(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "alpha", cfg={"a": 1})
    console.api_plugins_set_enabled("alpha", {"enabled": True})
    console.api_plugins_set_enabled("alpha", {"enabled": True})   # 重复启用
    on_disk = json.loads((proot / "enabled.json").read_text(encoding="utf-8"))
    assert on_disk == ["alpha"], f"重复启用不应追加重复项: {on_disk}"
    console.api_plugins_set_enabled("alpha", {"enabled": False})
    console.api_plugins_set_enabled("alpha", {"enabled": False})  # 重复禁用
    on_disk = json.loads((proot / "enabled.json").read_text(encoding="utf-8"))
    assert on_disk == [], f"重复禁用应恒空: {on_disk}"


# ── G18: 坏清单重建 (E2) — 坏 JSON / 非数组 / 含非字符串项 ⇒ 视同 [] ──
def test_g18_set_enabled_rebuilds_bad_manifest(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "alpha", cfg={"a": 1})
    # 坏 JSON
    (proot / "enabled.json").write_text("{not json", encoding="utf-8")
    console.api_plugins_set_enabled("alpha", {"enabled": True})
    on_disk = json.loads((proot / "enabled.json").read_text(encoding="utf-8"))
    assert on_disk == ["alpha"], f"坏 JSON 应重建为 [alpha]: {on_disk}"
    # 非数组
    (proot / "enabled.json").write_text('{"x": 1}', encoding="utf-8")
    console.api_plugins_set_enabled("alpha", {"enabled": False})
    on_disk = json.loads((proot / "enabled.json").read_text(encoding="utf-8"))
    assert on_disk == [], f"非数组应重建为 []: {on_disk}"
    # 含非字符串项 + 重复项 (去重保序 + 过滤)
    (proot / "enabled.json").write_text(
        json.dumps(["alpha", 42, None, "alpha", "beta"]), encoding="utf-8")
    _mk_plugin(proot, "beta", cfg={"b": 2})
    console.api_plugins_set_enabled("alpha", {"enabled": False})
    on_disk = json.loads((proot / "enabled.json").read_text(encoding="utf-8"))
    assert on_disk == ["beta"], f"应过滤非字符串+去重+移除 alpha: {on_disk}"


# ── G19: 名字穿透 (路径防护) ⇒ ValueError ──────────────────────────
def test_g19_set_enabled_name_traversal_rejected(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "alpha", cfg={"a": 1})
    for bad in ("../x", "a/b", ".", "..", "", "na me", "插件"):
        try:
            console.api_plugins_set_enabled(bad, {"enabled": True})
            assert False, f"名字 {bad!r} 应被拒"
        except ValueError:
            pass
    # 清单不变 (无半写)
    assert not (proot / "enabled.json").exists() or \
        json.loads((proot / "enabled.json").read_text(encoding="utf-8")) == []


# ── G20: 体形态闸 — 非 dict / enabled 缺失 / 1 / "true" / null ⇒ ValueError ──
def test_g20_set_enabled_body_shape_gates(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "alpha", cfg={"a": 1})
    bad_payloads = [[], "x", {}, {"enabled": 1}, {"enabled": "true"},
                    {"enabled": None}, {"enabled": 0}, {"other": True}]
    for bad_payload in bad_payloads:
        try:
            console.api_plugins_set_enabled("alpha", bad_payload)  # type: ignore[arg-type]
            assert False, f"体 {bad_payload!r} 应被拒"
        except ValueError:
            pass
    # bool 是 int 子类: True/False 必须放行 (严格布尔闸不误伤)
    r = console.api_plugins_set_enabled("alpha", {"enabled": True})
    assert r["enabled"] is True


# ── G21: 未知插件 + 坏 plugin.json + name 不一致 ⇒ 拒且清单不变 ────
def test_g21_set_enabled_unknown_or_bad_plugin_rejected(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    _mk_plugin(proot, "alpha", cfg={"a": 1})
    _mk_plugin(proot, "badjson", bad_json="{not json")
    _mk_plugin(proot, "wrongname", cfg={"a": 1}, wrong_name=True)
    _write_manifest(proot, ["alpha"])
    for bad_name in ("nope", "badjson", "wrongname"):
        try:
            console.api_plugins_set_enabled(bad_name, {"enabled": True})
            assert False, f"插件 {bad_name!r} 应被拒"
        except ValueError:
            pass
    on_disk = json.loads((proot / "enabled.json").read_text(encoding="utf-8"))
    assert on_disk == ["alpha"], f"拒绝后清单应不变: {on_disk}"


# ── G22: 并发 N 线程混合启停 ⇒ 合法数组无撕裂无残留 tmp + 保存后 GET 一致 ──
def test_g22_set_enabled_concurrent_no_torn_json(tmp_path, monkeypatch):
    proot = _env_plugins(tmp_path, monkeypatch)
    names = [f"p{i}" for i in range(8)]
    for n in names:
        _mk_plugin(proot, n, cfg={"a": 1})
    _write_manifest(proot, names[:4])

    def worker(i: int):
        target = names[i % len(names)]
        console.api_plugins_set_enabled(target, {"enabled": i % 2 == 0})
        return target

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(worker, range(24)))

    # 盘上恒为合法 JSON 数组 (无撕裂)
    on_disk = json.loads((proot / "enabled.json").read_text(encoding="utf-8"))
    assert isinstance(on_disk, list), f"撕裂: {on_disk!r}"
    assert all(isinstance(x, str) for x in on_disk), f"非字符串项: {on_disk!r}"
    # 无残留 tmp
    residue = [p.name for p in proot.iterdir()
               if p.name.startswith("enabled.") and p.name.endswith(".tmp")]
    assert residue == [], f"tmp 残留: {residue}"
    # 保存后 GET 一致 (响应投影 = 盘上真相)
    proj = console.api_plugins_get()
    disk_set = set(on_disk)
    for p in proj["plugins"]:
        assert p["enabled"] == (p["name"] in disk_set), \
            f"GET 投影与盘上不一致: {p['name']}"
