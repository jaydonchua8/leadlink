"""Compare four ways of deciding which lead records are the same person.

Prints pairwise precision and recall against the generator's ground truth, the
number of output clusters that contain two different people, and throughput.
Writes bench_results.json.
"""
import json
import time
from collections import Counter, defaultdict

from leadlink import link
from synth import generate

SEEDS = [1, 2, 3, 4, 5]
N_PEOPLE = 4000


def union_baseline(leads, keys_of):
    parent = list(range(len(leads)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    first = {}
    for i, lead in enumerate(leads):
        for k in keys_of(lead):
            if k in first:
                parent[find(i)] = find(first[k])
            else:
                first[k] = i
    return {l.id: find(i) for i, l in enumerate(leads)}


def raw_email(lead):
    e = lead.raw["email"].strip().lower()
    return ["e:" + e] if e else []


def email_or_phone(lead):
    digits = "".join(ch for ch in lead.raw["phone"] if ch.isdigit())[-10:]
    return raw_email(lead) + (["p:" + digits] if digits else [])


def evaluate(assign, truth):
    """Pairwise precision/recall and the count of clusters mixing people."""
    by_cluster, by_person = defaultdict(list), Counter(truth.values())
    for lid, c in assign.items():
        by_cluster[c].append(truth[lid])
    pairs = lambda n: n * (n - 1) // 2
    predicted = sum(pairs(len(m)) for m in by_cluster.values())
    correct = sum(pairs(n) for m in by_cluster.values() for n in Counter(m).values())
    actual = sum(pairs(n) for n in by_person.values())
    mixed = sum(1 for m in by_cluster.values() if len(set(m)) > 1)
    return {"predicted": predicted, "correct": correct, "actual": actual, "mixed": mixed}


METHODS = [
    ("exact email", lambda leads: union_baseline(leads, raw_email)),
    ("email or phone", lambda leads: union_baseline(leads, email_or_phone)),
    ("pair score >= 0.60 only", lambda leads: link(leads, weak_at=None, cluster_check=False).cluster_of()),
    ("pair score >= 0.50 only", lambda leads: link(leads, merge_at=0.50, cluster_check=False).cluster_of()),
    ("leadlink, strong links only", lambda leads: link(leads, weak_at=None).cluster_of()),
    ("leadlink, no numbered mailbox rule", lambda leads: link(leads, numbered_mailbox=False).cluster_of()),
    ("leadlink", lambda leads: link(leads).cluster_of()),
]


def main():
    totals = {name: Counter() for name, _ in METHODS}
    n_records = 0
    for seed in SEEDS:
        leads, truth = generate(N_PEOPLE, seed)
        n_records += len(leads)
        for name, fn in METHODS:
            totals[name].update(evaluate(fn(leads), truth))
    print("%d people per seed, %d seeds, %d records, %d true duplicate pairs" % (
        N_PEOPLE, len(SEEDS), n_records, totals["leadlink"]["actual"]))
    print()
    print("| method | precision | recall | wrong pairs | clusters mixing two people |")
    print("|---|---|---|---|---|")
    results = {"people_per_seed": N_PEOPLE, "seeds": SEEDS, "records": n_records,
               "true_pairs": totals["leadlink"]["actual"], "methods": {}}
    for name, _ in METHODS:
        t = totals[name]
        p = t["correct"] / t["predicted"] if t["predicted"] else 1.0
        r = t["correct"] / t["actual"]
        wrong = t["predicted"] - t["correct"]
        print("| %s | %.2f%% | %.1f%% | %d | %d |" % (name, 100 * p, 100 * r, wrong, t["mixed"]))
        results["methods"][name] = {"precision": round(p, 5), "recall": round(r, 4),
                                    "wrong_pairs": wrong, "mixed_clusters": t["mixed"]}
    print()
    leads, _ = generate(25000, 9)
    t0 = time.perf_counter()
    res = link(leads)
    dt = time.perf_counter() - t0
    print("speed: %d records linked in %.2f s (%d records/s), %d oversized blocks skipped" % (
        len(leads), dt, len(leads) / dt, res.skipped_blocks))
    results["speed"] = {"records": len(leads), "seconds": round(dt, 2),
                        "records_per_s": int(len(leads) / dt),
                        "skipped_blocks": res.skipped_blocks}
    with open("bench_results.json", "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
