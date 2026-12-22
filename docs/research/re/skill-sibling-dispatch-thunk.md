# SOURCE: skill sibling dispatch thunk — game.exe 1.14d

`FUN_004d8650`, an alias entry of the line-0x4f sibling dispatch (`FUN_004d85c0`,
the entry `unit_selected_skill_dispatch`'s names.tsv row describes as passing
line 0x4f and literal 0) reached from one site in the same panel-side function
`FUN_004dc7b0` (d2d ported). Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x4d8650 0x4d8670 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_004d8650` | `skill_sibling_dispatch_thunk` | five bytes, `e9 6b ff ff ff`: a bare tail jump to `0x4d85c0`, the sibling of `unit_selected_skill_dispatch` that reads its row at line 0x4f with literal 0; it is a fastcall over ECX/EDX ending on a plain RET, so the thunk passes the caller's ESP, return address and registers through and gives back whatever the dispatch answers in EAX. XrefsTo (2026-12-21) shows one call site, `0x4dc9bc` in `FUN_004dc7b0`, right after the site that reaches the first alias at `0x4d85b0`. | counterpart of no d2d code: the ported callers reach the dispatch directly (not compared) |

## Reading

Disasm 0x4d8650..0x4d8670 (2026-12-21): `004d8650 JMP 0x004d85c0` followed by an
`int3` pad; the raw bytes are `e9 6b ff ff ff cc`. The target's tail: fn.py on
`0x4d85c0` ends in plain returns, its last instruction a bare RET, so no stack
word is consumed past the return address.

## Oracle

`tools/emu/skill_sibling_dispatch_thunk.py` clones `skill_dispatch_thunk.py`
with the sibling as its target (same ten mutations) and checks per case: the
event at the target (relative ESP, the return-address word, ECX/EDX/EBX/ESI/EDI/EBP
as they stand there), the 4-byte stack region at the entry ESP, a heap sentinel,
then EAX against the scripted answer, the registers, the final ESP and
`EIP == RET_MAGIC`. 5 fixed cases plus random ones (300 at the default count);
its 10 mutations each caught at the default count and at `--count 1`:

```
cd d2decomped/tools/emu && .venv/bin/python skill_sibling_dispatch_thunk.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python skill_sibling_dispatch_thunk.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```