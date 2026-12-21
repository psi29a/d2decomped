# SOURCE: kill record step no-op — game.exe 1.14d

`FUN_0066a220`, a step the kill handler `FUN_0057ccb0` (drops.md:124, drops.md:173)
calls on its guarded path. Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x66a220 0x66a240 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_0066a220` | `kill_record_step_noop` | three bytes, `C2 08 00`, a bare `RET 8`: the two stack words (the record pointer ESI and the dying unit's MonStats id at `[unit+4]`) are dropped and no register, flag or memory changes; EAX passes through. XrefsTo (2026-12-21) shows one call site, `0x57cd78` in the kill handler `FUN_0057ccb0`, taken when `[unit+4]` sits below the MonStats row count at `[0x744304]+0xa80` and the record's first word is 0; the surrounding code then continues into the type-1 arm. | counterpart of no d2d code: the verified port of the kill handler runs its own sequence around this empty step, so there is nothing to compare (not compared) |

## Reading

Disasm 0x66a220..0x66a240 (2026-12-21): `0066a220 RET 8`. The call site
(0x57cd60..0x57cd7d) loads `[EBX+4]` (EBX the dying unit from drops.md:203),
compares it against `[0x744304]+0xa80` with `JNC`, tests `[ESI]` for zero and
pushes both words before the call; a bare `RET 8` discards them and returns.
The neighbouring `0066a250` / `0066a260` / `0066a270` are the same family of
short stubs (units.md:183-184 lists 0x66a250/0x66a260 in the player-data
alloc/free sequences).

## Oracle

`tools/emu/kill_record_step_noop.py` runs through `_leaf_rig`, the shared
harness for short leaves: the function executes byte-for-byte from the image
with seeded registers (EAX taking edge and random values), a stop address, and
the harness's eight-byte stack cleanup expectation. 300 cases at the default
count; `--mutation-check` catches both of the harness mutations ("flip result
bit", "wrong stack cleanup"), at the default count and at `--count 1`:

```
cd d2decomped/tools/emu && .venv/bin/python kill_record_step_noop.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python kill_record_step_noop.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```