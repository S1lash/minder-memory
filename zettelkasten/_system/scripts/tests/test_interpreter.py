"""`scripts/lib/interpreter.sh`: which Python the shell scripts run.

`python3`, `python`, `py -3`, in this order. A candidate counts when it exits 0 and
prints exactly the probe's line with 3.9 or newer; a launcher that opens a shop
window, prints nothing or reports an old version does not. The candidates here are
stubs around the interpreter running the suite, on a `PATH` that holds no other.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from typing import Dict, Optional

from ._install_fixture import REPO, InstallCase, clean_env, write
from ._interpreter_stubs import tools_without_python

HELPER = "scripts/lib/interpreter.sh"

REAL = sys.executable
WORKS = f'#!/bin/sh\n{{shift}}WHO={{who}} exec "{REAL}" "$@"\n'
STUBS = {
    "exits 9": "#!/bin/sh\nexit 9\n",
    "is silent and exits 0": "#!/bin/sh\nexit 0\n",
    "prints a message and exits 0": "#!/bin/sh\necho Python was not found\nexit 0\n",
    "adds a line of its own": f'#!/bin/sh\necho welcome\nexec "{REAL}" "$@"\n',
    "answers and then fails": f'#!/bin/sh\n"{REAL}" "$@"\nexit 1\n',
}


@unittest.skipIf(os.name == "nt", "the stubs are shell scripts on a PATH")
class ResolverCase(InstallCase):

    def setUp(self):
        super().setUp()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.path = os.pathsep.join([str(self.bin), str(tools_without_python())])

    def stub(self, name: str, text: str) -> None:
        path = write(self.bin, name, text)
        path.chmod(0o755)

    def works(self, name: str) -> None:
        # `py -3 …` drops its own argument; any other first word is not the launcher's.
        shift = '[ "$1" = "-3" ] || exit 9\nshift\n' if name == "py" else ""
        self.stub(name, WORKS.format(who=name, shift=shift))

    def old(self, name: str) -> None:
        """An interpreter that says it is 3.8."""
        write(self.tmp / "old", "sitecustomize.py",
              "import sys, platform\n"
              "class V(tuple):\n"
              "    major, minor, micro = 3, 8, 18\n"
              "sys.version_info = V((3, 8, 18, 'final', 0))\n"
              "sys.hexversion = 0x030812F0\n"
              "sys.version = '3.8.18 (default)'\n"
              "platform.python_version = lambda: '3.8.18'\n"
              "platform.python_version_tuple = lambda: ('3', '8', '18')\n")
        self.stub(name, f'#!/bin/sh\nPYTHONPATH="{self.tmp / "old"}" WHO={name} exec "{REAL}" "$@"\n')

    def env(self) -> Dict[str, str]:
        return clean_env(self.user, PATH=self.path)

    def run_python(self, code: str, *args: str, stdin: Optional[str] = None
                   ) -> subprocess.CompletedProcess:
        script = write(self.tmp, "script.py", code)
        return subprocess.run(["bash", str(self.clone / HELPER), str(script), *args],
                              capture_output=True, text=True, encoding="utf-8", input=stdin,
                              env=self.env(), cwd=str(self.tmp))

    def who(self) -> str:
        res = self.run_python("import os; print(os.environ['WHO'])\n")
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.strip()


class OrderTests(ResolverCase):

    def test_python3_then_python_then_the_launcher(self):
        for name in ("py", "python", "python3"):
            self.works(name)
            with self.subTest(newest=name):
                self.assertEqual(self.who(), name)

    def test_a_python3_that_is_none_is_passed_over(self):
        self.works("python")
        for reason, text in STUBS.items():
            with self.subTest(reason=reason):
                self.stub("python3", text)
                self.assertEqual(self.who(), "python")
        with self.subTest("two of them, then the launcher"):
            self.stub("python", STUBS["exits 9"])
            self.works("py")
            self.assertEqual(self.who(), "py")

    def test_an_older_version_is_passed_over(self):
        self.old("python3")
        self.works("python")
        self.assertEqual(self.who(), "python")

    def test_a_carriage_return_after_the_line_is_allowed(self):
        self.stub("python3", f'#!/bin/sh\nout="$(WHO=python3 "{REAL}" "$@")"; rc=$?\n'
                             'printf "%s\\r\\n" "$out"\nexit $rc\n')
        self.works("python")
        self.assertEqual(self.who(), "python3")

    def test_none_is_127_and_names_what_was_tried(self):
        self.stub("python3", STUBS["exits 9"])
        self.old("python")
        res = self.run_python("print('ran')\n")
        self.assertEqual(res.returncode, 127, res.stderr)
        self.assertNotIn("ran", res.stdout)
        for name in ("python3", "python", "py -3"):
            self.assertIn(name, res.stderr)

    def test_a_folder_with_a_space_holds_a_good_interpreter(self):
        spaced = self.tmp / "Program Files"
        shutil.move(str(self.bin), str(spaced))
        self.bin = spaced
        self.path = os.pathsep.join([str(spaced), str(tools_without_python())])
        self.works("python")
        self.assertEqual(self.who(), "python")


class PassThroughTests(ResolverCase):

    def setUp(self):
        super().setUp()
        self.works("python")

    def test_the_scripts_exit_code_arguments_and_input_pass_through(self):
        res = self.run_python("import os, sys\nprint(os.read(0, 99).decode(), sys.argv[1:])\nsys.exit(2)\n",
                              "two words", "", stdin="given")
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertEqual(res.stdout, "given ['two words', '']\n")

    def test_the_output_is_utf_8(self):
        res = self.run_python("import os; print(os.environ['PYTHONIOENCODING'].lower())\n")
        self.assertEqual(res.stdout.strip(), "utf-8", res.stderr)

    def test_sourced_it_names_the_interpreter_once_for_all(self):
        res = subprocess.run(
            ["bash", "-c", 'set -euo pipefail; . "$1"; '
                           'printf "%s|%s" "$MINDER_PY" "$PYTHONIOENCODING"',
             "caller", str(self.clone / HELPER)],
            capture_output=True, text=True, encoding="utf-8", env=self.env())
        self.assertEqual(res.returncode, 0, res.stderr)
        named, encoding = res.stdout.split("|")
        self.assertIn("python", named)
        self.assertEqual(encoding.lower(), "utf-8")


class UsersOfTheResolverTests(ResolverCase):
    """Each entry point works on a machine whose only Python is not called `python3`."""

    def assertRunsWith(self, *command: str, expect=(0,)) -> subprocess.CompletedProcess:
        self.stub("python3", STUBS["exits 9"])
        self.works("python")
        res = subprocess.run(["bash", *command], cwd=str(self.clone), capture_output=True,
                             text=True, encoding="utf-8", errors="replace", env=self.env())
        self.assertIn(res.returncode, expect, res.stdout + res.stderr)
        return res

    def test_the_installer(self):
        self.assertRunsWith(str(self.clone / "scripts/install/run.sh"), "apply")
        self.assertWiredTo(self.clone)

    def test_the_personal_data_linter(self):
        write(self.clone, "zettelkasten/_system/scripts/_common.py",
              (REPO / "zettelkasten/_system/scripts/_common.py").read_bytes())
        res = self.assertRunsWith(str(self.clone / "scripts/check-no-personal-data.sh"), "--help")
        self.assertIn("usage", res.stdout.lower())

    def test_a_migration(self):
        res = self.assertRunsWith(
            str(self.clone / "scripts/migrations/035-recover-reverted-tick-content.sh"), "--help")
        self.assertIn("usage", res.stdout.lower())

    def test_an_installer_with_no_python_says_so_and_writes_nothing(self):
        res = subprocess.run(["bash", str(self.clone / "scripts/install/run.sh"), "apply"],
                             capture_output=True, text=True, encoding="utf-8", env=self.env())
        self.assertEqual(res.returncode, 127, res.stdout + res.stderr)
        self.assertIn("py -3", res.stderr)
        self.assertFalse((self.home / "minder-memory").exists())


class BarePythonRuleTests(InstallCase):
    """The portability gate keeps a bare `python3` out of what the resolver covers."""

    def gate(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(self.clone / "scripts/check_portability.py"),
                               *args], cwd=str(self.clone), capture_output=True, text=True,
                              encoding="utf-8", env=clean_env(self.user))

    def test_the_rule_names_what_it_leaves_out(self):
        rules = self.gate("--rules").stdout
        self.assertIn("bare-python", rules)
        text = rules[rules.index("bare-python"):].split("\n\n")[0]
        self.assertIn(".claude/settings.json", text)
        self.assertIn("scripts/scheduler", text)

    def test_a_bare_call_in_a_covered_file_is_found(self):
        for call in ('python3 "$HERE/x.py"', "out=$(python x.py)", "exec python3 -c 1"):
            with self.subTest(call):
                write(self.clone, "scripts/migrations/031-minder-memory-harness-wiring.sh",
                      f"#!/usr/bin/env bash\nset -eu\n{call}\n")
                res = self.gate("--path", "scripts/migrations/031-minder-memory-harness-wiring.sh")
                self.assertEqual(res.returncode, 1, res.stdout)
                self.assertIn("bare-python", res.stdout)

    def test_the_resolver_a_comment_and_the_scheduler_are_no_finding(self):
        cases = {
            "scripts/migrations/031-minder-memory-harness-wiring.sh":
                '#!/usr/bin/env bash\n# python3 is asked for by the resolver\n'
                'bash "$ROOT/scripts/lib/interpreter.sh" "$HERE/x.py"\n',
            "scripts/scheduler/tick.sh": "#!/usr/bin/env bash\npython3 x.py\n",
        }
        for rel, text in cases.items():
            with self.subTest(rel):
                write(self.clone, rel, text)
                res = self.gate("--path", rel)
                self.assertNotIn("bare-python", res.stdout)
                self.assertEqual(res.returncode, 0, res.stdout)


if __name__ == "__main__":
    unittest.main()
