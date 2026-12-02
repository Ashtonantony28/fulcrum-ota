"""Unit tests for the offline SKILL interpreter/linter.  Run: pytest -q tools/skill_interp"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import pytest
import skill as S


def run(src):
    return S.Interp().run(src)


@pytest.mark.parametrize("src,val", [
    ("1 + 2 * 3", 7), ("10 - 4 - 3", 3), ("1 - 6 / 2.0", -2.0), ("7 / 2", 3), ("2 ** 3", 8),
    ("list(1 -2)", [1, -2]), ("list(1 - 2)", [-1]), ("x = y = 3 x", 3),
    ("let((a (b 2)) a = b * 5 a)", 10), ("car(cdr('(1 2 3)))", 2),
    ("if(nil then 1 else 2)", 2), ("if(t 1 2)", 1), ("cond((nil 1) (t 2))", 2),
    ("let((s) s = 0 for(i 1 4 s = s + i) s)", 10),
    ("let((dpl) dpl = list(nil 'a 1 'b 2) dpl->b)", 2),
    ("procedure(f(a @optional (b 5)) a + b) f(1)", 6),
    ("sprintf(nil \"%d-%s-%L\" 3 \"x\" '(1 2))", "3-x-(1 2)"),
    ("mapcar(lambda((x) x * x) '(1 2 3))", [1, 4, 9]),
])
def test_eval(src, val):
    assert run(src) == val


def test_unbalanced_paren():
    with pytest.raises(S.SkillSyntaxError):
        S.parse("procedure(f(x) x + 1")


def test_lint_unknown_function():
    msgs = S.lint({"a.il": "procedure(f(x) dbCreateRectt(x))"})
    assert any("unknown function dbCreateRectt" in m.msg for m in msgs)


def test_lint_undeclared_local():
    msgs = S.lint({"a.il": "procedure(f(x) y = x + 1 y)"})
    assert any(m.level == "warning" and "y" in m.msg for m in msgs)


def test_lint_clean():
    assert S.lint({"a.il": "procedure(f(x) let((y) y = x + 1 y))"}) == []


def test_dbcreaterect_rejects_inverted_box():
    I = S.Interp()
    I.g.v["cv"] = S.new_cellview(I, "l", "c", "layout")
    with pytest.raises(S.SkillError):
        I.run('dbCreateRect(cv list("met1" "drawing") list(list(1 1) list(0 0)))')
