#!/usr/bin/env bash
# k3s_worker.sh — k3s 形态 worker 容器 新建/还原/移除
#
# 背景 (用户拍板 Q2): console「生成 worker compose」按钮是 docker 专属, k3s 下作废;
# worker 增改一律走本脚本 (kubectl 渲染 04-worker-template.yaml)。
#
# 用法 (在 k3s 节点上, root):
#   sudo ./k3s_worker.sh <profile-name>            # = deploy
#   sudo ./k3s_worker.sh <profile-name> deploy     # 新建 worker (幂等, 已存在=更新)
#   sudo ./k3s_worker.sh <profile-name> restore    # 还原 worker (数据在 Retain PV, 同 deploy)
#   sudo ./k3s_worker.sh <profile-name> remove     # 移除工作负载 (PV/PVC 与数据保留!)
#
# 命名纪律: profile 名里的下划线自动转连字符 (k8s RFC 1123 不允许下划线);
# Service 名 = hermes-<name>, registry.json 的 api_url 必须同步为
# http://hermes-<name>:8642 (脚本每次结束都会提示, 评估 §3.6 步骤 5)。
set -euo pipefail

# ★ 与 k3s_install.sh 保持一致: 宿主机持久化根路径 (两处都要改成同一个值, 或用同名环境变量)
HOST_DATA_ROOT="${HOST_DATA_ROOT:-/srv/hermes-agents}"

REGISTRY="${REGISTRY:-localhost:5000}"   # 与 k3s_install.sh 同步 (P4: 真 distribution 端点)
IMAGE_NAME="${IMAGE_NAME:-hermes-agent}"
IMAGE_TAG="${IMAGE_TAG:-v2026.9.24}"
IMAGE="${REGISTRY}/${IMAGE_NAME}:${IMAGE_TAG}"
NAMESPACE="hermes-agents"
UID_HERMES=10000

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MANIFESTS="${SCRIPT_DIR}/manifests"
TEMPLATE="${MANIFESTS}/04-worker-template.yaml"
SECRETS_FILE="${HOST_DATA_ROOT}/mw_data/.k3s_secrets.env"

log()  { printf '\033[1;32m[k3s-worker]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[k3s-worker] ⚠ %s\033[0m\n' "$*" >&2; }
fail() { printf '\033[1;31m[k3s-worker] %s\033[0m\n' "$*" >&2; exit 1; }

[ $# -ge 1 ] || fail "用法: $0 <profile-name> [deploy|restore|remove]"
NAME_RAW="$1"
ACTION="${2:-deploy}"
case "${ACTION}" in deploy|restore|remove) : ;; *) fail "未知动作: ${ACTION} (可用: deploy restore remove)" ;; esac
command -v kubectl >/dev/null 2>&1 || fail "缺 kubectl — 本脚本必须在 k3s 节点上运行"
[ -f "${TEMPLATE}" ] || fail "缺模板: ${TEMPLATE}"

# RFC 1123: 小写字母/数字/连字符, 首尾字母数字; 下划线自动转连字符 (hermes_coder -> coder 类前缀保留)
NAME="$(printf '%s' "${NAME_RAW}" | tr '[:upper:]_' '[:lower:]-')"
printf '%s' "${NAME}" | grep -Eq '^[a-z0-9]([a-z0-9-]*[a-z0-9])?$' \
  || fail "profile 名 '${NAME_RAW}' 转 RFC 1123 后 '${NAME}' 不合法 (仅小写字母/数字/连字符, 首尾字母数字)"
[ "${#NAME}" -le 63 ] \
  || fail "profile 名 '${NAME_RAW}' 转 RFC 1123 后 '${NAME}' 长度 ${#NAME} 超过 63 (RFC 1123 标签上限)"
[ "${NAME}" != "main" ] || fail "hermes-main 是 main 的保留名, worker 不能叫 main"

SERVICE="hermes-${NAME}"
SECRET="hermes-worker-${NAME}"

if [ "${ACTION}" = "remove" ]; then
  [ "$(id -u)" -eq 0 ] || fail "需要 root"
  kubectl -n "${NAMESPACE}" delete deployment "${SERVICE}" --ignore-not-found
  kubectl -n "${NAMESPACE}" delete service "${SERVICE}" --ignore-not-found
  warn "已移除工作负载 ${SERVICE}。PV/PVC 与数据【保留】(Retain): ${HOST_DATA_ROOT}/optdata/${NAME}"
  warn "registry.json 里该 worker 条目请自行删除 (api_url=http://${SERVICE}:8642)"
  exit 0
fi

# deploy / restore: 需要 root (建目录/chown/Secret)
[ "$(id -u)" -eq 0 ] || fail "需要 root (建目录/chown ${UID_HERMES}/写 Secret)。用: sudo $0 ${NAME_RAW} ${ACTION}"

# 前置: main 必须先装好 (共享卷 PVC 由 k3s_install.sh 创建)
kubectl -n "${NAMESPACE}" get pvc pvc-share-workspace >/dev/null 2>&1 \
  || fail "缺 pvc-share-workspace — 请先跑 ./k3s_install.sh 部署 main"

if [ "${ACTION}" = "restore" ]; then
  log "restore: worker 数据在 Retain PV (${HOST_DATA_ROOT}/optdata/${NAME}), 重建工作负载即可"
fi

# 1. 宿主 optdata/<name> 目录 (要求3: 每 worker 单独持久化, 备份=tar 单目录)
mkdir -p "${HOST_DATA_ROOT}/optdata/${NAME}"
chown -R "${UID_HERMES}:${UID_HERMES}" "${HOST_DATA_ROOT}/optdata/${NAME}"
chmod -R u+rwX,g+rwX "${HOST_DATA_ROOT}/optdata/${NAME}"

# 2. worker 独立 Secret (existing kept; 真实密钥不入 git)
if kubectl -n "${NAMESPACE}" get secret "${SECRET}" >/dev/null 2>&1; then
  log "Secret ${SECRET} 已存在, 保留现有密钥 (existing kept)"
else
  WORKER_KEY="${WORKER_API_KEY:-$(openssl rand -hex 32)}"
  [ "${#WORKER_KEY}" -ge 16 ] || fail "WORKER_API_KEY 太短 (≥16 位); 生成: openssl rand -hex 32"
  kubectl -n "${NAMESPACE}" create secret generic "${SECRET}" \
    --from-literal=API_SERVER_KEY="${WORKER_KEY}" >/dev/null
  mkdir -p "${HOST_DATA_ROOT}/mw_data"
  touch "${SECRETS_FILE}" && chmod 600 "${SECRETS_FILE}"
  grep -q "^WORKER_${NAME}_API_SERVER_KEY=" "${SECRETS_FILE}" \
    || echo "WORKER_${NAME}_API_SERVER_KEY=${WORKER_KEY}" >> "${SECRETS_FILE}"
  log "Secret ${SECRET} 已生成 (密钥备份在 ${SECRETS_FILE}, chmod 600, 不入 git)"
fi

# 3. 渲染模板并 apply (Deployment + Service + 独立 optdata PV/PVC)
STAGE="$(mktemp -d)"; trap 'rm -rf "${STAGE}"' EXIT
sed -e "s|__WORKER_NAME__|${NAME}|g" \
    -e "s|__HOST_DATA_ROOT__|${HOST_DATA_ROOT}|g" \
    -e "s|__IMAGE__|${IMAGE}|g" \
    "${TEMPLATE}" > "${STAGE}/worker-${NAME}.yaml"
kubectl apply -f "${STAGE}/worker-${NAME}.yaml"
kubectl -n "${NAMESPACE}" rollout status deployment/"${SERVICE}" --timeout=180s

log "✔ worker ${SERVICE} 已就绪 (数据: ${HOST_DATA_ROOT}/optdata/${NAME})"
cat <<EOF
[k3s-worker] ── 下一步 (必做) ──────────────────────────────────────────
  在 registry.json 登记/更新本 worker (console 或手工编辑
  ${HOST_DATA_ROOT}/mw_data/registry.json):
    api_url = http://${SERVICE}:8642        ← 连字符, 不是下划线
    api_key = ${SECRETS_FILE} 里的 WORKER_${NAME}_API_SERVER_KEY
  然后在 console 在线徽章确认 online。
EOF
