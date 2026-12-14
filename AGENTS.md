# Rules for agents

Read `README.md` first. It gives the layout and the check commands.

## Toolchain

- Use Python 3.13 or later.
- The code runs only on Linux. On macOS, run mypy with `--platform linux`.

## Code

- Use only the Python standard library.
- Keep each file at 500 lines or less. If a file has too many lines, split the code.
- Do not start the name of a module level variable, constant, function or method
  with an underscore.
- Write the name of a module level constant in capitals. A logger and a type alias
  are exceptions.
- Give each module that has public names an `__all__` tuple. Put every name that
  the module defines in it, and every name that other modules import from it.
  Test modules do not need an `__all__` tuple.
- Give each module level variable that is not a string or number constant an
  immutable type. Use a tuple, a frozenset or a MappingProxyType.
- Make each dataclass frozen, slotted and keyword-only.
- Make a function that reads or writes a device take an open file descriptor from
  the caller. The caller then opens the device one time and chooses flags such as
  `O_EXCL`.
- Put ioctl numbers and partition type GUIDs in `truenas_pydisk/constants.py`. Get
  the values from the kernel headers or the specification and not from memory.
- Pack and unpack the on-disk GPT structures only in `truenas_pydisk/gpt/ondisk.py`.
- Export the public names of each package from its `__init__.py`. Other projects
  import from the package and not from its modules.
- Inside the library, import a name from the module that defines it and not from a
  package `__init__.py`. This prevents import cycles between packages.
- Do not put a docstring at the top of a module.
- Use absolute imports, also in the same package.
- Use `from __future__ import annotations` in each file. Use `dict`, `list`, `set`
  and `X | None` in annotations.
- Before you rename or remove a public name, search `middleware`,
  `truenas-installer` and `truenas_build` for it.

## Tests

- Test code that reads or writes a disk on a sparse temporary file and not on a
  real disk.
- Before each commit, run `ruff check`, `ruff format --check`, `mypy`,
  `mypy --platform linux` and `pytest`.
- The version in `pyproject.toml` and the version of the first entry in
  `debian/changelog` must be the same. `tests/test_version.py` checks this.

## Writing

Use ASD-STE100 Simplified Technical English and plain English in comments, docstrings, commit messages and documentation.

- Write few comments. Write a comment only for complex logic or a decision
  that is not clear.
- Use plain words.
- Keep each thought in one complete sentence rather than breaking it into
  short sentences or fragments.
- Do not glue separate thoughts into one sentence with commas, colons or
  semicolons.
- Leave out asides and clauses that the reader does not need.
- Do not repeat what the code says. Leave out history and figures from a
  single run.
- Do not use colons, semicolons or em dashes in commit messages and pull
  request descriptions.
