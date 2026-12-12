# Shared Workspace on Network Storage (NFS) — Design & Runbook

> 中文摘要见文末「附录 A：中文摘要」。

Status: DESIGN (not yet deployed). Written 2026-11-30 after the
mac-mini → Linux-host production migration, which exposed the
cross-host `share_workspace` problem described below.

## 1. Problem

The agent matrix splits `share_workspace` (task protocol files:
`projects/<p>/TODO.md`, `tasks/`, deliverables, evidence, design docs)
and `mw_data` (registry/ledger) across hosts whenever a worker runs on a
different machine than main — e.g. the `mac_mini` physical machine that
owns Flutter/Android builds.

Requirements observed from real operation:

* **Single source of truth, real-time visibility.** main writes a TODO,
  a worker claims it, the reaper scans statuses on a timer. Any
  replication lag (rsync-style) causes: claims against stale cards,
  false timeout verdicts, evidence written into a stale copy and lost.
  → rsync/one-way sync is NOT acceptable for this data.
* **No extra permanent copy.** Migration events must not multiply the
  data or require re-sync rituals.
* **Future-proof against host re-deployment.** The current host may be
  re-imaged; the storage layer should survive any single compute node.

## 2. Decision

**File-level network share (NFSv4) hosted on a dedicated third-party
storage node; all compute nodes mount the same export.**

```
storage layer (third-party NAS / small Linux box, DNS name e.g. nfs.svc.lan)
  └─ export: /srv/nfs/share_workspace   (NFSv4 + POSIX ACL)
     export: /srv/nfs/mw_data          (optional, same treatment)
compute layer (disposable, any number)
  ├─ host A: main + workers   /opt/data local, share_workspace = NFS mount
  └─ mac_mini: mac_mini worker /opt/data local, share_workspace = NFS mount
```

### 2.1 Why NFS (and not the alternatives)

| Option | Verdict | Reason |
|---|---|---|
| rsync periodic sync | **rejected** | time-difference breaks the task state machine (see §1) |
| iSCSI LUN shared to both hosts | **rejected** | block-level, not file-level: two OSes mounting the same LUN concurrently corrupts the filesystem. Multi-initiator needs cluster FS (unavailable on macOS). |
| SMB | fallback only | macOS client cache/oplock behavior has bitten us before; cross-host write-then-read staleness; slower small-file perf; Samba config traps |
| SSHFS / macFUSE | rejected | kernel-extension hassle on Apple Silicon, worst perf |
| CephFS / GlusterFS | rejected | operational cost far exceeds the scale |
| **NFSv4 (nfs-kernel-server)** | **chosen** | Linux server rock-solid; macOS client built into kernel; close-to-open consistency matches the write-close/read task-file pattern; predictable `hard` mount semantics |

NFS close-to-open consistency is sufficient because the task protocol is
single-writer per file (one agent writes a TODO/evidence file, others
open-and-read after close). Never let two nodes write the same file
concurrently — the existing card-claim protocol already enforces this.

### 2.2 What stays LOCAL (do not put on NFS)

`/opt/data` (HERMES_HOME) of every container — kanban.db, sessions,
toolchains, gradle/npm caches — is per-agent private state with heavy
random small IO. It has no cross-host sharing need and would crawl over
the network. It migrates with its own host (volume copy), see DEPLOY.md
volume-migration notes.

`share_workspace` and `mw_data` DO belong on the shared storage: both
are cross-node collaboration state.

## 3. Server setup (Linux NFS host)

One-time, on the storage node (example: `nfs.svc.lan`):

```bash
# Debian/Ubuntu
apt-get install -y nfs-kernel-server

# data dirs (import existing content first, preserving perms:
# rsync -aHAX from the current share_workspace)
mkdir -p /srv/nfs/share_workspace
setfacl -R -m u:10000:rwx /srv/nfs/share_workspace   # container uid
setfacl -R -m u:501:rwx   /srv/nfs/share_workspace   # mac_mini user (jayclaw)
setfacl -R -d -m u:10000:rwx /srv/nfs/share_workspace  # default ACL (inherit)
setfacl -R -d -m u:501:rwx   /srv/nfs/share_workspace
# (add other node users' uids the same way)

# /etc/exports — restrict to the LAN, no_root_squash NOT needed
/srv/nfs/share_workspace <your-lan-subnet>/24(rw,sync,no_subtree_check,sec=sys)

exportfs -ra
systemctl enable --now nfs-server
```

Notes:
* NFSv4 only (`sec=sys`) — fine inside a trusted LAN; Kerberos is
  overkill here.
* POSIX ACLs sidestep idmapd entirely: the container writes as uid
  10000, the human user writes as 501, both explicitly allowed.
* Use a **DNS name**, not an IP, in every client config. When the
  storage node is later replaced (bigger NAS), clients don't change.

## 4. Client mounts

### 4.1 Linux compute node

```bash
# /etc/fstab
nfs.svc.lan:/srv/nfs/share_workspace  /mnt/nfs/share_workspace  nfs4  \
  defaults,_netdev,hard,intr,rsize=1048576,wsize=1048576,noatime  0 0
mkdir -p /mnt/nfs/share_workspace && mount -a
```

`hard` is deliberate: if the NAS blips, agents block and resume instead
of erroring and losing writes.

### 4.2 macOS (mac_mini)

```bash
# /etc/fstab (automountd)
nfs.svc.lan:/srv/nfs/share_workspace  /Users/jayclaw/hermes_agents/share_workspace  nfs  rw,-a,nolocks,locallocks,rwdirperm2=execute,generic,xlate_none,soft  0 0
sudo mkdir -p /Users/jayclaw/hermes_agents/share_workspace
sudo launchctl kickstart -kp system/com.apple.autofsd   # or reboot
```

* Mount point = the path the mac_mini worker compose already uses, so
  the worker config doesn't change.
* `-a` (no AppleDouble `._` files), `xlate_none` keeps uids numeric.
  `nolocks,locallocks` avoids rpc.statd noise on macOS.
* If `._` files still appear, add `noxattrs`.

### 4.3 Guard: refuse to start on an unmounted share

An empty local dir where the mount should be is the classic silent
failure (compose happily bind-mounts an empty directory). Add to each
node a pre-start check (systemd `ExecStartPre`, or a launchd pre-step,
or wrap `docker compose up`):

```bash
# share_workspace must be a real NFS mount and non-empty
mountpoint -q /mnt/nfs/share_workspace || { echo "share_workspace NOT mounted"; exit 1; }
[ -n "$(ls -A /mnt/nfs/share_workspace)" ] || { echo "share_workspace EMPTY"; exit 1; }
```

Then compose mounts `/mnt/nfs/share_workspace:/share_workspace` instead
of the old `./data/share_workspace` bind.

## 5. Compose changes when the share moves

Only the bind source changes, one line per service:

```yaml
# before (data lives in the project dir)
- ./data/share_workspace:/share_workspace
# after (data lives on the NFS node)
- /mnt/nfs/share_workspace:/share_workspace     # Linux node
# mac_mini keeps its own mount-point path
```

`mw_data` (registry/ledger) gets the same treatment if you want main's
state to survive host loss as well.

## 6. Migration runbook (host re-deployment, the scenario this design targets)

Moving compute from host X to host Y, storage untouched:

1. Stop containers on X (main last, workers first — cosmetic).
2. Copy the project dir (compose files, deploy/, mw code) to Y.
   `data/volumes/*` (per-agent HERMES_HOME) travel with this copy or
   via volume export; `data/share_workspace` does NOT exist here
   anymore — it's the NFS mount.
3. On Y: install Docker, `docker network create simple-dot`, mount NFS
   (§4), run the guard (§4.3), `docker compose up -d`.
4. mac_mini: nothing changes at all.
5. Verify: console :8700 up, workers answer on `http://hermes_<name>:8642`,
   kanban count matches, `ls /share_workspace/projects` non-empty.

Decommissioning X: nothing storage-related to do (that's the point).

## 7. Operational caveats (enterprise checklist)

* **Single point of failure**: NFS down ⇒ all collaboration stalls
  (hard mount = block, not corrupt). Mitigate: UPS on the NAS, periodic
  snapshots/backups of the export, spare-parts plan. Failover
  (DRBD/keepalived) is possible but not worth it at this scale yet.
* **Wired network only** for storage traffic; 1 GbE minimum, 2.5G/10G
  recommended if Flutter builds ever run directly on the share.
* **Flutter/Android builds**: gradle/dart are IO-sensitive; building
  straight on NFS can be 2–3× slower. Policy: build from a local
  working copy on mac_mini's SSD, write only deliverables/evidence back
  to the share. This is a throwaway build copy, not a permanent replica.
* **macOS NFS client quirks**: `._` AppleDouble files (suppress with
  `-a`/`noxattrs`), occasional stale-handle after long sleep — the
  `hard` mount + automountd recovers; keep `mount_nfs` defaults simple.
* **Permissions**: keep container uid (10000) and every node user in the
  ACLs; re-run the `setfacl -R` after bulk imports (default ACLs only
  apply to newly created files).
* **Backups**: snapshot the NFS export (that's now the crown jewels:
  all task history + evidence). The per-host `/opt/data` volumes are
  disposable-ish (sessions/toolchains) but still worth periodic export.

## 附录 A：中文摘要

问题：mac_mini 实体机与 main/worker 不在同一宿主机，share_workspace
（TODO/evidence/设计文件等任务协议文件）必须跨机实时共享；rsync 定时同步
会引入时间差，导致认领过期卡、reaper 误判、evidence 写进旧副本等混乱，
被否决；iSCSI 是块级共享，两系统同时挂载同一 LUN 必然损坏文件系统，也被否决。

结论：第三方存储节点（NAS 或小 Linux 机）跑 NFSv4 导出 share_workspace
（建议连 mw_data 一起），所有计算节点挂载同一导出；容器私有 /opt/data
（HERMES_HOME）不上网络盘，跟各自宿主机走。选 NFS 不选 SMB：macOS 客户端
缓存/oplock 历史问题、小文件性能、Linux 端 nfs-kernel-server 更稳。

要点：服务端 POSIX ACL 放行容器 uid(10000) 与各节点用户，绕开 idmapd；
客户端 hard 挂载 + `_netdev`/automountd 自动恢复；用 DNS 名不用 IP，未来
换存储设备客户端零改动；compose 只改一行 bind 源路径；启动前必须校验
挂载点非空（防止空目录静默顶替）。Flutter 编译在 mac_mini 本地 SSD 工作
副本上进行，只把交付物写回共享盘。NFS 节点是单点，需 UPS + 快照备份。

未来主机重部署 = 拷项目目录 + 挂 NFS + 起容器，数据层完全不动。
