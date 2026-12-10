"""pydantic_core.to_json's number forms, for the static check (tools.to_json must write the same):

    <bu venv>/bin/python -I checks/float_cases.py <out.json>

Writes [[<argument text as a model sends it>, <pydantic_core.to_json(from_json(text))>], ...].
"""
import json
import random
import sys

import pydantic_core

random.seed(1012)
values = ["1.0", "-0.0", "0.1", "2.5e-5", "1e-5", "1.5e-6", "1e15", "1e16", "123456789012345.0", "1e21", "1e100",
          "5e-324", "1.7976931348623157e308", "12345678901234567890", "-7", "3.141592653589793", "100.0", "0.000123",
          "1E+2", "6.02214076e23"]
for _ in range(300):
    m = random.choice([random.random, lambda: random.uniform(-1e6, 1e6), lambda: random.random() * 10 ** random.randint(-12, 25)])()
    values.append(repr(m))
cases = []
for v in values:
    text = '{"x":' + v + ',"s":"\\u00e9 \\u0007 \\u2028 \\ud83d\\ude00 \\/"}'
    cases.append([text, pydantic_core.to_json(pydantic_core.from_json(text)).decode()])
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(cases, f, ensure_ascii=False, indent=0)
print(len(cases), "cases")
