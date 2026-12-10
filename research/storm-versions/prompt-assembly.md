# STORM 1.1.1: prompt assembly

Every request is one dspy predictor call. The prompt is the only message, role `user`; there is no system message.
`harnesses/storm/1.1.1/signatures.yaml` holds the 11 predictors as dspy renders them (`checks/build_yaml.py` writes
it from STORM's classes through dspy's own `signature_to_template`).

## The predictors, in pipeline order

| Predictor | Module | LM role | Guidelines | Inputs |
|---|---|---|---|---|
| `related_topics` (FindRelatedTopic) | ChainOfThought | question_asker_lm | yes | topic |
| `gen_persona` (GenPersona) | ChainOfThought | question_asker_lm | yes | topic, examples (Wikipedia TOCs, else "N/A") |
| `ask_question_with_persona` / `ask_question` | ChainOfThought | question_asker_lm | yes | topic, persona, conv |
| `generate_queries` (QuestionToQuery) | Predict | conv_simulator_lm | no (`show_guidelines=False`) | topic, question |
| `answer_question` (AnswerQuestion) | Predict | conv_simulator_lm | no | topic, conv (the question), info |
| `draft_page_outline` (WritePageOutline) | Predict | outline_gen_lm | yes | topic |
| `write_page_outline` (WritePageOutlineFromConv) | Predict | outline_gen_lm | yes | topic, conv, old_outline (an *output* field given as input) |
| `write_section` (WriteSection) | Predict | article_gen_lm | yes | info, topic, section |
| `write_lead` (WriteLeadSection) | Predict | article_gen_lm | no | topic, draft_page |
| `polish_page` (PolishPage) | Predict | article_polish_lm | no | draft_page (only with `remove_duplicate`; not in the README's run) |

## dspy 2.4.9's template (TemplateV2)

- Instructions: the signature's docstring as written (indentation kept), then, unless guidelines are off,
  "Follow the following format." with each field's prefix and description, then the query: each field's prefix and
  value. Parts are joined by `\n\n---\n\n` after `strip()`.
- A field's prefix and separator: `name:` then `" "`, or `"\n"` when the value has a newline. A field with
  `format=str` is written as is; without, `" ".join(x.split())`.
- "Augmented" layout (`\n\n` between fields instead of `\n`) when the template has more than three fields or any
  separator/description has a newline, or when the query has more lines than fields.
- The last field without a value is written as its bare prefix (the model continues from there).
- ChainOfThought adds `rationale` before the outputs: prefix "Reasoning: Let's think step by step in order to",
  description `${produce the <output>}. We ...`.

## Reading the reply and extensions (`_generate`)

`extract` splits the reply at each following field's `\n<prefix>`. If an output field is still missing (key absent
or None), dspy sets it to `""` and asks again with the partial completion rendered into the prompt, `n: 1`,
`temperature: 0.0`, `max_tokens = min(max(75, mt // 2), mt)`, at most twice (max_depth 2), then `AssertionError`.
A field set to `""` counts as present on the next extract, so with STORM's signatures (at most three fields) the
assert is never reached: an always-empty answer ends after one extension with the field `""` (checked: scenario
`extensions`). A null content raises `AttributeError` in `raw_pred.strip()`.

## What the pipeline does with the fields (host code, `storm_text.py`)

Persona lines (`\d+\.\s*(.*)`), the default persona "Basic fact writer: …" first, `max_perspective` more; the
conversation history (last four turns in full, earlier ones "Omit the answer here due to space limit.", citations
removed, 2,500 words); query lines (`-` and quotes stripped, three at most); the expert's info (`[n]: snippet`,
1,000 words) and answer (unfinished cited sentences cut; any failure → "Sorry, I cannot answer this question. Please
ask another question."); `clean_up_citation`; the outline (`clean_up_outline`: headings only, See also/References/…
removed); section info (`[n]\n` snippets, 1,500 words) and `clean_up_section`; the article (`StormArticle`:
references merged, citations renumbered) as the lead's draft page.
