# SPDX-License-Identifier: GPL-3.0-or-later
"""Defects planted in an oracle's model, by a change to its source: each must differ from game.exe on some case."""
import inspect


def mutant(model, old, new, within=None):
    """`model` with `old` turned to `new` in its source, or in that of `within`, a function it calls."""
    names = dict(model.__globals__)
    for function in dict.fromkeys((within or model, model)):
        source = inspect.getsource(function)
        source = source[source.index("def "):]                       # its decorators register it
        if function is (within or model):
            assert old in source, f"{function.__name__} has no {old!r}"
            source = source.replace(old, new, 1)
        exec(source, names)                                          # this file's own text  # noqa: S102
    return names[model.__name__]


def report(caught):
    """Prints {defect: caught}; the exit code."""
    missed = [name for name, found in caught.items() if not found]
    print(f"{len(caught) - len(missed)} of {len(caught)} mutations caught" + "".join(f"\n  missed: {name}" for name in missed))
    return int(bool(missed))
