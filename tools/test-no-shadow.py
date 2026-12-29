# No instance attribute takes a method's name. pointer_turn() kept what it last told the page as self.seen, and Panel
# has a method seen(): the tuple replaced it, the poll loop died at its next push_reply() ("'tuple' object is not
# callable"), silently under pythonw, and the Reply window never showed, no card changed its tab, no scan ran
# (2026-12-22). Every class in every .py and .pyw of the repo's root is read by ast: an assignment to self.<name>
# (plain, augmented, annotated, inside a tuple or list) or setattr(self, "<name>", ...) where <name> is a method of
# that class or of a class it derives from in the same file.
#   python -I tools/test-no-shadow.py
import ast, glob, os, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def shadows(src):
    """[(class, name, line)] for every self.<name> set where <name> is a method of the class (or a base in src)."""
    tree = ast.parse(src)
    classes = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}

    def methods(cls, seen=()):
        own = {m.name for m in cls.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for b in cls.bases:
            if isinstance(b, ast.Name) and b.id in classes and b.id not in seen:
                own |= methods(classes[b.id], seen + (cls.name,))
        return own

    found = []
    for cls in classes.values():
        names = methods(cls)
        for n in ast.walk(cls):
            targets = n.targets if isinstance(n, ast.Assign) else \
                [n.target] if isinstance(n, (ast.AugAssign, ast.AnnAssign)) else []
            for t in targets:
                for a in ast.walk(t):
                    if isinstance(a, ast.Attribute) and isinstance(a.value, ast.Name) and a.value.id == "self" \
                            and a.attr in names:
                        found.append((cls.name, a.attr, n.lineno))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "setattr" \
                    and len(n.args) > 1 and isinstance(n.args[0], ast.Name) and n.args[0].id == "self" \
                    and isinstance(n.args[1], ast.Constant) and n.args[1].value in names:
                found.append((cls.name, n.args[1].value, n.lineno))
    return found


class NoShadow(unittest.TestCase):
    def test_the_check_sees_it(self):
        src = ("class Base:\n    def told(self): pass\n"
               "class P(Base):\n    def seen(self, a): pass\n"
               "    def turn(self):\n        self.seen = (1, 2)\n        self.x, self.told = 1, 2\n"
               "        setattr(self, 'seen', 0)\n        self.fine = 1\n")
        self.assertEqual(shadows(src), [("P", "seen", 6), ("P", "told", 7), ("P", "seen", 8)])

    def test_no_attribute_takes_a_methods_name(self):
        files = sorted(glob.glob(os.path.join(ROOT, "*.py")) + glob.glob(os.path.join(ROOT, "*.pyw")))
        self.assertIn(os.path.join(ROOT, "agent-panel.pyw"), files)
        bad = []
        for f in files:
            with open(f, encoding="utf-8") as fh:
                bad += ["%s:%d %s.%s" % (os.path.basename(f), line, c, n) for c, n, line in shadows(fh.read())]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
