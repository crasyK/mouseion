"""Writes signatures.yaml (the `with` of harness.yaml's hook `predict`) from STORM's own code: every dspy predictor the
STORM Wiki pipeline calls, its signature as dspy 2.4.9 turns it into the legacy template it renders
(dspy.signatures.signature.signature_to_template: instructions, and per field its name, separator, description and
whether it has its own format), its module (Predict, or ChainOfThought with the rationale field dspy prepends), the LM
role it runs under, and whether its prompt shows dspy's "Follow the following format." guidelines
(dspy.settings.context(show_guidelines=False) around TopicExpert and the lead section).

    <storm venv>/bin/python -I checks/build_yaml.py > signatures.yaml

Also prints nothing else; checks/first_check.py compares the committed file with a fresh build.
"""
import sys

import dspy
from dspy.signatures.signature import signature_to_template
from knowledge_storm.storm_wiki.modules import (article_generation, article_polish, knowledge_curation,
                                                outline_generation, persona_generator)

# (name, signature class, module, LM role, guidelines shown, where STORM calls it)
PREDICTORS = [
    ("related_topics", persona_generator.FindRelatedTopic, "ChainOfThought", "question_asker_lm", True,
     "persona_generator.CreateWriterWithPersona.find_related_topic"),
    ("gen_persona", persona_generator.GenPersona, "ChainOfThought", "question_asker_lm", True,
     "persona_generator.CreateWriterWithPersona.gen_persona"),
    ("ask_question_with_persona", knowledge_curation.AskQuestionWithPersona, "ChainOfThought", "question_asker_lm",
     True, "knowledge_curation.WikiWriter.ask_question_with_persona"),
    ("ask_question", knowledge_curation.AskQuestion, "ChainOfThought", "question_asker_lm", True,
     "knowledge_curation.WikiWriter.ask_question"),
    ("generate_queries", knowledge_curation.QuestionToQuery, "Predict", "conv_simulator_lm", False,
     "knowledge_curation.TopicExpert.generate_queries"),
    ("answer_question", knowledge_curation.AnswerQuestion, "Predict", "conv_simulator_lm", False,
     "knowledge_curation.TopicExpert.answer_question"),
    ("draft_page_outline", outline_generation.WritePageOutline, "Predict", "outline_gen_lm", True,
     "outline_generation.WriteOutline.draft_page_outline"),
    ("write_page_outline", outline_generation.WritePageOutlineFromConv, "Predict", "outline_gen_lm", True,
     "outline_generation.WriteOutline.write_page_outline"),
    ("write_section", article_generation.WriteSection, "Predict", "article_gen_lm", True,
     "article_generation.ConvToSection.write_section"),
    ("write_lead", article_polish.WriteLeadSection, "Predict", "article_gen_lm", False,
     "article_polish.PolishPageModule.write_lead"),
    ("polish_page", article_polish.PolishPage, "Predict", "article_polish_lm", False,
     "article_polish.PolishPageModule.polish_page"),
]


def q(s: str) -> str:
    """A YAML double-quoted scalar (JSON's escapes are YAML's)."""
    import json
    return json.dumps(s, ensure_ascii=False)


def block(s: str, indent: str) -> list[str]:
    if "\n" not in s and not s.startswith(" ") and not s.endswith(" "):
        return [q(s)]
    if s != s.rstrip("\n") or s.startswith(" ") or any(line != line.rstrip() for line in s.split("\n")):
        return [q(s)]
    return ["|-"] + [(indent + line) if line else "" for line in s.split("\n")]


out = sys.stdout
out.write("# The `with` of harness.yaml's hook `predict`: STORM 1.1.1's dspy predictors as dspy 2.4.9 renders them\n"
          "# (signature_to_template), written by checks/build_yaml.py from STORM's own classes; do not edit.\n"
          "# MIT License, Copyright (c) 2024 Stanford Open Virtual Assistant Lab (STORM); dspy MIT, Copyright (c) 2023\n"
          "# Stanford Future Data Systems (full notices in NOTES.md).\n"
          "# Each: the LM role it runs under, dspy's module, whether the prompt shows the format guidelines, the\n"
          "# instructions, and the template's fields in order: name (the prefix, stripped), separator, description,\n"
          "# and `format: str` where the signature gives one (else dspy's default: whitespace runs become one space).\n")
for name, sig, module, role, guide, where in PREDICTORS:
    if module == "ChainOfThought":
        sig = dspy.ChainOfThought(sig).extended_signature
    t = signature_to_template(sig)
    out.write(f"{name}:\n  where: {where}\n  lm: {role}\n  module: {module}\n  guidelines: {str(guide).lower()}\n")
    lines = block(t.instructions, "    ")
    out.write("  instructions: " + lines[0] + "\n" + "".join(x + "\n" for x in lines[1:]))
    out.write("  fields:\n")
    for f in t.fields:
        fmt = t.format_handlers.get(f.input_variable)
        if fmt not in (None, str) and f.input_variable not in ("context", "passages", "answers"):
            raise SystemExit(f"{name}.{f.input_variable}: a format handler other than str")
        out.write(f"    - key: {f.input_variable}\n")
        out.write(f"      name: {q(f.name)}\n")
        out.write(f"      separator: {q(f.separator)}\n")
        out.write(f"      description: {q(f.description)}\n")
        out.write(f"      output: {str(f.input_variable in sig.output_fields).lower()}\n")
        if fmt is str:
            out.write("      format: str\n")
