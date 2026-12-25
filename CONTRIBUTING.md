# Contributing

## Development

Tabbit is written in Python and managed with [uv].

[pre-commit] can run the checks whenever you commit.

```shell
uv tool install pre-commit
pre-commit install
```

Before sending a patch, run the tests and the checks. GitHub Actions runs both, and a failure blocks
merging.

```shell
uv run pytest
pre-commit run --all-files
```

### Running

Run Tabbit from a checkout with

```shell
TABBIT_DATA_DIR=. uv run tabbit
```

`TABBIT_DATA_DIR` keeps development data in the checkout, away from any real tournaments on your
computer.

### Testing

Test a new feature. For a fix, add a test that fails without it.

The tests must run every line and branch of the code. To measure coverage with [coverage.py], run

```shell
uv run coverage erase
uv run coverage run -m pytest -n logical
uv run coverage report
```

### Typing

Annotate all code, and check it with `ty`. Use `# ty: ignore`, `typing.Any`, or `typing.cast` only
for a bug in the type checker or a limit of Python's type system.

[uv]: https://docs.astral.sh/uv/
[pre-commit]: https://pre-commit.com/
[coverage.py]: https://coverage.readthedocs.io/en/latest/
