"""Building the prompt text sent to the scorer."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))


def snippet_list(key: dict, include_reasoning: bool = False) -> str:
    lines = []
    for s in key["snippets"]:
        line = f'{s["id"]} | {s["quote"]} | {"; ".join(s["kinds"])}'
        if include_reasoning and s.get("reasoning"):
            line += f' | why it matters: {s["reasoning"]}'
        lines.append(line)
    return "\n".join(lines)


def render(template: str, **values: str) -> str:
    """Fill {placeholders} by plain replacement. str.format would break on the literal JSON braces
    in the templates, and on any braces inside a response."""
    out = template
    for name, value in values.items():
        out = out.replace("{" + name + "}", value)
    return out


def detection_prompt(cfg: dict, key: dict, question_code: str, response: str) -> tuple[str, str]:
    user = render(
        cfg["prompts"]["detection_user"],
        scenario_text=key["scenario_text"],
        snippet_list=snippet_list(key, cfg.get("include_reasoning_in_key", False)),
        question=QUESTIONS[question_code],
        response=response,
    )
    return cfg["prompts"]["detection_system"], user


def holistic_prompt(cfg: dict, key: dict, q1_text: str, q2_text: str) -> tuple[str, str]:
    """Builds the six-criterion holistic rubric prompt. Scenario-generic: everything that
    varies by scenario (the passage, the snippet list) comes from `key`, nothing is
    hardcoded to a specific scenario."""
    user = render(
        cfg["prompts"]["holistic_user"],
        scenario_text=key["scenario_text"],
        snippet_list=snippet_list(key, cfg.get("include_reasoning_in_key", False)),
        q1_text=q1_text,
        q2_text=q2_text,
    )
    return cfg["prompts"]["holistic_system"], user


def fia_prompt(cfg: dict, key: dict, q1_text: str, q2_text: str) -> tuple[str, str]:
    """FIA's seven-measure rubric prompt. Scenario-generic, same as holistic_prompt."""
    user = render(
        cfg["prompts"]["fia_user"],
        scenario_text=key["scenario_text"],
        snippet_list=snippet_list(key, cfg.get("include_reasoning_in_key", False)),
        q1_text=q1_text,
        q2_text=q2_text,
    )
    return cfg["prompts"]["fia_system"], user


def reasoning_prompt(cfg: dict, key: dict, question_code: str, response: str) -> tuple[str, str]:
    user = render(
        cfg["prompts"]["reasoning_user"],
        scenario_text=key["scenario_text"],
        question=QUESTIONS[question_code],
        response=response,
    )
    return cfg["prompts"]["reasoning_system"], user


def fia_pdf_prompt(cfg: dict, key: dict, q1_text: str, highlight_quotes: list[str],
                    explanations_text: str) -> tuple[str, str]:
    """FIA-rubric-and-visuals.pdf wording. The model sees the highlighted passages for
    context, but is never asked to count them -- measure4 is computed in code from
    highlight_quotes directly, never from the model's reply."""
    highlights_block = "\n".join(f'- "{q}"' for q in highlight_quotes) if highlight_quotes else "(none highlighted)"
    user = render(
        cfg["prompts"]["fia_pdf_user"],
        scenario_text=key["scenario_text"],
        snippet_list=snippet_list(key, cfg.get("include_reasoning_in_key", False)),
        q1_text=q1_text,
        q2_highlights=highlights_block,
        q2_explanations=explanations_text,
    )
    return cfg["prompts"]["fia_pdf_system"], user