"""notify-plugin classifier 测试: mock _post_json — 正常/低置信/非法 JSON/
超时/非 200; Backoff 指数与清零(D3/D6); 红线 3 model 恒 d3-nano。"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import notify.classifier as cl  # noqa: E402
from notify.config import NotifyConfig  # noqa: E402

EP = ("http://fake/v1", "k", "main-model")


def _resp(category, logprob):
    return (200, {"choices": [{
        "message": {"content": f'"{category}"'},
        "logprobs": {"content": [{"token": category, "logprob": logprob}]},
    }]})


def _cfg():
    return NotifyConfig()


def test_normal_judgement():
    with mock.patch.object(cl, "_post_json", return_value=_resp("task_report", math.log(0.9))):
        v = cl.classify("任务 t_abc12345 完成", _cfg(), EP)
        assert v.error is None and v.category == "task_report"
        assert abs(v.confidence - 0.9) < 1e-6


def test_none_category():
    with mock.patch.object(cl, "_post_json", return_value=_resp("NONE", math.log(0.95))):
        v = cl.classify("闲聊", _cfg(), EP)
        assert v.category == "NONE" and v.error is None


def test_model_always_d3_nano():
    # 红线 3/D5: 任何配置不得改判定模型
    seen = {}
    def fake_post(url, body, key, timeout):
        seen.update(body)
        return _resp("NONE", math.log(0.9))
    cfg = NotifyConfig(llm_model="whatever-else")
    with mock.patch.object(cl, "_post_json", side_effect=fake_post):
        cl.classify("x", cfg, EP)
        assert seen["model"] == "d3-nano"
        assert seen["response_format"]["type"] == "json_schema"
        # D-1: 端点实测支持 logprobs, 请求体恢复该参数(置信度门控可用)
        assert seen["logprobs"] is True and seen["top_logprobs"] == 2


def test_low_confidence_still_returns_value_gate_is_runner_job():
    with mock.patch.object(cl, "_post_json", return_value=_resp("summary", math.log(0.3))):
        v = cl.classify("小结", _cfg(), EP)
        assert v.category == "summary" and v.confidence < 0.6


def test_invalid_json_is_error():
    bad = (200, {"choices": [{"message": {"content": "not json at all"},
                              "logprobs": {"content": [{"token": "x", "logprob": 0.0}]}}]})
    with mock.patch.object(cl, "_post_json", return_value=bad):
        v = cl.classify("x", _cfg(), EP)
        assert v.error is not None


def test_out_of_enum_is_error():
    with mock.patch.object(cl, "_post_json", return_value=_resp("bogus_cat", 0.0)):
        assert cl.classify("x", _cfg(), EP).error is not None


def test_missing_logprobs_degrades_to_zero_confidence():
    # 容错: 响应缺 logprobs(端点异常等) ⇒ 不判 error, 置信度降级 0.0
    # (runner 门控对 conf=0 视为无置信信息, 仅按 category 判定)
    nolg = (200, {"choices": [{"message": {"content": '"NONE"'}}]})
    with mock.patch.object(cl, "_post_json", return_value=nolg):
        v = cl.classify("x", _cfg(), EP)
        assert v.error is None and v.category == "NONE" and v.confidence == 0.0


def test_timeout_is_error():
    with mock.patch.object(cl, "_post_json", side_effect=TimeoutError("timed out")):
        v = cl.classify("x", _cfg(), EP)
        assert v.error and "TimeoutError" in v.error


def test_non_200_is_error():
    with mock.patch.object(cl, "_post_json", return_value=(500, None)):
        assert cl.classify("x", _cfg(), EP).error is not None


def test_backoff_exponential_and_reset():
    b = cl.Backoff()
    now = 1000.0
    assert not b.blocked(now)
    b.fail(now)                       # n=1 ⇒ 60s
    assert b.blocked(now + 59) and not b.blocked(now + 60)
    b.fail(now + 60)                  # n=2 ⇒ 120s
    assert b.blocked(now + 60 + 119) and not b.blocked(now + 60 + 120)
    for _ in range(10):
        b.fail(now)                   # 封顶 600s
    assert b.blocked(now + 599) and not b.blocked(now + 600)
    b.ok()
    assert b.n == 0 and not b.blocked(now)
