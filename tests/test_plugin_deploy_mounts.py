"""PLUGIN-ARCH 部署面挂载守护 (s2 补充契约 2026-12-11; s2c ro→rw 修正)。

设计文档 §3.1 假设容器内 /opt/mwroot/plugins 存在 (PYTHONPATH=/opt/mwroot,
loader 默认插件根 = repo_root/plugins)。部署面必须同步, 否则容器内 loader
扫不到插件目录 (需求点 5/6 在容器形态落空)。

s2c 依据 (§4.5.5, R1 用户裁决 2026-12-11): console 写回 plugin.json config
段 ⇒ 插件目录在容器内**必须可写**。原「插件目录零写入」前提 (s2 R2, ro) 被
用户裁决取代; 本守护钉住新裁决 (rw 形态)。

  D1  deploy/main.compose.yaml: hermes_main 服务含 ./plugins:/opt/mwroot/plugins
      挂载行, 且**无 :ro 后缀** (rw — console 写回 plugin.json)。
  D2  deploy/k3s/manifests/03-main-deployment.yaml: main 容器 volumeMounts 含
      code 卷 subPath:plugins → /opt/mwroot/plugins, 且该行**无 readOnly: true**
      (rw)。另: code 卷本体 PVC (pvc-code) accessModes 必须含 ReadWriteOnce —
      kubelet 卷级强制只读 (ReadOnlyMany) 会让 mount 级去 readOnly 失效
      (main 实证 2026-12-11, §4.5.5 修正); 单节点 hostPath 语义下 RWO 成立。
  D3  只读性: worker 容器不挂 plugins (插件只在 main 容器由 loader 拉起;
      worker 模板不挂 code 卷 — 无副作用)。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

COMPOSE = (ROOT / "deploy" / "main.compose.yaml").read_text(encoding="utf-8")
MANIFEST = (ROOT / "deploy" / "k3s" / "manifests"
            / "03-main-deployment.yaml").read_text(encoding="utf-8")
PERSISTENT_VOLUMES = (ROOT / "deploy" / "k3s" / "manifests"
                      / "01-persistent-volumes.yaml").read_text(encoding="utf-8")


def test_d1_compose_mounts_plugins_dir_writable():
    """compose: ./plugins → /opt/mwroot/plugins 无 :ro (rw, §4.5.5 R1)。"""
    assert "./plugins:/opt/mwroot/plugins" in COMPOSE, (
        "main.compose.yaml 缺 plugins 目录挂载 "
        "(PLUGIN-ARCH §3.1: 容器内 /opt/mwroot/plugins 必须存在)")
    # 挂载行在 volumes 段内且非注释 (锚定上下文, 防止注释/字符串误命中)
    lines = COMPOSE.splitlines()
    hits = [i for i, l in enumerate(lines)
            if "./plugins:/opt/mwroot/plugins" in l and not l.lstrip().startswith("#")]
    assert hits, "plugins 挂载行不存在或被注释掉"
    # §4.5.5 (R1): 该行不得带 :ro 后缀 — console 写回 plugin.json 须可写
    for i in hits:
        mount_part = lines[i].split("#")[0].strip()
        assert not mount_part.endswith(":ro"), (
            "plugins 挂载不得为 :ro (§4.5.5 R1: console 写回 plugin.json config "
            "段 ⇒ 插件目录须容器内可写)")
    # 与 ./mw 挂载同区 (volumes 列表内相邻区域)
    mw_idx = next(i for i, l in enumerate(lines) if "./mw:/opt/mwroot/mw" in l)
    assert abs(hits[0] - mw_idx) <= 3, (
        "plugins 挂载应置于 ./mw 挂载同区 (volumes 列表), 实际相距过远")


def test_d2_k3s_manifest_mounts_plugins_subpath_writable():
    """k3s manifest: code 卷 subPath plugins → /opt/mwroot/plugins, 无 readOnly。"""
    assert "mountPath: /opt/mwroot/plugins" in MANIFEST, (
        "03-main-deployment.yaml 缺 /opt/mwroot/plugins 挂载 "
        "(PLUGIN-ARCH §3.1)")
    assert "subPath: plugins" in MANIFEST, (
        "plugins 挂载必须走 code 卷 subPath:plugins (code 卷 = 整仓, "
        "k3s_install.sh clone/rsync 已含 plugins/)")
    # 挂载行与 subPath 同行 (flow-style 单行 mount 规格), 且无 readOnly: true
    mount_lines = [l for l in MANIFEST.splitlines()
                   if "/opt/mwroot/plugins" in l and not l.lstrip().startswith("#")]
    assert mount_lines, "plugins 挂载行不存在或被注释掉"
    for l in mount_lines:
        assert "subPath: plugins" in l, "plugins 挂载行必须含 subPath: plugins"
        assert "readOnly: true" not in l, (
            "plugins 挂载不得 readOnly: true (§4.5.5 R1: console 写回 "
            "plugin.json config 段 ⇒ 须可写)")
    # §4.5.5 main 实证修正: pvc-code accessModes 必须 ReadWriteOnce —
    # kubelet 卷级强制只读 (ReadOnlyMany) 时仅去 mount 级 readOnly 不生效。
    assert "accessModes: [ReadWriteOnce]" in PERSISTENT_VOLUMES, (
        "01-persistent-volumes.yaml pvc-code/pv-code accessModes 必须含 "
        "ReadWriteOnce (§4.5.5: 单节点 hostPath 语义成立; 仅去 mount 级 "
        "readOnly 不足以让 plugins 可写)")
    # pv-code 段 (name: pv-code 之后) 的 accessModes 亦不得回退 ReadOnlyMany
    pv_idx = PERSISTENT_VOLUMES.index("name: pv-code")
    pv_block = PERSISTENT_VOLUMES[pv_idx:pv_idx + 400]
    assert "ReadOnlyMany" not in pv_block, (
        "pv-code accessModes 不得为 ReadOnlyMany (§4.5.5 实证修正)")


def test_d3_worker_compose_unaffected():
    """worker 侧不挂 plugins (插件只在 main 容器由 loader 拉起)。"""
    worker = (ROOT / "deploy" / "worker.compose.yaml").read_text(encoding="utf-8")
    assert "/opt/mwroot/plugins" not in worker, (
        "worker compose 不应挂 plugins (越界)")
