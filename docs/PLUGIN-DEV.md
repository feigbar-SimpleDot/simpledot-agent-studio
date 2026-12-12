# 插件开发规范 (Plugin Development Guide)

本规范是平台插件系统的**开发契约**: 目录结构、清单 schema、激活语义、
进程契约、配置写回 API、loader 降级语义、部署挂载、新增插件 checklist、
已知缺口与测试守护。所有 API 路径 / 字段名 / 校验文案均已对照实交代码
逐条核对 (核对基准: repo main@181e061, 2026-12-11)。

规范真源:

- 平台侧权威规格: [design.md §12 "Plugin system (plugins/)"](../design.md) (§12.1–§12.8)
- 设计过程文档 (workspace, 只读): `/share_workspace/projects/simpledot-agent-studio/docs/PLUGIN-ARCH.md`
  (§3 loader 契约 / §4.5 动态配置面 + §4.5.5 部署面实证修正)
- 参考实现: [`plugins/notify/`](../plugins/notify/) (notify 消息通知插件, 唯一在树插件)
- loader 代码: [`mw/plugins.py`](../mw/plugins.py) (140 行)
- 配置面代码: [`mw/console.py`](../mw/console.py) `api_plugins_get` / `api_plugins_save`

设计哲学 (design.md §12 开篇): 一个插件 = **一个目录** (载体) +
**两个 JSON 文件** (自描述 + 激活开关) + **一个 loader** (拉起器)。
没有注册表、没有数据库、没有索引、没有 SDK、没有沙箱 ——
清单文件即注册表, 启动脚本即生命周期, 插件与平台之间唯一的契约就是
目录结构加两个环境变量 (§12.4)。

---

## 1. 插件目录结构与命名

`plugins/` 位于 **repo 根** (容器内: `/opt/mwroot/plugins`,
`PYTHONPATH=/opt/mwroot`):

```
repo/
├── mw/                    # 平台代码 (loader = mw/plugins.py)
├── deploy/
└── plugins/               # 插件的唯一家园
    ├── enabled.json       # 激活清单 (纯数组, 只列启用项)
    └── notify/            # 一个插件 = 一个目录
        ├── plugin.json    # 插件自描述 (四字段)
        ├── start.sh       # 默认启动脚本
        ├── __init__.py    # ┐
        ├── __main__.py    # │ 自包含的插件实现
        ├── runner.py      # │ (notify 另有 config.py / scanner.py /
        └── …              # ┘  classifier.py 等, 全部插件内部事务)
```

命名纪律:

- **插件名 == 目录名**, 目录名是插件的唯一身份。`plugin.json` 的 `name`
  字段必须与目录名逐字相等; 不一致 ⇒ loader 跳过 + 留痕 (不启动)。
- 一个插件一个目录, 目录内自包含 (实现、配置、启动脚本都在目录里)。
- 路径解析单一真源: `mw/plugins.py::plugins_root()` =
  env `MW_PLUGINS_DIR` > `<repo_root>/plugins`。console 配置面只 import
  该函数, 不自建第二套路径逻辑; env 覆盖是隔离测试的注入点。
- 平台代码树**零插件实现**: notify 已整体迁出 (`mw/notify/` →
  `plugins/notify/`, git mv 保留历史), 删除 `plugins/notify/` 后平台代码树
  内 notify 实现为零。

## 2. plugin.json schema

每个插件目录一份 `plugin.json`, **仅 JSON** (全仓 stdlib-first, 插件清单
不用 YAML/TOML)。字段**恰好四个, 没有第五个** (以
`plugins/notify/plugin.json` 与 loader 校验逻辑为准):

```json
{
  "name": "notify",
  "config": {
    "scan_interval_seconds": 60,
    "confidence_threshold": 0.6,
    "llm_model": "",
    "batch_limit": 20
  },
  "depends": [],
  "start": "start.sh"
}
```

| 字段 | 类型 | 必填 | 语义 |
|---|---|---|---|
| `name` | string | 是 | 插件名, **必须等于目录名**。缺失/不匹配 ⇒ loader 硬跳过 + 留痕 |
| `config` | object | 可缺省 (视为 `{}`) | 插件自己的配置键与默认值。**loader 不解析不校验内容**, 原样留给插件自读 (平台不认识插件配置语义) |
| `depends` | string[] | 可缺省 (视为 `[]`) | 依赖的其他插件名 (目录名); 依赖未成功启动 ⇒ 本插件跳过 + 留痕 |
| `start` | string | 是 | 默认启动脚本, 相对插件目录的路径。loader 以 `sh <script>` 运行 (cwd = 插件目录), **不要求可执行位**; 缺失/空串 ⇒ loader 硬跳过 |

作者纪律: 四个字段都写全。loader 对 `name`/`start` 缺失或坏 (或 JSON 坏)
硬跳过, 对 `config`/`depends` 缺失宽容 (走默认) —— 宽容方向永远是
「不启动这个插件」, 平台不受伤害。**未知字段忽略** (向前兼容: 写回时
顶层未知字段也原样保留, 见 §5)。

值域校验归插件自己: 平台不校验 config 值范围。先例 notify
(`plugins/notify/config.py`): `INTERVAL_RANGE = (10, 600)`、
`THRESHOLD_RANGE = (0.0, 1.0)`, 越界在插件读取侧钳制并记 warning。

## 3. 激活与停用语义 (enabled.json)

`plugins/enabled.json` **只记录启用插件列表, 别的什么都不记**:

```json
["notify"]
```

- 纯字符串数组; 元素 = 插件目录名; **数组顺序 = 启动顺序**。
- **出厂初始内容: `[]` (空数组)** —— 保持「notify 默认关」语义
  (外呼花钱, 默认开是行为变更)。
- 文件缺失 / JSON 坏 / 非数组 ⇒ 视为空列表, 记一条 warning, 零插件启动,
  平台正常起 (最外层降底层, §6)。
- 不在清单里的插件目录: loader 永远不看 (扫描由清单驱动, 不是目录遍历;
  **目录存在 ≠ 启用**)。
- **启用/停用 = 编辑本文件 + 重启平台容器。没有运行期热切换**
  (文件监视器 + 状态机是本设计能加的最大实体, 被有意砍掉)。
  (PLUGIN-UI: 控制台设置页插件区 [启用]/[禁用] 亦写本文件, 原子;
  进程起停仍需重启 — 见 §8 步骤 5。)
- 清单重复项防双拉: loader 对已启动名直接跳过。
- 依赖语义: 单遍按清单顺序, **依赖必须列在依赖者之前**; 不做拓扑排序。

## 4. start.sh 进程契约

- **启动方式**: loader 以 `subprocess.Popen(["sh", <script>], cwd=<插件目录>, …)`
  拉起; `sh` 显式调用, 脚本无需可执行位。参考实现
  `plugins/notify/start.sh` 全文只有 `exec python3 -m notify` 一行逻辑
  (`exec` 让插件进程顶替 sh, 信号语义干净)。
- **注入 env** (在容器 env 之上追加): `PLUGIN_DIR=<插件目录绝对路径>`;
  `PYTHONPATH` 前置 plugins 根 (原 PYTHONPATH 保留在后)。因此插件内
  `import <自身包名>` 可直接工作 (plugins 根本身在 import path 上)。
- **输出**: 插件进程 stdout/stderr 追加到
  `${MW_HOME}/logs/plugins/<name>.log` (默认 `MW_HOME=/mw_data`; 目录建不出来
  降级 DEVNULL + 一条 loader warning)。插件内部日志位置是插件自己的业务
  (notify: `${MW_HOME}/logs/notify-plugin*.log`, 自带 RotatingFileHandler)。
- **脱离生命周期**: `start_new_session=True` —— 插件进程独立于 loader,
  loader 退出不影响已拉起插件; loader 是非阻塞的 (spawn 完继续下一个)。
- **无重试 / 无自动重启 / 进程级死不监管**: loader 是「扫描→拉起→退出」的
  一次性进程, 拉起后不再看顾。插件进程崩溃 ⇒ traceback 留在
  `<name>.log`, **恢复手段 = 重启容器**。这是明确的取舍, 不是遗漏。
  进程内韧性归插件自己 (notify 内部已有 5s 业务重启循环)。
- 调用点: `deploy/main_entry.sh:176` 附近, 在 env 导出与依赖探测之后、
  各 watchdog 之前**一次性**调用:
  `python3 -m mw.plugins || echo "[entry] plugins loader failed (non-fatal)" >&2`。
  放入口脚本而非 console 进程内, 是因为 console 有 5s watchdog 重启循环 ——
  loader 在其内会被反复重跑导致重复 spawn; 入口脚本每容器生命周期只跑一次,
  天然无重入。

## 5. 配置写回 API 契约 (console 动态配置面)

web 控制台**动态**呈现各插件配置键: 从 `plugins/` + `enabled.json` 发现
插件, 把每个 `plugin.json` 的 `config` 段渲染进设置区 (控件类型由 JSON 值
类型推断), 保存写回 `plugin.json`。配置编辑区**仅对已启用 (enabled) 插件
展开** (PLUGIN-UI: 数据驱动显隐, 零插件名特判; 未启用卡片只呈名称/徽标/
[启用] 操作/只读说明, 已保存配置值不丢 —— 禁用只写 `enabled.json`)。

**解耦红线 (全节最高约束)**: 平台代码不认识任何具体插件键 ——
console/前端零硬编码插件名或配置键。平台只认 **JSON 值类型族**
(bool/int/float/str/复合) 与 **四字段 plugin.json 契约**, 零配置语义识别。

### 5.1 GET /api/plugins — 发现与只读投影 (恒只读, 永不写盘)

响应 200 形状:

```json
{
  "plugins": [
    {"name": "notify", "enabled": false,
     "config": {"scan_interval_seconds": 60, "confidence_threshold": 0.6,
                "llm_model": "", "batch_limit": 20}}
  ],
  "skipped": [{"name": "bad", "reason": "plugin.json 缺失或不可读"}],
  "note": "<console.note.plugins_get 文案>"
}
```

规则:

- 合理性口径 = **配置文件级** (doc 是对象 / `name`==目录名 / `config` 是
  对象或缺省), **不镜像** loader 的启动级检查 (start 脚本存在性 / 依赖已启)
  —— 本面语义是「配置可调」, 不是「已启动」。start 脚本缺失的插件其配置
  仍可预置; `enabled` 标志只如实反映 `enabled.json`, 不谎报运行态。
- 每插件独立 try —— 一个坏插件不拖垮整个列表, 异常吸收进
  `skipped[]` (`{name, reason}`)。
- 排序: 目录名字典序 (确定性; 清单顺序是启动顺序语义, 不在 UI 呈现)。
- `enabled.json` 缺失/坏/非数组 ⇒ 全部插件 `enabled: false` (与 loader
  「坏清单零插件启动」同口径), 不单独报错。
- plugins 目录缺失 ⇒ 空 `plugins` + 空 `skipped` (目录在不在都正常)。

### 5.2 PUT /api/plugins/<name>/config — 写回与六闸校验

请求体 (包装段而非平铺 —— `plugin.json` 顶层另有 name/depends/start,
显式 `config` 段防歧义):

```json
{"config": {"scan_interval_seconds": 90}}
```

响应 200: `{"ok": true, "plugin": "<name>", "config": <写回后的完整 config 段>}`。

所有拒绝都是 `ValueError` → 既有 422 通道 (不新增错误机制)。**六闸按实交
运行顺序** (注意: 体形态闸 3 有意前置于存在性闸 2 —— 坏请求体在触碰磁盘 /
进入临界区之前就被拒; 闸编号不是运行顺序, 这是有意设计, 勿「纠正」回去):

| 运行序 | 闸 | 拒绝条件 | 422 文案 (实交原文) |
|---|---|---|---|
| 1 | 名字白名单 | name 不匹配 `^[A-Za-z0-9_.\-]+$` 或 ∈ {`.`, `..`} (路径穿透防护, 永远第一道) | `插件名非法` |
| 2 | 体形态 (编号 3, 前置) | payload 非对象 / `config` 段缺失或非对象 | `config 必须是对象` |
| 3 | 存在性 (编号 2, 锁内) | plugins 目录缺失 / `<name>/` 缺失 / `plugin.json` 缺失、坏、name 不一致、config 段非对象 | `插件不存在或配置不可读` |
| 4 | 未知键 | 提交键不在**当前文件** `config` 段 (白名单 = 既有键; **不支持经 UI 新增键** —— 新键 = 手工编辑 plugin.json) | `未知配置项: [...]` (排序后列表) |
| 5 | 类型族 | 见下表 | `<key> 必须是布尔值` / `必须是整数` / `必须是数字` / `必须是字符串` |
| 6 | 复合只读 | 当前值为 object/array/null (前端不渲染编辑控件, 后端同拒 = 纵深防御) | `<key> 为复合值, 只读` |

闸 3 前置于闸 2 的唯一可观测差异在**复合失败**场景 (插件坏 **且** 体也坏):
回体形态文案而非存在性文案。两者同走 422, 无写侧差异, 闸 1 防护仍最先 ——
无安全影响。

类型族闸 (期望类型锚定**当前文件值**的 JSON 类型 —— `plugin.json` 即
schema, 平台不另立 schema 文件):

| 当前值类型 | 接收提交值 | 落盘形态 | 备注 |
|---|---|---|---|
| bool | 仅 bool | bool | int 1/0 拒 (**bool 先判** —— Python 里 bool 是 int 子类, 显式排除) |
| int | 仅 int (非 bool) | int | float 2.5 拒、字符串 `"60"` 拒 —— 类型污染在入口拒 |
| float | int 或 float (非 bool) | **float** (int 提交 coerce 为 float) | 有意加宽: 0.6 键收 1 ⇒ 存 1.0, 文件类型稳定 |
| str | 仅 str | str | 空串合法 (notify `pick()` 视 `""` 为未设置, 回退 env/默认) |
| object/array/null | 一律拒 | — | 闸 6 |

### 5.3 写回协议 (并发 / 原子性)

模块级单例锁 `_PLUGIN_CFG_LOCK` (服务模型 = ThreadingHTTPServer 同进程
多线程) 下整段读-改-写:

1. **锁内 fresh 读** `plugin.json` —— 保存前发生的手工编辑被合并, 不丢失;
2. 闸 4/5/6 对 **fresh config** 校验 (不对 GET 时的旧副本);
3. **仅合并 `config` 段** (`name`/`depends`/`start` 及任何未知顶层字段
   原样保留 —— 向前兼容);
4. `tempfile.mkstemp(dir=插件目录, prefix="plugin.", suffix=".tmp")` 写
   `json.dumps(doc, ensure_ascii=False, indent=2)` → `os.replace` 原子发布;
   任何异常 ⇒ unlink 临时文件后 re-raise。

其余口径:

- 跨进程残余暴露: 宿主侧手工编辑与 console 保存并发时 last-writer-wins ——
  与 `settings.json` 既有暴露面同级, 不引 fcntl/etag 实体。
- 无单独尺寸闸: 复用 do_PUT 既有 body 上限预读闸; 键集封闭 (闸 4) 已把
  写面收敛到既有键。
- 无新增鉴权实体: console 既有信任态势不变; 防护 = 闸 1/2 + 仅 config 段
  可写 + 仅既有键可写。
- 幂等: 同 payload 重放结果一致。
- **生效时机由插件自己决定**: notify 每 tick 重读 config ⇒ 下一扫描周期
  热生效, 无需重启; 只在启动时读配置的插件 ⇒ 需重启容器。UI hint 是通用
  文案, 平台不对任何插件做生效承诺。

### 5.4 前端 (SettingsView 插件区)

复用 `ui/src/views/SettingsView.jsx` 既有结构, 不建新页面/路由/导航实体:
「插件配置」区在平台设置组之后; 每插件一卡片 (标题 = 插件名 mono +
enabled/disabled 徽标), 每配置键一行 (仅对已启用插件展开 — 见 §5 节首
PLUGIN-UI 注; 未启用卡片零配置行 + 只读说明 + [启用] 按钮),
**label 直接呈现原始键名** (插件键
无 i18n 词条 —— 数据不是文案); 控件类型按值的 JS 类型推断
(boolean→checkbox / 整值→text+parseInt / 浮点→text+Number / string→text /
复合→只读 dim 文本, 不提交); **每卡片独立保存按钮** (平台设置与插件配置是
两个独立资源; 仅已启用卡片有保存按钮 — 未启用卡片零配置行 + 只读说明 +
[启用] 按钮, 见 §5 节首 PLUGIN-UI 注); 插件区加载失败隔离为一行 dim 文案, 平台设置区照常可用。
新增 UI 词条全部在 `settings.plugins.*` i18n 子树 (20 键, 截至 PLUGIN-UI — 原 12 + 启用/禁用 8 键; en + zh-cn 同步)。
插件键名/值/reason 永不经 i18n。

## 6. loader 四层降级契约

`mw/plugins.py` 恒 `return 0` —— **平台启动永不受插件影响**。四层降级全部
朝同一方向叠加:

| 层 | 机制 | 触发例 |
|---|---|---|
| 1 清单级 | `enabled.json` 缺失/坏/非数组 ⇒ warning + 零插件启动 | 手滑写坏 JSON |
| 2 插件级 | 每插件一个统一 try/except (**无任何插件名特判**), handler 只有「留痕 + continue」 | 目录缺失 / plugin.json 缺失或坏 / 字段坏 / name 不匹配 / 依赖未启 / spawn 失败 (OSError) / 日志文件开不出 (降级 DEVNULL + warning) —— 全落同一 except |
| 3 loader 级 | 最外层 except ⇒ 恒 `return 0` | 任何未预期异常 |
| 4 入口级 | `python3 -m mw.plugins \|\| echo …` (main_entry.sh) | python3 本体出问题 |

决策流走 stdout (容器日志): 每插件一行 `started <name>` 或
`skip <name>: <类型>: <原因>`, 末尾一行
`done: started=N skipped=M` 汇总。日志文件开不出时降级 DEVNULL +
一条 stderr warning。

## 7. 部署拓扑

配置面写回 `plugin.json`, console 进程在 main 容器内 ⇒ **plugins 挂载必须
可写 (rw)**。原「插件目录零写入」(ro) 前提已被 2026-12-11 用户裁决推翻:

- **docker compose** (`deploy/main.compose.yaml:53`):
  `./plugins:/opt/mwroot/plugins`, **无 `:ro`** (rw)。先例 = `./data/mw_data`
  bind 挂载 (同样无 `:ro`) —— 信任态势与 uid 语义不新增。
- **k3s** (`deploy/k3s/manifests/03-main-deployment.yaml:99`):
  code 卷 `subPath: plugins` → `/opt/mwroot/plugins`, 该行**无 `readOnly: true`**。
  ★实证修正: 仅去 mount 级 readOnly **不够** —— `pvc-code` 原
  `accessModes: ReadOnlyMany` 使 kubelet 在**卷级**强制只读, ⇒ PV+PVC 两处
  accessModes 已同步改 `ReadWriteOnce`
  (`deploy/k3s/manifests/01-persistent-volumes.yaml`, pv-code/pvc-code)。
  单节点 hostPath 部署语义下 RWO 成立 (同文件其余 PVC 均 RWO 先例)。
- **worker 容器不挂 plugins** (插件只在 main 容器由 loader 拉起; worker
  模板不挂 code 卷, 无副作用)。
- 副作用知情项: 控制台保存配置 ⇒ 宿主 repo 工作树出现未提交 diff (config 值
  属用户数据, 写回真源即设计题中之义)。git 卫生归运维, 平台不管。
- 属主纪律 (k3s 66.1 测试实例实测结论之一): 容器内进程写出的文件属主为
  容器进程 uid, 宿主侧 ops 用户可能不可读/不可写回 —— 宿主侧手工编辑
  `plugin.json` 前注意属主 (详见 §9 留后项)。

## 8. 新增插件步骤 (checklist)

1. **建目录**: `plugins/<name>/` —— 目录名即插件名 (小写、唯一、
   匹配 `^[A-Za-z0-9_.\-]+$` 且非 `.`/`..`, 与配置面闸 1 同纪律)。
2. **写 `plugin.json`**: 四字段写全 (`name` == 目录名 / `config` 默认值 /
   `depends` / `start`), 仅 JSON。
3. **写 `start.sh`**: 以 `sh` 语义编写 (无需可执行位), 惯用
   `exec python3 -m <pkg>`; 自身实现放同目录包内 (PYTHONPATH 已含
   plugins 根)。需要进程内韧性的自己做 (notify: 5s 业务重启循环)。
4. **定 config 默认值**: 键即 schema —— 值类型即控件类型
   (bool/int/float/str); 值域钳制写进插件读取侧; 复合值 (object/array/
   null) 前端只读、PUT 拒绝, 谨慎使用。
5. **登记 `enabled.json`**: 把 `<name>` 加进数组 (顺序 = 启动顺序; 有依赖
   则依赖排前)。亦可在**控制台设置页插件区点「启用」**(PLUGIN-UI:
   `PUT /api/plugins/<name>/enabled`, 原子写回同一 `enabled.json`, 成功
   响应携带写后全量投影) —— UI 启用 = 追加队尾, 有依赖时依赖须先启用
   (顺序语义不变; loader 对未就绪依赖下次启动跳过并留痕, 既有降级兜底)。
6. **重启容器**: `docker compose … up -d` (或 k3s 等价操作)。启用/停用
   没有热切换。
7. **验证**: `GET /api/plugins` 投影 —— 新插件应出现在 `plugins[]`
   (`enabled: true`, config 段正确), 不在 `skipped[]`; 容器日志有
   `[plugins] started <name>` 行; 插件输出在
   `${MW_HOME}/logs/plugins/<name>.log`。控制台设置页「插件配置」区应
   渲染出对应卡片。

移除: `rm -rf plugins/<name>/` (清单里的残留名无害 —— loader 跳过+留痕)
→ 重启。停用: 从 `enabled.json` 删名 → 重启。增删插件本身**没有管理 UI**
(目录操作即管理)。

## 9. 已知缺口与留后 (LOW 观察项, 本卡不修)

如实记录 (k3s 66.1 实机验证 + 后续复核产出的 LOW 观察项, 均不阻塞使用):

1. **写回产 0600 权限**: `mkstemp` 建临时文件的权限是 0600, `os.replace`
   发布后 `plugin.json` 变为 0600 —— 宿主侧 ops 用户 (非容器进程属主)
   可能不可读。影响: 宿主侧手工查看/编辑刚被 console 写过的文件受阻。
2. **写回丢 POSIX 尾换行**: 写回用 `json.dumps(...)` 直写, 末尾无 `\n` ——
   保存过的 `plugin.json` 失去 POSIX 尾换行 (纯观感/diff 卫生问题)。
3. **动态 schema 字段无中文标签映射**: 插件配置键在 UI 直接呈现原始键名
   (设计如此 —— 数据不是文案, 平台零语义识别); zh-cn 用户看到的是英文
   键名。若未来要中文标签, 归插件侧 i18n 方案, 不归平台。

以上均为 LOW 观察项, 本卡 (dev-guide) 只记录不修复; 修复需另立卡。

## 10. 测试与守护钩子

- **部署挂载守护**: `tests/test_plugin_deploy_mounts.py` (3 例) ——
  - D1: compose 含 `./plugins:/opt/mwroot/plugins` 挂载行且**无 `:ro`**
    (rw), 且与 `./mw` 挂载同区;
  - D2: k3s manifest 含 `subPath: plugins` 挂载且**无 `readOnly: true`**,
    且 `01-persistent-volumes.yaml` 的 pv-code/pvc-code accessModes 必须
    `ReadWriteOnce`、不得回退 `ReadOnlyMany`;
  - D3: worker compose **不挂** plugins (越界防护)。
  任何回退到只读的改动都会让套件红 —— 这是 §5.3 「挂载回退 ro ⇒ 保存
  500」的防回归网。
- **插件相关测试怎么跑**: repo 根下
  `python3 -m pytest tests/test_plugin_deploy_mounts.py` (部署守护) 及
  `tests/` 内其余插件/console 配置面相关用例; 完整回归 `python3 -m pytest tests/`。
- loader 的隔离测试注入点: env `MW_PLUGINS_DIR` 指向临时目录, 即可在
  不碰真 `plugins/` 的情况下测 loader/配置面行为。

---

*本文档由 dev-guide 卡 (t_efb07144) 编写; 规范文本以实交代码为准逐条核对,
核对基准 repo main@181e061。修改插件系统行为前, 先改 design.md §12 与
PLUGIN-ARCH.md, 再同步本文档。*
