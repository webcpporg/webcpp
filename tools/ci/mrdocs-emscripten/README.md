# Job-local MrDocs for Emscripten

Use this source build only for references whose target is Emscripten.
Keep the published MrDocs 2026.9.29 for native references. Select the
executable before starting the generator. A failed invocation must fail
the documentation job.

For an individual library, run
`python3 tools/ci/matrix.py emscripten-reference "$LIBRARY"` from the
superproject. A result of `true` means the job needs this build. The
rendered link check also builds the pages linked directly from the
requested page. For example, Crypto links to Asio and Pratt links to
Trystero. The collection build passes an empty library name and builds
every page.

Run from the superproject on an Ubuntu 24.04 x86-64 runner with Docker.
Use a new absolute directory outside the checkout.

~~~bash
bash tools/ci/mrdocs-emscripten/build.sh "$RUNNER_TEMP/mrdocs-emscripten"
~~~

The resulting executable is `$RUNNER_TEMP/mrdocs-emscripten/bin/mrdocs`.
Keep the directory within this job. The build does not update installed
SDKs, publish packages, upload generated binaries or save a build cache.

## Source selection

Each TSV row gives SHA-256, byte count, filename and upstream HTTPS URL.
The 35 archives total 212,340,681 bytes. The existing
[downloader](../download.sh) verifies each transfer. The isolated
[build](compile.sh) checks all hashes and sizes again before use.

| Manifest | Inputs | Provenance |
| --- | ---: | --- |
| [Sources](sources.tsv) | 4 | MrDocs 2026.9.29 at `6a984f66`, Lua and JerryScript at the pinned source commits, Ninja 1.13.1 Linux release |
| [Ubuntu](ubuntu.tsv) | 8 | Ubuntu Noble archive snapshot of October 9, 2026 |
| [LLVM](llvm-23.1.8.tsv) | 23 | 20 LLVM Noble 23.1.8 packages from the December 15, 2026 signed index and three Ubuntu packages from the same October snapshot |

The source selection reproduces the Linux reference study of December 22,
2026. Its signed indexes used Ubuntu key
`F6ECB3762474EDA9D21B7022871920D1991BC93C` and LLVM key
`6084F3CF814B57C1CF12EFD515CF4D18AF4F7421`. The LLVM InRelease SHA-256
was `d10f15fd5eedb34304e5e65ad087e20393324242e8b989e4f9744722d6721daa`.
The pool can retire a package. Missing or changed inputs require review.

The [existing native image](../environments.json) provides the pinned
build environment. Network access stops before unpacking the inputs.
The build extracts development packages into temporary prefixes without
altering the host package database. LLVM needs RTTI. The GNU ABI used
by the generator requires omitting the checked libc++abi development
package from extraction. Keep the libc++ headers for the parser.

## Reproduction checks

The [CMake overlay](observer.cmake) preserves user-defined deduction
guides during repeated template deduction. It substitutes one translation
unit in the build directory and checks the original source digest. The
other 119 compilation commands stay the same. Assertions remain enabled
because the overload finalizer inserts overloads inside an assertion.
Only the AST visitor requires the inlining workaround.

The script configures the original and corrected builds at the same
paths as the Linux study. Both 120-command inventories and the generated
observer must match the reviewed digests. Only the corrected tool is
compiled. The script records its SHA-256 and verifies both runtime
libraries and the inventory of 2,243 support files. The
[launcher](launch.sh) sets the library path and a 32 MiB stack limit only for
its process tree. The host and the build container use the same limit.

The [checks](verify.py) exercise single and repeated deduction on native
and freestanding Emscripten targets. Both targets must reject a real
ambiguity and an undocumented record under strict diagnostics. A host
loader check follows outside the build container. Full documentation
generation, including the five Emscripten references, remains a separate
step in the same job.
