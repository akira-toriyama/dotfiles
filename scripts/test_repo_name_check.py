"""Tests for repo-name-check.

What is pinned:
  1. a command of the name is found in every place, and a name that nothing has is
     `free` in every place
  2. a place that cannot be read is `unread` and never `free`: a request that fails, an
     answer in another form, `gh` that refuses. The other places are still reported,
     and the exit status is 1
  3. a command, a package without one, and a longer name are told apart
  4. each request names only the tool in its User-Agent
  5. a name that no repository and command can share, and too many names, exit 2

Nothing here uses the network: `run`, which starts every command, is a fake.
"""

from __future__ import annotations

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import re
import sqlite3
import sys
import unittest
import zipfile
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_repo-name-check"

loader = importlib.machinery.SourceFileLoader("repo_name_check", str(SCRIPT))
spec = importlib.util.spec_from_loader("repo_name_check", loader)
assert spec is not None
check: Any = importlib.util.module_from_spec(spec)
sys.modules["repo_name_check"] = check  # dataclasses look their module up here
loader.exec_module(check)

DAY = "2026-10-06T20:18:58Z"
CASK = {
    "token": "foo-app",
    "name": ["Foo"],
    "old_tokens": [],
    "artifacts": [
        {"app": ["Foo.app"], "target": "/Applications/Foo.app"},
        {"binary": ["$APPDIR/foo"], "target": "$HOMEBREW_PREFIX/bin/foo"},
        {"zap": [{"trash": "~/Library/Foo"}]},
    ],
}
NO_FILES = '<p id="psearchnoresult">Sorry, your search gave no results</p>'
FILES = """
<td class="file">/usr/bin/<span class="keyword">foo</span></td>
<td><a href="/trixie/foo-utils">foo-utils</a> [<span>not mipsel</span>]</td>
<td class="file">/usr/share/doc/<span class="keyword">foo</span></td>
<td><a href="/trixie/foo-doc">foo-doc</a></td>
"""


TOO_WIDE = f"{FILES}<p>Note: Your search was too wide so we will only display …</p>"
POINTS = "[console_scripts]\nfoo = foo:main [cli]\n\n[other]\nbar = foo:bar\n"


def wheel(name: str, size: int = 9, kind: str = "bdist_wheel") -> dict[str, Any]:
    url = f"https://files.pythonhosted.org/{name}"
    return {
        "packagetype": kind,
        "size": size,
        "url": url,
        "upload_time_iso_8601": DAY,
    }


def go_item(path: str, module: str, version: str = "v1.0.0") -> dict[str, str]:
    return {"packagePath": path, "modulePath": module, "version": version}


def npm_item(name: str) -> dict[str, Any]:
    return {"package": {"name": name, "date": DAY}}


def crate(name: str) -> dict[str, Any]:
    return {
        "id": name,
        "default_version": "0.1.0",
        "downloads": 7,
        "updated_at": DAY,
    }


# The answers about a name that nothing has. A number is an HTTP status, and a URL that
# no key is part of is a 404.
FREE: dict[str, Any] = {
    "formula.json": [{"name": "bar", "aliases": [], "oldnames": []}],
    "cask.json": [],
    "executables.txt": "bar:bar barctl\nbaz(1.2):baz\n",
    "pkg.go.dev/v1/search": {"items": None, "total": 0},
    "registry.npmjs.org/-/v1/search": {"objects": []},
    "crates.io/api/v1/crates?q=": {"crates": []},
    "keywords=bin/": NO_FILES,
    "keywords=games/": NO_FILES,
    "aur.archlinux.org": {"type": "multiinfo", "results": []},
    "repology.org": {},
    "itunes.apple.com": {"results": []},
}
# The answers about `foo`, which every place has.
TAKEN: dict[str, Any] = {
    **FREE,
    "formula.json": [{"name": "bar", "aliases": ["foo"], "oldnames": []}],
    "cask.json": [CASK],
    "executables.txt": "bar:bar foo\n",
    "pkg.go.dev/v1/search": {
        "items": [
            go_item("example.com/foo", "example.com/foo"),
            go_item("example.com/tool/cmd/foo", "example.com/tool"),
            go_item("example.com/other/foo", "example.com/other"),
            go_item("example.com/foobar", "example.com/foobar"),
        ],
        "total": 4,
    },
    "v1/package/example.com/foo?": {"name": "foo"},
    "v1/package/example.com/tool/cmd/foo?": {"name": "main"},
    "v1/package/example.com/other/foo?": {"name": "foo"},
    "pkg.go.dev/v1/versions": {"items": [{"commitTime": DAY}]},
    "registry.npmjs.org/-/v1/search": {
        "objects": [npm_item("foo"), npm_item("@me/foo"), npm_item("other")]
    },
    "registry.npmjs.org/foo/latest": {"name": "foo"},
    "registry.npmjs.org/@me%2Ffoo/latest": {"name": "@me/foo", "bin": "cli.js"},
    "registry.npmjs.org/other/latest": {"name": "other", "bin": {"foo": "x.js"}},
    "crates.io/api/v1/crates?q=": {"crates": [crate("foo"), crate("foo-cli")]},
    "crates/foo/0.1.0": {"version": {"bin_names": []}},
    "crates/foo-cli/0.1.0": {"version": {"bin_names": ["foo"]}},
    "pypi.org/pypi/foo/json": {
        "info": {"name": "foo"},
        "urls": [wheel("points"), wheel("none", size=10)],
    },
    "keywords=bin/": FILES,
    "aur.archlinux.org": {
        "type": "multiinfo",
        "results": [{"Name": "foo-bin", "LastModified": 1791317938}],
    },
    "repology.org": {
        "foo": [
            {"repo": "alpine_3_24", "visiblename": "foo"},
            {"repo": "alpine_edge", "visiblename": "foo-doc"},
            {"repo": "aur", "visiblename": "foo"},
        ],
        "foo-linter": [
            {"repo": "gentoo", "visiblename": "dev-util/foo"},
            {"repo": "debian_13", "visiblename": "python3-foo"},
        ],
        "foo-lsp": [{"repo": "debian_13", "visiblename": "foo-lsp"}],
        "python:foo": [{"repo": "debian_13", "visiblename": "foo"}],
    },
    "itunes.apple.com": {
        "results": [
            {
                "trackId": 1,
                "trackName": "Foo: Notes",
                "currentVersionReleaseDate": DAY,
            },
            {"trackId": 2, "trackName": "Foobar"},
        ]
    },
}
REPO = {
    "name": "Foo",
    "full_name": "me/Foo",
    "language": "Go",
    "stargazers_count": 3,
    "pushed_at": DAY,
}


class World:
    """Stands for every command that the script starts."""

    def __init__(self, web: dict[str, Any], taken: bool) -> None:
        self.web = web
        self.taken = taken
        self.gh_fails = False
        self.gh_is_cut_off = False
        self.wheels: dict[str, dict[str, str]] = {
            "points": {"foo-1.dist-info/entry_points.txt": POINTS},
            "script": {"foo-1.data/scripts/foo.exe": ""},
            "none": {"foo/__init__.py": "", "foo-1.dist-info/METADATA": ""},
        }
        self.curls: list[tuple[str, ...]] = []

    def run(self, *command: str) -> str:
        tool = Path(command[0]).name
        answer: str = getattr(self, tool)(command)
        return answer

    def curl(self, command: tuple[str, ...]) -> str:
        self.curls.append(command)
        if "-o" in command:
            if files := self.wheels.get(command[-1].rpartition("/")[2]):
                target = command[command.index("-o") + 1]
                with zipfile.ZipFile(target, "w") as archive:
                    for path, text in files.items():
                        archive.writestr(path, text)
            return ""
        for part, body in self.web.items():
            if part in command[-1]:
                if isinstance(body, int):
                    return f"\n{body}"
                text = body if isinstance(body, str) else json.dumps(body)
                return f"{text}\n200"
        return "\n404"

    def tar(self, command: tuple[str, ...]) -> str:
        folder = command[command.index("-C") + 1]
        with contextlib.closing(sqlite3.connect(f"{folder}/programs.sqlite")) as nix:
            nix.execute("create table Programs (name, system, package)")
            name = "foo" if self.taken else "bar"
            nix.execute("insert into Programs values (?, 'x86_64-linux', 'x')", [name])
            nix.commit()
        return ""

    def gh(self, command: tuple[str, ...]) -> str:
        if self.gh_fails:
            raise check.Unread("HTTP 403: rate limit exceeded")
        if "search/code" in command:
            files = [
                {"repository": {"full_name": "me/x"}, "path": "cmd/foo/main.go"},
                {"repository": {"full_name": "me/y"}, "path": "cmd/foo/bar/main.go"},
            ]
            return self.found(files)
        if "search/repositories" in command:
            other = {**REPO, "name": "foobar"}
            return self.found([REPO, other])
        return json.dumps(REPO)

    def found(self, items: list[dict[str, Any]]) -> str:
        some = items if self.taken else []
        return json.dumps({"incomplete_results": self.gh_is_cut_off, "items": some})

    def zsh(self, command: tuple[str, ...]) -> str:
        return f"{command[-1]}: {'builtin' if self.taken else 'none'}\n"


class TestRepoNameCheck(unittest.TestCase):
    def check(self, world: World, *names: str) -> tuple[int, str, str]:
        for function in vars(check).values():
            if hasattr(function, "cache_clear"):
                function.cache_clear()
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(check, "run", world.run),
            mock.patch.object(check.time, "sleep"),
            mock.patch.object(check.shutil, "which", return_value=None),
            mock.patch.object(sys, "argv", ["repo-name-check", *names]),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            try:
                code = check.main()
            except SystemExit as end:
                code = end.code
        return code, out.getvalue(), err.getvalue()

    def cells(self, out: str) -> dict[str, str]:
        rows = re.findall(r"^\| ([^|]+) \| ([^|]+) \|$", out, re.MULTILINE)
        return dict(rows[1:])

    def test_taken(self) -> None:
        world = World(TAKEN, taken=True)
        code, out, err = self.check(world, "foo")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            self.cells(out),
            {
                "this Mac": "1 command",
                "Homebrew": "2 commands, 1 package",
                "nixpkgs": "1 command",
                "Go": "2 commands, 1 module",
                "GitHub": "1 repo",
                "npm": "2 commands, 1 package",
                "crates.io": "1 command, 1 package",
                "PyPI": "1 command",
                "Debian": "1 command",
                "AUR": "1 package",
                "Repology": "2 packages",
                "Mac apps": "2 apps",
            },
        )
        for line in (
            "- this Mac: command `zsh builtin`",
            "- Go: command `example.com/tool/cmd/foo` (updated 2026-10); "
            "command `github.com/me/x/cmd/foo` (updated 2026-10); "
            "module `example.com/foo` (updated 2026-10)",
            "- GitHub: repo `me/Foo` (Go, stars: 3, updated 2026-10)",
            "- PyPI: command `foo` (updated 2026-10)",
            "- Debian: command `foo-utils`",
            "- AUR: package `foo-bin` (commands unknown, updated 2026-10)",
            "- Repology: package `foo` (in alpine); package `foo-linter` (in gentoo)",
        ):
            self.assertIn(line, out.splitlines())

    def test_free(self) -> None:
        code, out, err = self.check(World(FREE, taken=False), "foo")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.cells(out), dict.fromkeys(check.PLACES, "free"))
        self.assertIn("- nothing found", out)

    def test_unread_is_not_free(self) -> None:
        cases: dict[str, tuple[str, ...]] = {
            "formula.json": ("Homebrew",),
            "cask.json": ("Homebrew", "Mac apps"),
            "executables.txt": ("Homebrew",),
            "pkg.go.dev/v1/search": ("Go",),
            "registry.npmjs.org/-/v1/search": ("npm",),
            "crates.io/api/v1/crates?q=": ("crates.io",),
            "keywords=bin/": ("Debian",),
            "keywords=games/": ("Debian",),
            "aur.archlinux.org": ("AUR",),
            "repology.org": ("Repology",),
            "itunes.apple.com": ("Mac apps",),
        }
        self.assertEqual(set(cases), set(FREE))
        for part, places in cases.items():
            for body in (503, 404, {"new": "form"}, "", "<html>"):
                with self.subTest(part=part, body=body):
                    world = World({**FREE, part: body}, taken=False)
                    code, out, err = self.check(world, "foo")
                    self.assertEqual(code, 1)
                    for place, cell in self.cells(out).items():
                        expected = "unread" if place in places else "free"
                        self.assertEqual(cell, expected, place)
                    self.assertIn(f"repo-name-check: {places[0]}: foo: ", err)
                    self.assertIn(f"- unread: {', '.join(places)}", out)
                    self.assertNotIn("nothing found", out)

    def test_unread_commands(self) -> None:
        world = World(FREE, taken=False)
        world.gh_fails = True
        code, out, err = self.check(world, "foo")
        self.assertEqual(code, 1)
        cells = self.cells(out)
        self.assertEqual((cells["Go"], cells["GitHub"]), ("unread", "unread"))
        self.assertIn("rate limit exceeded", err)
        with mock.patch.object(World, "tar", return_value=""):
            code, out, _ = self.check(World(FREE, taken=False), "foo")
        self.assertEqual((code, self.cells(out)["nixpkgs"]), (1, "unread"))

    def test_unread_answers_with_status_200(self) -> None:
        answers = {
            "AUR": (
                "aur.archlinux.org",
                {"type": "error", "error": "Too many package results.", "results": []},
            ),
            "Debian": ("keywords=bin/", TOO_WIDE),
        }
        for place, (part, body) in answers.items():
            with self.subTest(place=place):
                world = World({**FREE, part: body}, taken=False)
                code, out, _ = self.check(world, "foo")
                self.assertEqual((code, self.cells(out)[place]), (1, "unread"))
        world = World(FREE, taken=False)
        world.gh_is_cut_off = True
        code, out, _ = self.check(world, "foo")
        cells = self.cells(out)
        self.assertEqual((code, cells["Go"], cells["GitHub"]), (1, "unread", "unread"))

    def test_pypi_commands(self) -> None:
        too_big = wheel("points", check.MOST_WHEEL + 1)
        cases = (
            ("command `foo` (updated 2026-10)", [wheel("script")]),
            ("package `foo` (updated 2026-10)", [wheel("none"), wheel("points", 10)]),
            ("package `foo` (commands unknown, updated 2026-10)", [too_big]),
            (
                "package `foo` (commands unknown, updated 2026-10)",
                [wheel("sdist", kind="sdist")],
            ),
        )
        for expected, files in cases:
            with self.subTest(files=files):
                body = {"info": {"name": "foo"}, "urls": files}
                world = World({**FREE, "pypi.org/pypi/foo/json": body}, taken=False)
                with mock.patch.object(check, "run", world.run):
                    hits = check.in_pypi("foo")
                self.assertEqual([str(hit) for hit in hits], [expected])

    def test_go_find_without_a_date(self) -> None:
        world = World({**TAKEN, "pkg.go.dev/v1/versions": 400}, taken=True)
        code, out, err = self.check(world, "foo")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.cells(out)["Go"], "2 commands, 1 module")
        self.assertIn("command `example.com/tool/cmd/foo`;", out)

    def test_mac_app_with_a_space(self) -> None:
        cask = {**CASK, "name": ["Foo Bar"], "artifacts": []}
        for name in ("foobar", "foo-bar"):
            with self.subTest(name=name):
                world = World({**FREE, "cask.json": [cask]}, taken=False)
                _, out, _ = self.check(world, name)
                self.assertEqual(self.cells(out)["Mac apps"], "1 app")

    def test_user_agent(self) -> None:
        world = World(TAKEN, taken=True)
        self.check(world, "foo")
        self.assertGreater(len(world.curls), 10)
        for command in world.curls:
            self.assertEqual(command[command.index("-A") + 1], "repo-name-check")

    def test_second_try(self) -> None:
        world = World({**FREE, "repology.org": 503}, taken=False)
        with (
            mock.patch.object(check, "run", world.run),
            mock.patch.object(check.time, "sleep", lambda _: world.web.update(FREE)),
        ):
            self.assertEqual(check.in_repology("foo"), [])
        self.assertEqual(len(world.curls), 2)

    def test_untagged_go_version(self) -> None:
        version = "v0.0.0-20261018214702-5ade2d92e3ab"
        self.assertEqual(check.go_date("example.com/foo", version), "2026-10-18")

    def test_usage(self) -> None:
        for names in (["Foo"], ["foo bar"], ["foo&x=1"], [f"n{i}" for i in range(9)]):
            with self.subTest(names=names):
                code, out, err = self.check(World(FREE, taken=False), *names)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("repo-name-check: error: ", err)


if __name__ == "__main__":
    unittest.main()
