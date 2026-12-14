"""Reject statically identifiable float values assigned to Python dataclass members.

Run with Python 3.12+ and astroid installed. Source files are analyzed without importing Genesis at runtime.
"""

import argparse
import sys
from pathlib import Path
from typing import NamedTuple

import astroid
from astroid import bases, nodes
from astroid.util import safe_infer


class Diagnostic(NamedTuple):
    line: int
    column: int
    member: str


class DataclassFloatChecker:
    """Find float defaults, constructor arguments, and writes to dataclass attributes in one module."""

    def __init__(self, source: str, module_name: str, path: str = "") -> None:
        self.module = astroid.parse(source, module_name=module_name, path=path or None)
        self.lines = source.splitlines()
        self.diagnostics: set[Diagnostic] = set()

    def _get_dataclass(self, expression: nodes.NodeNG) -> nodes.ClassDef | None:
        value = safe_infer(expression)
        if value is None or value is astroid.Uninferable:
            annotation = self._get_annotation(expression)
            if annotation is not None:
                value = safe_infer(annotation)
        if isinstance(value, bases.Instance):
            value = value._proxied
        if isinstance(value, nodes.ClassDef) and any(cls.is_dataclass for cls in (value, *value.ancestors())):
            return value
        return None

    def _is_float_annotation(self, annotation: nodes.NodeNG | None) -> bool:
        if annotation is None:
            return False
        if isinstance(annotation, nodes.Const) and isinstance(annotation.value, str):
            return annotation.value in ("float", "builtins.float")
        value = safe_infer(annotation)
        return isinstance(value, nodes.ClassDef) and value.qname() == "builtins.float"

    def _get_annotation(self, expression: nodes.NodeNG) -> nodes.NodeNG | None:
        if isinstance(expression, nodes.Call):
            function = safe_infer(expression.func)
            if isinstance(function, nodes.FunctionDef):
                return function.returns
        if isinstance(expression, nodes.Name):
            _, definitions = expression.lookup(expression.name)
            if len(definitions) == 1:
                definition = definitions[0]
                if isinstance(definition.parent, nodes.AnnAssign):
                    return definition.parent.annotation
                if isinstance(definition.parent, nodes.Arguments):
                    arguments = definition.parent
                    parameters = arguments.posonlyargs + arguments.args + arguments.kwonlyargs
                    annotations = (
                        arguments.posonlyargs_annotations + arguments.annotations + arguments.kwonlyargs_annotations
                    )
                    for parameter, annotation in zip(parameters, annotations):
                        if parameter.name == expression.name:
                            return annotation
        return None

    def _is_float(self, expression: nodes.NodeNG) -> bool:
        value = safe_infer(expression)
        if isinstance(value, nodes.Const) and value.value is not None:
            return type(value.value) is float
        if isinstance(value, bases.Instance) and value.qname() == "builtins.float":
            return True
        # Astroid infers values from function bodies. An annotation also identifies a float when a body is unavailable.
        return self._is_float_annotation(self._get_annotation(expression))

    def _report_float(self, value: nodes.NodeNG, dataclass_type: nodes.ClassDef, member: str) -> None:
        if self._is_float(value) and "# noqa: GDC001" not in self.lines[value.lineno - 1]:
            self.diagnostics.add(Diagnostic(value.lineno, value.col_offset + 1, f"{dataclass_type.name}.{member}"))

    def _check_constructor(self, call: nodes.Call) -> None:
        dataclass_type = self._get_dataclass(call.func)
        if dataclass_type is None:
            return
        # Match positional arguments against the generated initializer, including inherited and keyword-only fields.
        initializer = next(dataclass_type.igetattr("__init__"), None)
        if not isinstance(initializer, (nodes.FunctionDef, bases.UnboundMethod)):
            return
        arguments = initializer.args
        parameter_names = [arg.name for arg in arguments.posonlyargs + arguments.args][1:]
        member_names = {name for cls in (dataclass_type, *dataclass_type.ancestors()) for name in cls.instance_attrs}
        for member, value in zip(parameter_names, call.args):
            if isinstance(value, nodes.Starred):
                break
            if member in member_names:
                self._report_float(value, dataclass_type, member)
        for keyword in call.keywords:
            if keyword.arg in member_names:
                self._report_float(keyword.value, dataclass_type, keyword.arg)

    def check(self) -> list[Diagnostic]:
        """Return source locations and member names for float assignments that can be resolved statically."""
        for node in self.module.nodes_of_class((nodes.AnnAssign, nodes.Assign, nodes.Call)):
            if isinstance(node, nodes.Call):
                self._check_constructor(node)
                continue
            if node.value is None:
                continue
            targets = node.targets if isinstance(node, nodes.Assign) else [node.target]
            for target in targets:
                if isinstance(target, nodes.AssignAttr):
                    dataclass_type = self._get_dataclass(target.expr)
                    if dataclass_type is not None:
                        self._report_float(node.value, dataclass_type, target.attrname)
                elif isinstance(node, nodes.AnnAssign) and isinstance(node.parent, nodes.ClassDef):
                    dataclass_type = self._get_dataclass(node.parent)
                    if dataclass_type is None or target.name not in dataclass_type.instance_attrs:
                        continue
                    value = node.value
                    if isinstance(value, nodes.Call):
                        function = safe_infer(value.func)
                        if isinstance(function, nodes.FunctionDef) and function.qname() == "dataclasses.field":
                            for keyword in value.keywords:
                                if keyword.arg == "default":
                                    self._report_float(keyword.value, dataclass_type, target.name)
                            continue
                    self._report_float(value, dataclass_type, target.name)
        return sorted(self.diagnostics)


def main() -> int:
    """Check the supplied Python files and return a failing status for float assignments or analysis errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path)
    arguments = parser.parse_args()
    has_errors = False
    sys.path.insert(0, str(Path.cwd()))
    for path in arguments.paths:
        module_name = ".".join(path.with_suffix("").parts)
        if module_name.endswith(".__init__"):
            module_name = module_name.removesuffix(".__init__")
        try:
            checker = DataclassFloatChecker(path.read_text(), module_name, str(path))
            diagnostics = checker.check()
        except (astroid.AstroidError, SyntaxError) as error:
            print(f"{path}: GDC000 Cannot analyze source: {error}")
            has_errors = True
            continue
        for diagnostic in diagnostics:
            print(
                f"{path}:{diagnostic.line}:{diagnostic.column}: GDC001 "
                f"Float assigned to dataclass member {diagnostic.member}"
            )
        has_errors |= bool(diagnostics)
    return int(has_errors)


if __name__ == "__main__":
    sys.exit(main())
