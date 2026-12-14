import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from check_dataclass_float_assignments import DataclassFloatChecker


class DataclassFloatAssignmentTests(unittest.TestCase):
    def test_reject_float_assignments(self):
        for assignment in (
            "State(1.5)",
            "State(value=1.5)",
            "state = State(1); state.value = 1.5",
            "state = State(1); state.value = float('1.5')",
            "value = 1.5; State(value)",
            "State(-1.5)",
            "State(1 / 2)",
            "def get_value() -> float: ...\nState(get_value())",
            "def update(state: State, value: float):\n    state.value = value",
            "def create(value: float):\n    State(value)",
        ):
            with self.subTest(assignment=assignment):
                source = "from dataclasses import dataclass\n@dataclass\nclass State:\n    value: object\n" + assignment
                diagnostics = DataclassFloatChecker(source, "example").check()
                self.assertEqual([entry.member for entry in diagnostics], ["State.value"])

    def test_reject_float_defaults(self):
        for default in ("1.5", "field(default=1.5)"):
            with self.subTest(default=default):
                source = (
                    "from dataclasses import dataclass, field\n"
                    "@dataclass\nclass State:\n"
                    f"    value: object = {default}\n"
                )
                diagnostics = DataclassFloatChecker(source, "example").check()
                self.assertEqual([entry.member for entry in diagnostics], ["State.value"])

    def test_allow_annotations_and_non_float_assignments(self):
        source = textwrap.dedent("""\
            from dataclasses import dataclass
            from typing import ClassVar

            @dataclass
            class State:
                value: float
                constant: ClassVar[float] = 1.5

            value: float = 1
            State(value)
            State(1)
            State(None)
            State([1.5])
            State((1.5,))
            state = State(1)
            state.value = 2
            state.value = 1.5  # noqa: GDC001

            class Other:
                value: float = 1.5

            other = Other()
            other.value = 2.5
        """)
        self.assertEqual(DataclassFloatChecker(source, "example").check(), [])

    def test_resolve_imports_aliases_and_inherited_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "float_lint_model.py").write_text(
                textwrap.dedent("""\
                from dataclasses import dataclass as container, field

                @container
                class Parent:
                    value: object
                    scale: object = field(kw_only=True)

                @container
                class Child(Parent):
                    count: int = 1
            """)
            )
            caller = root / "caller.py"
            caller.write_text(
                textwrap.dedent("""\
                from float_lint_model import Child as State

                state = State(1.5, scale=2.5)
                state.value = 3.5
            """)
            )
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("check_dataclass_float_assignments.py")), "caller.py"],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(result.stdout.count("GDC001"), 3, result.stdout)
            self.assertIn("Child.scale", result.stdout)


if __name__ == "__main__":
    unittest.main()
