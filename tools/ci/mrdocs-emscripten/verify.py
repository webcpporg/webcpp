#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Verify the installed support files and strict deduction behavior on both targets."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess

SUPPORT = "f12106f381e2af1aa2edd6a2ccb2a953457b9c491394e5da710d80de156a2ad4"
LICENSE = """// Copyright (c) 2026 WebCpp.org
//
// Distributed under the Boost Software License, Version 1.0. (See
// accompanying file LICENSE_1_0.txt or copy at
// https://www.boost.org/LICENSE_1_0.txt)

"""
ROW = """template<class A, class B> struct row { constexpr row(A const&, B const&) {} };
template<class A, class B> row(A, B) -> row<A, B>;
"""
FIRST = "inline auto first = row{1, 1};\n"
EXAMPLES = {
    "once": ROW + FIRST,
    "twice": ROW + FIRST + "inline auto next = row{2, 2};\n",
    "invalid": ROW + "template<class A, class B> row(A const&, B const&) -> row<B, A>;\n" + FIRST,
    "undocumented": "struct missing_documentation {};\n",
}


def support(prefix: Path) -> None:
    """Check every support file from the paired Linux installations."""
    manifest = {}
    for path in (prefix / "share/mrdocs").rglob("*"):
        if path.is_symlink():
            raise ValueError(path)
        if not path.is_dir():
            manifest[path.relative_to(prefix).as_posix()] = sha256(path.read_bytes()).hexdigest()
    data = "".join(f"{manifest[k]}  {k}\n" for k in sorted(manifest))
    if len(manifest) != 2243 or sha256(data.encode("ascii")).hexdigest() != SUPPORT:
        raise ValueError("Unexpected MrDocs support inventory")


def example(tool: Path, dest: Path, args: list[str], case: str) -> None:
    dest.mkdir(parents=True)
    source = dest / "example.cpp"
    source.write_text(LICENSE + EXAMPLES[case])
    syntax = subprocess.run([*args, "-fsyntax-only", source], cwd=dest, check=False,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if syntax.returncode != (1 if case == "invalid" else 0):
        raise ValueError(syntax.stdout.decode(errors="replace"))
    database = dest / "compile_commands.json"
    database.write_text(json.dumps([dict(directory=str(dest), file=str(source),
                                         arguments=[*args, "-c", str(source)])]))
    output = dest / "example.adoc"
    config = dest / "mrdocs.yml"
    config.write_text(f"""source-root: "{dest}"
compilation-database: "{database}"
input:
  - "{source}"
generator: adoc
multipage: false
embedded: true
output: "{output}"
""" + ("warnings: true\nwarn-if-undocumented: true\nwarn-as-error: true\n"
       if case == "undocumented" else ""))
    result = subprocess.run([tool, f"--config={config}"], cwd=dest, check=False,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = result.stdout.decode(errors="replace")
    if case == "invalid":
        ok = result.returncode == 1 and "ambiguous deduction" in log and not output.exists()
    elif case == "undocumented":
        ok = result.returncode == 1 and "missing_documentation: record is undocumented" in log
    else:
        ok = result.returncode == 0 and "=== Deduction Guides" in output.read_text()
    if not ok:
        raise ValueError(f"Unexpected result in {dest}\n{log}")


def main() -> None:
    prefix = Path("/work/runtime")
    support(prefix)
    driver = Path("/work/emscripten-clang++")
    driver.symlink_to("/usr/bin/clang++-18")
    targets = {"native": ["clang++"],
               "em": [str(driver), "-target", "wasm32-unknown-emscripten", "-nostdinc"]}
    for target, words in targets.items():
        for case in EXAMPLES:
            example(prefix / "bin/mrdocs", Path("/work/examples") / target / case,
                    [*words, "-std=c++23"], case)
            print(target, case, "passed")


if __name__ == "__main__":
    main()
