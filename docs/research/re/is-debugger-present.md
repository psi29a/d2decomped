# The IsDebuggerPresent wrapper, `FUN_004013a0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x4013a0 0x4013d0`, `Disasm 0x408980 0x4089a0` and `XrefsTo
0x4013a0` on 2026-12-22. The oracle is `tools/emu/is_debugger_present.py`; it
runs game.exe's own code with the import stub answering:

```sh
cd tools/emu && .venv/bin/python is_debugger_present.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004013a0` | `is_debugger_present` | Seventeen bytes: calls kernel32!IsDebuggerPresent through the IAT slot at `0x6cc284`, then normalises its answer with SUB/NEG/SBB/ADD — one when the import answers exactly 1, zero for any other word; plain `RET`, then fifteen `cc` bytes from 0x4013b1 through 0x4013bf before 0x4013c0 | no counterpart in d2d (not compared) |

## The seventeen bytes

```
CALL dword ptr [0x6cc284]   ; ff 15 84 c2 6c 00   IsDebuggerPresent
SUB EAX,0x1                 ; 83 e8 01
NEG EAX                     ; f7 d8
SBB EAX,EAX                 ; 1b c0
ADD EAX,0x1                 ; 83 c0 01
RET                         ; c3
```

The slot at `0x6cc284` is the import address table entry of
kernel32!IsDebuggerPresent (the PE import directories name it, confirmed
through pefile; a fresh `emu.Emu` of this exe hands that slot the stub at
`0x7f000590`, measured on 2026-12-22 — emu has no default answer for it). The
arithmetic sets EAX to one when the import answers exactly 1 and zero otherwise,
so a BOOL that is not strictly 1 normalises to zero.

win32.tsv already names this function IsDebuggerPresent (line 2), and two rows
read it: runtime-support.md:178 ("`FUN_004013a0` (`IsDebuggerPresent() == 1`,
win32.tsv) skips") and error_class_report's names.tsv row ("IsDebuggerPresent
(FUN_004013a0) skips the report"). qserver-message-answer.md:55 records an
oracle answering it 0.

## The caller

`XrefsTo 0x4013a0` on 2026-12-22 lists one site: `0x408997` in
error_class_report (FUN_00408900, names.tsv — its row reads "IsDebuggerPresent
(FUN_004013a0) skips the report"). Disassembled at `0x408980..0x4089a0` on
2026-12-22, the site tests the answer with `TEST AL,AL` / `JNZ 0x408a05`, the
skip runtime-support.md describes.

## The oracle

The rig keeps the IAT slot at `0x6cc284` holding emu's own stub address for
IsDebuggerPresent and takes over that stub slot so the import answers with each
case's word and pops nothing, its parameterless form. The observables are the
hook event at IsDebuggerPresent — the entry-ESP offset (-4, the call's own
return word) and that return word (0x4013a6) — a scratch buffer nothing may
touch, the caller's return word at the entry `ESP`, and the registers, ESP and
EIP on the way out.

`--mutation-check` plants 15 defects in the model: `import_skipped`,
`esp_off_by_four`, `ret_word_clobbered`, `answer_is_raw`, `equality_against_zero`,
`final_eax_is_one`, `ecx_not_kept`, `ebx_is_zero`, `edx_is_zero`, `esi_not_kept`,
`edi_is_zero`, `ebp_is_zero_final`, `entry_word_missing`, `esp_off_by_four_after`
and `heap_written`; the run catches each of them at the default count and at
`--count 1` (both runs on 2026-12-22).