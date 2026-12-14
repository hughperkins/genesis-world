# Dataclass float assignments

`GDC001` rejects statically identifiable scalar floats assigned to Python dataclass members. It checks assigned defaults, positional and keyword constructor arguments, and attribute assignments. A float annotation without a value is allowed. Arrays and containers of floats are outside this rule.

```python
from dataclasses import dataclass

@dataclass
class State:
    value: object

State(value=1.5)  # GDC001
state = State(1)
state.value = float("2.5")  # GDC001
```

The checker uses Astroid to resolve imports, aliases, inheritance, and expressions. It also recognizes float annotations on source variables, function parameters, and function return values. It analyzes source without executing Genesis. It runs through pre-commit and the existing lint workflow, with no simulation-time overhead.

```bash
pre-commit run dataclass-float-assignments --all-files
```

For development without installing Genesis:

```bash
python -m pip install astroid==4.0.4
python -m unittest discover -s .github/linters -v
python .github/linters/check_dataclass_float_assignments.py genesis/engine/render_context.py
```

An intentional exception can use `# noqa: GDC001` on the line containing the assigned value. Existing violations have no automatic exemption, so enabling the hook requires resolving or explicitly suppressing them.

## Limits

This is a static check, not a guarantee about runtime values. Unknown values are skipped. Dynamic attributes, unresolved imports, values hidden behind `Any`, constructor argument unpacking, default factories, augmented assignments, and classes created dynamically can escape detection. The rule covers Python dataclasses recognized by Astroid, not data-oriented classes or Genesis's dynamically generated `Data` classes. It does not determine whether a dataclass reaches a Quadrants kernel.

The pre-commit hook checks supplied files under `genesis/`, excluding vendored `genesis/ext/`. Run with `--all-files` after changing shared declarations to check their callers too. The lint workflow already uses that full scan.
