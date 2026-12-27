import unittest

from microscopium import CheckRunner, Condition, Lean, Relation, SpecRegistry, check


class TestRelation(unittest.TestCase):
    proof = Lean(project="demo", module="Demo", theorem="Demo.ok")

    def test_reads_conditions_as_data(self):
        expression = "events.append('ran')"
        events = []
        mapping = {"x": "n"}

        @check(
            self.proof,
            relation=Relation(
                "positive",
                "positive output",
                (Condition("domain", expression),),
                mapping,
                ("test_zero", "test_one"),
            ),
        )
        def positive(x):
            return x + 1

        mapping.clear()
        self.assertEqual(positive(1), 2)
        (binding,) = SpecRegistry().collect(positive)
        self.assertEqual(
            binding.relation.to_dict(),
            {
                "id": "positive",
                "property": "positive output",
                "conditions": [{"kind": "domain", "expression": expression}],
                "mapping": {"x": "n"},
                "tests": ["test_one", "test_zero"],
            },
        )
        self.assertEqual(events, [])

    def test_invalid_fields_identify_relation_and_field(self):
        for field, value in [
            ("id", " "),
            ("property", 1),
            ("conditions", ["x"]),
            ("conditions", [Condition("", "x")]),
            ("conditions", [Condition("domain", 42)]),
            ("mapping", {"x": None}),
            ("mapping", []),
            ("tests", "abc"),
            ("tests", [""]),
            ("tests", ["a", "a"]),
        ]:
            with self.subTest(field=field, value=value):
                fields = {"id": "example", "property": "ok", field: value}
                with self.assertRaisesRegex(ValueError, field) as error:
                    Relation(**fields)
                if field != "id":
                    self.assertIn("example", str(error.exception))
        with self.assertRaisesRegex(ValueError, "relation"):
            check(self.proof, relation="example")

    def test_unique_ids_across_functions_and_theorems(self):
        @check(self.proof, relation=Relation("one", "first"))
        @check(Lean("A.lean", theorem="A.two"), relation=Relation("two", "second"))
        def first(): ...

        @check(self.proof, relation=Relation("three", "third"))
        def second(): ...

        @check(self.proof, relation=Relation("one", "duplicate"))
        def third(): ...

        registry = SpecRegistry()
        registry.collect(first)
        registry.collect(first)
        self.assertEqual(
            {
                (b.relation.id, b.function, b.lean.theorem)
                for b in registry.collect(second)
            },
            {
                ("one", first, "Demo.ok"),
                ("two", first, "A.two"),
                ("three", second, "Demo.ok"),
            },
        )
        with self.assertRaisesRegex(ValueError, "one.*first.*third"):
            registry.collect(third)

    def test_runner_rejects_duplicate_ids_on_one_function(self):
        @check(self.proof, relation=Relation("one", "first"))
        @check(self.proof, relation=Relation("one", "second"))
        def example(): ...

        with self.assertRaisesRegex(ValueError, "one.*example"):
            CheckRunner().verify(example)
