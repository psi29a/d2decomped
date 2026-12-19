#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""clang-tidy on one file, skipped when an identical input already ran: its result replayed.

    tools/tidy-cache.py [--cache DIR] [--clang-tidy PATH] -p BUILD [clang-tidy args...] FILE

Runs `clang-tidy -p BUILD [args...] FILE` and passes its output and exit code
through. A run that came out clean, or with findings, leaves a marker named by
a hash of everything that decides the result:
clang-tidy's version and arguments; for each compile command the database
holds for the file, its arguments, its folder, and its preprocessed text
(comments kept, through the clang++ beside clang-tidy, with --extra-arg /
--extra-arg-before applied); the bytes of the source and of every file that
text includes (a NOLINT in a macro's definition doesn't survive
preprocessing); the .clang-tidy files clang-tidy reads (the source's folder
up to the root) and a --config-file's contents. With that marker there, the
file isn't run again: a clean run's marker is empty (exit 0, no output), a
run with findings keeps its output and exit code, given back as clang-tidy
gave them. The key is taken again after the run and the marker written only
if it still matches. A run that failed with no finding (a crash, a load
error) or printed only on stderr is never recorded; anything the key can't
be taken for (no database, no entry, no compiler) just runs. The cache
(default $D2D_TIDY_CACHE, else ~/.cache/d2d-tidy); delete it to start over.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

# A compile command's arguments that write files or name outputs: dropped for -E.
OUTPUT_FLAGS_WITH_VALUE = {"-o", "-MF", "-MT", "-MQ"}
OUTPUT_FLAGS = {"-c", "-MD", "-MMD"}
LINE_MARKER = re.compile(rb'^# \d+ "((?:[^"\\]|\\.)*)"', re.M)
# A clang-tidy finding on stdout: `file:line:column: warning|error: text`.
FINDING = re.compile(r"^\S+?:\d+:\d+: (?:warning|error): ", re.M)


def compile_commands(build, source):
    """Every compile_commands.json entry for `source` as (arguments, folder); None without a database."""
    database = Path(build) / "compile_commands.json"
    try:
        entries = json.loads(database.read_text())
    except (OSError, ValueError):
        return None
    wanted = os.path.realpath(source)
    found = []
    for entry in entries:
        path = entry["file"] if os.path.isabs(entry["file"]) else os.path.join(entry["directory"], entry["file"])
        if os.path.realpath(path) == wanted:
            found.append((entry.get("arguments") or shlex.split(entry["command"]), entry["directory"]))
    return found


def extra_args(tidy_args):
    """clang-tidy's --extra-arg-before and --extra-arg values, in that order of placement."""
    before, after = [], []
    for argument in tidy_args:
        for prefix, into in (("--extra-arg-before=", before), ("--extra-arg=", after)):
            if argument.startswith(prefix):
                into.append(argument[len(prefix):])
    return before, after


def preprocess_command(arguments, clang_tidy, tidy_args):
    """The compile command as `clang++ -E -C` with clang-tidy's extra arguments: same flags and file, no outputs."""
    while arguments and os.path.basename(arguments[0]) == "ccache":
        arguments = arguments[1:]
    beside = Path(os.path.realpath(clang_tidy)).parent / "clang++"
    compiler = str(beside) if beside.is_file() else arguments[0]
    before, after = extra_args(tidy_args)
    out, skip = [compiler, *before], False
    for argument in arguments[1:]:
        if skip:
            skip = False
        elif argument in OUTPUT_FLAGS_WITH_VALUE:
            skip = True
        elif argument not in OUTPUT_FLAGS and not argument.startswith(("-o", "-MF")):
            out.append(argument)
    # GCC-only warning flags would make clang++ stop: they don't change the preprocessed text
    return [*out, *after, "-E", "-C", "-Wno-unknown-warning-option", "-w"]


def config_files(source, tidy_args):
    """The configuration clang-tidy reads: the .clang-tidy files from the source's folder up, and --config-file's."""
    found = []
    folder = Path(os.path.abspath(source)).parent
    while True:
        if (config := folder / ".clang-tidy").is_file():
            found.append(config)
        if folder == folder.parent:
            break
        folder = folder.parent
    for argument in tidy_args:
        if argument.startswith("--config-file="):
            found.append(Path(argument[len("--config-file="):]))
    return found


def input_hash(clang_tidy, tidy_args, commands):
    """The hash of what decides clang-tidy's result, or None when it can't be taken."""
    if not commands:
        return None
    digest = hashlib.sha256()
    try:
        digest.update(subprocess.run([clang_tidy, "--version"], capture_output=True, check=False).stdout)
        digest.update("\0".join([*tidy_args[:-1], os.path.abspath(tidy_args[-1])]).encode())
        read = set()
        for arguments, directory in commands:
            run = subprocess.run(preprocess_command(arguments, clang_tidy, tidy_args), cwd=directory, capture_output=True, check=False)
            if run.returncode != 0:
                return None
            digest.update("\0".join([directory, *arguments]).encode() + b"\1" + run.stdout)
            for name in sorted({match.group(1).decode(errors="replace") for match in LINE_MARKER.finditer(run.stdout)}):
                path = os.path.normpath(os.path.join(directory, name))
                if path not in read and os.path.isfile(path):
                    read.add(path)
                    digest.update(path.encode() + b"\0" + Path(path).read_bytes())
        for config in config_files(tidy_args[-1], tidy_args):
            digest.update(str(config).encode() + b"\0" + config.read_bytes())
    except OSError:
        return None
    return digest.hexdigest()


def read_marker(marker):
    """The recorded run, or None for a marker that isn't one (cut short: run again)."""
    text = marker.read_text()
    if not text:
        return {"returncode": 0, "stdout": "", "stderr": ""}
    try:
        recorded = json.loads(text)
        return {"returncode": int(recorded["returncode"]), "stdout": str(recorded["stdout"]), "stderr": str(recorded["stderr"])}
    except (ValueError, KeyError, TypeError):
        return None


def main():
    """Run clang-tidy on the file unless a clean run of the same input is on record."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cache", default=os.environ.get("D2D_TIDY_CACHE", str(Path.home() / ".cache" / "d2d-tidy")))
    parser.add_argument("--clang-tidy", default=shutil.which("clang-tidy") or "clang-tidy")
    parser.add_argument("-p", dest="build", required=True)
    known, tidy_args = parser.parse_known_args()
    if not tidy_args:
        parser.error("no file")
    source = tidy_args[-1]
    command = [known.clang_tidy, "-p", known.build, *tidy_args]
    key = input_hash(known.clang_tidy, tidy_args, compile_commands(known.build, source))
    marker = Path(known.cache) / key[:2] / key if key else None
    recorded = read_marker(marker) if marker and marker.exists() else None
    if recorded is not None:
        sys.stdout.write(recorded["stdout"])
        sys.stderr.write(recorded["stderr"])
        return int(recorded["returncode"])
    run = subprocess.run(command, capture_output=True, text=True, check=False)
    sys.stdout.write(run.stdout)
    sys.stderr.write(run.stderr)
    clean = run.returncode == 0 and not run.stdout.strip() and not run.stderr.strip()
    found = run.returncode in (0, 1) and FINDING.search(run.stdout) is not None
    # an edit while clang-tidy ran: the result is for other bytes than the key's
    if marker and (clean or found) and input_hash(known.clang_tidy, tidy_args, compile_commands(known.build, source)) == key:
        marker.parent.mkdir(parents=True, exist_ok=True)
        # another run reads the marker whole or not at all
        written = marker.with_name(f"{marker.name}.{os.getpid()}")
        written.write_text("" if clean else json.dumps({"returncode": run.returncode, "stdout": run.stdout, "stderr": run.stderr}))
        os.replace(written, marker)
    return run.returncode


if __name__ == "__main__":
    sys.exit(main())
