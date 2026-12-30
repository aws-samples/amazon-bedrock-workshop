"""Regression tests for the GSM8K reward function (P578846025 / SOCCRE-34805).

Run with:  python -m pytest test_gsm8k_rew_func.py   or   python test_gsm8k_rew_func.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gsm8k_rew_func as gsm8k
import gsm8k_gptoss_rew_func as gsm8k_gptoss

# Responses that the previous parser scored 1.0 even though the answer is wrong
# or ambiguous (reproduced by AWS CloudOps against main).
WRONG_BUT_PREVIOUSLY_REWARDED = [
    ("#### 18 cents", "18"),
    ("#### 105 or 110", "105"),
    ("#### 12 + 1 = 13 days", "12"),
    ("Work...\n#### 30\nThe correct answer is 32.", "30"),
]

# Additional responses that must not earn the full score.
OTHER_INVALID = [
    ("#### 30\n#### 32", "32"),             # two answer lines
    ("The answer is 18", "18"),             # no answer line
    ("", "18"),                             # empty response
    ("#### eighteen", "18"),                # not a number
    ("#### 18\n\nHope this helps!", "18"),  # text after the answer line
]

CORRECT = [
    ("Janet sells 16 - 3 - 4 = 9 eggs.\n#### 18", "18"),
    ("#### 1,000", "1000"),
    ("#### 1000", "1,000"),
    ("#### $18", "18"),
    ("#### 18.", "18"),
    ("#### 18.0", "18"),
    ("####18", "18"),
    ("#### -5", "-5"),
    ("#### 0.25  ", "0.25"),
]


def _check(score_fn):
    for response, truth in WRONG_BUT_PREVIOUSLY_REWARDED + OTHER_INVALID:
        assert score_fn(response, truth) == 0.0, (response, truth)
    for response, truth in CORRECT:
        assert score_fn(response, truth) == 1.0, (response, truth)
    # a well-formatted wrong answer gets format_score (0.0 by default)
    assert score_fn("#### 17", "18") == 0.0


def test_gsm8k():
    _check(lambda r, t: gsm8k.compute_score(r, t))


def test_gsm8k_gptoss():
    _check(lambda r, t: gsm8k_gptoss.compute_score("id", r, t).aggregate_reward_score)


if __name__ == "__main__":
    test_gsm8k()
    test_gsm8k_gptoss()
    print("all GSM8K reward function tests passed")
