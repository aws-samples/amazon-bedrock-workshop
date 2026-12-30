import json
import re
from decimal import Decimal, InvalidOperation
from dataclasses import dataclass, asdict
from typing import List

_SOLUTION_CLIP_CHARS = 300


@dataclass
class RewardOutput:
    id: str
    aggregate_reward_score: float
    score: float
    metrics_list: List[dict]


# Strict GSM8K answer format: the response must END with exactly one line of the
# form "#### <number>". A "$" prefix, thousands separators and a trailing period
# are accepted. Units, alternatives ("105 or 110"), arithmetic ("12 + 1 = 13") or
# any text after the "####" line make the answer invalid.
_STRICT_ANSWER_LINE = re.compile(
    r"^####[ \t]*\$?[ \t]*(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)[ \t]*\.?[ \t]*$"
)
_NUMBER = re.compile(r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")


def _to_number(value):
    """Return value as a Decimal (commas and "$" removed), or None if it is not a number."""
    if value is None:
        return None
    text = str(value).strip().replace(",", "").replace("$", "")
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def extract_solution(solution_str, method="strict"):
    """Extract the final numeric answer from a model response.

    strict:   only accepts a response whose last non-empty line is a single
              "#### <number>" line, and which contains no other "####" line.
    flexible: returns the last number in the tail of the response. This mode is
              lenient by design and will reward a correct number that appears
              anywhere near the end; use strict for training.
    """
    assert method in ["strict", "flexible"]
    if not solution_str:
        return None

    if method == "strict":
        lines = [line.strip() for line in solution_str.splitlines() if line.strip()]
        if not lines:
            return None
        marker_lines = [line for line in lines if line.startswith("####")]
        # Exactly one answer line, and it must be the last line of the response.
        if len(marker_lines) != 1 or not lines[-1].startswith("####"):
            return None
        match = _STRICT_ANSWER_LINE.match(lines[-1])
        if not match:
            return None
        return match.group(1).replace(",", "")

    # flexible
    # For math problems the final answer is usually at the end, so only the
    # tail of the response is scanned.
    tail = solution_str[-_SOLUTION_CLIP_CHARS:]
    numbers = _NUMBER.findall(tail)
    if not numbers:
        return None
    return numbers[-1].replace(",", "")


def answers_match(answer, ground_truth):
    """Compare two answers numerically, so "1,000", "1000" and "1000.0" are equal."""
    a, b = _to_number(answer), _to_number(ground_truth)
    return a is not None and b is not None and a == b


def compute_score(trajectory_id, solution_str, ground_truth, method="strict", format_score=0.0, score=1.0):
    answer = extract_solution(solution_str=solution_str, method=method)
    if answer is not None and answers_match(answer, ground_truth):
        final_score = score
    elif answer is not None:
        final_score = format_score
    else:
        final_score = 0.0

    return RewardOutput(
        id=trajectory_id,
        aggregate_reward_score=float(final_score),
        score=float(final_score),
        metrics_list=[],
    )


def lambda_handler(event, context):
    """
    Receives a batch of trajectory objects as a JSON array.
    Each trajectory has: id, messages, reference_answer.
    Returns a JSON array of: [{"id": "...", "aggregate_reward_score": float, "metrics_list": [...]}, ...]
    """
    print("Event: ", json.dumps(event))

    trajectories = event if isinstance(event, list) else event.get("trajectories", [])

    scores = []
    for trajectory in trajectories:
        trajectory_id = trajectory.get("id", "no-id")

        # Response is in the last assistant message
        response = ""
        for msg in reversed(trajectory.get("messages", [])):
            if msg.get("role") == "assistant":
                response = msg.get("content", "")
                break

        reference_answer = trajectory.get("reference_answer", {})
        reference_text = reference_answer.get('text', '') if isinstance(reference_answer, dict) else ''

        # Extract ground truth from the trusted GSM8K reference answer ("#### <number>").
        gt_match = _NUMBER.findall(reference_text.rsplit("####", 1)[-1]) if "####" in reference_text else []
        ground_truth = gt_match[0].replace(",", "") if gt_match else ''

        result = compute_score(
            trajectory_id=trajectory_id,
            solution_str=response,
            ground_truth=ground_truth,
        )
        scores.append(result)
        print(f"id={trajectory_id} answer={extract_solution(response)} truth={ground_truth} score={result.aggregate_reward_score}")

    return [asdict(s) for s in scores]
