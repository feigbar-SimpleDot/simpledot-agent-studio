#!/usr/bin/env bash
# k3s_install.sh — k3s 形态一键部署/持续部署 main (方案 A: hostPath 静态 PV, 单节点)
#
# 唯一依据: docs/k3s-eval/K3S-DEPLOY-EVAL.md + docs/dispatch/K3S-DEPLOY-BRIEF.md 用户拍板 Q1-Q7。
# 心智对齐 docker 形态: 「git pull + 一条部署命令 + verify」(评估 §3.5)。
# 幂等: 重复运行不覆盖已有数据 (existing kept), 可安全重跑; 重跑 = 持续部署流。
# docker 形态的 install.sh 原样保留, 两条部署链互不干扰。
#
# 用法 (在 k3s 节点上, root):
#   sudo ./k3s_install.sh              # 部署/更新 main (默认 git pull 代码目录)
#   sudo ./k3s_install.sh --no-pull    # 跳过代码目录 git pull
#   sudo ./k3s_install.sh --dry-run    # 只渲染 + kubectl apply --dry-run=client, 不落集群变更
set -euo pipefail

# ══════════════════════════════════════════════════════════════════════
# ★ 唯一需要用户修改的地方: 宿主机持久化根路径 (要求1/2/3 全部落在这里)
HOST_DATA_ROOT="${HOST_DATA_ROOT:-/srv/hermes-agents}"
# ══════════════════════════════════════════════════════════════════════

# 其余参数均可用环境变量覆盖, 无需改脚本:
#   REGISTRY      本地镜像仓库 (P4 实机修正: 默认 localhost:5000 = 真 distribution 端点;
#                 100.64.0.19:8088 是 registry-console 的 web 界面, 不是镜像端点。
#                 localhost 主机名 k3s containerd 默认放行 http, 无需 registries.yaml;
#                 跨机访问 IP 形式仓库仍需 insecure 配置, 见 README)
#   IMAGE_NAME / IMAGE_TAG   镜像名/标签
#   NODEPORT_CONSOLE         console 对外 NodePort (Q3 拍板: NodePort 直连, 无 Ingress)
#   LANG                     部署语言 en|zh-cn (默认读 repo .env, 兜底 en; 中文部署显式 SAS_LANG=zh-cn)
REGISTRY="${REGISTRY:-localhost:5000}"
IMAGE_NAME="${IMAGE_NAME:-hermes-agent}"
IMAGE_TAG="${IMAGE_TAG:-v2026.9.24}"
IMAGE="${REGISTRY}/${IMAGE_NAME}:${IMAGE_TAG}"
NAMESPACE="hermes-agents"          # 与 manifests/ 内固定值一致, 勿单改
NODEPORT_CONSOLE="${NODEPORT_CONSOLE:-30700}"
UID_HERMES=10000                   # 容器 hermes uid (install.sh:170 同纪律)
SKILL_NAMES="mw-task-dispatch team-work-chain-advance team-work-chain-orchestration worker-message-relay"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
MANIFESTS="${SCRIPT_DIR}/manifests"
SECRETS_FILE="${HOST_DATA_ROOT}/mw_data/.k3s_secrets.env"

DRY_RUN=0
DO_PULL=1
for arg in "$@"; do
  case "${arg}" in
    --dry-run) DRY_RUN=1 ;;
    --no-pull) DO_PULL=0 ;;
    *) echo "[k3s-install] 未知参数: ${arg} (可用: --dry-run --no-pull)" >&2; exit 1 ;;
  esac
done

log()  { printf '\033[1;32m[k3s-install]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[k3s-install] ⚠ %s\033[0m\n' "$*" >&2; }
fail() { printf '\033[1;31m[k3s-install] %s\033[0m\n' "$*" >&2; exit 1; }

# ── 0. 前置检查 ─────────────────────────────────────────────────────────
command -v kubectl >/dev/null 2>&1 || fail "缺 kubectl — 本脚本必须在 k3s 节点上运行 (k3s 自带 /usr/local/bin/k3s kubectl 或装 kubectl)"
[ -d "${MANIFESTS}" ] || fail "缺 manifests 目录: ${MANIFESTS}"
if [ "${DRY_RUN}" -eq 0 ] && [ "$(id -u)" -ne 0 ]; then
  fail "需要 root (建目录/chown ${UID_HERMES}/写 registries.yaml)。用: sudo ./k3s_install.sh"
fi

# LANG: 优先显式 SAS_LANG 环境变量, 其次 repo .env 的 LANG=, 兜底 en
# (对齐 install.sh §1 哨兵语义; 刻意不读 POSIX $LANG —— 终端 locale 与部署语言无关)
SAS_LANG="${SAS_LANG:-}"
if [ -z "${SAS_LANG}" ] && [ -f "${REPO_ROOT}/.env" ]; then
  SAS_LANG="$(sed -n 's/^LANG=//p' "${REPO_ROOT}/.env" | tail -1)"
fi
SAS_LANG="${SAS_LANG:-en}"
case "${SAS_LANG}" in
  en|zh-cn) : ;;
  *) fail "LANG='${SAS_LANG}' 非法 — 允许值: en(默认) | zh-cn" ;;
esac

log "HOST_DATA_ROOT=${HOST_DATA_ROOT}  IMAGE=${IMAGE}  LANG=${SAS_LANG}  NodePort(console)=${NODEPORT_CONSOLE}"

# ── 1. 本地镜像仓库 insecure 配置 (Q6: http 私有仓库, containerd 需显式放行) ──
# k3s containerd 默认只走 https; http 仓库必须 registries.yaml (或安装期 --insecure-registry)。
# F-1 修复: POSIX [ ] 的 = 是字面比较不做模式匹配, 必须用 [[ ]] == 才生效
if [[ "${REGISTRY}" == http://* ]] && [ -d /etc/rancher/k3s ]; then
  REG_HOST="${REGISTRY#http://}"
  REGISTRIES_YAML=/etc/rancher/k3s/registries.yaml
  if [ ! -f "${REGISTRIES_YAML}" ]; then
    if [ "${DRY_RUN}" -eq 0 ]; then
      mkdir -p /etc/rancher/k3s
      cat > "${REGISTRIES_YAML}" <<EOF
# k3s_install.sh 生成: 本地 http 镜像仓库放行 (改后需 systemctl restart k3s)
mirrors:
  ${REG_HOST}:
    endpoint:
      - http://${REG_HOST}
configs:
  ${REG_HOST}:
    tls:
      insecure_skip_verify: true
EOF
      log "已生成 ${REGISTRIES_YAML} (http 仓库 ${REG_HOST} 放行)"
      warn "若 k3s 已在运行: systemctl restart k3s 后新仓库配置才生效"
    else
      log "[dry-run] 将生成 ${REGISTRIES_YAML} 放行 http 仓库 ${REG_HOST}"
    fi
  elif ! grep -qF "${REG_HOST}" "${REGISTRIES_YAML}"; then
    warn "${REGISTRIES_YAML} 已存在但不含 ${REG_HOST} — 请手工追加 mirrors/configs 段 (README「本地镜像仓库」有模板), 否则拉镜像 x509/超时"
  fi
elif [[ "${REGISTRY}" == http://* ]]; then
  # N-1: /etc/rancher/k3s 不存在时不静默跳过, 提示手工配置
  warn "/etc/rancher/k3s 目录不存在 — 跳过 registries.yaml 自动生成; 请手工创建该目录并配置 http 仓库 ${REGISTRY#http://} 放行 (README「本地镜像仓库」有模板), 否则拉镜像 x509/超时"
fi

# ── 2. 宿主持久化目录树 (要求1/2/3 落点; 对齐评估 §3.6 步骤 1) ──────────
if [ "${DRY_RUN}" -eq 0 ]; then
  mkdir -p "${HOST_DATA_ROOT}/code" \
           "${HOST_DATA_ROOT}/share_workspace/tasks" \
           "${HOST_DATA_ROOT}/mw_data" \
           "${HOST_DATA_ROOT}/optdata/main" \
           "${HOST_DATA_ROOT}/migrate/optdata-main"
  # uid 10000 属主纪律 (install.sh:170-171, 396-399): 容器 hermes 用户可写
  chown -R "${UID_HERMES}:${UID_HERMES}" \
    "${HOST_DATA_ROOT}/share_workspace" "${HOST_DATA_ROOT}/mw_data" "${HOST_DATA_ROOT}/optdata"
  chmod -R u+rwX,g+rwX "${HOST_DATA_ROOT}/share_workspace" "${HOST_DATA_ROOT}/mw_data" "${HOST_DATA_ROOT}/optdata"
  log "持久化目录树就绪: ${HOST_DATA_ROOT}/{code,share_workspace,mw_data,optdata/main,migrate}"
else
  log "[dry-run] 将创建 ${HOST_DATA_ROOT}/{code,share_workspace,mw_data,optdata/main,migrate} 并 chown ${UID_HERMES}"
fi

# ── 3. 代码目录 (子方案 A1: 宿主 git pull, 容器只读直挂) ────────────────
# 脚本从当前 repo 工作树取 deploy 资产; git pull 后重跑 = 持续部署流。
CODE_DIR="${HOST_DATA_ROOT}/code"
if [ -d "${CODE_DIR}/.git" ]; then
  if [ "${DO_PULL}" -eq 1 ] && [ "${DRY_RUN}" -eq 0 ]; then
    git -C "${CODE_DIR}" pull --ff-only && log "code 目录已 git pull --ff-only" \
      || warn "git pull 失败 (本地改动/分叉?) — 沿用现有代码继续, 请自行处理 ${CODE_DIR}"
  fi
elif [ "${DRY_RUN}" -eq 0 ]; then
  # P3 实机修复: clone 失败必须硬失败或回退 rsync。旧写法 `git clone ... && log`
  # 在非交互无凭据时 clone 失败却不中止, 带空 code 目录继续部署, 运行期必坏。
  ORIGIN_URL="$(git -C "${REPO_ROOT}" remote get-url origin 2>/dev/null || true)"
  CODE_SEEDED=0
  if [ -n "${ORIGIN_URL}" ]; then
    if git clone "${ORIGIN_URL}" "${CODE_DIR}"; then
      log "已 clone ${ORIGIN_URL} -> ${CODE_DIR}"
      CODE_SEEDED=1
    else
      warn "git clone ${ORIGIN_URL} 失败 (非交互无凭据?) — 回退 rsync 当前工作树 ${REPO_ROOT}"
      rm -rf "${CODE_DIR}"   # 清掉 clone 失败可能留下的半截目录
    fi
  fi
  if [ "${CODE_SEEDED}" -eq 0 ]; then
    command -v rsync >/dev/null 2>&1 \
      || fail "${CODE_DIR} 不存在、git clone 失败或无 git origin, 且 rsync 不可用 — 手工 git clone 本仓库到 ${CODE_DIR} 后重跑"
    rsync -a --exclude .git "${REPO_ROOT}/" "${CODE_DIR}/" \
      || fail "clone 与 rsync 均失败 — 手工 git clone 本仓库到 ${CODE_DIR} 后重跑 (需含 mw/deploy/ui 代码)"
    log "已 rsync 当前工作树 -> ${CODE_DIR}"
  fi
  chown -R "${UID_HERMES}:${UID_HERMES}" "${CODE_DIR}" 2>/dev/null || true
fi

# deploy_lang: 每次覆写 (install.sh:62 同纪律; main_entry.sh 启动读取导出 MW_LANG)
if [ "${DRY_RUN}" -eq 0 ]; then
  printf '%s\n' "${SAS_LANG}" > "${HOST_DATA_ROOT}/mw_data/deploy_lang"
fi

# ── 4. Secret hermes-keys (existing kept; 真实密钥绝不入 git) ───────────
if kubectl -n "${NAMESPACE}" get secret hermes-keys >/dev/null 2>&1; then
  log "Secret hermes-keys 已存在, 保留现有密钥 (existing kept)"
elif [ "${DRY_RUN}" -eq 1 ]; then
  log "[dry-run] 将创建 Secret hermes-keys (API_SERVER_KEY 取 env 或 openssl 生成)"
else
  MAIN_KEY="${API_SERVER_KEY:-$(openssl rand -hex 32)}"
  [ "${#MAIN_KEY}" -ge 16 ] || fail "API_SERVER_KEY 太短 (≥16 位); 生成: openssl rand -hex 32"
  kubectl create namespace "${NAMESPACE}" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  kubectl -n "${NAMESPACE}" create secret generic hermes-keys \
    --from-literal=API_SERVER_KEY="${MAIN_KEY}" >/dev/null
  touch "${SECRETS_FILE}" && chmod 600 "${SECRETS_FILE}"
  grep -q '^MAIN_API_SERVER_KEY=' "${SECRETS_FILE}" \
    || echo "MAIN_API_SERVER_KEY=${MAIN_KEY}" >> "${SECRETS_FILE}"
  log "Secret hermes-keys 已生成 (密钥备份在 ${SECRETS_FILE}, chmod 600, 不入 git)"
fi

# ── 5. SKILL/SOUL ConfigMap (替代 install.sh §6 .runtime-* 暂存) ────────
# key 形如 <skill>__SKILL.md, 与 03-main-deployment.yaml 的 subPath 挂载一一对应。
cd "${REPO_ROOT}"
SKILL_ARGS=()
for sk in ${SKILL_NAMES}; do
  src="deploy/skills/${sk}/SKILL.${SAS_LANG}.md"
  [ -f "${src}" ] || fail "缺技能源文件 ${src} (LANG=${SAS_LANG})"
  SKILL_ARGS+=(--from-file="${sk}__SKILL.md=${src}")
done
SOUL_SRC="docs/main-soul.${SAS_LANG}.md"
[ -f "${SOUL_SRC}" ] || fail "缺 SOUL 源文件 ${SOUL_SRC} (LANG=${SAS_LANG})"

apply_configmap() {
  kubectl -n "${NAMESPACE}" create configmap "$1" "${@:2}" \
    --dry-run=client -o yaml | kubectl apply -f - >/dev/null
}
if [ "${DRY_RUN}" -eq 0 ]; then
  kubectl create namespace "${NAMESPACE}" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  apply_configmap hermes-skills "${SKILL_ARGS[@]}"
  apply_configmap hermes-soul --from-file="SOUL.md=${SOUL_SRC}"
  log "ConfigMap hermes-skills / hermes-soul 已按 LANG=${SAS_LANG} 生成"
else
  log "[dry-run] 将生成 ConfigMap hermes-skills (${SKILL_NAMES}) + hermes-soul (${SOUL_SRC})"
fi

# ── 6. 渲染并 apply manifests (PV/PVC Retain / ConfigMap / main Deployment+Service) ──
STAGE="$(mktemp -d)"
trap 'rm -rf "${STAGE}"' EXIT
for f in 00-namespace.yaml 01-persistent-volumes.yaml 02-configmap-env.yaml 03-main-deployment.yaml; do
  sed -e "s|__HOST_DATA_ROOT__|${HOST_DATA_ROOT}|g" \
      -e "s|__IMAGE__|${IMAGE}|g" \
      -e "s|__NODEPORT_CONSOLE__|${NODEPORT_CONSOLE}|g" \
      "${MANIFESTS}/${f}" > "${STAGE}/${f}"
done
# 注意: secret.example.yaml 是占位示例, 永不 apply (真实 Secret 见 §4)。
if [ "${DRY_RUN}" -eq 1 ]; then
  kubectl apply --dry-run=client -f "${STAGE}/" && log "[dry-run] manifests 渲染 + dry-run 通过"
  exit 0
fi
kubectl apply -f "${STAGE}/00-namespace.yaml"
kubectl apply -f "${STAGE}/01-persistent-volumes.yaml"
kubectl apply -f "${STAGE}/02-configmap-env.yaml"
kubectl apply -f "${STAGE}/03-main-deployment.yaml"
# ConfigMap 变更不触发 Pod 重启; 持续部署流显式 rollout restart (Recreate 保证不双实例)。
kubectl -n "${NAMESPACE}" rollout restart deployment/hermes-main

# ── 7. verify (评估 §3.5 步骤 6 等价检查) ──────────────────────────────
log "等待 rollout ..."
kubectl -n "${NAMESPACE}" rollout status deployment/hermes-main --timeout=300s
log "rollout 完成, 探测 console (NodePort ${NODEPORT_CONSOLE}) ..."
OK=0
for _ in $(seq 1 30); do
  if curl -fsS -o /dev/null "http://127.0.0.1:${NODEPORT_CONSOLE}/" 2>/dev/null; then OK=1; break; fi
  sleep 2
done
[ "${OK}" -eq 1 ] || fail "console 健康探测失败 — 排查: kubectl -n ${NAMESPACE} describe pod -l app=hermes-main; logs --prev"
log "✔ main 部署完成并通过健康探测: http://<节点IP>:${NODEPORT_CONSOLE}/"
log "worker 增改: ./k3s_worker.sh <profile-name> deploy (registry api_url=http://hermes-<name>:8642)"
