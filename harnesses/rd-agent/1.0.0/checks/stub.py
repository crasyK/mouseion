"""The scripted model for checks/rd_side.py: answers R&D-Agent's requests by the call's system prompt.

Scenarios:
  main     every call answered once, well; the code runs and scores (two loops: the second builds on the first's SOTA).
  trouble  the paths around the answers: an HTTP 500 (R&D-Agent's loop sends again), a reply that isn't JSON in a
           json_mode call (JSONParser's message sets the JSON hint: the next try carries "Please respond in json
           format."), hypotheses with a float score (TypeAdapter fails: another try), a coder reply cut at the length
           limit (continued as an assistant message), code that fails at first (the evaluator says no, CoSTEER's next
           step), an evaluator reply without a field (build_cls's next attempt with the error appended).
Embeddings: 16 numbers from each input's sha256, so equal texts get equal vectors.
"""
from __future__ import annotations

import hashlib
import json

CODE = r'''
import argparse, time
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import cross_val_score
print("=== Start of EDA part ===")
print("4 numeric features, 3 classes")
print("=== End of EDA part ===")
p = argparse.ArgumentParser(); p.add_argument("--debug", action="store_true"); a = p.parse_args()
train = pd.read_csv("./workspace_input/train.csv"); test = pd.read_csv("./workspace_input/test.csv")
target = [c for c in train.columns if c not in test.columns][0]
X = train.drop(columns=["id", target]); y = train[target]
m = RandomForestClassifier(n_estimators=TREES, random_state=0)
s = cross_val_score(m, X, y, cv=3).mean()
print(f"cv accuracy {s:.4f}")
t0 = time.time(); m.fit(X, y); dt = time.time() - t0
print(f"debug_time: {dt:.1f}")
print(f"estimated_time: {dt * 10:.1f}")
pd.DataFrame({"id": test["id"], target: m.predict(test.drop(columns=["id"]))}).to_csv("submission.csv", index=False)
pd.DataFrame({"accuracy": [s, s]}, index=["RandomForest", "ensemble"]).to_csv("scores.csv")
'''
BAD = 'import pandas as pd\nprint("loading")\nraise ValueError("no such column: species2")\n'


def sse(model: str, parts: list[tuple[str, str | None]]) -> bytes:
    base = {"id": "chk", "object": "chat.completion.chunk", "created": 1796000000, "model": model}
    out = ["data: " + json.dumps({**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}}]})]
    for text, finish in parts:
        out.append("data: " + json.dumps({**base, "choices": [{"index": 0, "delta": {"content": text}}]}))
        if finish:
            out.append("data: " + json.dumps({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}],
                                              "usage": {"prompt_tokens": 9, "completion_tokens": 9, "cost": 0}}))
    out.append("data: [DONE]")
    return ("\n\n".join(out) + "\n\n").encode()


def kind(system: str) -> str:
    if '"hyperparameter_tuning_decision"' in system:
        return "runner_eval"
    if "Replace Best Result" in system:
        return "feedback"
    if "# Task 2: Hypothesis Evaluation" in system:
        return "hypotheses"
    if "Key Challenges" in system:
        return "problems"
    if "# Guidelines for Sketching the `main.py` Workflow" in system:
        return "task"
    if "generate robust, debuggable, and iteration-friendly code" in system:
        return "coder"
    if '"return_checking":' in system and '"final_decision"' in system:
        return "coder_eval"
    if "Submission channel number" in system:
        return "analysis"
    return "unknown"


class Scenario:
    def __init__(self, name: str) -> None:
        if name not in ("main", "trouble"):
            raise SystemExit(f"no scenario {name!r}")
        self.name = name
        self.n: dict[str, int] = {}

    def answer(self, seq: int, path: str, req: dict) -> tuple[int, str, bytes]:
        if path.endswith("/embeddings"):
            data = [{"object": "embedding", "index": i,
                     "embedding": [(b - 128) / 128 for b in hashlib.sha256(t.encode()).digest()[:16]]}
                    for i, t in enumerate(req["input"])]
            return 200, "application/json", json.dumps({"object": "list", "data": data, "model": req["model"],
                                                        "usage": {"prompt_tokens": 5, "total_tokens": 5, "cost": 0}}).encode()
        k = kind(req["messages"][0]["content"])
        i = self.n[k] = self.n.get(k, 0) + 1
        t = self.name == "trouble"
        model = req["model"]

        def say(text: str) -> tuple[int, str, bytes]:
            return 200, "text/event-stream", sse(model, [(text, "stop")])
        if k == "analysis":
            if t and i == 1:
                return 500, "application/json", b'{"error": {"message": "stub: internal error", "code": 500}}'
            if t and i == 2:
                return say("Sure! The task is a classification of flowers.")
            return say(json.dumps({"Task Type": "Classification", "Data Type": "Tabular", "Brief Description": "Flowers.",
                                   "Dataset Description": "train.csv, test.csv", "Submission Specifications": "id and the class",
                                   "Submission channel number to each sample": 1, "Metric Evaluation Description": "Accuracy.",
                                   "Metric Name": "accuracy", "Metric Direction": True, "Longer time limit required": False}))
        if k == "problems":
            return say(json.dumps({f"Weak baseline {i}": {"problem": "The model is plain.", "reason": "It can do better."}}))
        if k == "hypotheses":
            names = [ln.split(". ", 1)[1] for ln in req["messages"][-1]["content"].splitlines()
                     if ln.startswith("## ") and ". " in ln and ln[3:4].isdigit()]
            score = 9.5 if (t and i == 1) else 9
            return say(json.dumps({nm: {"reason": "Plain model.", "component": "Workflow",
                                        "hypothesis": f"More trees help ({nm}).",
                                        "evaluation": {"alignment_score": score, "impact_score": 8 - j, "novelty_score": 5,
                                                       "feasibility_score": 10, "risk_reward_balance_score": 8}}
                                   for j, nm in enumerate(names)}))
        if k == "task":
            return say(json.dumps({"description": f"### Plan {i}\nLoad the data, a random forest, write the files.",
                                   "packages": ["pandas", "scikit-learn"]}))
        if k == "coder":
            code = CODE.strip().replace("TREES", str(20 + 10 * i))
            if t and i == 1:
                code = BAD
            if t and i == 2:
                full = "Here is the code.\n```python\n" + code + "\n```\n"
                return 200, "text/event-stream", sse(model, [(full[:300], "length")])
            if t and i == 3:
                full = "Here is the code.\n```python\n" + code + "\n```\n"
                return say(full[300:])
            return say("Here is the code.\n```python\n" + code + "\n```\n")
        if k == "coder_eval":
            ok = "Code ran successfully" in req["messages"][-1]["content"]
            fb = {"execution": "ran" if ok else "failed", "return_checking": "ok" if ok else "no scores",
                  "code": "[Code analysis] fine" if ok else "[Code analysis] broken", "final_decision": ok}
            if t and i == 1:
                del fb["code"]
            return say("```json\n" + json.dumps(fb) + "\n```")
        if k == "runner_eval":
            return say(json.dumps({"execution": "ok", "return_checking": "ok", "code": "fine", "acceptable": True,
                                   "hyperparameter_tuning_suggestion": "", "hyperparameter_tuning_decision": False}))
        if k == "feedback":
            return say(json.dumps({"Observations": "It scored.", "Feedback for Hypothesis": "Confirmed.",
                                   "New Hypothesis": "More trees.", "Reasoning": "Better.", "Replace Best Result": "yes",
                                   "Code Change Summary": "trees", "Evaluation Aligned With Task": "yes",
                                   "EDA Improvement": "no", "Acceptable": "yes"}))
        return 400, "application/json", json.dumps({"error": {"message": f"stub: unknown call {k}"}}).encode()
