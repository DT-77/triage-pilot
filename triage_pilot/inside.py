"""The only part that runs inside the container.

The project is mounted read-only, so this copies it to a scratch folder, runs all its tests
there and prints the results as one line of JSON.
"""

import json
import os
import shutil
import sys

KEEP = 20_000  # characters of test output to pass on


class Results:
    """Collects what happened to each test."""

    ORDER = ("passed", "skipped", "failed")

    def __init__(self):
        self.outcomes = {}

    def pytest_collectreport(self, report):
        if report.failed:
            self.outcomes[report.nodeid] = "error"  # the file could not even be loaded

    def pytest_runtest_logreport(self, report):
        # A test has three stages: setup, the test itself and cleaning up. The worst one counts.
        so_far = self.outcomes.get(report.nodeid, "passed")
        self.outcomes[report.nodeid] = max(so_far, report.outcome, key=self.ORDER.index)


def main():
    import pytest

    shutil.copytree("/project", "/work/project")
    os.chdir("/work/project")
    sys.path[:0] = ["/work/project", "/work/project/src"]

    # Everything the tests print goes to a file, so it cannot be mistaken for the results.
    answer = os.dup(1)
    log = os.open("/tmp/output", os.O_CREAT | os.O_RDWR | os.O_APPEND)
    os.dup2(log, 1)
    os.dup2(log, 2)

    results = Results()
    pytest.main(["-q", "--no-header", "--tb=short", "--color=no", "-p", "no:cacheprovider",
                 "--continue-on-collection-errors"], plugins=[results])
    sys.stdout.flush()
    with open("/tmp/output", encoding="utf-8", errors="replace") as f:
        output = f.read()[-KEEP:]
    line = json.dumps({"outcomes": results.outcomes, "output": output}).encode()
    while line:
        line = line[os.write(answer, line):]


main()
