#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""clang-tidy on one file, skipped when an identical input already came out clean.

    tools/tidy-cache.py [--cache DIR] [--clang-tidy PATH] -p BUILD [clang-tidy args...] FILE

Runs `clang-tidy -p BUILD [args...] FILE` and passes its output and exit code
through. A run that exits 0 and prints nothing leaves an empty marker named
by a hash of everything that decides the result: the file's preprocessed
source with its comments (NOLINT is a comment) through the clang++ beside
clang-tidy (so `__clang__` branches count), clang-tidy's version, the
.clang-tidy files it reads (the file's folder up to the root) and the arguments. With that marker there, the file
isn't run again. A run with any finding is never recorded, so a cached file
is one that passed. The cache (default $D2D_TIDY_CACHE, else
~/.cache/d2d-tidy) holds only empty files; delete it to start over.
"""
import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

# A compile command's arguments that write files or name outputs: dropped for -E.
OUTPUT_FLAGS_WITH_VALUE = {"-o", "-MF", "-MT", "-MQ"}
OUTPUT_FLAGS = {"-c", "-MD", "-MMD"}


def compile_command(build, source):
    """The compile_commands.json entry's arguments and directory for `source`, or None."""
    wanted = os.path.realpath(source)
    for entry in json.loads((Path(build) / "compile_commands.json").read_text()):
        path = entry["file"] if os.path.isabs(entry["file"]) else os.path.join(entry["directory"], entry["file"])
        if os.path.realpath(path) == wanted:
            arguments = entry.get("arguments") or shlex.split(entry["command"])
            return arguments, entry["directory"]
    return None


def preprocess_command(arguments, clang_tidy):
    """The compile command as `clang++ -E -C`: the same flags and file, no outputs, no ccache."""
    while arguments and os.path.basename(arguments[0]) == "ccache":
        arguments = arguments[1:]
    beside = Path(os.path.realpath(clang_tidy)).parent / "clang++"
    compiler = str(beside) if beside.is_file() else arguments[0]
    out, skip = [compiler], False
    for argument in arguments[1:]:
        if skip:
            skip = False
        elif argument in OUTPUT_FLAGS_WITH_VALUE:
            skip = True
        elif argument not in OUTPUT_FLAGS and not argument.startswith(("-o", "-MF")):
            out.append(argument)
    # GCC-only warning flags would make clang++ stop: they don't change the preprocessed text
    return [*out, "-E", "-C", "-Wno-unknown-warning-option", "-w"]


def input_hash(clang_tidy, tidy_args, arguments, directory):
    """The hash of what decides clang-tidy's result, or None when the source can't be preprocessed."""
    run = subprocess.run(preprocess_command(arguments, clang_tidy), cwd=directory, capture_output=True, check=False)
    if run.returncode != 0:
        return None
    digest = hashlib.sha256(run.stdout)
    digest.update(subprocess.run([clang_tidy, "--version"], capture_output=True, check=False).stdout)
    digest.update("\0".join(tidy_args).encode())
    folder = Path(os.path.realpath(tidy_args[-1])).parent
    while True:                                   # clang-tidy's own lookup: the source's folder up to the root
        if (config := folder / ".clang-tidy").is_file():
            digest.update(str(config).encode() + b"\0" + config.read_bytes())
        if folder == folder.parent:
            break
        folder = folder.parent
    return digest.hexdigest()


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
    found = compile_command(known.build, source)
    key = input_hash(known.clang_tidy, tidy_args[:-1] + [os.path.realpath(source)], *found) if found else None
    marker = Path(known.cache) / key[:2] / key if key else None
    if marker and marker.exists():
        return 0
    run = subprocess.run(command, capture_output=True, text=True, check=False)
    sys.stdout.write(run.stdout)
    sys.stderr.write(run.stderr)
    if marker and run.returncode == 0 and not run.stdout.strip():
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
    return run.returncode


if __name__ == "__main__":
    sys.exit(main())
