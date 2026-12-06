# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Run SQL parser tests and fail on new skips in the quality environment."""

import sys
import unittest

NATIVE_TESTS = {
    "test_policy.PolicyBundleTests.test_opa_matches_python_on_typed_nested_facts_and_scope",
    "test_wbs_pilot.WbsPilotTests.test_two_native_applications",
}


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.discover("tests")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    unexpected = [test.id() for test, _ in result.skipped if test.id() not in NATIVE_TESTS]
    if unexpected:
        print("Unexpected skipped tests:", *unexpected, sep="\n", file=sys.stderr)
    sys.exit(0 if result.wasSuccessful() and not unexpected and result.testsRun else 1)
