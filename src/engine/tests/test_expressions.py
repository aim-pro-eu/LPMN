"""The expression language (docs/lpmn-expressions.md): grammar §2, and evaluation §3 to §7."""
import unittest
from datetime import timedelta

import support                                                              # noqa: F401  (sets the path)
from lpmn_engine import expr as X
from lpmn_engine.expr import EvalError, ExprSyntaxError, LSet, parse, parse_effect, parse_path

ACCEPTED = r"""
1
1.5
45min
1.5h
"a \"b\" \\ \n \t"
""
true
false
null
ONLINE_ASYNC
member
group
course
process
$output.score
$attempt
$unmet
@sql_select
@G_justify
@Order
[]
[1]
[1, [2, 3]]
(1)
((1 + 2)) * 3
a.b.c
member.mastery[@c]
member.mastery
group.challenger.members
1 + 2 - 3 * 4 / 5
a == b
a != b
a < b
a <= b
a > b
a >= b
a in [b]
(a < b) == true
not a
not not a
not a == b
a and b or not c and d
people(LEARNER)
now()
min(1, 2)
all(x in s where p)
any(x in s where p)
count(x in a.b where x in y)
filter(x in [a, b] where true)
collect(x.y for x in s)
avg(x + 1 for x in filter(y in s where z))
size(collect(x for x in s)) > 2
1+2
a<b
""".strip().splitlines()

REFUSED = r"""

1 +
+ 1
-1
1 2
1.
.5
45 min
45mins
1e3
0x1
'text'
"open
"bad \x"
a < b < c
a == b == c
a in b in c
a = b
a += b
a && b
a || b
!a
a ? b : c
a[0]
a.b[@c]
member.mastery[c]
member.mastery[@c
member.mastery["c"]
@
@ c
@1
$
$Output
$ output
output.Score
member.in
and
not
a and
or a
where
for
[1,]
[,1]
[1 2]
[1
(1
1)
()
people(
people(LEARNER
people(LEARNER,)
all(x in s)
all(x in s where)
all(member in s where p)
all(X in s where p)
all(in s where p)
all x in s where p
filter(p for x in s)
collect(x in s where p)
collect(x for s)
avg(x for x s)
avg(x)
AbC
a; b
a.b()
lambda: 1
""".strip("\n").splitlines()


class Grammar(unittest.TestCase):
    def test_accepted(self):
        for text in ACCEPTED:
            with self.subTest(text):
                parse(text)

    def test_near_misses_are_refused(self):
        for text in REFUSED:
            with self.subTest(text), self.assertRaises(ExprSyntaxError):
                parse(text)

    def test_every_reserved_word_is_no_name(self):
        for word in "and or not in where for true false null member group course process all any count filter collect avg".split():
            with self.subTest(word), self.assertRaises(ExprSyntaxError):
                parse(f"all({word} in s where true)")

    def test_precedence(self):
        for text, same in (("a or b and c", "a or (b and c)"), ("not a == b", "not (a == b)"), ("not a and b", "(not a) and b"),
                           ("a + b * c", "a + (b * c)"), ("a - b - c", "(a - b) - c"), ("a / b * c", "(a / b) * c"),
                           ("a + b < c * d", "(a + b) < (c * d)"), ("a or b or c", "(a or b) or c")):
            with self.subTest(text):
                self.assertEqual(parse(text), parse(same))
                self.assertNotEqual(parse("a or (b or c)"), parse("a or b or c"))

    def test_effects_and_paths(self):
        """§7"""
        self.assertEqual(parse_effect("member.mastery[@c] = $output.v")[:2], (("member", "mastery", "c"), "SET"))
        self.assertEqual(parse_effect("course.board += [a]")[:2], (("course", "board", None), "ADD"))
        self.assertEqual(parse_path("member.mastery"), ("member", "mastery", None))
        for text in ("member = 1", "$output.x = 1", "a.b = 1", "member.card.ok = 1", "member.n == 1", "member.n", "member.n = ",
                     "member.n -= 1", "member.n = 1 = 2", "member.attempts + 1"):
            with self.subTest(text), self.assertRaises(ExprSyntaxError):
                parse_effect(text)
        for text in ("member", "member.attempts + 1", "$output.score", "member.toolCard.approved", "@c"):
            with self.subTest(text), self.assertRaises(ExprSyntaxError):
                parse_path(text)

    def test_nesting_and_length_are_limited(self):
        """A normal syntax error, never a crash."""
        n = 5000
        for text in ("(" * n + "1" + ")" * n, "[" * n, "not " * n + "true", "1" + " + 1" * n, "a" + ".b" * n, "a" + " or a" * n,
                     "all(x in " * n, "min(" * n, "1" * 100_000):
            with self.subTest(text[:12]), self.assertRaises(ExprSyntaxError):
                parse(text)
        parse("(" * 20 + "1" + ")" * 20)
        parse(" and ".join(["a"] * 50))


def value(text):
    return X.evaluate(parse(text), X.Env(None))


class Evaluation(unittest.TestCase):
    def check(self, cases):
        for text, expected in cases.items():
            with self.subTest(text):
                found = value(text)
                self.assertEqual(found, expected)
                self.assertEqual(type(found), type(expected))

    def test_numbers_and_durations(self):
        self.check({"2 + 3": 5, "2 * 1.5": 3.0, "1 / 2": 0.5, "round(2.4)": 2, "min(2, 3)": 2, "max(2, 3)": 3,
                    "1h + 30min": timedelta(minutes=90), "1h - 30min": timedelta(minutes=30), "1h * 2": timedelta(hours=2),
                    "1h / 2": timedelta(minutes=30), "1h > 59min": True, "1w == 7d": True})

    def test_null(self):
        """§6"""
        self.check({"null + 1": None, "1h * null": None, "null < 1": False, "1 >= null": False, "null == null": True, "1 == null": False,
                    "1 != null": True, "null != null": False, "min(null, 3)": 3, "max(2, null)": 2, "size([1, null])": 1,
                    "[null]": LSet(), "null in [1]": False})

    def test_sets(self):
        """§2: no duplicates, no nesting, no null."""
        self.check({"[1, 1, 2]": LSet([1, 2]), "[1, [2, [3]]]": LSet([1, 2, 3]), "[1, 2] == [2, 1]": True, "2 in [1, 2]": True,
                    "size([])": 0})

    def test_binders(self):
        self.check({"all(x in [] where false)": True, "any(x in [] where true)": False, "count(x in [1, 2, 3] where x > 1)": 2,
                    "filter(x in [1, 2, 3] where x > 1)": LSet([2, 3]), "collect(x * 2 for x in [1, 2])": LSet([2, 4]),
                    "collect([x, 9] for x in [1, 2])": LSet([1, 9, 2]), "collect(null for x in [1])": LSet(),
                    "avg(x for x in [1, 2])": 1.5, "avg(x for x in [])": None,
                    "all(x in [1, 2] where any(y in [2, 3] where y > x))": True, "count(x in [1] where null)": 0})

    def test_logic_stops_early_and_null_counts_as_false(self):
        self.check({"false and 1 / 0 > 1": False, "true or 1 / 0 > 1": True, "not null": True, "null and true": False,
                    "null or true": True})

    def test_what_cannot_be_evaluated(self):
        big = "9" * 18
        for text in ("1 / 0", "1h / 0", f"{big} * {big}", f"{big} + {big} * 100", f"1w * {big}", f"1w * {big} * 1.5"):
            with self.subTest(text), self.assertRaises(EvalError):
                value(text)


if __name__ == "__main__":
    unittest.main()
