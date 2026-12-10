"""The recording run's 11 tasks (a smoke task + 10), made offline at image build from scikit-learn's bundled and
generated datasets (no download, no Kaggle account), in the folder shape R&D-Agent's custom data science scenario
reads (`rdagent/scenarios/data_science/example/README.md`: `<local_data_path>/<competition>/description.md` and the
data files beside it).

    python -I make_tasks.py <out dir>

<out dir>/<task>/                description.md, train.csv, test.csv, sample_submission.csv (what R&D-Agent sees)
<out dir>/answers/<task>.csv     the held-out targets (outside the data path R&D-Agent reads; never shown to it)
<out dir>/tasks.json             the tasks in run order: name, the files' sha256

Every split is fixed (random_state 0), and the CSVs are written by the image's pandas, so the bytes are the same at
every build (tasks.json pins them; record-rd-agent.sh compares). No `eval/` folder: R&D-Agent's test-set grading
(`TestEval`) stays off, as for a custom dataset without one.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn import datasets
from sklearn.model_selection import train_test_split

OUT = Path(sys.argv[1])

DESC = """# {title}

## Task Description

{task}

## Objective

{objective}

## Data Description

- `train.csv`: {n_train} rows. Columns: `id`, {features}, and the target column(s) {targets}.
- `test.csv`: {n_test} rows. Columns: `id` and the same features; the target column(s) are missing.
- `sample_submission.csv`: the submission format: `id` and {targets}, one row per test row.

## Evaluation

{evaluation}

## Submission Format

A CSV file `submission.csv` with the header `id,{target_header}` and one row per row of `test.csv`, in the same
order as `sample_submission.csv`.
"""


def frame(bunch, target: str, names: bool = False) -> pd.DataFrame:
    X = pd.DataFrame(bunch.data, columns=[str(c).replace(" ", "_") for c in bunch.feature_names])
    if bunch.target.ndim == 1:
        X[target] = np.array(bunch.target_names)[bunch.target] if names else bunch.target
    else:
        for i, name in enumerate(bunch.target_names):
            X[name] = bunch.target[:, i]
    return X


def tabular(name: str, title: str, df: pd.DataFrame, targets: list[str], classify: bool, task: str,
            objective: str, evaluation: str) -> dict:
    df = df.copy()
    df.insert(0, "id", range(len(df)))
    train, test = train_test_split(df, test_size=0.25, random_state=0,
                                   stratify=df[targets[0]] if classify else None)
    d = OUT / name
    d.mkdir(parents=True, exist_ok=True)
    train.sort_values("id").to_csv(d / "train.csv", index=False)
    test.sort_values("id").drop(columns=targets).to_csv(d / "test.csv", index=False)
    sample = test.sort_values("id")[["id", *targets]].copy()
    for t in targets:
        sample[t] = train[t].mode()[0] if classify else round(float(train[t].mean()), 3)
    sample.to_csv(d / "sample_submission.csv", index=False)
    (OUT / "answers").mkdir(parents=True, exist_ok=True)
    test.sort_values("id")[["id", *targets]].to_csv(OUT / "answers" / f"{name}.csv", index=False)
    features = [c for c in df.columns if c not in ("id", *targets)]
    shown = ", ".join(f"`{c}`" for c in features) if len(features) <= 12 else \
        f"{len(features)} numeric features (`{features[0]}` to `{features[-1]}`)"
    (d / "description.md").write_text(DESC.format(
        title=title, task=task, objective=objective, n_train=len(train), n_test=len(test), features=shown,
        targets=", ".join(f"`{t}`" for t in targets), evaluation=evaluation, target_header=",".join(targets)), "utf-8")
    return {"name": name}


ACC = "Classification accuracy on the test set (higher is better)."
RMSE = "Root mean squared error on the test set (lower is better)."
tasks = [
    # smoke
    tabular("iris", "Iris species", frame(datasets.load_iris(), "species", names=True), ["species"], True,
            "Predict the species of each iris flower from its four measurements (cm).",
            "Classify each flower in `test.csv` as setosa, versicolor or virginica.", ACC),
    tabular("wine", "Wine cultivars", frame(datasets.load_wine(), "cultivar"), ["cultivar"], True,
            "Predict the cultivar (0, 1 or 2) of each wine from its chemical analysis.",
            "Classify each wine in `test.csv`.", ACC),
    tabular("breast_cancer", "Breast cancer diagnosis", frame(datasets.load_breast_cancer(), "benign"), ["benign"],
            True, "Predict whether each tumour is benign (1) or malignant (0) from features of its cell nuclei.",
            "Give, for each tumour in `test.csv`, the probability that it is benign (target 1).",
            "ROC AUC on the test set (higher is better)."),
    tabular("digits", "Handwritten digits", frame(datasets.load_digits(), "digit"), ["digit"], True,
            "Recognise the handwritten digit (0 to 9) of each 8x8 image, given as 64 pixel columns (0 to 16).",
            "Classify each image in `test.csv`.", ACC),
    tabular("diabetes", "Diabetes progression", frame(datasets.load_diabetes(), "progression"), ["progression"],
            False, "Predict a quantitative measure of disease progression one year after baseline from ten "
            "baseline variables (already centred and scaled).", "Predict `progression` for each patient in "
            "`test.csv`.", RMSE),
    tabular("linnerud", "Linnerud exercise", frame(datasets.load_linnerud(), "unused"), ["Chins", "Situps", "Jumps"],
            False, "Predict three exercise results of middle-aged men from their weight, waist and pulse; the "
            "data set has only 20 men.", "Predict `Chins`, `Situps` and `Jumps` for each man in `test.csv`.",
            "Mean absolute error over the three targets on the test set (lower is better)."),
]
X, y = datasets.make_friedman1(n_samples=2000, n_features=10, noise=1.0, random_state=0)
tasks.append(tabular("friedman1", "Friedman #1 regression", pd.DataFrame(X, columns=[f"x{i}" for i in range(10)])
                     .assign(y=y), ["y"], False, "Predict a synthetic target from ten uniform features, only five "
                     "of which matter.", "Predict `y` for each row in `test.csv`.", RMSE))
X, y = datasets.make_classification(n_samples=3000, n_features=20, n_informative=6, weights=[0.9, 0.1],
                                    random_state=0)
tasks.append(tabular("imbalanced", "Imbalanced binary classification",
                     pd.DataFrame(X, columns=[f"f{i}" for i in range(20)]).assign(label=y), ["label"], True,
                     "Predict a binary label from 20 numeric features; about one row in ten is positive.",
                     "Predict `label` (0 or 1) for each row in `test.csv`.",
                     "F1 score of the positive class on the test set (higher is better)."))
X, y = datasets.make_hastie_10_2(n_samples=4000, random_state=0)
tasks.append(tabular("hastie", "Hastie 10.2", pd.DataFrame(X, columns=[f"x{i}" for i in range(10)])
                     .assign(label=y.astype(int)), ["label"], True, "Predict a label (1 or -1) from ten standard "
                     "normal features.", "Predict `label` for each row in `test.csv`.", ACC))
X, y = datasets.make_moons(n_samples=1500, noise=0.3, random_state=0)
tasks.append(tabular("moons", "Two moons", pd.DataFrame(X, columns=["x0", "x1"]).assign(label=y), ["label"], True,
                     "Predict which of two interleaving half circles each noisy 2-D point belongs to.",
                     "Predict `label` (0 or 1) for each point in `test.csv`.", ACC))
X, y = datasets.make_regression(n_samples=1200, n_features=15, n_informative=8, noise=10.0, random_state=0)
tasks.append(tabular("sparse_regression", "Sparse linear regression",
                     pd.DataFrame(X, columns=[f"f{i}" for i in range(15)]).assign(target=y), ["target"], False,
                     "Predict a noisy linear target from 15 features, eight of which are informative.",
                     "Predict `target` for each row in `test.csv`.", RMSE))

for t in tasks:
    root = OUT / t["name"]
    t["files"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.iterdir()) if p.is_file()}
(OUT / "tasks.json").write_text(json.dumps(tasks, indent=1) + "\n", "utf-8")
print(f"{len(tasks)} tasks in {OUT}: " + ", ".join(t["name"] for t in tasks))
