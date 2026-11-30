"""Run with: python test_leadlink.py"""
import unittest

from leadlink import (Lead, canonical, link, norm_company, norm_email, norm_name,
                      norm_phone, score, within_one_edit)
from synth import generate


def groups(leads, **kw):
    return sorted(sorted(l.id for l in c) for c in link(leads, **kw).clusters())


class Normalizing(unittest.TestCase):
    def test_email(self):
        self.assertEqual(norm_email(" Bob.Lee+demo@Gmail.com ")[0], "boblee@gmail.com")
        self.assertEqual(norm_email("Bob.Lee+x@acme.io")[0], "bob.lee@acme.io")
        self.assertEqual(norm_email("info@acme.io")[2], "role")
        self.assertEqual(norm_email("not an email"), ("", "", ""))

    def test_phone(self):
        for raw in ("(415) 555-0142", "+1 415 555 0142", "415.555.0142", "4155550142 x12"):
            self.assertEqual(norm_phone(raw), "4155550142")
        self.assertEqual(norm_phone("555-0142"), "")

    def test_company(self):
        for raw in ("Acme Inc.", "ACME, INC.", "acme", "https://www.acme.com", "The Acme Co."):
            self.assertEqual(norm_company(raw), "acme")
        self.assertNotEqual(norm_company("Acme Labs"), norm_company("Acme"))

    def test_name(self):
        self.assertEqual(norm_name("Okafor, Robert"), ("robert", "okafor"))
        self.assertEqual(norm_name("Dr. Robert J. Okafor"), ("robert", "okafor"))

    def test_one_edit(self):
        self.assertTrue(within_one_edit("okafor", "okaofr"))
        self.assertTrue(within_one_edit("okafor", "okafr"))
        self.assertFalse(within_one_edit("okafor", "okoro"))


class Scoring(unittest.TestCase):
    def test_name_conflict_beats_shared_email(self):
        a = Lead("a", "Dana Whitfield", "team@acme.io", "Acme")
        b = Lead("b", "Priya Raman", "team@acme.io", "Acme")
        self.assertLess(score(a, b)[0], 0)

    def test_nickname_and_plus_tag(self):
        a = Lead("a", "Robert Okafor", "robert.okafor@acme.io")
        b = Lead("b", "Bob Okafor", "Robert.Okafor+demo@acme.io")
        self.assertGreaterEqual(score(a, b)[0], 0.6)

    def test_same_name_other_company_is_not_enough(self):
        a = Lead("a", "John Smith", "jsmith@acme.io", "Acme")
        b = Lead("b", "John Smith", "john@other.com", "Other")
        self.assertLess(score(a, b)[0], 0.5)


class Linking(unittest.TestCase):
    def test_switchboard_does_not_merge_coworkers(self):
        leads = [Lead("a", "Dana Whitfield", "dana@acme.io", "Acme", "415-555-0100"),
                 Lead("b", "Priya Raman", "priya@acme.io", "Acme", "415-555-0100")]
        self.assertEqual(groups(leads), [["a"], ["b"]])

    def test_phone_links_personal_address_to_work_record(self):
        leads = [Lead("a", "Robert Okafor", "robert.okafor@acme.io", "Acme", "(415) 555-0142"),
                 Lead("b", "Okafor, Bob", "bobokafor77@gmail.com", "", "415.555.0142")]
        self.assertEqual(groups(leads), [["a", "b"]])

    def test_namesakes_with_two_mailboxes_stay_apart(self):
        leads = [Lead("a", "John Smith", "jsmith@acme.io", "Acme"),
                 Lead("b", "John Smith", "jsmith2@acme.io", "Acme"),
                 Lead("c", "John Smith", "info@acme.io", "Acme")]
        # c could be either John, so it joins neither
        self.assertEqual(groups(leads), [["a"], ["b"], ["c"]])

    def test_name_and_company_link_when_unambiguous(self):
        leads = [Lead("a", "Dana Whitfield", "dana.whitfield@acme.io", "Acme"),
                 Lead("b", "Dana Whitfield", "info@acme.io", "Acme Inc.")]
        self.assertEqual(groups(leads), [["a", "b"]])
        self.assertEqual(groups(leads, weak_at=None), [["a"], ["b"]])

    def test_cluster_check_stops_a_chain(self):
        # a-b share a phone, b-c share a personal address, c-d share a phone.
        # Each link is fine alone, but a and d are different mailboxes at one
        # domain, so the chain must break somewhere.
        leads = [Lead("a", "John Smith", "jsmith@acme.io", "Acme", "415-555-0101"),
                 Lead("b", "John Smith", "johnsmith9@gmail.com", "", "415-555-0101"),
                 Lead("c", "John Smith", "johnsmith9@gmail.com", "", "415-555-0202"),
                 Lead("d", "John Smith", "jsmith2@acme.io", "Acme", "415-555-0202")]
        res = link(leads)
        where = res.cluster_of()
        self.assertNotEqual(where["a"], where["d"])
        self.assertEqual(len(res.refused), 1)
        self.assertEqual(len(link(leads, cluster_check=False).clusters()), 1)

    def test_two_mailbox_spellings_of_one_person(self):
        leads = [Lead("a", "John Smith", "jsmith@acme.io", "Acme", "415-555-0142"),
                 Lead("b", "John Smith", "john.smith@acme.io", "Acme", "415-555-0142")]
        self.assertEqual(groups(leads), [["a", "b"]])

    def test_canonical_prefers_work_email(self):
        leads = [Lead("a", "Okafor, Bob", "bobokafor77@gmail.com", "", "415.555.0142"),
                 Lead("b", "Robert Okafor", "robert.okafor@acme.io", "Acme", "(415) 555-0142")]
        c = canonical(link(leads).clusters()[0])
        self.assertEqual(c["email"], "robert.okafor@acme.io")
        self.assertEqual(c["company"], "Acme")

    def test_order_does_not_change_the_answer(self):
        leads, _ = generate(300, seed=7)
        as_sets = lambda ls: {frozenset(l.id for l in c) for c in link(ls).clusters()}
        self.assertEqual(as_sets(leads), as_sets(list(reversed(leads))))


class OnSyntheticData(unittest.TestCase):
    def test_precision_floor(self):
        leads, truth = generate(1500, seed=11)
        wrong = right = 0
        for cluster in link(leads).clusters():
            ids = [truth[l.id] for l in cluster]
            for i in range(len(ids)):
                for j in range(i + 1, len(ids)):
                    if ids[i] == ids[j]:
                        right += 1
                    else:
                        wrong += 1
        self.assertGreater(right, 1000)
        self.assertGreater(right / (right + wrong), 0.99)


if __name__ == "__main__":
    unittest.main()
