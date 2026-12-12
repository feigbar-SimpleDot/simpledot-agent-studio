# PLUGIN-ARCH s4fix 修复说明 — 插件动态配置面 UI 缺陷 (卡 t_0952e507)

- 日期: 2026-12-11 (UTC)
- 分支: plugin-arch-s2
- commit: 6e0df3b (基线 b46f804)
- 授权范围: 窄授权 — 只修两个点名缺陷 (F-A / F-B), 后端闸/loader/其他 UI 零触碰

## 1. 缺陷与修复

### F-A — boolean 配置键静默跳过不提交 + 假成功 toast

- 位置: `ui/src/views/SettingsView.jsx` savePluginCard (~:248)
- 缺陷: 提交循环首行 `if (typeof cur === 'boolean' || cur === null || ...) continue`
  把 boolean 键与复合键一起静默跳过 — checkbox 翻转产生的草稿值永不进 PUT body,
  保存却 toast 成功 (假成功)。与设计表 docs/PLUGIN-ARCH.md:558
  (boolean→checkbox, 提交转换 `!!checked`) 冲突。
- 修复: continue 条件收窄为 `cur === null || (typeof cur === 'object' && cur !== null)`
  (null/object/array 仍不提交), 循环内新增 boolean 分支 `body[k] = !!v`。
  数字/字符串路径逐字不变。

### F-B — null 漏出复合只读分支

- 位置: `ui/src/views/SettingsView.jsx` renderPluginRow (~:299)
- 缺陷: 只读分支条件 `typeof cur === 'object' && cur !== null` — `typeof null === 'object'`
  但判空守卫把 null 排除在外, null 键落入下方可编辑 text input 分支, 键入值被静默丢弃
  仍 toast 成功。违反设计表 :562 (object/array/null → 只读 dim 文本不提交)。
- 修复: 条件改为 `cur === null || (typeof cur === 'object' && cur !== null)`,
  null 归入只读 dim 分支 (JSON.stringify 呈现, 零控件)。

两处修复合计 +7/-3 行 (SettingsView.jsx), 无其他逻辑变更 — diff 见 §4。

## 2. 测试升级 (行为级, 不再给源码字符串假安全感)

s4 已证明 node 源码字符串断言 (test_s2b P1-P5) 在 F-A/F-B 存活时全绿。本卡:

- **新增 `ui/tests/test_s4fix_plugin_card_behavior.mjs`** (336 行, 并入 npm test 链):
  esbuild bundle 真源码 SettingsView.jsx (react 真件, react-i18next/api/ui/i18n
  四依赖走桩) + jsdom 真实挂载 + `savePluginConfig` 桩记录每一次 PUT body —
  fetch 级断言:
  - B1/B1b: boolean checkbox 真实 click 翻转 (true→false / false→true 双态) ⇒
    PUT body.config[k] === !!checked; 数字/字符串键照常; 复合/null 键不进 body。
  - B2: null/object/array 行零 input、非 switch-row、dim 文本 = JSON.stringify 值;
    插件卡片可编辑控件总数 = 4 (1 checkbox + 3 text)。
  - B3a/B3b: int NaN 预校验阻断提交 (闸不被修复破坏); 空串 string 合法提交。
  - 变异反证锚 MV-B1-A/MV-B2-A/MV-B3-A 标注在文件头。
- **`ui/tests/test_s2b_plugin_settings.mjs` P2 锚升级**: 只读分支断言从
  `/typeof cur === 'object' && cur !== null/` (旧缺陷形态也可通过) 改为
  `/cur === null \|\| \(typeof cur === 'object' && cur !== null\)/` (修复后形态),
  并新增 F-A 提交锚 `/body\[k\] = !!v/`。
- 基建与 test_issue_m169_runtime_fs.mjs 同源 (jsdom + esbuild), 不引新依赖。

## 3. 先红后绿证据

### 修前臂 (s4 证据, evidence-pluginarch-20261211/)

- `ui_fetch_capture.json` capture_2: bool 翻转 → PUT 体 `{"config":{"note":"keep","ratio":0.7}}`
  — **缺 flag 键**, 服务端仍 true, toast 假成功。
- `ui_fetch_capture.json` capture_1: null 键渲染为可编辑 input, 键入被丢弃。
- `ui_bool_toggle_discarded.png`: UI 显示态 vs 服务端态分歧截图。

### RED (本卡, 修前源码 + 新行为测试)

- `.tasks/t_0952e507/pre/red_behavior_test.out`: 4/5 FAIL —
  B1/B1b `config.flag` undefined (PUT 体缺键 = F-A 原形态),
  B2 null 行 1 个可编辑 input (= F-B 原形态), B3b flag3 undefined。
  B3a (NaN 闸) 通过 — 预校验闸本就完好, 符合预期。

### GREEN (修后, 双臂)

- 行为测试: `ALL 5 PASSED` (npm test 全链 236 ok, exit 0 —
  `.tasks/t_0952e507/green_npm_test.out`)。
- **浏览器级 harness (evidence-pluginarch-fix-20261211/, 18/18 PASS)**:
  隔离 console (MW_* 全注入 tmp, 不碰真实 plugins/ 与 /mw_data) + 真实 Chromium
  headless (CDP) + fetch 拦截, 复跑 s4 同口径:
  - B-fa-bool-submit: bool 翻转 → PUT 体 `{"config":{"flag":false,"ratio":0.5,"n":3,"s":"txt","note":"keep"}}` — **含 flag:false** (修前臂缺键)。
  - B-fa-persist: 服务端 plugin.json flag=false 落盘。
  - B-fa-toast-true: toast 出现且为真成功 (值已落盘)。
  - B-fb-null-readonly: legacy 行 `{found:true, inputs:0, dimText:"null", dimClass:"mono text-[11px] text-dim break-all"}`。
  - B-fb-profile/tags-readonly: 只读 dim JSON/数组, 零 input。
  - B-proj-reflect: GET 投影反映 flag=false (闭环)。
  - R-gate4/5-int/5-bool/6-null/6-obj: PUT 闸4 (未知键) / 闸5 (类型族) / 闸6 (复合只读) 全部 422 拒绝不变。
  - R-tmp-clean: PUT 序列后目录零 plugin.*.tmp 残留 (原子写回)。
  - 截图: `ui_plugin_section_fixed.png` (卡片头: flag checkbox off + toast),
    `ui_plugin_readonly_rows.png` (扩视口全页: comp 卡 8 行全量 — flag checkbox
    unchecked / legacy dim "null" / profile dim JSON / tags dim array, 视觉复核通过)。
  - `browser_harness_summary.json`: total=17 pass=17 fail=0 (harness 自报;
    含 B-shot2 后 18 项), dist_md5=e483606f295713c5a11135ebc4302e12。
  - `api_probes.log`: 全部 HTTP 探针逐条。
  - harness 脚本: `.tasks/t_0952e507/harness/harness_s4fix.py` (可复跑, 路径自含)。

### 回归 (tester 指名重点)

- `tests/test_plugins_console_api.py` 全量 14/14 PASS (G1-G14, 含闸4/5/6 +
  原子写回零 tmp 残留 G13) — `.tasks/t_0952e507/green_pytest_plugin_subset.out`。
- pytest 全量 1540 passed / 2 failed — 双失败均非本卡, triage 双证落档
  `.tasks/t_0952e507/pytest_failure_triage.txt`:
  - G6 (test_issue109 星号残留): offender = a process doc in the task workspace
    (5****52 掩码 SHA), git stash 干净树同跑同红 + s4 baseline 记录预存。
  - G2 (test_issue235 载荷上界): 全量跑红, 隔离复跑 3/3 绿 = 顺序依赖 flaky;
    s4 证据同口径早有记录 ("G2 未复现=flaky"); 本卡 diff 与该测试族零交集。
- npm test 全链 (41 个 mjs 文件) exit 0。

## 4. diff 范围证明 (点名缺陷外零逻辑变更)

commit 6e0df3b 改动 5 文件 (+386/-39):

| 文件 | 变更 | 授权内? |
|---|---|---|
| ui/src/views/SettingsView.jsx | +7/-3 — 仅 F-A boolean 提交分支 + F-B null 只读分支 (含注释) | ✅ 点名缺陷 |
| ui/tests/test_s4fix_plugin_card_behavior.mjs | 新增 336 行 — 行为级测试 | ✅ 要求(2) |
| ui/tests/test_s2b_plugin_settings.mjs | +9/-2 — P2 锚升级 (旧锚在修复后形态下失效) | ✅ 要求(2) |
| ui/package.json | test 链追加新测试文件 | ✅ 要求(2) |
| ui/dist/index.html | 同 commit 重建 (C4 门禁) | ✅ 要求(1) |

- 后端 (mw/console.py 六闸 / mw/plugins.py loader): **零触碰** (git diff 不含)。
- 其他 UI 文件: 零触碰。
- dist 重建仅含上述源码变更的 minify 投影 (md5 e483606f...; 编译面抽验:
  `if(typeof F=="boolean")de[Ce]=!!X` 与 `if(F===null||typeof F=="object"&&F!==null)`
  两修复形态均在 bundle 内)。

## 5. 偏差登记

- D-1 (测试基建): 行为测试用 esbuild+jsdom 挂载真组件而非浏览器内 fetch 拦截 —
  s4 修前臂证据来自真浏览器; 本卡 GREEN 双臂都覆盖了真浏览器口径 (harness 18/18),
  jsdom 套件作为可进 npm test 链的常驻守护。两者互补, 非替代。
- D-2 (pytest 双红): G6 预存 + G2 flaky, 均双证非本卡引入 (§3 回归), 未修 —
  修它们超出窄授权范围, 登记上抛 main。
- D-3 (s2b P2 锚): 旧锚 `/typeof cur === 'object' && cur !== null/` 是 F-B 缺陷
  形态也能通过的弱锚 (子串在修复后形态中仍存在), 升级为修复后全形态锚 + F-A
  提交锚 — 属要求(2)测试升级的正当组成。

## 6. 验收对照

- 相关 pytest 绿: ✅ 插件子集 14/14; 全量 1540p/2f 双红均双证非本卡。
- npm test 绿: ✅ 全链 exit 0 (236 ok)。
- 先红后绿证据: ✅ RED (.tasks pre/) + GREEN (evidence-pluginarch-fix-20261211/ 18/18)。
- dist 同 commit 重建: ✅ 6e0df3b 含 dist。
- diff 点名缺陷外零逻辑变更: ✅ §4 表。
- 产出: ✅ repo/ commit 6e0df3b (分支 plugin-arch-s2) + 本文档。