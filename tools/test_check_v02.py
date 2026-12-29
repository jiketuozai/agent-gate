"""v0.2 新增四块的冒烟测试：merge 树重算 / 取侧回滚 / 密钥扫描 / policy 自检。

用法：python -m unittest 20-projects/v2-portable/tools/test_check_v02.py（在仓库根目录）
"""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
_TMPDIRS: list[str] = []


def tearDownModule():
    import shutil
    for d in _TMPDIRS:
        shutil.rmtree(d, ignore_errors=True)


def _run(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)


def _init_repo():
    d = tempfile.mkdtemp(prefix="chk02-")
    _TMPDIRS.append(d)
    _run(d, "init", "-q", "-b", "main")
    _run(d, "config", "user.name", "t")
    _run(d, "config", "user.email", "t@t")
    return d


def _commit(repo, msg, files):
    for p, c in files.items():
        full = os.path.join(repo, p)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write(c)
    _run(repo, "add", "-A")
    rc = _run(repo, "commit", "-q", "-m", msg)
    assert rc.returncode == 0, rc.stderr
    return _run(repo, "rev-parse", "HEAD").stdout.strip()


class TestSecretScan(unittest.TestCase):
    def test_private_key(self):
        # 特征串拆开拼，避免测试文件本身被闸密钥扫描误判（2026-12-23 首推被拒）
        hdr = "-----BEGIN " + "RSA PRIVATE KEY-----"
        self.assertEqual(check.secret_scan_text(hdr + "\nabc"), "私钥")
        self.assertEqual(check.secret_scan_text("-----BEGIN " + "OPENSSH PRIVATE KEY-----"), "私钥")

    def test_tokens(self):
        self.assertEqual(check.secret_scan_text("x ghp_" + "a" * 36 + " y"), "token")
        self.assertEqual(check.secret_scan_text("AKIA" + "B" * 16), "token")
        self.assertEqual(check.secret_scan_text("sk-proj-" + "a" * 24), "token")

    def test_clean(self):
        self.assertIsNone(check.secret_scan_text("hello world 1234567890abcdef"))


class TestPolicySelfCheck(unittest.TestCase):
    def test_real_main_clean(self):
        # 现役 main（含 origin/main）的 policy 应通过自检
        ref = "origin/main" if _run(REPO, "rev-parse", "--verify", "origin/main").returncode == 0 else "HEAD"
        self.assertEqual(check.validate_policy_ref(REPO, ref), [])


class TestMerge(unittest.TestCase):
    def test_clean_merge_and_evil(self):
        d = _init_repo()
        base = _commit(d, "base", {"a.txt": "1\n"})
        _run(d, "checkout", "-q", "-b", "feat")
        tip = _commit(d, "feat", {"b.txt": "2\n"})
        _run(d, "checkout", "-q", "main")
        _run(d, "merge", "-q", "--no-ff", "-m", "merge feat", "feat")
        m = _run(d, "rev-parse", "HEAD").stdout.strip()
        par = _run(d, "rev-list", "--parents", "-n", "1", m).stdout.split()[1:]
        self.assertEqual(check.merge_tree_check(d, m, par), [])

        # 手工构造 evil merge：树里塞一个两父都没有的文件
        _commit(d, "evil prep", {"evil.txt": "x\n"})
        tree = _run(d, "rev-parse", "HEAD^{tree}").stdout.strip()
        evil = _run(d, "commit-tree", tree, "-p", base, "-p", tip, "-m", "evil").stdout.strip()
        errs = check.merge_tree_check(d, evil, [base, tip])
        self.assertTrue(any("不一致" in e for e in errs), errs)

    def test_take_side_paths(self):
        d = _init_repo()
        base = _commit(d, "base", {"x.txt": "base\n"})
        _run(d, "checkout", "-q", "-b", "p2")
        _commit(d, "p2 change", {"x.txt": "p2\n"})
        _run(d, "checkout", "-q", "main")
        _commit(d, "p1 change", {"x.txt": "p1\n"})
        # merge -s ours p2：结果保留 p1 版本，丢弃 p2 的改动 → x.txt 是取侧回滚
        _run(d, "merge", "-q", "-s", "ours", "--no-ff", "-m", "ours", "p2")
        m = _run(d, "rev-parse", "HEAD").stdout.strip()
        par = _run(d, "rev-list", "--parents", "-n", "1", m).stdout.split()[1:]
        self.assertEqual(check.take_side_paths(d, m, par), ["x.txt"])

    def test_short_merge_fails(self):
        d = _init_repo()
        c = _commit(d, "only", {"a.txt": "1\n"})
        self.assertTrue(any("双父" in e for e in check.merge_tree_check(d, c, [c])))


if __name__ == "__main__":
    unittest.main()