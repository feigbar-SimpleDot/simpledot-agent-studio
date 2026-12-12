# mw/console_files.py — 文件浏览 API (issue #46 只读面 + issue #158 写面)
#
# 提供 GET /api/fs/list 与 GET /api/fs/file 两个端点的纯函数实现:
#   - api_fs_list(project, path): 单层目录 + 排序 + 截断1000 + size/mtime/link 元数据
#   - api_fs_file(project, path, mode): 流式回源 (64KB chunk) + 按 mode 出响应头
#   - handle_fs_get(handler, p, qs): 路由分发 + 错误码映射
# issue #158 追加写面 (上传/删除, 全部复用 _fs_resolve 五层链, 零旁路):
#   - api_fs_upload(payload): base64 上传 (双次 _fs_resolve + O_EXCL 落盘)
#   - api_fs_delete(payload): 硬删文件 (服务端 confirm 闸门 + 只允许删文件)
#   - handle_fs_post(handler, p, payload, body_bytes): 写面路由分发 + 错误码映射
#
# 安全核心 _fs_resolve 五层链 (§3.2):
#   1. project 形状 (FS_PROJECT_RE)
#   2. rel 语法 (\x00 / \\ / 超长 / / 开头 / .. 子串)
#   3. normpath 锚本项目
#   4. realpath 锚 symlink 逃逸
#   5. symlink 终判 (OQ-3, 一律 403)
#
# 设计依据: docs/ARCH-FILEBROWSER.md §3 (issue #46, s3-arch)
# 不变量 (s5 必查):
#   - _fs_resolve 是 /api/fs/* 唯一取路径入口
#   - 它永不返回 WS_PROJECTS 根或兄弟项目路径下的位置
#   - 错误响应不回显 str(e)、绝对路径、请求 URL (AC-G2/F1)
import os
import re
import json
import html
import urllib.parse as urlparse_mod

# 与 mw/console.py 同源 env: 由 console.py do_GET lazy-import 本模块,
# 本模块顶层不 import console(避循环); 常量复制读取同一 env,
# 并在 tests/test_fs_api.py 断言两模块 WS_PROJECTS 相等, 防漂移。
# 注意: 运行时由 console.py Handler 类实例调用, 可直接用 handler._write_all。
WS_ROOT = os.environ.get("MW_ALLOWED_WS_PREFIX", "/share_workspace")
WS_PROJECTS = os.path.join(WS_ROOT, "projects")

# project 名正则: 比 console.WS_NAME_RE 宽 (允许 . 与 _, 但不含 .. 子串),
# 路径安全链 2/3/4/5 兜底足够拦截。
FS_PROJECT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
LIST_LIMIT = 1000          # R1.4 截断
MAX_REL_BYTES = 4096       # 路径长度护栏
CHUNK = 65536              # 64KB 流式读块

# 扩展名/类型单一口径表 (前后端各持一份, 必须逐行一致)。
# 与 kinds.js 的 KNOWN_EXTS + extOf 完全对齐。
# 文件类型 = (content_type, mode=embed 下加 sandbox 吗?, mode=open 的 CSP)
# 仅按 ext 区分; "目录"与"未知扩展名"在调用侧处理。
TEXT_EXT = {".md", ".markdown", ".txt", ".log", ".json", ".yaml", ".yml",
            ".csv", ".py", ".js", ".jsx", ".sh", ".ini", ".toml"}
HTML_EXT = {".html", ".htm"}
PDF_EXT = {".pdf"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
# svg 不在预览白名单 (ADR-4), 走兜底卡, open/download 仍可用。

# 默认扩展名 → MIME (text 类统一 text/plain;charset=utf-8)
_EXT_TO_CT = {}
for _ext in TEXT_EXT:
    _EXT_TO_CT[_ext] = "text/plain; charset=utf-8"
for _ext in HTML_EXT:
    _EXT_TO_CT[_ext] = "text/html; charset=utf-8"
_EXT_TO_CT[".pdf"] = "application/pdf"
for _ext in IMAGE_EXT:
    _EXT_TO_CT[_ext] = f"image/{'jpeg' if _ext in ('.jpg', '.jpeg') else _ext[1:]}"


class FsPathError(Exception):
    """fs 接口统一错误: code=HTTP 状态, msg=固定英文短消息 (不回显 e)。"""

    def __init__(self, code: int, msg: str):
        self.code, self.msg = code, msg
        super().__init__(msg)


def _is_text(ext: str) -> bool:
    return ext in TEXT_EXT


def _is_html(ext: str) -> bool:
    return ext in HTML_EXT


def _is_pdf(ext: str) -> bool:
    return ext in PDF_EXT


def _is_image(ext: str) -> bool:
    return ext in IMAGE_EXT


def _content_type_for(ext: str) -> str:
    return _EXT_TO_CT.get(ext, "application/octet-stream")


def _decode_rel(raw: str) -> str:
    """ARCH §3.2: 输入已是 URL-percent-decoded 一次 (parse_qs 已做)。
    这里保持原样透传, 不二次解码 — 双重编码变体 (如 ..%252f → 解码后 .. → 拒)
    由层 2-5 (子串检查 + normpath/realpath + islink) 兜底拦截。
    历史注: 旧版本曾再 unquote 一次, 会把合法含字面 %20 / %2e 的文件名误解码, 故修正。
    """
    if raw is None:
        return ""
    return raw


def _check_project(project: str) -> str:
    """层 1: project 形状白名单。失败 → 403。"""
    if not isinstance(project, str) or not FS_PROJECT_RE.match(project):
        raise FsPathError(403, "forbidden")
    return project


def _check_rel_syntax(rel: str) -> str:
    """层 2: rel 语法校验 (空字节/反斜杠/超长// 开头//.. 子串 → 拒)。
    返回归一化后 (decode) 的 rel; normpath 收敛空段、./ 等冗余。
    """
    if not isinstance(rel, str):
        raise FsPathError(400, "bad request")
    raw_bytes = rel.encode("utf-8", errors="replace")
    if len(raw_bytes) > MAX_REL_BYTES:
        raise FsPathError(400, "bad request")
    if "\x00" in rel or "\\" in rel:
        raise FsPathError(400, "bad request")
    if rel.startswith("/"):
        raise FsPathError(403, "forbidden")
    # 任一路径段含 ".." 子串 (宁拦错文件名, 不让编码变体钻空)。
    for seg in rel.split("/"):
        if ".." in seg:
            raise FsPathError(400, "bad request")
    return rel


def _fs_resolve(project: str, rel: str) -> str:
    """五层安全解析链 (§3.2)。
    输入 project + rel (URL-percent-decoded); 返回 abs 路径 (normpath, 非 realpath);
    失败抛 FsPathError。
    调用方拿到此 abs 后, 自己再 os.path.isdir / isfile / iterdir 做后续动作。
    """
    project = _check_project(project)
    rel = _check_rel_syntax(rel)
    # 空 rel = 项目根
    if rel == "":
        rel = "."

    P_root = os.path.normpath(os.path.join(WS_PROJECTS, project))
    # 层 3: normpath 锚本项目
    norm = os.path.normpath(os.path.join(P_root, rel))
    if norm != P_root and not norm.startswith(P_root + os.sep):
        raise FsPathError(403, "forbidden")
    # 层 4: realpath 锚 symlink 逃逸 (含中间段)
    rp = os.path.realpath(norm)
    rp_root = os.path.realpath(P_root)
    if rp != rp_root and not rp.startswith(rp_root + os.sep):
        raise FsPathError(403, "forbidden")
    # 层 5: symlink 终判 (OQ-3: 一律 403)
    if os.path.islink(norm):
        raise FsPathError(403, "forbidden")
    # 存在性: 不存在 → 404 (list/file 都查)
    if not os.path.exists(norm):
        raise FsPathError(404, "not found")
    return norm


def _ext_of(name: str) -> str:
    if not isinstance(name, str):
        return ""
    i = name.rfind(".")
    if i <= 0:
        return ""
    return name[i:].lower()


def api_fs_list(project: str, path: str = "") -> dict:
    """GET /api/fs/list?project=<p>&path=<rel>

    返回: {project, path, items[], truncated, total}
    排序: 目录在前、文件在后, 各按 name 字典序 (Python 码点序)。
    截断: 过滤后 >1000 → 取前 1000, truncated:true, total: 全量过滤后数。
    """
    norm = _fs_resolve(project, path)
    if not os.path.isdir(norm):
        raise FsPathError(400, "bad request")

    rel_norm = ""
    if path:
        # 归一化的 rel 用于响应 (展示用, 不回显绝对路径)
        try:
            rel_norm = os.path.relpath(norm,
                                       os.path.normpath(
                                           os.path.join(WS_PROJECTS, project)))
            if rel_norm == ".":
                rel_norm = ""
        except ValueError:
            rel_norm = path

    raw_items = []
    try:
        it = os.scandir(norm)
    except OSError:
        raise FsPathError(500, "internal error")
    for entry in it:
        try:
            name = entry.name
            if name.startswith("."):
                continue
            is_dir = entry.is_dir(follow_symlinks=False)
            is_link = entry.is_symlink()
            # lstat 元数据: link 不取 stat (follow_symlinks=False 已拒绝 symlink 进入,
            # 这里 list 仍允许 symlink 显示但记 link=true)
            st = entry.stat(follow_symlinks=False)
            raw_items.append({
                "name": name,
                "dir": bool(is_dir and not is_link),  # symlink 目录算 link, 不算 dir
                "size": st.st_size,
                "mtime": int(st.st_mtime),
                "link": bool(is_link),
            })
        except OSError:
            continue

    raw_items.sort(key=lambda x: (not x["dir"], x["name"]))
    total = len(raw_items)
    items = raw_items[:LIST_LIMIT]
    return {
        "project": project,
        "path": rel_norm,
        "items": items,
        "truncated": total > LIST_LIMIT,
        "total": total,
    }


def _parse_qs_list(qs) -> str:
    """从 parse_qs 字典里取 path 字符串 (单值)。"""
    if not qs:
        return ""
    v = qs.get("path", [""])
    if isinstance(v, list):
        return v[0] if v else ""
    return v


def _parse_qs_get(qs, key: str, default: str = "") -> str:
    if not qs:
        return default
    v = qs.get(key, [default])
    if isinstance(v, list):
        return v[0] if v else default
    return v


def _send_headers(handler, code: int, headers: dict, body: bytes) -> None:
    """统一写响应头 + body (do_GET 已 send_header Cache-Control 等通用头, 这里扩写)。"""
    handler.send_response(code)
    for k, v in headers.items():
        handler.send_header(k, v)
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    if body:
        # issue #62 A-4: 复用 console.Handler._write_all 单点真源 (懒导入避循环,
        # 调用时 mw.console 必已加载); wbufsize=0 短写纪律与 console 侧一致。
        from .console import Handler
        Handler._write_all(handler.wfile, body)


def _csp_for_open_html() -> str:
    """open 模式 html: 强制 sandbox CSP, 禁脚本禁外链 (ADR-4)。"""
    return "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"


# issue #122: open 模式 .md 服务端渲染的大小上限 (超限回退 text/plain 流式,
# 防大文件读入内存 OOM; 降级口径在 FIX-NOTES-122 文档化)。
MD_OPEN_MAX_BYTES = 1024 * 1024  # 1 MiB

# issue #122: 渲染页最小骨架。内联 <style> 是 index.css .md-body 规则的精简移植
# (标题/列表/代码块/表格 + overflow-wrap:anywhere 四形态换行红线),
# 无外链资源、无 <script> —— 与 sandbox CSP (无 allow-scripts) 自洽。
# 用 .replace 占位, 不用 str.format (CSS 花括号会炸 format)。
_MD_PAGE_TMPL = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root { color-scheme: light dark; }
body { margin:0; padding:24px 28px; background:#fff; color:#1a1a1a;
       font:14px/1.6 -apple-system,"Segoe UI","PingFang SC","Noto Sans CJK SC",sans-serif; }
@media (prefers-color-scheme: dark) { body { background:#111318; color:#e5e7eb; } }
.md { max-width: 860px; overflow-wrap: anywhere; }
.md > *:first-child { margin-top: 0; }
.md h1,.md h2,.md h3,.md h4 { font-weight:700; margin:1.2em 0 .5em; line-height:1.3; }
.md h1 { font-size:22px; } .md h2 { font-size:18px; } .md h3 { font-size:16px; }
.md p { margin:.5em 0; }
.md ul,.md ol { padding-left:1.5em; margin:.5em 0; }
.md li { margin:.2em 0; }
.md code { font-family:ui-monospace,Menlo,Consolas,monospace; font-size:12.5px;
          background:rgba(127,127,127,.14); border-radius:4px; padding:1px 5px;
          overflow-wrap:anywhere; }
.md pre { background:rgba(127,127,127,.12); border-radius:10px; padding:12px 14px;
         margin:.6em 0; overflow-x:hidden; white-space:pre-wrap;
         overflow-wrap:anywhere; }
.md pre code { background:none; padding:0; }
.md a { color:#2563eb; overflow-wrap:anywhere; }
.md table { width:100%; border-collapse:collapse; table-layout:fixed; margin:.6em 0;
           font-size:13px; }
.md th,.md td { border:1px solid rgba(127,127,127,.35); padding:6px 10px;
               text-align:left; overflow-wrap:anywhere; }
.md th { background:rgba(127,127,127,.12); font-weight:600; }
.md hr { border:0; border-top:1px solid rgba(127,127,127,.35); margin:1em 0; }
.md blockquote { border-left:2px solid rgba(127,127,127,.5); margin:.6em 0;
                padding-left:12px; color:inherit; opacity:.8; font-style:italic; }
</style></head><body>__BODY__</body></html>"""


def _render_md_open_page(abs_path: str, name: str):
    """issue #122: open 模式 .md → 自包含渲染 HTML bytes; 超限/读败 → None (回退流式)。"""
    try:
        size = os.path.getsize(abs_path)
    except OSError:
        raise FsPathError(404, "not found")
    if size > MD_OPEN_MAX_BYTES:
        return None  # 降级: 走原 text/plain 流式 (文档化, 防 OOM)
    try:
        with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read()
    except OSError:
        return None
    from .md_render import render_markdown_safe
    try:
        # I-1 兜底: 渲染段任何异常 (对抗性输入等) → None 走既有 text/plain
        # 降级路径, 不让异常穿透 handle_fs_get 造成请求 500。
        body = render_markdown_safe(raw)
    except Exception:
        return None
    # issue#127 S-4: 单趟替换, 封死双向二次污染。
    #
    # 改前是链式 .replace(__TITLE__).replace(__BODY__), 有两个方向的串位:
    #   方向1 (文件名含 "__BODY__"): TITLE 替换把 __BODY__ 带进 <title> 区,
    #        随后的 BODY 替换二次展开 → body 内容注入 <title>。
    #   方向2 (正文含 "__TITLE__"): BODY 替换把 __TITLE__ 带进正文区,
    #        随后的 TITLE 替换二次展开 → 文件名注入正文。
    # 单纯调换顺序只能封死方向1 —— 正文是任意内容, 不可假设。
    #
    # re.sub 回调单趟从左到右扫模板, 命中占位符即替换为对应值, 且
    # **替换进去的值不再被扫描** ⇒ 两个方向同时封死。返回值走 lambda
    # (而非字符串模板) 天然规避 \g 等反斜杠序列的转义问题。
    _replacements = {
        "__TITLE__": html.escape(name, quote=True),
        "__BODY__": body,
    }
    page = re.sub(r"__TITLE__|__BODY__",
                  lambda m: _replacements[m.group(0)], _MD_PAGE_TMPL)
    return page.encode("utf-8")


def _csp_for_open_pdf() -> str:
    return "default-src 'none'; sandbox"


def _csp_for_open_svg() -> str:
    return "default-src 'none'; sandbox"


def _stream_file(handler, abs_path: str, mode: str) -> None:
    """mode=embed|open|download 的响应头 + 流式回源 (§3.4 矩阵)。"""
    name = os.path.basename(abs_path) or "file"
    ext = _ext_of(name)
    ct = _content_type_for(ext)
    is_html = _is_html(ext)
    is_pdf = _is_pdf(ext)
    is_image = _is_image(ext)
    is_text = _is_text(ext)
    # disposition
    disposition = "attachment" if mode == "download" else "inline"
    # RFC 5987 filename* (UTF-8'' + quote)
    fname_ascii = "".join(c if (ord(c) < 128 and c.isalnum() or c in ".-_") else "_"
                          for c in name) or "file"
    fname_star = urlparse_mod.quote(name, safe="")
    headers = {
        "Content-Type": ct,
        "Content-Disposition":
            f'{disposition}; filename="{fname_ascii}"; '
            f"filename*=UTF-8''{fname_star}",
        "X-Content-Type-Options": "nosniff",
    }
    # 决定是否带 CSP: 仅 open 模式带 (embed 模式靠 iframe sandbox 隔离, 不带 CSP)
    if mode == "open":
        if is_html:
            headers["Content-Security-Policy"] = _csp_for_open_html()
        elif is_pdf:
            headers["Content-Security-Policy"] = _csp_for_open_pdf()
        elif ext == ".svg":
            headers["Content-Type"] = "image/svg+xml"
            headers["Content-Security-Policy"] = _csp_for_open_svg()
        elif is_image:
            headers["Content-Security-Policy"] = "sandbox"

    # issue #122: open 模式 .md → 服务端渲染 HTML (escape-first, 见 md_render.py)。
    # 1 MiB 超限 / 读败 → 回退下方 text/plain 流式 (降级口径文档化)。
    # embed/download 路径零改动; 其余 text 类 open 行为零改动 (§2.3)。
    if mode == "open" and ext in (".md", ".markdown"):
        page = _render_md_open_page(abs_path, name)
        if page is not None:
            _send_headers(handler, 200, {
                "Content-Type": "text/html; charset=utf-8",
                "Content-Disposition":
                    f'inline; filename="{fname_ascii}"; '
                    f"filename*=UTF-8''{fname_star}",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": _csp_for_open_html(),
            }, page)
            return

    try:
        size = os.path.getsize(abs_path)
    except OSError:
        raise FsPathError(404, "not found")

    handler.send_response(200)
    for k, v in headers.items():
        handler.send_header(k, v)
    handler.send_header("Content-Length", str(size))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    try:
        # issue #62/64 A-4 → P-2: Apple container 代理截断适配; chunk 本身 64 KB
        # → 实际走 _write_paced 直通, 但为 fs/file 整文件一次性写出面与纪律统一,
        # 改调用即可, 行为不变; 流中断兜底原样保留。
        from .console import Handler
        with open(abs_path, "rb") as f:
            while True:
                chunk = f.read(CHUNK)
                if not chunk:
                    break
                Handler._write_paced(handler.wfile, chunk)
    except (BrokenPipeError, ConnectionResetError):
        # 流中断: 客户端已走, 静默吞 (R-2)
        return
    except OSError:
        # 读取中途失败: 已发 200, 仅断流, 不抛 5xx (避免重复 send_response)
        return


def handle_fs_get(handler, path: str, qs) -> None:
    """console.py do_GET 唯一调用入口: 路由分发 + 错误码映射。"""
    try:
        if path == "/api/fs/list":
            project = _parse_qs_get(qs, "project", "")
            rel_raw = _parse_qs_list(qs)
            rel = _decode_rel(rel_raw)
            data = api_fs_list(project, rel)
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            _send_headers(handler, 200,
                          {"Content-Type": "application/json; charset=utf-8"},
                          body)
            return
        if path == "/api/fs/file":
            project = _parse_qs_get(qs, "project", "")
            rel_raw = _parse_qs_list(qs)
            rel = _decode_rel(rel_raw)
            mode = _parse_qs_get(qs, "mode", "embed")
            if mode not in ("embed", "open", "download"):
                mode = "embed"  # 宽松: 拼错不炸 400
            norm = _fs_resolve(project, rel)
            if not os.path.isfile(norm):
                # file 命中目录 → 400 (list 命中文件也是 400, 对称)
                raise FsPathError(400, "bad request")
            _stream_file(handler, norm, mode)
            return
        # 路径 /api/fs/<other> → 404
        handler.send_response(404)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        # issue #62/64: 统一使用 pacing 循环写全(Apple container 代理截断适配)
        handler._write_paced(handler.wfile, b'{"error":"not found"}')
    except FsPathError as e:
        body = json.dumps({"error": e.msg}, ensure_ascii=False).encode("utf-8")
        try:
            handler.send_response(e.code)
            handler.send_header("Content-Type",
                                "application/json; charset=utf-8")
            handler.send_header("Content-Length", str(len(body)))
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()
            # issue #62/64: 统一使用 pacing 循环写全
            handler._write_paced(handler.wfile, body)
        except (BrokenPipeError, ConnectionResetError):
            return


# ══════════════════════════════════════════════════════════════════
# issue #158: 写面 (上传 / 删除)
#
# ★ 红线 (PLAN-L §2.1): 目标路径**必须且只能**经 `_fs_resolve` 五层链取得,
#   本段零新增取路径通道 —— 所有落盘/删除目标都由 _fs_resolve 锚定后才使用;
#   本段零新增项目根常量拼接 (grep 命中数与只读面基线一致)。
# ★ 错误响应零回显 (AC-G2/F1 口径): FsPathError.msg 一律固定英文短语。
# ★ 传输: base64 JSON (与 /api/upload 惯例对齐, 不引入 multipart)。
# ══════════════════════════════════════════════════════════════════

# 与 mw/console.py 的 UPLOAD_MAX_BYTES 刻意等值 (同 WS_* 根常量的"复制读取
# + 测试防漂移"模式, 见本文件头部注释); 防漂移断言在
# tests/test_issue158_fs_write.py T-158-K (MV-158-J 的牙齿)。
FS_UPLOAD_MAX_BYTES = 200 * 1024 * 1024   # 解码后原始文件上限 (200MB, 对齐 /api/upload)
FS_UPLOAD_MAX_BODY = 272 * 1024 * 1024    # 请求体原始字节上限 (base64(200MiB)≈266.67MiB + JSON 包装余量)
FS_NAME_MAX_LEN = 200                    # 消毒后文件名长度上限 (防 ENAMETOOLONG)


def _sanitize_fs_name(name: str) -> str:
    """文件名消毒 (PLAN §2.6, 沿用 api_upload 口径):
    非 [A-Za-z0-9_.-] 一律替换为 _ (天然剥掉路径分隔符), 剥前后 ._- (不产生
    隐藏文件), 超长截断 200, 空名兜底 "file"。
    ★ 消毒后仍含 ".." 子串的名字 (如 "a..b") **不静默改名** —— 交由
      _fs_resolve 第 2 层以 400 拒绝, 这是方案明文的正确行为。
    """
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name)).strip("._-")
    if len(safe) > FS_NAME_MAX_LEN:
        safe = safe[:FS_NAME_MAX_LEN]
    return safe or "file"


def _decode_upload_b64(data_url: str) -> bytes:
    """剥 data URL 前缀后解码 base64 (与 api_upload 同逻辑); 非法输入 → 400。"""
    import base64
    if not data_url:
        raise FsPathError(400, "missing data")
    if data_url.startswith("data:") and "," in data_url[:128]:
        b64 = data_url.split(",", 1)[1]
    else:
        b64 = data_url
    try:
        return base64.b64decode(b64)
    except Exception:
        raise FsPathError(400, "bad base64")


def _rel_out(path: str, extra: str = "") -> str:
    """响应用 rel 归一化 (纯字符串运算, 不触碰项目根常量, 零回显)。"""
    rel = f"{path}/{extra}" if path else extra
    rel = os.path.normpath(rel) if rel else ""
    return "" if rel == "." else rel


def api_fs_upload(project: str, path: str, name: str, raw: bytes) -> dict:
    """POST /api/fs/upload 纯函数面: 上传文件到锚定目录内。

    安全链 (PLAN §2.1/§2.3, 每一步取路径都经 _fs_resolve, 零旁路):
      ① 体积闸 (解码后 ≤ FS_UPLOAD_MAX_BYTES, 超限 413, 先于任何路径运算)
      ② 目标目录 _fs_resolve (五层链; 目录必须存在)
      ③ 文件名消毒 _sanitize_fs_name
      ④ 最终路径再过一次 _fs_resolve —— ★ 双查是硬要求: 只查目录不查最终
         路径 = 可穿越缺口 (MV-158-B 的牙齿)。_fs_resolve 的五层校验全部
         先于存在性检查执行, 故 404 = "五层全过、仅文件尚不存在" = 可安全
         落盘; 正常返回 = 目标已存在 → 409 拒绝 (同名不覆盖, REQ §2.3)。
      ⑤ O_EXCL ('xb') 原子独占落盘 —— TOCTOU 窗口被撞上也绝不覆盖已有文件
    """
    # ① 体积闸
    if len(raw) > FS_UPLOAD_MAX_BYTES:
        raise FsPathError(413, "file too large")
    # ② 目标目录经五层链
    dir_abs = _fs_resolve(project, path)
    if not os.path.isdir(dir_abs):
        raise FsPathError(400, "bad request")
    # ③ 文件名消毒
    safe = _sanitize_fs_name(name)
    # ④ 最终路径复核 (第二次 _fs_resolve)
    target_rel = _rel_out(path, safe)
    try:
        _fs_resolve(project, target_rel)
        # 正常返回 = 目标已存在 (文件或目录) → 拒绝, 永不覆盖
        raise FsPathError(409, "conflict")
    except FsPathError as e:
        if e.code != 404:
            raise  # 400/403 = 五层链拦截, 原样上抛
        # 404 = 五层链全过、目标不存在 → 可落盘。dir_abs 已锚定 + safe 为
        # 单段消毒名 (无分隔符), join 结果必在项目内 (与 _fs_resolve 的
        # normpath 结果同值; 安全判定已由 ④ 完成, 此处仅物化路径)。
        target = os.path.normpath(os.path.join(dir_abs, safe))
    # ⑤ O_EXCL 独占落盘 (TOCTOU 兜底: 并发同名也绝不覆盖)
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        raise FsPathError(409, "conflict")
    except OSError:
        raise FsPathError(500, "internal error")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
    except OSError:
        # 写失败: 清掉半成品, 不留残留文件 (T-158-E 断言无残留)
        try:
            os.unlink(target)
        except OSError:
            pass
        raise FsPathError(500, "internal error")
    return {"ok": True, "name": safe, "path": target_rel, "size": len(raw)}


def api_fs_delete(project: str, path: str, confirm) -> dict:
    """POST /api/fs/delete 纯函数面: 硬删单个文件 (PLAN §2.4/§2.5)。

    安全链:
      ① 服务端独立二次确认: confirm 必须**严格布尔真** (is True)。缺失 /
         false / "true" 字符串一律 400 —— 防绕过 UI 直接 curl 误删 (MV-158-D)。
      ② 目标经 _fs_resolve 五层链 (symlink 终判 403 在此生效, MV-158-I)。
      ③ 只允许删文件: isfile 判定, 目录 → 400 (防误删整树, MV-158-E/F)。
      ④ os.unlink 硬删 (裁决: 不实现回收站; 已知边界 = 不可恢复)。
    """
    if confirm is not True:
        raise FsPathError(400, "confirm required")
    target = _fs_resolve(project, path)
    if not os.path.isfile(target):
        raise FsPathError(400, "bad request")
    try:
        os.unlink(target)
    except OSError:
        raise FsPathError(500, "internal error")
    return {"ok": True, "path": _rel_out(path)}


def handle_fs_post(handler, p: str, payload, body_bytes: int = 0) -> None:
    """console.py do_POST 唯一写面入口: 路由分发 + 错误码映射 (与
    handle_fs_get 的只读面结构对称; 错误体只含固定英文短语, 零回显)。"""
    try:
        if p == "/api/fs/upload":
            # 请求体上限在解码前卡 (do_POST 预读无上限, 超大 body 先在此拦)
            if body_bytes > FS_UPLOAD_MAX_BODY:
                raise FsPathError(413, "payload too large")
            if not isinstance(payload, dict):
                raise FsPathError(400, "bad request")
            raw = _decode_upload_b64(str(payload.get("data") or ""))
            # D6 早释 (docs/upload-200mb/PLAN.md §5): 解码成功后释放 payload
            # 里的 base64 大字符串引用, 写盘期省内存, 零语义变化。
            payload["data"] = ""
            data = api_fs_upload(str(payload.get("project") or ""),
                                 str(payload.get("path") or ""),
                                 str(payload.get("name") or ""), raw)
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            _send_headers(handler, 200,
                          {"Content-Type": "application/json; charset=utf-8"},
                          body)
            return
        if p == "/api/fs/delete":
            if not isinstance(payload, dict):
                raise FsPathError(400, "bad request")
            data = api_fs_delete(str(payload.get("project") or ""),
                                 str(payload.get("path") or ""),
                                 payload.get("confirm"))
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            _send_headers(handler, 200,
                          {"Content-Type": "application/json; charset=utf-8"},
                          body)
            return
        # /api/fs/<other> 的 POST → 404 (与只读面兜底形态一致)
        _send_headers(handler, 404,
                      {"Content-Type": "application/json; charset=utf-8"},
                      b'{"error":"not found"}')
    except FsPathError as e:
        body = json.dumps({"error": e.msg}, ensure_ascii=False).encode("utf-8")
        try:
            _send_headers(handler, e.code,
                          {"Content-Type": "application/json; charset=utf-8"},
                          body)
        except (BrokenPipeError, ConnectionResetError):
            return