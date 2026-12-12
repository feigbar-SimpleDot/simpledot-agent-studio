"""notify-plugin channels 测试: LogChannel 落文件含四要素(F1);
渠道注册表可插第二个假渠道(F2); 单渠道失败不阻断。"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import notify.channels as ch  # noqa: E402
from notify.channels import (CHANNELS, LogChannel, Notification,  # noqa: E402
                                NotifyChannel)


def _n():
    return Notification(ts="2026-12-06T21:30:00Z", category="task_report",
                        task_ref="t_9ba2c1d0", message_id=1234,
                        markdown="【任务报告】xxx 结算落账(t_9ba2c1d0)\n摘要: 完成\n关键细节: 略")


def test_logchannel_file_has_four_elements():
    with tempfile.TemporaryDirectory() as d:
        p = str(Path(d) / "notify-plugin.log")
        import logging
        logging.getLogger("notify-plugin").handlers.clear()
        c = LogChannel(path=p)
        c.send(_n())
        text = Path(p).read_text(encoding="utf-8")
        assert "2026-12-06" in text          # 时间戳
        assert "[task_report]" in text        # 分类
        assert "task=t_9ba2c1d0" in text      # 任务/卡标识
        assert "msg_id=1234" in text
        assert "结算落账" in text              # markdown 正文整体写入
        assert "任务报告" in text             # 中文分类标签
        logging.getLogger("notify-plugin").handlers.clear()


def test_registry_contains_logchannel():
    assert any(isinstance(c, LogChannel) for c in CHANNELS)
    assert all(isinstance(c, NotifyChannel) for c in CHANNELS)


def test_second_channel_pluggable():
    sent = []

    class FakeChannel(NotifyChannel):
        name = "fake"
        def send(self, n):
            sent.append(n)

    with tempfile.TemporaryDirectory() as d:
        import logging
        logging.getLogger("notify-plugin").handlers.clear()
        chans = [LogChannel(path=str(Path(d) / "n.log")), FakeChannel()]
        # runner 只依赖 NotifyChannel.send 边界: 逐渠道 send 即可, 无需改扫描/判定代码
        for c in chans:
            c.send(_n())
        assert len(sent) == 1 and sent[0].message_id == 1234
        assert Path(d, "n.log").exists()
        logging.getLogger("notify-plugin").handlers.clear()


def test_channel_failure_is_isolated():
    class Boom(NotifyChannel):
        name = "boom"
        def send(self, n):
            raise RuntimeError("channel down")

    with tempfile.TemporaryDirectory() as d:
        import logging
        logging.getLogger("notify-plugin").handlers.clear()
        chans = [Boom(), LogChannel(path=str(Path(d) / "n2.log"))]
        for c in chans:
            try:
                c.send(_n())
            except Exception:
                pass  # runner 逐渠道捕获
        assert Path(d, "n2.log").exists()  # 前渠道炸不影响后渠道
        logging.getLogger("notify-plugin").handlers.clear()


def test_no_double_category_label():
    # S-3: markdown 首行已含【分类】⇒ 不再双重拼接; 缺标签时兜底补上
    with tempfile.TemporaryDirectory() as d:
        import logging
        p = str(Path(d) / "n3.log")
        logging.getLogger("notify-plugin").handlers.clear()
        c = LogChannel(path=p)
        c.send(_n())  # _n().markdown 首行已含【任务报告】
        text = Path(p).read_text(encoding="utf-8")
        assert text.count("【任务报告】") == 1
        logging.getLogger("notify-plugin").handlers.clear()
        p2 = str(Path(d) / "n4.log")
        c2 = LogChannel(path=p2)
        n2 = Notification(ts="t", category="task_report", task_ref="t_x",
                          message_id=1, markdown="裸正文无标签")
        c2.send(n2)
        text2 = Path(p2).read_text(encoding="utf-8")
        assert text2.count("【任务报告】") == 1
        logging.getLogger("notify-plugin").handlers.clear()

def test_no_double_label_english_enum_head():
    # T-2: 正文首行是英文枚举标签(旧模板产物形态) ⇒ 兜底识别为已有标签, 不再双拼
    with tempfile.TemporaryDirectory() as d:
        import logging
        logging.getLogger("notify-plugin").handlers.clear()
        p = str(Path(d) / "n5.log")
        c = LogChannel(path=p)
        n = Notification(ts="t", category="task_report", task_ref="t_x",
                         message_id=1,
                         markdown="【task_report】标题(t_x)\n摘要: 完成")
        c.send(n)
        text = Path(p).read_text(encoding="utf-8")
        assert text.count("【任务报告】") == 0
        assert text.count("【task_report】") == 1
        logging.getLogger("notify-plugin").handlers.clear()
