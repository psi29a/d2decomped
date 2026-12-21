# SOURCE: skill dispatch thunk — game.exe 1.14d

`FUN_004d85b0`, an alias entry of `unit_selected_skill_dispatch` (`FUN_004d8520`,
names.tsv) reached from one site in the panel-side function `FUN_004dc7b0`
(d2d ported). Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x4d85b0 0x4d85b6 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_004d85b0` | `skill_dispatch_thunk` | five bytes, `e9 6b ff ff ff`: a bare tail jump to `0x4d8520`, which takes ECX/EDX as a fastcall and ends on a plain RET (collision.md:2093-2121 describes it as the unit's selected-skill dispatch), so the thunk passes the caller's ESP, return address and registers through and gives back whatever the dispatch answers in EAX. XrefsTo (2026-12-21) shows one call site, `0x4dc98d` in `FUN_004dc7b0`, which loads ECX/EDX from its own registers and calls the thunk where a direct call to the dispatch would do the same. | counterpart of no d2d code: the ported callers reach the dispatch directly (not compared) |

## Reading

Disasm 0x4d85b0..0x4d85b6 (2026-12-21): `004d85b0 JMP 0x004d8520` followed by
an `int3` pad. The target's signature and tail: fn.py on `0x4d8520` shows the
skill-list lookup, a PlrSkills.cpp row check at line 0x26 and two branches that
end in plain returns; its last instruction is a bare RET, so no stack word is
consumed past the return address.

## Oracle

`tools/emu/skill_dispatch_thunk.py` hooks the tail target (the pattern of
`add_stat_thunk.py`, with zero stack words) and checks per case: the event at
the target (relative ESP, the return-address word, ECX/EDX/EBX/ESI/EDI/EBP as
they stand there), the 4-byte stack region at the entry ESP, a heap sentinel,
then EAX against the scripted answer, the registers, the final ESP and
`EIP == RET_MAGIC`. 5 fixed cases plus random ones (300 at the default count);
10 mutations — tail_jump_not_taken, eax_is_zero, eax_gets_ecx, esp_off_by_four,
return_word_missing, ecx_zeroed, edx_zeroed, esi_not_kept, edi_not_kept,
heap_written — each caught at the default count and at `--count 1`:

```
cd d2decomped/tools/emu && .venv/bin/python skill_dispatch_thunk.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python skill_dispatch_thunk.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```