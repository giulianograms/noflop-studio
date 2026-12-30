#!/usr/bin/env python3
"""Gets this computer ready for one look, and nothing more than that look needs.

    python3 setup.py --look cartoon --check      says what is missing, with size and license. Installs nothing.
    python3 setup.py --look cartoon --install    installs exactly that list. Run it after the person said yes.
    python3 setup.py --where blender             the full path of a program, for the next command.
    python3 setup.py --remove                    takes away what --install brought.

Only Python's own library. Programs come from Homebrew, winget or apt, or else from the project's own download page
with a checksum. Repos come from their own address at one fixed commit. Everything that isn't a normal program stays
inside this folder. It never uses sudo unless you add --sudo, and it never runs a script straight from the internet.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIST = HERE / "repos.json"
VENV, PROGRAMS, REPOS, RECORD = HERE / ".venv", HERE / "programs", HERE / "repos", HERE / "installed.json"
SYSTEM = {"Darwin": "macos", "Windows": "windows"}.get(platform.system(), "linux")
CHIP = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
WINDOWS = SYSTEM == "windows"
QUIET = {
    "HOMEBREW_NO_AUTO_UPDATE": "1",
    "HOMEBREW_NO_ANALYTICS": "1",
    "HOMEBREW_NO_ENV_HINTS": "1",
    "HOMEBREW_NO_INSTALL_UPGRADE": "1",
    "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "DO_NOT_TRACK": "1",
}


class Stop(Exception):
    """Something the person has to know, in words they can use."""


def say(text=""):
    print(text, flush=True)


def run(command, *, quiet=False, cwd=None, wait=3600):
    """One program with its arguments, never a line for a shell."""
    done = subprocess.run(
        [str(part) for part in command],
        cwd=cwd,
        env={**os.environ, **QUIET},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE if quiet else None,
        stderr=subprocess.STDOUT if quiet else None,
        timeout=wait,
        check=False,
    )
    return done.returncode, (done.stdout or b"").decode("utf-8", "replace")


def known():
    return json.loads(LIST.read_text(encoding="utf-8"))


def record():
    try:
        return json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def remember(item, how):
    now = record()
    if how is None:
        now.pop(item, None)
    else:
        now[item] = how
    RECORD.write_text(json.dumps(now, indent=1), encoding="utf-8")


# ------------------------------------------------------------ what is here already


def numbers(text):
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3])


def python():
    """The Python of this folder. The tools use it, so nothing gets mixed into other projects."""
    return VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")


def places(command):
    """Where a program can be, the best place first."""
    ours = record().get(command) or {}
    if ours.get("path"):
        yield Path(ours["path"])
    if found := shutil.which(command):
        yield Path(found)
    if SYSTEM == "macos":
        for folder in ("/opt/homebrew/bin", "/usr/local/bin"):
            yield Path(folder, command)
        if command == "blender":
            for folder in ("/Applications", Path.home() / "Applications"):
                yield Path(folder, "Blender.app/Contents/MacOS/Blender")
    if WINDOWS and command == "blender":
        home = Path(os.environ.get("PROGRAMFILES", "C:/Program Files"), "Blender Foundation")
        yield from sorted(home.glob("Blender */blender.exe"), reverse=True)
    if WINDOWS:
        yield Path(os.environ.get("LOCALAPPDATA", ""), "Microsoft/WinGet/Links", command + ".exe")
    yield VENV / ("Scripts" if WINDOWS else "bin") / (command + (".exe" if WINDOWS else ""))


def answers(path, item):
    """The version of a program if it runs, is new enough and can do what we need."""
    try:
        code, text = run([path, "-version" if item["id"] == "ffmpeg" else "--version"], quiet=True, wait=90)
        if code:
            return None
        found = re.search(r"(?:version |Blender |v|^)n?(\d+(?:\.\d+)+)", text, re.MULTILINE)
        version = found.group(1) if found else ""
        # A build made from the newest source has a date in place of a number. That is new enough.
        if version and numbers(version) < numbers(item["at_least"]) and not re.search(r"version N-", text):
            return None
        if item["id"] == "ffmpeg":
            code, coders = run([path, "-hide_banner", "-encoders"], quiet=True, wait=90)
            if code or "libx264" not in coders or not re.search(r"\baac\b", coders):
                return None
            # Some start and still crash at the first video. So let it write one, the way the tools do.
            steady = ["-x264-params", "asm=neon"] if SYSTEM == "linux" and CHIP == "arm64" else []
            tiny = ["-f", "lavfi", "-i", "testsrc=size=128x128:rate=10:duration=0.5", "-pix_fmt", "yuv420p"]
            tiny += ["-c:v", "libx264", *steady, "-f", "null", "-"]
            if run([path, "-hide_banner", "-nostdin", *tiny], quiet=True, wait=90)[0]:
                return None
        return version or "here"
    except (OSError, subprocess.SubprocessError):
        return None


def program(item):
    seen = set()
    for path in places(item["command"]):
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        if version := answers(path, item):
            return path, version
    if item["id"] == "ffmpeg" and python().is_file():
        # The small FFmpeg that came as a Python package.
        code, text = run(
            [python(), "-c", "import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())"], quiet=True, wait=90
        )
        path = Path(text.strip()) if not code else None
        if path and path.is_file() and (version := answers(path, item)):
            return path, version
    return None


def here(item):
    """Where it is and which version. None if it is missing."""
    if item["kind"] == "program":
        return program(item)
    if item["kind"] == "python":
        if not python().is_file():
            return None
        code, _ = run([python(), "-c", "import " + ", ".join(item["modules"])], quiet=True, wait=180)
        return (VENV, item["version"]) if not code else None
    folder = REPOS / item["id"]
    mark = folder / ".noflop-commit"
    if not mark.is_file() or mark.read_text(encoding="utf-8").strip() != item["commit"]:
        return None
    if item.get("npm") and not npm_program(item).is_file():
        return None
    return folder, item["version"]


def npm_program(item):
    name = item["npm"].rsplit("@", 1)[0]
    return PROGRAMS / name / "node_modules" / name / "package.json"


# ------------------------------------------------------------ getting it


def fetch(url, sha256, target):
    """From the project's own page, and only if it is exactly the file we tested."""
    if not url.startswith("https://"):
        raise Stop("Only addresses that begin with https are used.")
    mark, size = hashlib.sha256(), 0
    ask = urllib.request.Request(url, headers={"User-Agent": "noflop-studio"})  # noqa: S310
    with urllib.request.urlopen(ask, timeout=60) as answer, open(target, "wb") as file:  # noqa: S310
        while block := answer.read(1 << 20):
            file.write(block)
            mark.update(block)
            size += len(block)
    if mark.hexdigest() != sha256:
        Path(target).unlink()
        raise Stop(f"The file from {url} is not the one we tested, so it was deleted. Nothing was installed.")
    return size


def inside(folder, name):
    """A name in an archive must stay in its folder."""
    path = (folder / name).resolve()
    if path != folder.resolve() and folder.resolve() not in path.parents:
        raise Stop("This archive wants to write outside its folder, so it was not opened.")


def unpack(archive, name, folder):
    folder.mkdir(parents=True, exist_ok=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as files:
            for one in files.infolist():
                inside(folder, one.filename)
            files.extractall(folder)  # noqa: S202
            for one in files.infolist():
                # Python leaves out which files may be started.
                if one.external_attr >> 16 & stat.S_IXUSR:
                    path = folder / one.filename
                    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    elif name.endswith(".dmg"):
        with tempfile.TemporaryDirectory() as mount:
            code, text = run(
                ["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", mount, archive],
                quiet=True,
            )
            if code:
                raise Stop("The disk image could not be opened. " + text[-300:])
            try:
                for app in Path(mount).glob("*.app"):
                    code, text = run(["ditto", app, folder / app.name], quiet=True)
                    if code:
                        raise Stop("The app could not be copied. " + text[-300:])
            finally:
                run(["hdiutil", "detach", mount], quiet=True)
    else:
        with tarfile.open(archive) as files:
            for one in files.getmembers():
                inside(folder, one.name)
                if one.issym() or one.islnk():
                    start = Path(one.name).parent if one.issym() else Path()
                    inside(folder, start / one.linkname)
                elif not (one.isfile() or one.isdir()):
                    raise Stop("This archive holds something that is no file, so it was not opened.")
            if hasattr(tarfile, "data_filter"):
                files.extractall(folder, filter="data")  # noqa: S202
            else:
                files.extractall(folder)  # noqa: S202


def from_file(item, way):
    one = way.get(CHIP) or (way.get("x64") if SYSTEM != "linux" else None)
    if not one:
        raise Stop(f"{item['name']} has no ready download for this computer. See {item['home']}")
    folder = PROGRAMS / item["id"]
    shutil.rmtree(folder, ignore_errors=True)
    PROGRAMS.mkdir(exist_ok=True)
    name = one["url"].rsplit("/", 1)[-1]
    with tempfile.TemporaryDirectory(dir=PROGRAMS) as place:
        archive = Path(place, name)
        say(f"  Downloading {name}, about {one['mb']} MB, from {one['url'].split('/')[2]}")
        fetch(one["url"], one["sha256"], archive)
        unpack(archive, name, folder)
    path = folder / one["holds"]
    if not path.is_file():
        raise Stop(f"{name} looks different than expected.")
    return {"with": "file", "path": str(path)}


def pip(packages):
    if not python().is_file():
        code, text = run([sys.executable, "-m", "venv", VENV], quiet=True)
        if code or not python().is_file():
            shutil.rmtree(VENV, ignore_errors=True)
            raise Stop(
                "Python can't make its own folder for packages here. On Debian or Ubuntu the package "
                "python3-venv is missing. " + text[-300:]
            )
    # Ready-made packages only, so no build script of somebody else runs. pip compares every file with PyPI's checksum.
    code, text = run(
        [
            python(),
            "-m",
            "pip",
            "install",
            "--only-binary",
            ":all:",
            "--no-cache-dir",
            "--no-input",
            *packages,
        ],
        quiet=True,
    )
    if code:
        raise Stop("These packages could not be installed: " + ", ".join(packages) + "\n" + text[-600:])


def from_git(item):
    """Only the folders we use, at exactly one commit. Git itself checks that every file belongs to that commit."""
    if not shutil.which("git"):
        raise Stop("git is missing. Install it first, or leave this one out with --without " + item["id"])
    folder = REPOS / item["id"]
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    # Paths that begin with a slash mean the top of the repo.
    wanted = ["/" + path for path in item["paths"]]
    for command in (
        ["init", "-q"],
        ["remote", "add", "origin", item["source"]],
        ["sparse-checkout", "set", "--no-cone", *wanted],
        ["fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", item["commit"]],
        ["-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD"],
    ):
        code, text = run(["git", "-c", "core.hooksPath=/dev/null", *command], quiet=True, cwd=folder)
        if code:
            shutil.rmtree(folder, ignore_errors=True)
            raise Stop(f"{item['name']} could not be fetched from {item['source']}. {text[-400:]}")
    code, text = run(["git", "rev-parse", "HEAD"], quiet=True, cwd=folder)
    if code or text.strip() != item["commit"]:
        shutil.rmtree(folder, ignore_errors=True)
        raise Stop(f"{item['name']} came with another commit than the one we tested, so it was deleted.")
    (folder / ".noflop-commit").write_text(item["commit"], encoding="utf-8")


def from_npm(item, items):
    node = here(items["node"])
    if not node:
        raise Stop("Node.js has to be there first.")
    npm = node[0].parent / ("npm.cmd" if WINDOWS else "npm")
    if not npm.is_file():
        npm = Path(shutil.which("npm") or npm)
    folder = PROGRAMS / item["npm"].rsplit("@", 1)[0]
    folder.mkdir(parents=True, exist_ok=True)
    os.environ["PATH"] = f"{node[0].parent}{os.pathsep}{os.environ.get('PATH', '')}"
    code, text = run(
        [npm, "install", "--prefix", folder, "--ignore-scripts", "--no-audit", "--no-fund", item["npm"]],
        quiet=True,
    )
    if code:
        raise Stop(f"npm could not install {item['npm']}. {text[-400:]}")


def ways(item, sudo):
    """The ways that can work on this computer."""
    for way in item["get"][SYSTEM]:
        kind = way["with"]
        if kind in ("brew", "winget") and not shutil.which(kind):
            continue
        if kind == "apt" and not (sudo and shutil.which("apt-get")):
            continue
        yield way


def get_program(item, data, sudo):
    problems = []
    for way in ways(item, sudo):
        kind, how = way["with"], None
        try:
            if kind == "brew":
                code, _ = run(["brew", "install", *(["--cask"] if way.get("cask") else []), way["name"]])
                how = None if code else {"with": "brew", "name": way["name"], "cask": bool(way.get("cask"))}
            elif kind == "winget":
                code, _ = run(
                    ["winget", "install", "--id", way["name"], "--version", way["version"], "--exact"]
                    + ["--source", "winget", "--accept-package-agreements", "--accept-source-agreements"]
                )
                how = None if code else {"with": "winget", "name": way["name"]}
            elif kind == "apt":
                code, _ = run(["sudo", "-n", "apt-get", "install", "-y", way["name"]])
                how = None if code else {"with": "apt", "name": way["name"]}
            elif kind == "pip":
                pip(data["pins"][way["name"]])
                how = {"with": "pip", "name": way["name"]}
            else:
                how = from_file(item, way)
        except (Stop, OSError, subprocess.SubprocessError) as problem:
            problems.append(f"{kind}: {problem}")
            continue
        if how:
            remember(item["id"], how)
            if here(item):
                return
            problems.append(f"{kind}: it is installed, but it doesn't start")
        else:
            problems.append(f"{kind}: it said no")
    raise Stop(
        f"{item['name']} could not be installed. Get it from {item['home']} and run --check again.\n  "
        + "\n  ".join(problems)
    )


def get(item, items, data, sudo):
    if item["kind"] == "program":
        get_program(item, data, sudo)
        return
    if item["kind"] == "python":
        pip(item["packages"])
    else:
        from_git(item)
        if item.get("npm"):
            from_npm(item, items)
    remember(item["id"], {"with": item["kind"]})


# ------------------------------------------------------------ what people read


def chosen(data, look, also, without):
    items = {item["id"]: item for item in data["items"]}
    for name in [*also, *without]:
        if name not in items:
            raise Stop(f"There is no {name}. These are there: {', '.join(items)}")
    wanted = [i for i in items.values() if (look in i["looks"] or i["id"] in also) and i["id"] not in without]
    names = {item["id"] for item in wanted}
    for item in list(wanted):
        for need in item.get("needs", []):
            if need not in names:
                wanted.insert(wanted.index(item), items[need])
                names.add(need)
    return wanted, items


def minutes(size):
    low = max(2, round(size / 150) + 1)
    return f"{low} to {low * 3} minutes"


def report(look, wanted, found):
    missing = [item for item in wanted if not found[item["id"]]]
    size = sum(item["mb"][SYSTEM] for item in missing)
    ready = [f"{i['name']} {found[i['id']][1]}" for i in wanted if found[i["id"]]]
    say(f"Look: {look}")
    if ready:
        say("Here already: " + ", ".join(ready))
    if not missing:
        say("Nothing is missing. You can start.")
        return missing
    say(f"\nMissing: {len(missing)}, about {size} MB in all, roughly {minutes(size)}. Everything is free.")
    say("Unpacked it takes about three times as much room on the disk.\n")
    for item in missing:
        say(f"- {item['name']} {item['version']} · about {item['mb'][SYSTEM]} MB · {item['license']}")
        say(f"  {item['why']}")
        say(f"  From {item['source']}")
    if any(item["kind"] not in ("program", "python") for item in missing) and not shutil.which("git"):
        say(
            "\ngit is missing too, and the repos in this list need it. Get it from https://git-scm.com/downloads"
        )
    return missing


def check(look, wanted, more):
    found = {item["id"]: here(item) for item in wanted}
    if report(look, wanted, found):
        say("\nNothing was installed. Show this list to the person and ask once. After a yes:")
        say(f"python3 setup.py --look {look} --install{more}")
        say("Leave something out with --without and its short name: " + ", ".join(i["id"] for i in wanted))
    return 0


def install(look, wanted, items, data, sudo):
    found = {item["id"]: here(item) for item in wanted}
    missing = report(look, wanted, found)
    failed = []
    for item in missing:
        say(f"\nInstalling {item['name']}")
        try:
            get(item, items, data, sudo)
            where = here(item)
            if not where:
                raise Stop(f"{item['name']} is installed, but it doesn't start.")
            say(f"  Ready: {where[0]}")
        except (Stop, OSError, subprocess.SubprocessError) as problem:
            failed.append(item)
            say(f"  {problem}")
    if failed:
        say("\nStill missing: " + ", ".join(item["name"] for item in failed))
        return 1
    if missing:
        say("\nEverything is installed and starts.")
    return 0


def remove():
    """Only what we brought. A program that was there before stays."""
    now = record()
    failed = False
    for item, how in list(now.items()):
        command = {
            "brew": ["brew", "uninstall", *(["--cask"] if how.get("cask") else []), how.get("name")],
            "winget": ["winget", "uninstall", "--id", how.get("name"), "--exact"],
        }.get(how["with"])
        if how["with"] == "apt":
            say(f"{how['name']} came through apt. Take it away with: sudo apt-get remove {how['name']}")
        elif command:
            say(f"Removing {how['name']}")
            try:
                code, _ = run(command)
            except (OSError, subprocess.SubprocessError):
                code = 1
            if code:
                failed = True
                say(f"  {how['name']} is still there. Another program may need it.")
                continue
        remember(item, None)
    for folder in (VENV, PROGRAMS, REPOS):
        shutil.rmtree(folder, ignore_errors=True)
    if not failed:
        RECORD.unlink(missing_ok=True)
    say("What setup.py brought is gone. To remove the skill too, delete this folder:")
    say(str(HERE))
    return 1 if failed else 0


def main(arguments=None):
    data = known()
    ask = argparse.ArgumentParser(description="Gets this computer ready to make a video in one look.")
    ask.add_argument("--look", choices=data["looks"], default="none", help="the look from the plan")
    ask.add_argument("--also", action="append", default=[], metavar="NAME", help="one more from the list")
    ask.add_argument("--without", action="append", default=[], metavar="NAME", help="leave this one out")
    ask.add_argument(
        "--sudo", action="store_true", help="on Linux: may use sudo apt-get, after they said yes"
    )
    what = ask.add_mutually_exclusive_group()
    what.add_argument("--check", action="store_true", help="only say what is missing (this is the default)")
    what.add_argument("--install", action="store_true", help="install what is missing")
    what.add_argument("--remove", action="store_true", help="take away what --install brought")
    what.add_argument("--where", metavar="NAME", help="the full path of a program")
    form = ask.parse_args(arguments)
    try:
        if form.remove:
            return remove()
        wanted, items = chosen(data, form.look, form.also, form.without)
        if form.where:
            if form.where not in items:
                raise Stop(f"There is no {form.where}. These are there: {', '.join(items)}")
            found = here(items[form.where])
            if not found:
                raise Stop(f"{items[form.where]['name']} is missing. Run --check first.")
            say(str(found[0]))
            return 0
        more = "".join(f" --also {n}" for n in form.also) + "".join(f" --without {n}" for n in form.without)
        if form.install:
            return install(form.look, wanted, items, data, form.sudo)
        return check(form.look, wanted, more)
    except Stop as problem:
        print(problem, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
