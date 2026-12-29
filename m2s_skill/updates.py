"""Read-only version checks. The calling agent handles the user's decision."""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from http.client import HTTPException
from urllib.request import Request, urlopen


SKILL = "muscriptor2sky-skill"
CORE = "muscriptor2sky"
UPDATE_PENDING = 3
_in_conversion = ContextVar("m2s_skill_in_conversion", default=False)


class UpdateAvailable(RuntimeError):
    """No user input has been processed. Ask before upgrading or resuming."""


def _number(version):
    # Both repositories publish stable X.Y.Z versions. Ignore dev/rc/local builds.
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,9}){2}", version):
        raise ValueError("invalid release")
    return tuple(map(int, version.split(".")))


def _latest(project):
    req = Request(
        "https://pypi.org/simple/" + project + "/",
        headers={"Accept": "application/vnd.pypi.simple.v1+json",
                 "User-Agent": "muscriptor2sky-skill/check-updates"},
    )
    with urlopen(req, timeout=3) as response:
        index = json.loads(response.read(2 * 1024 * 1024))
    if not isinstance(index, dict) or index.get("name") != project or not isinstance(index.get("files"), list):
        raise ValueError("invalid index")
    # Only compare versions with an actual, non-yanked release file.
    name = re.escape(project).replace(r"\-", "[-_]")
    pattern = re.compile(name + r"-([0-9]+\.[0-9]+\.[0-9]+)(?:\.tar\.gz|\.zip|-.+\.whl)")
    versions = []
    for file in index["files"]:
        if not isinstance(file, dict) or file.get("yanked", False) is not False:
            continue
        match = pattern.fullmatch(str(file.get("filename", "")))
        if match:
            version = match.group(1)
            if project == CORE and _number(version)[0] >= 3:
                continue  # Keep the current Skill's core dependency below 3.
            versions.append(version)
    return max(versions, key=_number)


def _compare(item):
    project, local = item
    try:
        remote = _latest(project)
        newer = _number(remote) > _number(local)
        return newer, False, f"{project}  当前 {local}，PyPI {remote}"
    except (OSError, HTTPException, ValueError, RecursionError):
        return False, True, f"{project}  当前 {local}，无法确认 PyPI 版本"


def check_updates(*, report=False, keep_current=False):
    """Query the active modules, including an unpacked copy shadowing site-packages."""
    from . import __version__
    try:
        import muscriptor2sky
        core_version = getattr(muscriptor2sky, "__version__", None)
    except ImportError:
        core_version = None
    packages = [(SKILL, __version__), (CORE, core_version)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_compare, packages))
    for newer, failed, line in results:
        if failed:
            print("[版本检查] " + line, file=sys.stderr)
        elif report:
            print(line + ("（有更新）" if newer else "（无需更新）"))
    changes = [line for newer, _, line in results if newer]
    if changes and not keep_current:
        raise UpdateAvailable(
            "发现可用更新，已暂停，尚未处理输入文件。\n" + "\n".join(changes) +
            "\n是否先更新再继续？请 Agent 等待用户答复。用户选择本次不更新时，原命令加 --keep-current。"
        )
    return not any(failed for _, failed, _ in results)


@contextmanager
def checked_run(*, keep_current=False, offline=False):
    """One check per conversion, shared by its CLI, pipeline and rendering stages."""
    if _in_conversion.get():
        yield
        return
    if not offline:
        check_updates(keep_current=keep_current)
    token = _in_conversion.set(True)
    try:
        yield
    finally:
        _in_conversion.reset(token)
