"""The recording run's 11 tasks (a smoke task + 10), made offline at image build: AIDE's own two examples and
scikit-learn's bundled datasets (no download, no Kaggle account).

    python -I make_tasks.py <aide example_tasks dir> <out dir>

<out dir>/<task>/data/   what AIDE gets as data_dir (train.csv, test.csv, sample_submission.csv, or AIDE's files)
<out dir>/<task>/answers.csv  the held-out targets (outside data_dir; for grading only, never shown to AIDE)
<out dir>/tasks.json     the tasks in run order: name, goal, eval, the files' sha256

Every split is fixed (random_state 0), and the CSVs are written by pandas 2.1.4 from the image's lock, so the bytes
are the same at every build (tasks.json pins them; record-aide.sh compares). Each goal and eval is checked to come
back unchanged through OmegaConf's command-line parsing, which AIDE's overrides go through: a ": " would make a
dict of it, " #" would cut it, a bare number would become an int (research/aide-versions/README.md).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from omegaconf import OmegaConf
from sklearn import datasets
from sklearn.model_selection import train_test_split

EXAMPLES, OUT = Path(sys.argv[1]), Path(sys.argv[2])
SUB = "Save the test predictions to ./working/submission.csv in the format of sample_submission.csv."


def frame(bunch, target: str) -> pd.DataFrame:
    X = pd.DataFrame(bunch.data, columns=[str(c).replace(" ", "_") for c in bunch.feature_names])
    if bunch.target.ndim == 1:
        X[target] = bunch.target if not hasattr(bunch, "target_names") or target != "species" \
            else np.array(bunch.target_names)[bunch.target]
    else:
        for i, name in enumerate(bunch.target_names):
            X[name] = bunch.target[:, i]
    return X


def tabular(name: str, df: pd.DataFrame, targets: list[str], classify: bool, goal: str, eval_: str) -> dict:
    df = df.copy()
    df.insert(0, "id", range(len(df)))
    train, test = train_test_split(df, test_size=0.25, random_state=0,
                                   stratify=df[targets[0]] if classify else None)
    d = OUT / name / "data"
    d.mkdir(parents=True, exist_ok=True)
    train.sort_values("id").to_csv(d / "train.csv", index=False)
    test.sort_values("id").drop(columns=targets).to_csv(d / "test.csv", index=False)
    sample = test.sort_values("id")[["id", *targets]].copy()
    for t in targets:
        sample[t] = train[t].mode()[0] if classify else round(float(train[t].mean()), 3)
    sample.to_csv(d / "sample_submission.csv", index=False)
    test.sort_values("id")[["id", *targets]].to_csv(OUT / name / "answers.csv", index=False)
    return {"name": name, "goal": goal, "eval": eval_}


def example(name: str, goal: str, eval_: str) -> dict:
    d = OUT / name / "data"
    shutil.copytree(EXAMPLES / name, d)
    return {"name": name, "goal": goal, "eval": eval_}


tasks = [
    # smoke
    tabular("iris", frame(datasets.load_iris(), "species"), ["species"], True,
            f"Predict the species of each iris flower in test.csv from its four measurements. {SUB}",
            "Classification accuracy on the test set (higher is better)."),
    # AIDE's examples (goal and eval as its README runs house_prices; bitcoin's from its task file)
    example("house_prices", "Predict the sales price for each house",
            "Use the RMSE metric between the logarithm of the predicted and observed values."),
    example("bitcoin_price", "Build a timeseries forecasting model for bitcoin close price.",
            "Root-Mean-Squared-Error (RMSE) between the logarithm of the predicted value and the logarithm of the "
            "observed price."),
    tabular("wine", frame(datasets.load_wine(), "cultivar"), ["cultivar"], True,
            f"Predict the cultivar (0, 1 or 2) of each wine in test.csv from its chemical analysis. {SUB}",
            "Classification accuracy on the test set (higher is better)."),
    tabular("breast_cancer", frame(datasets.load_breast_cancer(), "benign"), ["benign"], True,
            f"Predict the probability that each tumour in test.csv is benign (target 1) from the cell nuclei "
            f"features. {SUB}", "ROC AUC on the test set (higher is better)."),
    tabular("digits", frame(datasets.load_digits(), "digit"), ["digit"], True,
            f"Recognise the handwritten digit (0 to 9) of each 8x8 image in test.csv, given as 64 pixel columns. {SUB}",
            "Classification accuracy on the test set (higher is better)."),
    tabular("diabetes", frame(datasets.load_diabetes(), "progression"), ["progression"], False,
            f"Predict the disease progression one year after baseline for each patient in test.csv. {SUB}",
            "Root mean squared error on the test set (lower is better)."),
    tabular("linnerud", frame(datasets.load_linnerud(), "unused"), ["Chins", "Situps", "Jumps"], False,
            f"Predict the three exercise results (Chins, Situps, Jumps) of each man in test.csv from his "
            f"weight, waist and pulse. {SUB}", "Mean absolute error over the three targets (lower is better)."),
]
X, y = datasets.make_friedman1(n_samples=2000, n_features=10, noise=1.0, random_state=0)
tasks.append(tabular("friedman1", pd.DataFrame(X, columns=[f"x{i}" for i in range(10)]).assign(y=y), ["y"], False,
                     f"Predict the target y of each row in test.csv from the ten numeric features. {SUB}",
                     "Root mean squared error on the test set (lower is better)."))
X, y = datasets.make_classification(n_samples=3000, n_features=20, n_informative=6, weights=[0.9, 0.1],
                                    random_state=0)
tasks.append(tabular("imbalanced", pd.DataFrame(X, columns=[f"f{i}" for i in range(20)]).assign(label=y), ["label"],
                     True, f"Predict the binary label of each row in test.csv; about one row in ten is positive. "
                     f"{SUB}", "F1 score of the positive class on the test set (higher is better)."))
X, y = datasets.make_hastie_10_2(n_samples=4000, random_state=0)
tasks.append(tabular("hastie", pd.DataFrame(X, columns=[f"x{i}" for i in range(10)]).assign(label=y.astype(int)),
                     ["label"], True, f"Predict the label (1 or -1) of each row in test.csv from ten standard "
                     f"normal features. {SUB}", "Classification accuracy on the test set (higher is better)."))

for t in tasks:
    for k in ("goal", "eval"):
        back = OmegaConf.from_dotlist([f"{k}={t[k]}"])[k]
        assert back == t[k] and isinstance(back, str), f"{t['name']} {k} doesn't survive OmegaConf: {back!r}"
    root = OUT / t["name"] / "data"
    t["files"] = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in sorted(root.rglob("*")) if p.is_file()}
(OUT / "tasks.json").write_text(json.dumps(tasks, indent=1) + "\n", "utf-8")
print(f"{len(tasks)} tasks in {OUT}: " + ", ".join(t["name"] for t in tasks))
