theorem Demo.grow (n : Nat) : n < n + 1 := Nat.lt_succ_self n
theorem Demo.positive (n : Nat) : 0 < n + 1 := Nat.succ_pos n
