"""dspy 2.4.9's legacy prompt template (dsp/templates/template_v2.py, template_v3.py) and the completion check of
dsp/primitives/predict.py's `_generate`, as STORM 1.1.1's predictors use them: no demos, one completion (n=1),
`dspy.settings.release` 0 (2.4.9's default), `query_only` off.

A predictor's template is the signature data of signatures.yaml (build_yaml.py writes it from dspy's own
signature_to_template): instructions, and per field its name (the prefix, stripped), separator, description, and
whether its format is `str` (else dspy's default handler: `" ".join(x.split())`).

Ported from dspy 2.4.9 (MIT License, Copyright (c) 2023 Stanford Future Data Systems).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Field:
    name: str
    separator: str
    key: str            # input_variable = output_variable (template_v3)
    description: str
    format_str: bool    # the signature's format=str (else dspy's default handler)


class Template:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.instructions: str = spec["instructions"]
        self.fields = [Field(f["name"], f["separator"], f["key"], f["description"], f.get("format") == "str")
                       for f in spec["fields"]]

    @staticmethod
    def _format(field: Field, value: Any) -> str:
        if field.format_str:
            return str(value)
        assert type(value) == str, f"Need format_handler for {field.key} of type {type(value)}"  # noqa: E721
        return " ".join(value.split())

    def _has_augmented_guidelines(self) -> bool:
        return len(self.fields) > 3 or any(("\n" in f.separator) or ("\n" in f.description) for f in self.fields)

    def query(self, example: dict[str, Any], is_demo: bool = False) -> str:
        """TemplateV2.query (mutates `example` as dspy's does: the first field without a value is set to "")."""
        result: list[str] = []
        if not is_demo:
            has_value = [f.key in example and example[f.key] is not None and example[f.key] != "" for f in self.fields]
            if not any(has_value):
                example[self.fields[0].key] = ""
            else:
                for i in range(1, len(has_value)):
                    if has_value[i - 1] and not any(has_value[i:]):
                        example[self.fields[i].key] = ""
                        break
        for f in self.fields:
            if f.key in example and example[f.key] is not None:
                formatted = self._format(f, example[f.key])
                separator = "\n" if f.separator == " " and "\n" in formatted else f.separator
                result.append(f"{f.name}{separator}{formatted}")
        if self._has_augmented_guidelines() and example.get("augmented", False):
            return "\n\n".join([r for r in result if r])
        return "\n".join([r for r in result if r])

    def guidelines(self, show_guidelines: bool = True) -> str:
        if not show_guidelines:
            return ""
        result = "Follow the following format.\n\n"
        example: dict[str, Any] = {}
        for f in self.fields:
            example[f.key] = f.description
        example["augmented"] = self._has_augmented_guidelines()
        result += self.query(example)
        return result

    def __call__(self, example: dict[str, Any], show_guidelines: bool = True) -> str:
        """TemplateV2.__call__ without demos."""
        example = dict(example)
        if self.fields[-1].key in example:
            del example[self.fields[-1].key]
        long_query = self._has_augmented_guidelines()
        if long_query:
            example["augmented"] = True
        query = self.query(example)
        if len(query.split("\n")) > len(self.fields):
            long_query = True
            if not example.get("augmented", False):
                example["augmented"] = True
                query = self.query(example)
        parts = [self.instructions, self.guidelines(show_guidelines), query]
        prompt = "\n\n---\n\n".join([p.strip() for p in parts if p])
        return prompt.strip()

    def extract(self, example: dict[str, Any], raw_pred: str) -> dict[str, Any]:
        """TemplateV2.extract with dspy.settings.release 0 (no "---" trimming). `raw_pred` None raises as dspy's
        `raw_pred.strip()` does (AttributeError)."""
        example = dict(example)
        raw_pred = raw_pred.strip()
        idx = 0
        while idx < len(self.fields):
            if self.fields[idx].key not in example or example[self.fields[idx].key] is None:
                break
            idx += 1
        idx = min(idx, len(self.fields) - 1)
        while raw_pred != "" and idx < len(self.fields):
            if idx < len(self.fields) - 1:
                next_field_name = "\n" + self.fields[idx + 1].name
                offset = raw_pred.find(next_field_name)
                if offset >= 0:
                    example[self.fields[idx].key] = raw_pred[:offset].strip()
                    raw_pred = raw_pred[offset + len(next_field_name):].strip()
                    idx += 1
                else:
                    example[self.fields[idx].key] = raw_pred.strip()
                    raw_pred = ""
                    idx += 1
                    break
            else:
                assert idx == len(self.fields) - 1, (idx, len(self.fields))
                example[self.fields[idx].key] = raw_pred.strip()
                break
        return example

    def missing(self, completion: dict[str, Any]) -> int | None:
        """_generate's check for one completion: the index of the first field without a value (None: complete)."""
        last = 0
        for i, f in enumerate(self.fields):
            if f.key in completion and completion[f.key] is not None:
                last = i + 1
            # dspy filters the completions that have the key; with one completion a missing key keeps last where it is
        return last if last < len(self.fields) else None


def extension_max_tokens(max_tokens: int) -> int:
    """_generate's limit for the request that continues an incomplete completion."""
    return min(max(75, max_tokens // 2), max_tokens)
