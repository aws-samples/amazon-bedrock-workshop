import re
from decimal import Decimal, InvalidOperation

_SOLUTION_CLIP_CHARS = 300


def lambda_handler(event, context):
    """AWS Lambda handler for GSM8K reward function."""
    results = []
    for item in event:
        item_id = item.get("id") or item.get("task_id", "unknown")
        messages = item.get("messages", [])
        metadata = item.get("metadata", {})

        # Get ground truth - check both metadata and top-level reference_answer
        ground_truth = metadata.get("reference_answer", {}).get("final_answer")
        if not ground_truth:
            ground_truth = item.get("reference_answer", {}).get("final_answer")
        if not ground_truth:
            print(f"No ground truth found for id: {item_id}")

        # Get assistant response
        assistant_response = ""
        for msg in messages:
            if msg.get("role") == "assistant":
                assistant_response = msg.get("content", "")

        # Compute score
        score = compute_score(assistant_response, ground_truth) if ground_truth else 0.0

        results.append({
            "id": item_id,
            "aggregate_reward_score": score,
            "reward_components": {"correctness": score}
        })

    return results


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


def compute_score(
    solution_str, ground_truth, method="strict", format_score=0.0, score=1.0
):
    """The scoring function for GSM8k.

    Reference: Trung, Luong, et al. "Reft: Reasoning with reinforced fine-tuning." Proceedings of the 62nd Annual
    Meeting of the Association for Computational Linguistics (Volume 1: Long Papers). 2024.

    The answer parsing is adapted from the open-source verl project, tightened so that
    a response only earns the full score when its final "#### <number>" line contains
    nothing but the correct number.

    Args:
        solution_str: the solution text
        ground_truth: the ground truth
        method: the method to extract the solution, choices are 'strict' and 'flexible'
        format_score: the score for a well-formatted but wrong answer
        score: the score for the correct answer
    """
    answer = extract_solution(solution_str=solution_str, method=method)
    if answer is None:
        return 0.0
    if answers_match(answer, ground_truth):
        return score
    return format_score
