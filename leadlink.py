"""leadlink: decide which lead records are the same person.

Standard library only. See README.md.
"""
import csv
import re
import sys
from collections import defaultdict

FREE_MAIL = {
    "gmail.com", "googlemail.com", "yahoo.com", "hotmail.com", "outlook.com",
    "icloud.com", "aol.com", "proton.me", "protonmail.com", "live.com", "me.com",
}
ROLE_LOCALS = {
    "info", "sales", "hello", "contact", "admin", "support", "team", "marketing",
    "office", "billing", "hr", "jobs", "careers", "founders", "press", "help",
}
COMPANY_NOISE = {
    "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "co",
    "company", "gmbh", "plc", "the", "group", "holdings", "hq",
}
NICKNAMES = {
    "bob": "robert", "rob": "robert", "bobby": "robert", "bill": "william",
    "will": "william", "billy": "william", "liz": "elizabeth", "beth": "elizabeth",
    "mike": "michael", "jim": "james", "jimmy": "james", "kate": "katherine",
    "katie": "katherine", "kathy": "katherine", "tom": "thomas", "dave": "david",
    "dan": "daniel", "danny": "daniel", "chris": "christopher", "matt": "matthew",
    "nick": "nicholas", "alex": "alexander", "sam": "samuel", "ben": "benjamin",
    "joe": "joseph", "tony": "anthony", "steve": "steven", "stephen": "steven",
    "jen": "jennifer", "jenny": "jennifer", "andy": "andrew", "drew": "andrew",
    "greg": "gregory", "jon": "jonathan", "josh": "joshua", "pat": "patricia",
    "meg": "margaret", "maggie": "margaret", "becky": "rebecca", "vicky": "victoria",
    "ed": "edward", "ted": "edward", "rick": "richard", "rich": "richard",
    "dick": "richard", "chuck": "charles", "charlie": "charles", "abby": "abigail",
}

MERGE_AT = 0.60       # pair score needed to link two records
WEAK_AT = 0.50        # same name and company only: linked when unambiguous
MAX_BLOCK = 400       # blocks larger than this are skipped (and counted)


# ---------------------------------------------------------------- normalizing

def norm_email(raw):
    """Return (address, domain, kind). kind is 'person', 'role' or ''."""
    s = (raw or "").strip().lower()
    if s.count("@") != 1:
        return "", "", ""
    local, domain = s.split("@")
    local = local.split("+", 1)[0]
    if domain == "googlemail.com":
        domain = "gmail.com"
    if domain == "gmail.com":
        local = local.replace(".", "")
    if not local or "." not in domain:
        return "", "", ""
    kind = "role" if local in ROLE_LOCALS else "person"
    return local + "@" + domain, domain, kind


def norm_phone(raw):
    digits = re.sub(r"\D", "", raw or "")
    ext = re.search(r"(?:x|ext\.?)\s*\d+\s*$", (raw or "").lower())
    if ext:
        digits = digits[: len(digits) - len(re.sub(r"\D", "", ext.group(0)))]
    if len(digits) == 11 and digits[0] == "1":
        digits = digits[1:]
    return digits if len(digits) == 10 else ""


def norm_company(raw):
    s = re.sub(r"^https?://(www\.)?", "", (raw or "").strip().lower())
    s = s.replace("&", " and ")
    words = [w for w in re.split(r"[^a-z0-9]+", s) if w and w not in COMPANY_NOISE]
    if len(words) > 1 and words[-1] in ("com", "io", "ai", "net", "org"):
        words = words[:-1]
    return "".join(words)


def norm_name(raw):
    """Return (first, last). Handles 'Last, First', middle initials, case."""
    s = (raw or "").strip().lower()
    if "," in s:
        last, first = s.split(",", 1)
        s = first + " " + last
    parts = [p for p in re.split(r"[^a-z'\-]+", s) if p]
    parts = [p for p in parts if p not in ("mr", "mrs", "ms", "dr", "jr", "sr")]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], parts[-1]


def within_one_edit(a, b):
    """True if a and b differ by at most one insert, delete, substitute or swap."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diff = [i for i in range(la) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return (len(diff) == 2 and diff[1] == diff[0] + 1
                and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    if la > lb:
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def first_compatible(a, b):
    if not a or not b:
        return None
    if a == b or NICKNAMES.get(a, a) == NICKNAMES.get(b, b):
        return True
    if len(a) == 1 or len(b) == 1:
        return a[0] == b[0]
    return min(len(a), len(b)) >= 5 and within_one_edit(a, b)


def last_compatible(a, b):
    if not a or not b:
        return None
    return a == b or (min(len(a), len(b)) >= 5 and within_one_edit(a, b))


# -------------------------------------------------------------------- records

class Lead:
    __slots__ = ("id", "raw", "first", "last", "email", "domain", "ekind",
                 "phone", "company")

    def __init__(self, id, name="", email="", company="", phone=""):
        self.id = id
        self.raw = {"name": name, "email": email, "company": company, "phone": phone}
        self.first, self.last = norm_name(name)
        self.email, self.domain, self.ekind = norm_email(email)
        self.phone = norm_phone(phone)
        self.company = norm_company(company)

    def company_keys(self):
        keys = set()
        if self.company:
            keys.add(self.company)
        if self.domain and self.domain not in FREE_MAIL:
            keys.add(self.domain.rsplit(".", 1)[0].replace(".", "").replace("-", ""))
        return keys


def name_relation(a, b):
    """'same', 'conflict' or 'unknown' for two leads' names."""
    f = first_compatible(a.first, b.first)
    l = last_compatible(a.last, b.last)
    if f is False or l is False:
        return "conflict"
    if f and l:
        return "same"
    return "unknown"


def score(a, b):
    """Evidence that a and b are one person. Returns (score, reasons)."""
    s, why = 0.0, []
    names = name_relation(a, b)
    if names == "conflict":
        return -1.0, ["name conflict"]
    if a.email and a.email == b.email:
        if a.ekind == "person":
            s += 0.60
            why.append("email")
        else:
            s += 0.15
            why.append("role email")
    elif (a.ekind == b.ekind == "person" and a.domain == b.domain
          and a.domain not in FREE_MAIL):
        # two different personal mailboxes at one company domain
        la, lb = a.email.split("@")[0], b.email.split("@")[0]
        if not _locals_agree(la, lb, a, b):
            s -= 0.40
            why.append("different mailbox, same domain")
    if a.phone and a.phone == b.phone:
        s += 0.30
        why.append("phone")
    if names == "same":
        exact = a.first == b.first and a.last == b.last
        s += 0.35 if exact else 0.30
        why.append("name")
    if a.company_keys() & b.company_keys():
        s += 0.15
        why.append("company")
    return round(s, 2), why


def _locals_agree(la, lb, a, b):
    """jsmith and john.smith can be one person; jsmith and jsmith2 usually are not."""
    first = NICKNAMES.get(a.first, a.first) or NICKNAMES.get(b.first, b.first)
    last = a.last or b.last
    if not first or not last:
        return False
    forms = {first + "." + last, first[0] + last, first + last, first + "_" + last,
             last + "." + first, first, last, first + last[0], first + "." + last[0]}
    for nick, full in NICKNAMES.items():
        if full == first:
            forms |= {nick + "." + last, nick + last, nick}
    return la in forms and lb in forms


# ------------------------------------------------------------------- linking

def block_keys(lead):
    if lead.email:
        yield "e:" + lead.email
    if lead.phone:
        yield "p:" + lead.phone
    if lead.last:
        for c in lead.company_keys():
            yield "n:" + lead.last[:3] + ":" + c


class Result:
    def __init__(self, leads, parent, links, refused, skipped_blocks):
        self.leads = leads
        self._parent = parent
        self.links = links              # [(id_a, id_b, score, reasons)]
        self.refused = refused          # links dropped by the cluster check
        self.skipped_blocks = skipped_blocks

    def cluster_of(self):
        """Map lead id -> cluster id (the smallest lead index in the cluster)."""
        return {l.id: _find(self._parent, i) for i, l in enumerate(self.leads)}

    def clusters(self):
        out = defaultdict(list)
        for i, l in enumerate(self.leads):
            out[_find(self._parent, i)].append(l)
        return list(out.values())


def _find(parent, i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def link(leads, merge_at=MERGE_AT, weak_at=WEAK_AT, cluster_check=True,
         numbered_mailbox=True):
    """Group leads into people.

    Pairs are generated inside blocks and scored. Links at merge_at or above
    are merged best first. With cluster_check on, a merge is refused when any
    record on one side conflicts (name or mailbox) with any record on the
    other, so a chain of individually good links cannot join two people.

    Links between weak_at and merge_at (in practice: same name and same
    company, nothing else) are handled last and only when unambiguous. If a
    cluster has weak links to two clusters that conflict with each other, it
    could belong to either, so it is left alone. With numbered_mailbox on, a
    cluster holding a work address like jsmith2@ is also left alone, because
    the number says a namesake exists. Pass weak_at=None to skip this phase.
    """
    blocks = defaultdict(list)
    for i, lead in enumerate(leads):
        for k in block_keys(lead):
            blocks[k].append(i)
    pairs, skipped = set(), 0
    for group in blocks.values():
        if len(group) < 2:
            continue
        if len(group) > MAX_BLOCK:
            skipped += 1
            continue
        for x in range(len(group)):
            for y in range(x + 1, len(group)):
                pairs.add((group[x], group[y]))
    floor = merge_at if weak_at is None else min(weak_at, merge_at)
    strong, weak = [], []
    for i, j in pairs:
        s, why = score(leads[i], leads[j])
        if s >= merge_at:
            strong.append((s, i, j, why))
        elif s >= floor:
            weak.append((s, i, j, why))
    # ties are broken by lead id so the result does not depend on input order
    order = lambda t: (-t[0],) + tuple(sorted((leads[t[1]].id, leads[t[2]].id)))
    strong.sort(key=order)
    weak.sort(key=order)

    parent = list(range(len(leads)))
    members = {i: [i] for i in range(len(leads))}
    links, refused = [], []

    def conflict(ri, rj):
        return any(name_relation(leads[x], leads[y]) == "conflict"
                   or _mailbox_conflict(leads[x], leads[y])
                   for x in members[ri] for y in members[rj])

    def merge(ri, rj):
        if len(members[ri]) < len(members[rj]):
            ri, rj = rj, ri
        parent[rj] = ri
        members[ri].extend(members.pop(rj))

    for s, i, j, why in strong:
        ri, rj = _find(parent, i), _find(parent, j)
        if ri == rj:
            continue
        if cluster_check and conflict(ri, rj):
            refused.append((leads[i].id, leads[j].id, s, why))
            continue
        merge(ri, rj)
        links.append((leads[i].id, leads[j].id, s, why))

    # weak phase: decide ambiguity on the clusters as they stand now
    neighbours = defaultdict(set)
    for s, i, j, why in weak:
        ri, rj = _find(parent, i), _find(parent, j)
        if ri != rj:
            neighbours[ri].add(rj)
            neighbours[rj].add(ri)
    blocked = set()
    for r, near in neighbours.items():
        near = sorted(near)
        if numbered_mailbox and any(_numbered(leads[x]) for x in members[r]):
            blocked.add(r)      # jsmith2@ implies another J. Smith works there
        elif any(conflict(a, b) for x, a in enumerate(near) for b in near[x + 1:]):
            blocked.add(r)
    snapshot = {i: _find(parent, i) for _, i, j, _ in weak for i in (i, j)}
    for s, i, j, why in weak:
        ri, rj = _find(parent, i), _find(parent, j)
        if ri == rj:
            continue
        if snapshot[i] in blocked or snapshot[j] in blocked or conflict(ri, rj):
            refused.append((leads[i].id, leads[j].id, s, why))
            continue
        merge(ri, rj)
        links.append((leads[i].id, leads[j].id, s, why))
    return Result(leads, parent, links, refused, skipped)


def _numbered(lead):
    return (lead.ekind == "person" and lead.domain not in FREE_MAIL
            and lead.email.split("@")[0][-1].isdigit())


def _mailbox_conflict(a, b):
    if not (a.ekind == b.ekind == "person") or a.email == b.email:
        return False
    if a.domain != b.domain or a.domain in FREE_MAIL:
        return False
    return not _locals_agree(a.email.split("@")[0], b.email.split("@")[0], a, b)


def canonical(cluster):
    """One merged record for a cluster: the most common non-empty raw value per
    field, preferring a work email over a free-mail one."""
    out = {"ids": [l.id for l in cluster]}
    for field in ("name", "company", "phone"):
        vals = [l.raw[field].strip() for l in cluster if l.raw[field].strip()]
        out[field] = max(vals, key=lambda v: (vals.count(v), "," not in v, len(v))) if vals else ""
    work = [l.email for l in cluster if l.ekind == "person" and l.domain not in FREE_MAIL]
    other = [l.email for l in cluster if l.email]
    out["email"] = (work or other or [""])[0]
    return out


# ------------------------------------------------------------------------ CLI

def read_csv(path):
    with open(path, newline="") as f:
        return [Lead(r.get("id") or str(n), r.get("name", ""), r.get("email", ""),
                     r.get("company", ""), r.get("phone", ""))
                for n, r in enumerate(csv.DictReader(f), 1)]


def main(argv):
    if len(argv) != 2:
        print("usage: python leadlink.py leads.csv   (columns: id,name,email,company,phone)")
        return 2
    res = link(read_csv(argv[1]))
    for n, cluster in enumerate(sorted(res.clusters(), key=lambda c: -len(c)), 1):
        c = canonical(cluster)
        print("person %d: %s <%s> %s  records=%s" % (
            n, c["name"], c["email"], c["company"], ",".join(c["ids"])))
    for a, b, s, why in res.links:
        print("  linked %s ~ %s  score %.2f  (%s)" % (a, b, s, ", ".join(why)))
    for a, b, s, why in res.refused:
        print("  refused %s ~ %s  score %.2f  (ambiguous or conflicting)" % (a, b, s))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
