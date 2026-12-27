from microscopium import Condition, Lean, Relation, check


growth = Lean(project="demo", module="Demo", theorem="Demo.grow")
positive = Lean(project="demo", module="Demo", theorem="Demo.positive")
domain = (Condition("domain", "x >= 0"),)


class Counter:
    @check(
        growth,
        relation=Relation("grow", "x < result", domain, {"x": "n"}, ["add_zero"]),
    )
    @check(
        positive,
        relation=Relation("positive", "0 < result", domain, {"x": "n"}, ["add_zero"]),
    )
    def add(self, x: int) -> int:
        return x + 1

    @check(
        growth,
        relation=Relation("next", "x < result", domain, {"x": "n"}, ["next_one"]),
    )
    def next(self, x: int) -> int:
        return self.add(x)
