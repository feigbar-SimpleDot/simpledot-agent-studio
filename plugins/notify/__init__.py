"""plugins/notify — main 消息通知插件 (notify-plugin)。

独立常驻进程 `python3 -m notify` (loader 以 sh start.sh 拉起,
PYTHONPATH 已含 plugins 根): 定期只读扫描 main 聊天库(state.db
messages), 用 d3-nano 判定四类需要通知用户的消息(汇总小结/澄清/任务报告/
严重错误), 判定命中后再调 LLM 整理 markdown 富文本, 经渠道层(本期唯一
实现 = LogChannel)发出。

设计唯一依据: docs/PLUGIN-ARCH.md (§4 notify 迁移方案)。红线:
- 激活权 = plugins/enabled.json 清单 (loader 拉起与否; 进程内无开关);
- 只判「发出」(role='assistant' 且 active 且非压缩行);
- 判定模型恒为 d3-nano(代码常量, 不可配);
- 分类固定四类 + NONE;
- 判定命中后才调 LLM 整理富文本;
- 渠道抽象可扩展(本期日志渠道);
- 单向通知, 无任何回复接收路径。
"""

__all__ = ["main"]


def main() -> int:  # pragma: no cover - 薄再导出, 实现在 __main__
    from .__main__ import main as _main
    return _main()
