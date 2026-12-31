# Packaging and compatibility

Project minimum remains Python 3.10. Direct dependencies and development tools are pinned in pyproject.toml. requirements-windows-py312.lock records the complete Windows Python 3.12 environment used for executed tests, including transitive/dev/build dependencies; it is platform/version-specific and has no local paths or credentials.

Do not apply the Python 3.12 lock on Python 3.10. pip download with `--python-version 3.10 --only-binary=:all:` successfully resolved all runtime dependencies on Windows. The resolver selected compatible releases where newer transitive versions require 3.11: pydantic-settings 2.15.0, python-multipart 0.0.32, rpds-py 0.30.0, sse-starlette 3.5.1, starlette 1.7.0, uvicorn 0.54.0, more-itertools 11.1.0 and pycparser 3.11. This is dependency-resolution verification, not Python 3.10 runtime execution. Actual unit/STDIO tests used Python 3.12.

Build: `python -m build --wheel`. Installed wheel includes xsiam/contracts.json and both entrypoints. Agent Skill, docs and tests are distributed in the source repository; wheel installation alone does not install the Skill. Ownership/license remains pending confirmation; no MIT grant has been assigned.

Build releases from a clean checkout or archive any existing `build/` directory before building. Changing the package name does not remove modules left in setuptools' `build/lib`; an incremental wheel can otherwise include obsolete packages. Inspect the finished wheel: Python modules must be under `xsiam/`, with only the current distribution's `.dist-info` metadata alongside them. The 2026-12-12 review rebuilt and checked this layout after archiving stale build and distribution artifacts.

Initial wheel was installed offline with --no-deps into a new virtualenv; the complete locked dependencies were then installed there, followed by pip check and CLI verification. This avoided a Windows permission difference when the elevated pip process attempted to read a wheel produced inside the sandbox. No sharing of the editable package's site-packages was used.
