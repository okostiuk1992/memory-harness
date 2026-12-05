"""Check the bounded-context and layer rules that AGENTS.md states."""

import ast
import unittest
from collections.abc import Iterator
from pathlib import Path

import memory_harness
from memory_harness.shared.paths import REPOSITORY_ROOT

PACKAGE = Path(memory_harness.__file__).parent
PACKAGE_NAME = "memory_harness"
CONTEXTS = {"retrieval", "live", "sdebench", "catalog", "reporting"}
LAYERS = ("domain", "application", "infrastructure", "interface")
# The layers and areas that a module of each layer can import.
ALLOWED = {
    "domain": {"domain"},
    "application": {"domain", "application", "infrastructure", "shared"},
    "infrastructure": {"domain", "infrastructure", "shared"},
    "interface": {"domain", "application", "infrastructure", "interface", "shared"},
    "shared": {"shared"},
}
# Standard modules without I/O, process state, or a clock read.
PURE_IMPORTS = {
    "__future__",
    "collections",
    "dataclasses",
    "datetime",
    "enum",
    "functools",
    "hashlib",
    "itertools",
    "json",
    "math",
    "random",
    "re",
    "statistics",
    "string",
    "typing",
}
# Built-in functions that read or write outside the process memory.
IO_BUILTINS = {"open", "print", "input"}
CLASS_SUFFIXES = ("Service", "Manager", "Helper")
# A report renderer receives computed values. It does no statistics and ranks no board.
RENDERER_PREFIX = "reporting.interface."
COMMAND_LINE_SUFFIX = "_cli"
STATISTICS_MODULES = {"random", "statistics"}
LEDGER_MODULE = "memory_harness.reporting.domain.leaderboard"
LEDGER_COMPUTATIONS = {"compare", "find", "live_outcomes", "paired", "ranked"}
EXTERNAL_PRODUCT = "mem_construct"
# The helper that sets process environment variables. Only infrastructure uses it.
ENVIRONMENT_MODULE = "shared.environment"
ENTRY_FOLDERS = ("benchmarks", "checks")
# These files run in the Python of the agent-memory-benchmark runner. That interpreter
# does not have this package, so the files cannot be thin entry scripts.
RUNNER_FILES = {
    "benchmarks/sdebench_corpus.py",
    "benchmarks/sdebench_provider.py",
    "benchmarks/sdebench_retrieval.py",
}


def modules() -> list[str]:
    """Return the dotted name of each module, relative to the package."""
    names = []
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE).with_suffix("")
        if relative.name != "__init__":
            names.append(".".join(relative.parts))
    return names


def tree_of(module: str) -> ast.Module:
    return ast.parse((PACKAGE / (module.replace(".", "/") + ".py")).read_text())


def area(module: str) -> str:
    """Return the layer of a context module, or "shared"."""
    parts = module.split(".")
    if parts[0] in CONTEXTS:
        return parts[1]
    return parts[0]


def imports(tree: ast.AST, module: str = "") -> Iterator[tuple[ast.stmt, str]]:
    """Yield each import node and the full name of each module that it imports.

    module is the dotted name of the importing module. It resolves relative imports.
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node, alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = module.split(".")
                base = [PACKAGE_NAME, *parts[: len(parts) - node.level]]
                source = ".".join(base + ([node.module] if node.module else []))
            else:
                source = node.module or ""
            for alias in node.names:
                submodule = f"{source}.{alias.name}"
                local = submodule.removeprefix(f"{PACKAGE_NAME}.").replace(".", "/")
                is_module = (PACKAGE / f"{local}.py").exists()
                yield node, submodule if is_module else source


def package_imports(tree: ast.AST, module: str) -> Iterator[tuple[ast.stmt, str]]:
    for node, name in imports(tree, module):
        if name.startswith(f"{PACKAGE_NAME}."):
            yield node, name.removeprefix(f"{PACKAGE_NAME}.")


def entry_scripts() -> list[Path]:
    scripts = []
    for folder in ENTRY_FOLDERS:
        for path in sorted((REPOSITORY_ROOT / folder).glob("*.py")):
            if str(path.relative_to(REPOSITORY_ROOT)) not in RUNNER_FILES:
                scripts.append(path)
    return scripts


def is_main_guard(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
        and not node.orelse
    )


def thin_script_problem(tree: ast.Module) -> str | None:
    """Return why a script is not a thin entry script, or None when it is one."""
    body = list(tree.body)
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
    ):
        body = body[1:]
    *heads, guard = body or [ast.Pass()]
    for node in heads:
        imports_package = isinstance(node, ast.ImportFrom) and (
            node.module or ""
        ).startswith(f"{PACKAGE_NAME}.")
        if not imports_package:
            return f"line {node.lineno} is not an import from {PACKAGE_NAME}"
    if not is_main_guard(guard):
        return "the script does not end with one __main__ guard"
    assert isinstance(guard, ast.If)
    calls_one_function = (
        len(guard.body) == 1
        and isinstance(guard.body[0], ast.Expr)
        and isinstance(guard.body[0].value, ast.Call)
        and isinstance(guard.body[0].value.func, ast.Name)
        and not guard.body[0].value.args
        and not guard.body[0].value.keywords
    )
    if not calls_one_function:
        return "the __main__ guard does more than call one function"
    return None


class LayerTests(unittest.TestCase):
    def test_each_context_module_is_in_a_layer_folder(self) -> None:
        for module in modules():
            parts = module.split(".")
            if parts[0] in CONTEXTS:
                self.assertEqual(len(parts), 3, module)
                self.assertIn(parts[1], LAYERS, module)
            else:
                self.assertEqual(parts[0], "shared", module)
                self.assertEqual(len(parts), 2, module)

    def test_package_files_hold_only_a_docstring(self) -> None:
        for path in sorted(PACKAGE.rglob("__init__.py")):
            body = ast.parse(path.read_text()).body
            only_docstring = len(body) <= 1 and all(
                isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                for node in body
            )
            self.assertTrue(only_docstring, str(path.relative_to(PACKAGE)))

    def test_each_folder_holds_a_module(self) -> None:
        for folder in sorted(p for p in PACKAGE.rglob("*") if p.is_dir()):
            if folder.name == "__pycache__":
                continue
            self.assertTrue(
                (folder / "__init__.py").is_file(), str(folder.relative_to(PACKAGE))
            )
            names = {p.name for p in folder.rglob("*.py")} - {"__init__.py"}
            self.assertTrue(names, str(folder.relative_to(PACKAGE)))

    def test_imports_follow_the_layer_direction(self) -> None:
        for module in modules():
            layer = area(module)
            for node, imported in package_imports(tree_of(module), module):
                where = f"{module}:{node.lineno} imports {imported}"
                self.assertIn(area(imported), ALLOWED[layer], where)

    def test_domain_modules_use_only_pure_standard_modules(self) -> None:
        for module in modules():
            if area(module) != "domain":
                continue
            for node, imported in imports(tree_of(module), module):
                if not imported.startswith(f"{PACKAGE_NAME}."):
                    root = imported.split(".")[0]
                    self.assertIn(root, PURE_IMPORTS, f"{module}:{node.lineno}")

    def test_domain_modules_do_no_io(self) -> None:
        for module in modules():
            if area(module) != "domain":
                continue
            for node in ast.walk(tree_of(module)):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in IO_BUILTINS
                ):
                    self.fail(f"{module}:{node.lineno} calls {node.func.id}().")

    def test_domain_and_application_read_no_environment(self) -> None:
        for module in modules():
            if area(module) not in ("domain", "application"):
                continue
            for node in ast.walk(tree_of(module)):
                reads_os = (
                    isinstance(node, ast.Attribute)
                    and isinstance(node.value, ast.Name)
                    and node.value.id == "os"
                    and node.attr in ("environ", "getenv")
                )
                imports_reader = (
                    isinstance(node, ast.ImportFrom)
                    and node.module == "os"
                    and any(a.name in ("environ", "getenv") for a in node.names)
                )
                if reads_os or imports_reader:
                    self.fail(f"{module}:{node.lineno} reads the environment.")

    def test_domain_and_application_change_no_environment(self) -> None:
        for module in modules():
            if area(module) not in ("domain", "application"):
                continue
            for node, imported in package_imports(tree_of(module), module):
                self.assertNotEqual(
                    imported, ENVIRONMENT_MODULE, f"{module}:{node.lineno}"
                )

    def test_only_infrastructure_imports_mem_construct(self) -> None:
        for module in modules():
            if area(module) == "infrastructure":
                continue
            for node, imported in imports(tree_of(module), module):
                root = imported.split(".")[0]
                self.assertNotEqual(root, EXTERNAL_PRODUCT, f"{module}:{node.lineno}")

    def test_classes_are_named_for_their_capability(self) -> None:
        for module in modules():
            for node in ast.walk(tree_of(module)):
                if isinstance(node, ast.ClassDef):
                    self.assertFalse(
                        node.name.endswith(CLASS_SUFFIXES),
                        f"{module}:{node.lineno} {node.name}",
                    )


class RendererTests(unittest.TestCase):
    def test_report_renderers_receive_computed_values(self) -> None:
        for module in modules():
            is_renderer = module.startswith(RENDERER_PREFIX) and not module.endswith(
                COMMAND_LINE_SUFFIX
            )
            if not is_renderer:
                continue
            tree = tree_of(module)
            for node, imported in imports(tree, module):
                where = f"{module}:{node.lineno} imports {imported}"
                self.assertNotIn(imported.split(".")[0], STATISTICS_MODULES, where)
            for node in ast.walk(tree):
                imports_computation = (
                    isinstance(node, ast.ImportFrom)
                    and node.module == LEDGER_MODULE
                    and any(a.name in LEDGER_COMPUTATIONS for a in node.names)
                )
                calls_computation = (
                    isinstance(node, ast.Attribute)
                    and isinstance(node.value, ast.Name)
                    and node.value.id == "leaderboard"
                    and node.attr in LEDGER_COMPUTATIONS
                )
                if imports_computation or calls_computation:
                    self.fail(f"{module}:{node.lineno} computes a ledger board.")


class EntryScriptTests(unittest.TestCase):
    def test_each_entry_script_calls_one_package_function(self) -> None:
        for path in entry_scripts():
            problem = thin_script_problem(ast.parse(path.read_text()))
            where = str(path.relative_to(REPOSITORY_ROOT))
            self.assertIsNone(problem, f"{where}: {problem}")


if __name__ == "__main__":
    unittest.main()
