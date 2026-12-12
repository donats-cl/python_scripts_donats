"""Dataset building + a simple linear model (logistic regression).

One row = one match of the hero. Features = which shop items the player owned
at the end of the match (binary). Target = won. Predicting a build is then
just: build its item vector, read P(win).
"""
import json
import os
from collections import Counter

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score

import deadlock_api as api
import fetch_data

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "models")

MIN_SUPPORT = 20   # an item must appear in >= this many matches to be a feature


def _final_items(row):
    """Item ids the player owned at the end (skip consumed components: flags==1)."""
    ids = row.get("item_ids") or []
    flags = row.get("item_flags") or []
    return {
        iid
        for i, iid in enumerate(ids)
        if (flags[i] if i < len(flags) else 0) != 1
    }


def load_rows(hero_name):
    with open(fetch_data.raw_path(hero_name), encoding="utf-8") as f:
        return json.load(f)


def build_dataset(hero_name, min_support=MIN_SUPPORT):
    by_name, _ = api.shop_items()
    shop_ids = set(by_name.values())   # keep only real purchasable items
    rows = load_rows(hero_name)
    item_sets = [_final_items(r) & shop_ids for r in rows]
    y = np.array([1 if r["won"] else 0 for r in rows], dtype=int)

    counter = Counter()
    for s in item_sets:
        counter.update(s)
    feature_ids = sorted(iid for iid, c in counter.items() if c >= min_support)
    col = {iid: j for j, iid in enumerate(feature_ids)}

    X = np.zeros((len(rows), len(feature_ids)), dtype=np.float32)
    for r, s in enumerate(item_sets):
        for iid in s:
            j = col.get(iid)
            if j is not None:
                X[r, j] = 1.0
    return X, y, feature_ids


def train(hero_name, C=1.0):
    X, y, feature_ids = build_dataset(hero_name)
    if not feature_ids:
        raise SystemExit("No frequent items found; fetch more matches first.")

    clf = LogisticRegression(C=C, max_iter=2000, class_weight="balanced")
    clf.fit(X, y)
    acc = clf.score(X, y)
    try:
        cv = cross_val_score(clf, X, y, cv=3, scoring="accuracy").mean()
    except Exception:
        cv = float("nan")
    base = float(y.mean())

    print(f"matches={len(y)}  features(items)={len(feature_ids)}")
    print(f"train accuracy={acc:.3f}  cv3 accuracy={cv:.3f}  baseline(winrate)={base:.3f}")

    _, id2name = api.shop_items()
    coefs = clf.coef_[0]
    order = np.argsort(coefs)
    print("Most win-linked items:")
    for j in order[-5:][::-1]:
        print(f"   {coefs[j]:+.3f}  {id2name.get(feature_ids[j], feature_ids[j])}")
    print("Most loss-linked items:")
    for j in order[:5]:
        print(f"   {coefs[j]:+.3f}  {id2name.get(feature_ids[j], feature_ids[j])}")

    os.makedirs(MODELS, exist_ok=True)
    path = os.path.join(MODELS, hero_name.lower() + ".joblib")
    joblib.dump({"model": clf, "feature_ids": feature_ids, "baseline": base}, path)
    print(f"Saved model -> {path}")
    return path


def predict(hero_name, item_ids):
    path = os.path.join(MODELS, hero_name.lower() + ".joblib")
    if not os.path.exists(path):
        raise SystemExit(f"No model for {hero_name}. Run: python main.py train {hero_name}")
    bundle = joblib.load(path)
    clf, feature_ids, base = bundle["model"], bundle["feature_ids"], bundle["baseline"]

    col = {iid: j for j, iid in enumerate(feature_ids)}
    x = np.zeros((1, len(feature_ids)), dtype=np.float32)
    known, unknown = [], []
    for iid in dict.fromkeys(item_ids):
        if iid in col:
            x[0, col[iid]] = 1.0
            known.append(iid)
        else:
            unknown.append(iid)

    p = float(clf.predict_proba(x)[0, 1])
    return p, base, known, unknown


def item_winrates(hero_name):
    """{item_id: (matches, winrate)} over the hero dataset (shop items only)."""
    by_name, _ = api.shop_items()
    shop_ids = set(by_name.values())
    rows = load_rows(hero_name)
    stats = {}
    for r in rows:
        for iid in _final_items(r) & shop_ids:
            n, w = stats.get(iid, (0, 0))
            stats[iid] = (n + 1, w + (1 if r["won"] else 0))
    return {iid: (n, w / n) for iid, (n, w) in stats.items()}


def model_coefs(hero_name):
    """{item_id: coef} from the saved model, plus its baseline."""
    path = os.path.join(MODELS, hero_name.lower() + ".joblib")
    if not os.path.exists(path):
        return {}, 0.5
    bundle = joblib.load(path)
    coefs = dict(zip(bundle["feature_ids"], bundle["model"].coef_[0]))
    return coefs, bundle["baseline"]
