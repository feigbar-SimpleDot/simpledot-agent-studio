"""编排 (PLAN §1.2): tick 主循环 + run_cycle 单轮数据流。

单线程、无并发重叠(H1): 一轮未完不开下一轮。依赖注入(cfg_loader/sleep/
classifier/composer)便于测试。失败语义:
- 库 busy ⇒ 记日志跳轮, 不计失败退避(C4);
- 判定失败 ⇒ 游标冻结 + 退避, 本轮终止(D6);
- 整理失败 ⇒ 最小通知降级, 游标推进(E5);
- 游标写失败 ⇒ 本轮不推进不通知(宁缺勿错发, PLAN §11)。
"""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass

from . import classifier as classifier_mod
from . import composer as composer_mod
from . import config as config_mod
from . import scanner as scanner_mod
from . import state as state_mod
from .channels import CHANNELS, Notification
from .channels import CATEGORY_LABELS, runtime_logger

TICK_S = 5


@dataclass
class CycleStats:
    scanned: int = 0
    judged: int = 0
    notified: int = 0
    below_gate: int = 0
    failed: int = 0
    skipped: str = ""
    dur_ms: int = 0


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def run_cycle(cfg, *, classifier=None, compose=None, channels=None,
              log=None) -> CycleStats:
    """一轮扫描(PLAN §1.2 步骤 1-4)。classifier/compose 注入点便于测试。"""
    classifier = classifier or classifier_mod.classify
    compose = compose or composer_mod.compose_markdown
    channels = CHANNELS if channels is None else channels
    log = log or runtime_logger()
    stats = CycleStats()
    t0 = time.monotonic()
    db = config_mod.state_db_path()
    state_file = config_mod.state_file_path()

    ep = config_mod.model_endpoint()
    if ep is None:
        stats.skipped = "model endpoint unresolved"
        log.info("[cycle] skip: model endpoint unresolved")
        return stats

    try:
        conn = scanner_mod.open_ro(db)
    except sqlite3.Error as e:
        stats.skipped = f"db busy: {e}"
        log.info("[cycle] skip: db busy/%s", e)
        return stats
    try:
        cursor = state_mod.load_cursor(state_file)
        if cursor is None:
            baseline = state_mod.init_baseline(conn, state_file)
            log.info("[cycle] baseline=%s (首轮不回放)", baseline)
            stats.skipped = "baseline"
            return stats

        try:
            msgs = scanner_mod.fetch_new(conn, cursor, cfg.batch_limit, log=log)
        except sqlite3.Error as e:
            stats.skipped = f"db busy: {e}"
            log.info("[cycle] skip: db busy/%s", e)
            return stats
        stats.scanned = len(msgs)

        backoff = _BACKOFF
        for m in msgs:
            # 3a 判定
            if backoff.blocked():
                log.info("[cycle] backoff active, stop judging this cycle")
                break
            v = classifier(m.content, cfg, ep)
            stats.judged += 1
            if v.error:
                n = backoff.fail()
                stats.failed += 1
                log.info("[judge] msg_id=%s error=%s (backoff n=%s)",
                         m.id, v.error, n)
                break  # 游标冻结, 本轮终止(D6)
            backoff.ok()
            # D-1 修复: 请求已恢复 logprobs ⇒ 命中通常带真实置信度, 低于
            # threshold 走 below_gate(不通知)。conf=0.0 视为无置信信息(端点
            # 容错降级), 仅按 category 判定(非 NONE 即通知)。
            if v.category == "NONE" or (v.confidence > 0.0
                                        and v.confidence < cfg.threshold):
                if v.category == "NONE":
                    log.info("[judge] msg_id=%s NONE conf=%.2f", m.id, v.confidence)
                else:
                    stats.below_gate += 1
                    log.info("[judge] msg_id=%s below_gate conf=%.2f category=%s",
                             m.id, v.confidence, v.category)
                cursor = m.id
                if not _persist(cursor, state_file, stats, log):
                    break  # 游标写失败 ⇒ 不推进不通知(PLAN §11, S-1)
                continue
            log.info("[judge] msg_id=%s category=%s conf=%.2f",
                     m.id, v.category, v.confidence)
            # 3c 整理(判定命中才调 LLM, E1)
            task_ref, _paths = composer_mod.extract_refs(m.content)
            workspace = composer_mod.workspace_for_task(task_ref) or ""
            try:
                ctx = composer_mod.gather_context(m.content, v.category,
                                                  workspace=workspace)
                md = compose(m.content, v, ctx, cfg, ep)
            except Exception as e:
                log.info("[compose] degraded msg_id=%s reason=%s", m.id, e)
                md = composer_mod.minimal_notification(
                    m.content, v, task_ref=task_ref or f"msg:{m.id}",
                    session_id=m.session_id, msg_id=m.id, workspace=workspace)
            # 3d 游标推进并落盘(先落盘再发送, 保证写失败时不通知)
            cursor = m.id
            if not _persist(cursor, state_file, stats, log):
                break  # 游标写失败 ⇒ 不推进不通知(PLAN §11, S-1)
            # 3e 逐渠道发送(单渠道失败不阻断)
            n_obj = Notification(ts=_now_iso(), category=v.category,
                                 task_ref=task_ref or f"msg:{m.id}",
                                 message_id=m.id, markdown=md)
            for ch in channels:
                try:
                    ch.send(n_obj)
                except Exception as e:
                    log.info("[send] channel=%s msg_id=%s failed: %s",
                             getattr(ch, "name", "?"), m.id, e)
            stats.notified += 1
    finally:
        conn.close()

    stats.dur_ms = int((time.monotonic() - t0) * 1000)
    log.info("[cycle] scanned=%d judged=%d notified=%d below_gate=%d "
             "failed=%d dur_ms=%d", stats.scanned, stats.judged, stats.notified,
             stats.below_gate, stats.failed, stats.dur_ms)
    return stats


def _persist(cursor: int, state_file: str, stats: CycleStats, log) -> bool:
    try:
        state_mod.save_cursor(state_file, cursor)
        return True
    except OSError as e:
        # /mw_data 不可写 ⇒ 不推进不通知(PLAN §11)
        log.info("[cycle] state write failed, stop cycle: %s", e)
        stats.skipped = f"state write failed: {e}"
        return False


# 进程级退避状态(runner 单线程)
_BACKOFF = classifier_mod.Backoff()


def loop(cfg_loader=config_mod.load, sleep=time.sleep, *, run_cycle_fn=None,
         tick_s: int = TICK_S):
    """tick 主循环: 每 tick_s 秒重读配置(编辑 plugin.json 重启容器生效)。

    激活权在 plugins/enabled.json (loader 决定是否拉起本进程), 进程内无
    开关分支 (PLUGIN-ARCH §4.2/§4.4: 一个开关只留一处)。
    """
    log = runtime_logger()
    run_cycle_fn = run_cycle_fn or run_cycle
    last_scan = 0.0
    log.info("[loop] notify-plugin loop started (tick=%ss)", tick_s)
    while True:
        try:
            cfg = cfg_loader()
            for w in cfg.warnings:
                log.info("[config] %s", w)
            now = time.monotonic()
            if now - last_scan < cfg.interval_s:
                sleep(tick_s)
                continue
            last_scan = now
            run_cycle_fn(cfg)
        except Exception as e:  # 顶层兜底: 记日志继续, 进程不因业务异常退出
            try:
                log.info("[loop] cycle error: %s: %s", type(e).__name__, e)
            except Exception:
                pass
            sleep(tick_s)
