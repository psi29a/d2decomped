# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe's ignore-list key for a name: FUN_0060dff0, against d2d's rules::IgnoreList::key.

    D2_MPQ_DIR=/path/to/game uv run python ignore_key.py [--mutation-check]

The key is the name from its first '*' on, else the whole name, 17 characters of either. The mirror here is the
C++ (tests/test_ignore_list.cpp pins the same). --mutation-check breaks it three ways, each of which must be
caught. Nothing is hooked: the function only copies strings.
"""
import argparse
import sys

from emu import Emu

KEY = 0x60dff0
NAMES = ["", "a", "Gheed", "abcdefghijklmnop", "abcdefghijklmnopq", "abcdefghijklmnopqrst", "*", "*Account",
         "char*Account", "char*", "a*b*c", "Name*abcdefghijklmnopqrstuvwxyz", "abcdefghijklmnopqrst*x"]


def key_port(name, limit=17, star=True, whole=False):
    """IgnoreList::key, with the knobs the mutants turn."""
    at = name.find("*") if star else -1
    out = name if at < 0 or whole else name[at:]
    return out[:limit]


def game_key(e, name):
    """FUN_0060dff0's answer: stdcall (name, out, 0x100)."""
    out = e.put(b"\xcc" * 0x200)
    e.call(KEY, e.put(name.encode() + b"\0"), out, 0x100)
    return e.read(out, 0x100).split(b"\0")[0].decode()


def main():
    """Run the comparison, and its mutants when asked."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    e = Emu()
    got = {name: game_key(e, name) for name in NAMES}
    bad = [(name, key) for name, key in got.items() if key != key_port(name)]
    if bad:
        sys.exit(f"ignore_key: {len(bad)} of {len(got)} differ, first {bad[:4]}")
    print(f"ok: {len(got)} keys same")
    if not args.mutation_check:
        return
    mutants = {"no limit": dict(limit=100), "no star": dict(star=False), "head of a star name": dict(whole=True)}
    for what, knobs in mutants.items():
        caught = [name for name, key in got.items() if key != key_port(name, **knobs)]
        if not caught:
            sys.exit(f"ignore_key: mutant not caught: {what}")
        print(f"caught: {what} ({len(caught)} names)")


if __name__ == "__main__":
    main()
