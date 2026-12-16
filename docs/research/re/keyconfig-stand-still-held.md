# SOURCE: the Stand Still key check — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0044ce90`, the key
state behind `DAT_007a0664`. net-join.md's "More Game.cpp functions" table
carries the first reading of it from the disassembly; this row adds the oracle
run. Read from the disassembly (135 bytes) and its three callees; run by
`tools/emu/keyconfig_stand_still_held.py` (`--mutation-check`), which hooks
the two key helpers and the import the pointer at 0x6cc460 names, records the
words each is handed, seeds the flag dword and the dword after it and reads
the flag back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x44ce90 0x44cf17`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044ce90` | `keyconfig_stand_still_held` | No arguments; the prologue saves the caller's ESI and loads it from the pointer at 0x6cc460, the `GetAsyncKeyState` import. Two passes over the Stand Still action, 0x24 per controls.md: slot 1 then slot 0. `FUN_00469d90` (ECX the function, EDX the slot) steps the pass on when it reports a key, `FUN_00469aa0` gives that slot's key unless it is 0xffff, and the key goes to the import, whose word's bit 15 is the held bit. The first pass stores 1 at 0x7a0664 and returns on a held key; the second stores 1 or 0 by its own key, and the two routes that reach no key store 0. Its one call site (XrefsTo via analyzeHeadless, measured 2026-12-15) is `FUN_0044efa0` at 0x44f04c | not compared with d2d yet |

## The callees

`FUN_00469aa0` is names.tsv's `keyconfig_key_of`, which controls.md reads as
the scan of the 114 records at 0x7a6f90 returning the first matching pair's
key or 0xffff. The same doc lists 0x24 among the actions with a release
handler, "Stand Still", and `keyconfig.hpp`'s `Action` names the ids.

`FUN_00469d90` takes the same pair and answers whether the pair has a key
that is not 0xffff, the reading speech-box-char-key-match-or-skip.md gives at
its 0x4a187c call.

The import at 0x6cc460 is `GetAsyncKeyState`; the emulator's stub table names
it, and the pointer at 0x6cc460 already holds that stub's address, so the rig
replaces the slot entry rather than patching code.

## What the oracle pins

The `--mutation-check` run (`tools/emu/keyconfig_stand_still_held.py --exe /path/to/game.exe --mutation-check`, run 2026-12-15) prints one `caught` line per planted model defect, each caught: the first pass asking slot 0,
the second asking slot 1, the function id 0x25, the `FUN_00469d90` call
dropped or a zero answer treated as a key, the `FUN_00469aa0` call dropped,
the import call dropped or given the key plus one, the no-key word 0xfffe or
the test on it dropped, the first pass continuing after storing 1, that pass
storing 0 in place of the second pass, the second pass dropped, the held bit
7 instead of 15 or the test dropped, the held store 2, the clear store 1 or
dropped, the flag read at 0x7a0668, the answer the last call's value plus
four, ESI taken as clobbered and the stack words left on the stack. Fixed
cases cover a held first key, a first key that is not held with a held
second, a first slot without a key and a held second, two slots without a
key, a first key of 0xffff with a held second, two keys of 0xffff, a second
key whose word carries bit 7 only, and a first key that is not held with a
second slot without a key; the rest up to `--count` are random (the run prints the case total, 32
at the default count on 2026-12-15).

Two details the cases pin through the real code: the two passes reach the
same action id through different encodings, `lea ecx,[edx+0x23]` after
`mov edx,1` and `lea ecx,[edx+0x24]` after `xor edx,edx`, both landing on
0x24 with EDX carrying the slot, and the held test reads bit 15 of the word
while the key handed to the import is the zero-extended low word.