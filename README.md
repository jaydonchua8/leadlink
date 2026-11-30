# leadlink

Decide which lead records are the same person, without merging two different people.

Leads arrive from forms, list imports and enrichment tools, and the same person shows up several times: once as "Bob Okafor" with a work address, once as "Okafor, Robert" with a Gmail address and the same phone number in a different format. Routing, scoring and outbound all get worse when those are treated as separate people. The obvious fixes go wrong in the other direction. Matching on phone merges everyone behind a company switchboard, and matching on email merges everyone who wrote in from `info@`.

I built this after reading an intern posting about writing scripts to enrich and qualify leads at scale, from a company whose stack notes mention identity graphs for enrichment. `leadlink` is the small core of that problem: one file, about 400 lines of Python, no dependencies.

## Results

`python3 bench.py` generates 4,000 people per seed across 5 seeds (37,845 records, 26,848 true duplicate pairs) and compares methods on pairwise precision and recall.

| method | precision | recall | wrong pairs | clusters mixing two people |
|---|---|---|---|---|
| exact email | 82.12% | 45.1% | 2636 | 351 |
| email or phone | 4.19% | 63.4% | 389685 | 1277 |
| pair score >= 0.60 only | 99.67% | 67.0% | 60 | 27 |
| pair score >= 0.50 only | 98.67% | 85.5% | 310 | 80 |
| leadlink, strong links only | 99.70% | 66.3% | 53 | 26 |
| leadlink, no numbered mailbox rule | 99.37% | 84.5% | 143 | 56 |
| leadlink | 99.52% | 83.1% | 107 | 45 |

The comparison I care about is the last row against "pair score >= 0.50 only". Both accept links that rest on name and company alone. Lowering the threshold gets 85.5% recall with 310 wrong pairs. Accepting those links only when they are unambiguous gets 83.1% recall with 107 wrong pairs.

Speed in the same run: 47,503 records linked in 8.48 s, about 5,600 records per second, single process.

## How it works

1. **Normalize.** Emails are lowercased, `+tags` are removed, Gmail dots are removed, and addresses like `info@` and `sales@` are marked as role mailboxes. Phones are reduced to 10 digits. Company names lose suffixes and punctuation, so "ACME, INC." and `https://www.acme.com` both become `acme`. Names handle "Last, First", titles, middle initials and a nickname table.
2. **Block.** Pairs are only compared when they share an email, a phone, or a last name prefix plus company. Blocks over 400 records are skipped and counted.
3. **Score pairs.** Same personal mailbox adds 0.60, same phone 0.30, compatible name 0.30 to 0.35, same company 0.15, a shared role mailbox 0.15. A conflicting name ends the comparison. Two different mailboxes at one company domain subtract 0.40 unless both look like spellings of the same name (`jsmith` and `john.smith`).
4. **Merge strong links, best first, with a cluster check.** A merge is refused if any record on one side conflicts with any record on the other. This stops a chain of good links from joining two people.
5. **Merge weak links only when unambiguous.** A link scoring 0.50 to 0.60 is name plus company and nothing else. If a cluster has weak links to two clusters that conflict with each other, it could be either person, so it joins neither. A cluster holding a numbered work address such as `jsmith2@` is also left alone, because the number says a namesake works there.

`link()` returns the clusters, every accepted link with its score and reasons, and every refused link. `canonical()` builds one merged record per cluster.

```
$ python3 leadlink.py example_leads.csv
person 1: Robert Okafor <robert.okafor@northpine.io> Northpine Inc.  records=L1,L2,L3
person 2: Dana Whitfield <dana.whitfield@northpine.io> Northpine  records=L4,L6
person 3: Priya Raman <priya@northpine.io> Northpine Inc  records=L5,L8
person 4: Dana Whitfield <dwhitfield@harborlane.com> Harbor Lane LLC  records=L7
  linked L1 ~ L2  score 1.05  (email, name, company)
  linked L1 ~ L3  score 0.65  (phone, name)
  linked L4 ~ L6  score 0.50  (name, company)
  linked L5 ~ L8  score 0.50  (name, company)
```

In that file L4 and L5 share a switchboard number and L6 and L8 share `info@`, and neither pair is merged.

## What did not work as well as I expected

- The cluster check in step 4 barely matters on this data. It takes wrong pairs from 60 to 53. The pair score already rejects most of what it would catch. I kept it because the chain case is real (there is a test for it), but I would not claim it as the main result.
- My first test for order independence failed. Reversing the input changed which of two tied weak links was accepted. Ties are now broken by lead id.
- The numbered mailbox rule helps (143 wrong pairs to 107) but costs recall (84.5% to 83.1%), and it is the rule most likely to be flattered by my generator, which numbers namesakes the way many companies do.
- The 107 remaining wrong pairs are mostly two people with the same name at the same company where only one of their mailboxes appears in the data. I do not see a way to separate those from these fields alone.
- Most of the missed 16.9% are records with a personal address, no company and no shared phone. Name alone is not enough to link them, and I think refusing is correct.

## Limits

- All data is synthetic and I wrote both the generator and the matcher, so the numbers show the method behaves as designed on the cases I thought of. They do not show how it does on real CRM exports.
- It is not connected to any CRM, enrichment tool or product. Input is a CSV with `id,name,email,company,phone`.
- The weights and thresholds are set by hand, not learned.
- The nickname table is short and English only. Phone handling assumes US numbers.
- It links people, not accounts. Parent and subsidiary companies are out of scope.
- Everything is in memory and batch. There is no incremental mode for matching one new lead against an existing set.

## Run it

```
python3 test_leadlink.py
python3 bench.py
python3 leadlink.py example_leads.csv
```

Python 3.9 or newer. Nothing to install. `bench.py` takes about a minute.
