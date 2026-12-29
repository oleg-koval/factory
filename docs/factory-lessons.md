# Factory regression lessons

Check these mechanisms against the current change before reusing a test.
The Factory maintainers own these checks.

| Cause | Where to check | Prevention and regression evidence |
|---|---|---|
| Protected state drift | `scripts/zeroshot_leaf.py` | Check protected JSON types even after a worker failure. Allow formatting changes and authorized charges. Run `OvernightTest.test_zeroshot_post_run_guards` and `test_zeroshot_state_serialization`. See [#105](https://github.com/oleg-koval/factory/pull/105) and [#106](https://github.com/oleg-koval/factory/pull/106). |
| Pi executable collision | `scripts/zeroshot_leaf.py` | A login shell can select an unrelated Python program called pi. Check the managed binary and reject an incompatible CLI before charging. Run `OvernightTest.test_pi_managed_binary_and_read_only_profile` and `test_direct_pi`. |
