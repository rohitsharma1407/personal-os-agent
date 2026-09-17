# Testing

Run `python -m unittest discover -s tests -v` for unit tests. Tests mock ADB, permissions, model clients, and memory paths; physical Android hardware is not required.

Compile checks can be run with `python -m compileall .`. Hardware and real-provider integration require separate manual setup and must not be represented as unit-test coverage.
