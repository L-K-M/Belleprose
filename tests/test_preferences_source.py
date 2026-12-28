"""Source-level regression tests for the preferences window.

The GTK window itself needs GI/Adw and only constructs on Linux, so these tests
inspect the AST instead: they run everywhere and catch the regression where a
local assignment in Preferences.__init__ shadowed the module-level action() row
constructor (the window then failed to open with "SimpleAction is not callable").
"""

import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "belleprose" / "preferences.py"


def _calls(node):
    return [n for n in ast.walk(node) if isinstance(n, ast.Call)]


class PreferencesSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)
        cls.cls = next(
            n for n in cls.tree.body if isinstance(n, ast.ClassDef) and n.name == "Preferences"
        )
        cls.init = next(
            n for n in cls.cls.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"
        )
        cls.methods = {n.name for n in cls.cls.body if isinstance(n, ast.FunctionDef)}
        cls.module_functions = {
            n.name for n in cls.tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

    def _action_pairs(self):
        """(action name, callback method) pairs from the app-action registration loop."""
        pairs = []
        for node in ast.walk(self.init):
            if isinstance(node, ast.For) and isinstance(node.iter, ast.Tuple):
                for element in node.iter.elts:
                    if not (isinstance(element, ast.Tuple) and len(element.elts) == 2):
                        continue
                    name, callback = element.elts
                    if not (isinstance(name, ast.Constant) and isinstance(callback, ast.Lambda)):
                        continue
                    body = callback.body
                    if (
                        isinstance(body, ast.Call)
                        and isinstance(body.func, ast.Attribute)
                        and isinstance(body.func.value, ast.Name)
                        and body.func.value.id == "self"
                    ):
                        pairs.append((name.value, body.func.attr))
        return pairs

    def test_init_does_not_shadow_module_constructors(self):
        # A name assigned anywhere in __init__ is local for the whole function;
        # it must never collide with a module-level helper that __init__ calls.
        assigned = {
            n.id
            for n in ast.walk(self.init)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
        }
        called = {c.func.id for c in _calls(self.init) if isinstance(c.func, ast.Name)}
        shadowed = assigned & called & self.module_functions
        self.assertEqual(shadowed, set(), "local assignment shadows a helper used in __init__")

    def test_menu_items_match_registered_actions(self):
        menu_actions = set()
        for call in _calls(self.init):
            if (
                isinstance(call.func, ast.Attribute)
                and call.func.attr == "append"
                and len(call.args) == 2
                and isinstance(call.args[1], ast.Constant)
                and isinstance(call.args[1].value, str)
                and call.args[1].value.startswith("app.")
            ):
                menu_actions.add(call.args[1].value.removeprefix("app."))
        pairs = self._action_pairs()
        self.assertEqual(menu_actions, {name for name, _ in pairs})
        # Each pair is registered through Gio.SimpleAction.new inside the loop.
        loop = next(
            n
            for n in ast.walk(self.init)
            if isinstance(n, ast.For)
            and isinstance(n.iter, ast.Tuple)
            and any(isinstance(e, ast.Tuple) for e in n.iter.elts)
        )
        new_calls = [
            c
            for c in _calls(loop)
            if isinstance(c.func, ast.Attribute)
            and c.func.attr == "new"
            and isinstance(c.func.value, ast.Attribute)
            and c.func.value.attr == "SimpleAction"
        ]
        # One SimpleAction.new call inside the loop, executed once per pair.
        self.assertEqual(len(new_calls), 1)
        self.assertEqual(len(pairs), 3)

    def test_menu_callbacks_call_existing_methods(self):
        pairs = self._action_pairs()
        self.assertEqual({name for name, _ in pairs}, {"shortcuts", "reset", "about"})
        for name, method in pairs:
            self.assertIn(method, self.methods, f"app.{name} calls missing method {method}")

    def test_no_redundant_shortcuts_button(self):
        # The menu offers "Keyboard shortcuts"; a second header-bar button for
        # the same dialog is redundant.
        self.assertNotIn("preferences-desktop-keyboard-shortcuts-symbolic", self.source)
        menu_buttons = [
            c for c in _calls(self.init) if isinstance(c.func, ast.Attribute) and c.func.attr == "MenuButton"
        ]
        self.assertEqual(len(menu_buttons), 1)


if __name__ == "__main__":
    unittest.main()
