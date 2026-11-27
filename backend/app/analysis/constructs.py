"""Language constructs in a student's code, each with its line.

Python is parsed with ast, C++ with tree-sitter-cpp. Besides the catalog ids
there are open ones: call:<name> for every call (name without module or object)
and import:<module> (import / from ... import, #include <x>).
"""

import ast
from dataclasses import dataclass
from typing import Literal

import tree_sitter_cpp
from tree_sitter import Language, Node, Parser

CATALOG: dict[str, str] = {
    "loop_for": "цикл for",
    "loop_while": "цикл while",
    "recursion": "рекурсия",
    "function": "функции",
    "lambda": "лямбда-функции",
    "class": "классы",
    "comprehension": "генераторы списков",
    "pointer": "указатели",
    "stl_container": "контейнеры STL",
    "dict_set": "словари и множества",
    "builtin_sort": "встроенная сортировка",
    "exceptions": "исключения",
    "goto": "оператор goto",
    "slicing": "срезы",
}


@dataclass(frozen=True)
class Construct:
    id: str
    line: int


def detect_constructs(lang: Literal["python", "cpp"], source: str) -> list[Construct]:
    """Constructs sorted by line; a syntax error gives an empty list."""
    if lang == "python":
        found = _python(source)
    elif lang == "cpp":
        found = _cpp(source)
    else:
        raise ValueError(f"constructs are not detected for {lang}")
    return sorted(set(found), key=lambda c: (c.line, c.id))


# Python

_PY_NODES: dict[type[ast.AST], str] = {
    ast.For: "loop_for",
    ast.AsyncFor: "loop_for",
    ast.While: "loop_while",
    ast.FunctionDef: "function",
    ast.AsyncFunctionDef: "function",
    ast.Lambda: "lambda",
    ast.ClassDef: "class",
    ast.ListComp: "comprehension",
    ast.SetComp: "comprehension",
    ast.DictComp: "comprehension",
    ast.GeneratorExp: "comprehension",
    ast.Dict: "dict_set",
    ast.Set: "dict_set",
    ast.Try: "exceptions",
    ast.TryStar: "exceptions",
    ast.Raise: "exceptions",
}
_PY_DICT_SET_CALLS = {"dict", "set", "frozenset", "defaultdict", "Counter"}


def _py_call_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _is_self_call(call: ast.Call, name: str) -> bool:
    func = call.func
    if isinstance(func, ast.Name):
        return func.id == name
    # a method calling itself: self.name(...) or cls.name(...)
    return (
        isinstance(func, ast.Attribute)
        and func.attr == name
        and isinstance(func.value, ast.Name)
        and func.value.id in ("self", "cls")
    )


class _PyVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.found: list[Construct] = []
        self.functions: list[str] = []

    def add(self, construct_id: str, node: ast.AST) -> None:
        self.found.append(Construct(construct_id, getattr(node, "lineno", 0)))

    def generic_visit(self, node: ast.AST) -> None:
        if (construct_id := _PY_NODES.get(type(node))) is not None:
            self.add(construct_id, node)
        super().generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.functions.append(node.name)
        self.generic_visit(node)
        self.functions.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node: ast.Call) -> None:
        name = _py_call_name(node)
        if name is not None:
            self.add(f"call:{name}", node)
            if name in _PY_DICT_SET_CALLS:
                self.add("dict_set", node)
        # sorted(...) and the method x.sort(); a plain sort(...) is the student's own
        is_method = isinstance(node.func, ast.Attribute)
        if (name == "sorted" and not is_method) or (name == "sort" and is_method):
            self.add("builtin_sort", node)
        if self.functions and _is_self_call(node, self.functions[-1]):
            self.add("recursion", node)
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        parts = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        if any(isinstance(part, ast.Slice) for part in parts):
            self.add("slicing", node)
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.add(f"import:{alias.name}", node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module and not node.level:
            self.add(f"import:{node.module}", node)


def _python(source: str) -> list[Construct]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return []
    visitor = _PyVisitor()
    visitor.visit(tree)
    return visitor.found


# C++

_CPP = Parser(Language(tree_sitter_cpp.language()))
_CPP_NODES = {
    "for_statement": "loop_for",
    "for_range_loop": "loop_for",
    "while_statement": "loop_while",
    "do_statement": "loop_while",
    "lambda_expression": "lambda",
    "class_specifier": "class",
    "pointer_declarator": "pointer",
    "abstract_pointer_declarator": "pointer",
    "pointer_expression": "pointer",
    "new_expression": "pointer",
    "delete_expression": "pointer",
    "try_statement": "exceptions",
    "throw_statement": "exceptions",
    "goto_statement": "goto",
}
_STL_CONTAINERS = {
    "vector",
    "map",
    "multimap",
    "set",
    "multiset",
    "unordered_map",
    "unordered_multimap",
    "unordered_set",
    "unordered_multiset",
    "deque",
    "list",
    "stack",
    "queue",
    "priority_queue",
}
_CPP_SORTS = {"sort", "stable_sort"}


def _text(node: Node | None) -> str:
    return node.text.decode(errors="replace") if node and node.text else ""


def _last_name(node: Node | None) -> str | None:
    """Plain name of a callee or declarator: std::sort -> sort, v.size -> size."""
    if node is None:
        return None
    if node.type in ("identifier", "field_identifier", "destructor_name"):
        return _text(node)
    field = {
        "qualified_identifier": "name",
        "template_function": "name",
        "field_expression": "field",
        "function_declarator": "declarator",
    }.get(node.type)
    return _last_name(node.child_by_field_name(field)) if field else None


def _function_name(node: Node) -> str | None:
    declarator = node.child_by_field_name("declarator")
    # int *f(...) and int &f(...) wrap the function declarator
    while declarator is not None and declarator.type != "function_declarator":
        declarator = declarator.child_by_field_name("declarator")
    return _last_name(declarator)


def _cpp_walk(node: Node, functions: list[str], found: list[Construct]) -> None:
    line = node.start_point[0] + 1
    kind = node.type
    if (construct_id := _CPP_NODES.get(kind)) is not None:
        found.append(Construct(construct_id, line))
    if (
        kind == "field_expression"
        and _text(node.child_by_field_name("operator")) == "->"
    ):
        found.append(Construct("pointer", line))
    if kind == "type_identifier" and _text(node) in _STL_CONTAINERS:
        found.append(Construct("stl_container", line))
    if kind == "preproc_include":
        path = _text(node.child_by_field_name("path")).strip('<>"')
        if path:
            found.append(Construct(f"import:{path}", line))
    if kind == "call_expression":
        callee = node.child_by_field_name("function")
        name = _last_name(callee)
        if name:
            found.append(Construct(f"call:{name}", line))
            is_member = callee is not None and callee.type == "field_expression"
            # std::sort / stable_sort, or the member list::sort
            if (name in _CPP_SORTS and not is_member) or (name == "sort" and is_member):
                found.append(Construct("builtin_sort", line))
            if functions and name == functions[-1] and not is_member:
                found.append(Construct("recursion", line))
    if kind == "function_definition":
        name = _function_name(node) or ""
        if name != "main":
            found.append(Construct("function", line))
        functions.append(name)
    for child in node.children:
        _cpp_walk(child, functions, found)
    if kind == "function_definition":
        functions.pop()


def _cpp(source: str) -> list[Construct]:
    tree = _CPP.parse(source.encode())
    if tree.root_node.has_error:
        return []
    found: list[Construct] = []
    _cpp_walk(tree.root_node, [], found)
    return found
