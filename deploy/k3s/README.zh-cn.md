# k3s 部署指南 (deploy/k3s)

> 唯一依据: `docs/k3s-eval/K3S-DEPLOY-EVAL.md` (评估) + `docs/dispatch/K3S-DEPLOY-BRIEF.md`
> (用户拍板 Q1-Q7)。本目录是 k3s 形态的全部部署资产; docker 形态的
> `deploy/install.sh` 原样保留, 两条部署链互不干扰。

## 0. 架构速览 (拍板口径)

| 决策点 | 口径 |
|---|---|
| 拓扑 | k3s **单节点**, worker 与 main 同节点 (Q1) → 方案 A: hostPath 静态 PV |
| console 对外 | **NodePort 直连** (默认 30700→8700), 无 Ingress/HTTPS (Q3) |
| 代码分发 | 一期 = hostPath 挂 code 目录 + git pull (Q4, 方案 A1) |
| 镜像仓库 | 本地 http 仓库 `localhost:5000` (P4 实机修正: 真 distribution 端点; `100.64.0.19:8088` 是 registry-console 的 web 界面), 地址参数化 |
| webui / pixel-agents | 不需要, manifests 无对应挂载 (Q7) |
| console「生成 worker compose」按钮 | k3s 下**作废** (Q2), worker 一律用 `k3s_worker.sh` 管理 |
| gateway 8642 | 不发布宿主端口, 仅集群内 Service 可达 (对齐 issue #109) |

宿主持久化目录树 (全部在 `HOST_DATA_ROOT` 下, Retain, 部署永不覆盖):

```
$HOST_DATA_ROOT/            # 默认 /srv/hermes-agents, 唯一改动点 = 脚本顶部变量
├── code/                   # git clone 的仓库 (mw/deploy/ui 代码, 容器只读直挂)
├── share_workspace/        # main↔worker 共享工作区 (RWX)
├── mw_data/                # ledger/registry/settings/workflows.yaml + .k3s_secrets.env
├── optdata/main/           # main 的 /opt/data (每容器一个子目录)
├── optdata/<worker>/       # 每 worker 的 /opt/data
└── migrate/optdata-main/   # 迁移期一次性导出目录 (docker 命名卷 → 这里), 稳态可空
```

## 1. 前置条件

- 一台 Linux 节点已装 k3s, 脚本在该节点上以 **root** 运行 (`sudo`)。
- `kubectl` 可用 (k3s 自带: `export KUBECONFIG=/etc/rancher/k3s/k3s.yaml`)。
- 镜像已推到本地仓库, 或按 §4 配好 insecure 让节点能拉。
- 宿主目录必须 Linux 本地盘 (ext4 等) —— **禁止 NFS/virtiofs**
  (sqlite+flock+gateway.sock 组合在网络文件系统上会复刻 E95 类中毒, 评估 §1.6)。

## 2. 全新环境部署 (三步)

```bash
git clone <本仓库> && cd <repo>/deploy/k3s

# (可选) 改持久化根路径: 编辑 k3s_install.sh 顶部 HOST_DATA_ROOT,
# 或临时用环境变量: export HOST_DATA_ROOT=/data/simpledot_data
sudo ./k3s_install.sh                 # 建目录树 + Secret + ConfigMap + PV/PVC + main
sudo ./k3s_worker.sh coder deploy     # 按需逐个建 worker
```

> **sudo 环境变量传递 (P2 实机提示)**: 若本机 sudo 被 askpass 包装,
> `sudo -E` 会被忽略 (`preserving the entire environment ... '-E' is ignored`),
> 脚本会拿全套默认值跑偏。此时改用显式传参:
> `sudo env HOST_DATA_ROOT=... REGISTRY=... IMAGE_NAME=... IMAGE_TAG=... SAS_LANG=zh-cn bash k3s_install.sh`。
>
> **语言 (P6)**: repo 无 `.env` 时 LANG 兜底 `en`; 中文部署显式
> `SAS_LANG=zh-cn` (或在 repo/.env 写 `LANG=zh-cn`)。

`k3s_install.sh` 做的事: 目录树 + uid 10000 属主 → 代码目录 clone/pull →
deploy_lang → Secret `hermes-keys` (自动生成, existing kept) → skills/soul
ConfigMap (按 LANG 从 repo 生成) → apply manifests → rollout → 健康探测
(`http://<节点IP>:30700/`)。全程幂等, 可安全重跑。

首次部署后到 console 核对两件事:
1. `mw_data/settings.json` 里 docker 专属字段 (`docker_compose_dir` 等) 按 k3s 环境核对;
2. `mw_data/registry.json` (P8): k3s 形态首装 seed 写空 `{}` (不再拷 repo
   mw/registry.json 的旧 docker 主机默认值), worker 条目由 `k3s_worker.sh`
   deploy 结束时提示登记 (`api_url=http://hermes-<name>:8642` + key)。
worker 注册见 §6。

## 3. 从 docker 形态迁移数据 (停机窗口)

假设旧 docker 栈的 repo 根为 `<OLD>` (即旧 `data/` 所在目录):

```bash
# 1) main 的 /opt/data 在 docker 命名卷里, 导出到迁移目录:
docker run --rm -v mw-hermes_main_main_hermes_main:/s alpine \
  tar cf - -C /s . | tar xf - -C $HOST_DATA_ROOT/migrate/optdata-main/
# (卷名以 docker volume ls 实际为准; 若 /opt/data 本就是宿主目录则直接 cp)

# 2) mw_data 与 share_workspace 直接拷:
cp -a <OLD>/data/mw_data/*          $HOST_DATA_ROOT/mw_data/
cp -a <OLD>/data/share_workspace/*  $HOST_DATA_ROOT/share_workspace/

# 3) 正常部署 main (initContainer 会把迁移目录播种进 optdata/main, 非空不覆盖):
sudo ./k3s_install.sh

# 4) registry.json 一次性改写下划线→连字符:
sed -i 's#http://hermes_#http://hermes-#g' $HOST_DATA_ROOT/mw_data/registry.json
# 并给每个 worker 在 Secret 里补 key (k3s_worker.sh 会生成并提示)

# 5) 逐个部署 worker, console 在线徽章验证:
sudo ./k3s_worker.sh coder deploy
```

回退: 旧 docker 栈整机保留 ≥7 天; 回退 = 停 k3s deployment, 数据 rsync 回
`<OLD>/data/`, 重跑 docker 形态 `install.sh`。

## 4. 本地镜像仓库 (http, insecure)

默认 `REGISTRY=localhost:5000` (P4 实机修正): 真 distribution 端点在 `:5000`;
`100.64.0.19:8088` 是 registry-console 的 **web 界面** (`/v2/_catalog` 404),
不是镜像端点。k3s containerd 对 `localhost` 主机名**默认放行 http**,
所以单节点同机部署 `localhost:5000` 形态**完全不需要**
`/etc/rancher/k3s/registries.yaml`, 也不需要重启 k3s。

**跨机访问** (IP 形式仓库, 如 `http://100.64.0.19:5000`) 时 containerd 默认
只走 https, 仍须走 registries.yaml insecure 路径。`REGISTRY=http://...` 时
`k3s_install.sh` 会自动生成 `/etc/rancher/k3s/registries.yaml` (仅当文件不存在):

```yaml
mirrors:
  100.64.0.19:5000:
    endpoint:
      - http://100.64.0.19:5000
configs:
  100.64.0.19:5000:
    tls:
      insecure_skip_verify: true
```

- 文件已存在但缺该仓库 → 脚本只告警, 按上面模板手工追加。
- `/etc/rancher/k3s` 目录不存在 → 脚本跳过自动生成并告警, 需手工创建目录并按上面模板配置。
- **改完 registries.yaml 必须 `systemctl restart k3s`** 才生效。
- 换仓库/换 tag 不改脚本: `sudo REGISTRY=... IMAGE_TAG=... ./k3s_install.sh`。

## 5. 持续部署流 (替代 docker 形态的 git pull + install.sh)

```bash
cd <repo> && git pull --ff-only
cd deploy/k3s && sudo ./k3s_install.sh        # 内含 code 目录 pull + apply + rollout restart + verify
sudo ./k3s_worker.sh coder deploy             # worker 代码同卷, 逐个 rollout
```

`k3s_install.sh` 每次 `rollout restart` (strategy=Recreate, 不会出现双实例并挂
sqlite)。只想预览不落盘: `./k3s_install.sh --dry-run` (kubectl apply --dry-run=client)。

## 6. worker 管理 (console 按钮已作废)

```bash
sudo ./k3s_worker.sh <name> deploy    # 新建/更新 (幂等)
sudo ./k3s_worker.sh <name> restore   # 还原 (数据在 Retain PV, 重建工作负载)
sudo ./k3s_worker.sh <name> remove    # 删工作负载; PV/PVC/数据保留
```

- 名字里的下划线自动转连字符: `code_reviewer` → Service `hermes-code-reviewer`。
- 每个 worker 独立 Secret `hermes-worker-<name>`, key 备份在
  `$HOST_DATA_ROOT/mw_data/.k3s_secrets.env` (chmod 600, **不入 git**)。
- 部署完必须去 registry.json 登记: `api_url=http://hermes-<name>:8642`
  (连字符!) + 对应 api_key, console 徽章确认 online。

## 7. 常见坑

1. **拉镜像 x509 / 超时** → insecure registries.yaml 没配或没重启 k3s (§4)。
2. **Permission denied 写 /mw_data /opt/data** → 宿主目录没 chown 10000;
   重跑 `k3s_install.sh` 即可 (脚本自带属主纪律)。
3. **console 打开是极老兜底页** → `ui/dist/index.html` 缺失导致 stamp 没生成;
   `cd ui && npm run build` 提交后重跑脚本 (initContainer 每次重写 stamp)。
4. **worker 在 console 永远离线** → registry.json 的 api_url 还是下划线
   `hermes_<name>`; k8s DNS 不允许下划线, 必须 `hermes-<name>` (§6)。
5. **workflow 修改被 git pull 冲掉** → 确认 ConfigMap 里
   `MW_WORKFLOWS_PATH=/mw_data/workflows.yaml` 在 (k3s 形态已根治, 评估 §3.4);
   若被人为改回代码目录路径, 会退回 docker 形态的老坑。
6. **PV 一直 Pending** → `storageClassName: ""` 静态绑定被改坏, 或宿主路径
   `type: Directory` 的 `code/` 目录不存在 (先跑 k3s_install.sh 建目录)。
7. **双实例并挂 sqlite** → 永远不要把 main/worker 的 strategy 改成
   RollingUpdate 或 replicas>1 (Recreate 是铁律)。
8. **Secret 想换值** → Secret 是 existing-kept, 脚本不覆盖; 手工
   `kubectl -n hermes-agents create secret generic hermes-keys --from-literal=API_SERVER_KEY=... --dry-run=client -o yaml | kubectl apply -f -` 后 rollout restart。
9. **NodePort 访问不通** → 确认 30700 在节点防火墙放行; console Service 是
   NodePort 类型 (P5 拆分后名为 `hermes-main-console`, gateway `hermes-main`
   是 ClusterIP 不占宿主端口), `kubectl -n hermes-agents get svc` 对端口。
10. **webui/pixel 相关 env** → k3s 形态按 Q7 拍板不生成; 若需要, 属新需求,
    先立卡改评估, 不要直接改 manifests。
11. **`sudo -E` 被忽略** → 本机 sudo 走 askpass 包装时整个环境保留不被支持,
    脚本会拿默认值跑偏; 用 `sudo env K=V ... bash k3s_install.sh` 显式传参 (§2)。
12. **误部署后的清理 (Retain PV 不随 PVC 删除, 必须手删)** →
    `kubectl delete ns hermes-agents` +
    `kubectl delete pv pv-share-workspace pv-mw-data pv-main-opt-data pv-code`
    (worker 另有 `pv-worker-<name>-opt-data`) + `rm -rf $HOST_DATA_ROOT`。

## 8. 文件清单

```
deploy/k3s/
├── k3s_install.sh                     # 一键部署/持续部署 main (顶部 HOST_DATA_ROOT 唯一改动点)
├── k3s_worker.sh                      # worker deploy/restore/remove
├── README.zh-cn.md                    # 本文
└── manifests/
    ├── 00-namespace.yaml              # namespace hermes-agents
    ├── 01-persistent-volumes.yaml     # 静态 hostPath PV/PVC, 全部 Retain
    ├── 02-configmap-env.yaml          # 非敏感 env (含 MW_WORKFLOWS_PATH 根治点)
    ├── 03-main-deployment.yaml        # main Deployment(Recreate)+Service(ClusterIP gateway / NodePort console)
    ├── 04-worker-template.yaml        # worker 模板 (k3s_worker.sh 渲染)
    └── secret.example.yaml            # Secret 结构示例 (占位符, 永不 apply)
```

manifests 里的 `__HOST_DATA_ROOT__` / `__IMAGE__` / `__NODEPORT_CONSOLE__` /
`__WORKER_NAME__` 是脚本渲染的变量占位符; 手工 apply 前先 sed 替换, 推荐始终走脚本。
