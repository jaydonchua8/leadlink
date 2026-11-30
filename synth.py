"""Synthetic lead data with known ground truth, for bench.py and the tests.

Every record carries the id of the person who produced it. The generator is
deliberately unkind: people share names, coworkers share a switchboard number
and a role mailbox, and the same person shows up with a nickname, a typo, a
personal address or a reformatted phone number.
"""
import random

from leadlink import Lead, NICKNAMES

FIRST = ("robert william elizabeth michael james katherine thomas david daniel "
         "christopher matthew nicholas alexander samuel benjamin joseph anthony "
         "steven jennifer andrew gregory jonathan joshua patricia margaret rebecca "
         "victoria edward richard charles abigail priya wei ana omar fatima hiro "
         "elena marco sofia lucas maria ahmed chen yuki ivan nora leila diego "
         "grace henry olivia ethan chloe mason amara kofi ingrid tomas").split()
LAST = ("smith johnson williams brown jones garcia miller davis rodriguez martinez "
        "hernandez lopez gonzalez wilson anderson thomas taylor moore jackson martin "
        "lee perez thompson white harris sanchez clark ramirez lewis robinson walker "
        "young allen king wright scott torres nguyen hill flores green adams nelson "
        "baker hall rivera campbell mitchell carter roberts patel okafor whitfield "
        "raman kowalski lindqvist tanaka haddad osei novak castellano brennan "
        "fitzgerald marchetti yamamoto abernathy delacroix vasquez steinberg "
        "oyelaran petrov sandoval mcallister").split()
CO_A = ("north harbor bright iron cedar quiet blue copper swift open clear stone "
        "river summit lumen delta maple granite pine amber").split()
CO_B = ("pine lane works labs systems freight health grid loop stack ledger cloud "
        "field metrics forge path signal dock").split()
SUFFIX = ["Inc.", "Inc", "LLC", "Corp", "", "", "Co."]
FREE = ["gmail.com", "yahoo.com", "outlook.com"]
BY_FULL = {}
for _nick, _full in NICKNAMES.items():
    BY_FULL.setdefault(_full, []).append(_nick)


def _phone(rng):
    return "%03d%03d%04d" % (rng.randint(201, 989), rng.randint(200, 999), rng.randint(0, 9999))


def _fmt_phone(rng, d):
    return rng.choice([
        "(%s) %s-%s", "%s-%s-%s", "%s.%s.%s", "+1 %s %s %s", "1%s%s%s", "%s%s%s",
    ]) % (d[:3], d[3:6], d[6:])


def _typo(rng, s):
    if len(s) < 5:
        return s
    i = rng.randrange(1, len(s) - 1)
    return s[:i] + s[i + 1] + s[i] + s[i + 2:]


def generate(n_people=2000, seed=0):
    """Return (leads, truth) where truth maps lead id -> person id."""
    rng = random.Random(seed)
    n_co = max(4, n_people // 12)
    companies, seen = [], set()
    while len(companies) < n_co:
        a, b = rng.choice(CO_A), rng.choice(CO_B)
        tag = "" if (a, b) not in seen else str(len(companies))
        seen.add((a, b))
        companies.append({
            "name": (a + b + tag).capitalize(), "spaced": (a + " " + b + tag).title(),
            "domain": a + b + tag + rng.choice([".com", ".io", ".ai"]),
            "switchboard": _phone(rng), "pattern": rng.choice(["f.l", "fl", "f"]),
            "locals": set(),
        })
    # a few large companies, many small ones
    weights = [1.0 / (i + 1) ** 0.8 for i in range(n_co)]
    people = []
    for pid in range(n_people):
        co = rng.choices(companies, weights)[0]
        first, last = rng.choice(FIRST), rng.choice(LAST)
        local = {"f.l": first + "." + last, "fl": first[0] + last, "f": first}[co["pattern"]]
        n = 2
        base = local
        while local in co["locals"]:          # jsmith, jsmith2, jsmith3
            local = base + str(n)
            n += 1
        co["locals"].add(local)
        people.append({
            "pid": pid, "first": first, "last": last, "co": co,
            "work": local + "@" + co["domain"],
            "home": first + last + str(rng.randint(1, 99)) + "@" + rng.choice(FREE),
            "direct": _phone(rng) if rng.random() < 0.7 else "",
        })
    leads, truth = [], {}
    for p in people:
        for _ in range(rng.choices([1, 2, 3, 4], [0.45, 0.30, 0.15, 0.10])[0]):
            lid = "L%06d" % len(leads)
            leads.append(_record(rng, lid, p))
            truth[lid] = p["pid"]
    order = list(range(len(leads)))
    rng.shuffle(order)
    return [leads[i] for i in order], truth


def _record(rng, lid, p):
    co = p["co"]
    first, last = p["first"], p["last"]
    if first in BY_FULL and rng.random() < 0.20:
        first = rng.choice(BY_FULL[first])
    if rng.random() < 0.05:
        last = _typo(rng, last)
    elif rng.random() < 0.03:
        first = _typo(rng, first)
    style = rng.random()
    if style < 0.15:
        name = last.title() + ", " + first.title()
    elif style < 0.25:
        name = (first + " " + last).upper()
    elif style < 0.32:
        name = first.title() + " " + rng.choice("abcdejmr").upper() + ". " + last.title()
    else:
        name = first.title() + " " + last.title()
    r = rng.random()
    if r < 0.68:
        email = p["work"]
    elif r < 0.90:
        email = p["home"]
    elif r < 0.96:
        email = rng.choice(["info", "sales", "hello"]) + "@" + co["domain"]
    else:
        email = ""
    if email and rng.random() < 0.06:
        local, dom = email.split("@")
        email = local + "+" + rng.choice(["demo", "trial", "news"]) + "@" + dom
    if email and rng.random() < 0.10:
        email = email.title() if rng.random() < 0.5 else email.upper()
    personal = email.lower().endswith(tuple(FREE))
    if rng.random() < (0.45 if personal else 0.12):
        company = ""
    else:
        company = rng.choice([
            co["name"] + " " + rng.choice(SUFFIX), co["spaced"], co["name"].lower(),
            co["name"].upper() + ", INC.", co["domain"], "https://www." + co["domain"],
        ]).strip()
    phone = ""
    if rng.random() < 0.55:
        number = p["direct"] if (p["direct"] and rng.random() < 0.75) else co["switchboard"]
        phone = _fmt_phone(rng, number)
    return Lead(lid, name, email, company, phone)
