# FUN_004117a0 — `storm_mem_error_report`

The Storm memory error report chat-ignorelist.md documents ("Cited from the
decompile; no oracle run" until this file). It is the report half of the SMem
allocator's error path: a null or bad-block free ends here instead of exiting.

## The disassembly (0x4117a0..0x4117c9)

| Address  | Instruction                       | Role                                              |
|----------|-----------------------------------|---------------------------------------------------|
| 0x4117a0 | `push ebp; mov ebp,esp; push esi` | frame; ESI is pushed as the setter's argument      |
| 0x4117a4 | `call FUN_0041c340`               | Storm's last-error setter: stores the code (ESI) in DAT_007790f4 and calls the import at [DAT_006cc2e4] (`ret 4`) |
| 0x4117a9 | `cmp dword [0x7784c0],0; jz`      | the report gate word                              |
| 0x4117b2 | `mov eax,[ebp+0xc]; mov ecx,[ebp+8]` | the integer argument and the source string pointer |
| 0x4117b8 | six pushes, `call FUN_0041caf0`   | the error reporter (`ret 0x18`, source-error-detail.md "Stack 6"): code, source, integer, then 0, 1, 1 |
| 0x4117c6 | `pop ebp; ret 8`                  | drops the two stack words; EAX carries the reporter's answer (or the setter hook's on a skip) |

Two stack words — the source-module string at `[EBP+8]` and an integer
(line/kind) at `[EBP+0xc]` — plus an incoming ESI holding Storm's error code.
The gate is DAT_007784c0; the neighbour DAT_007784c4 ("Debug Memory", per the
FUN_004119b0 section of chat-ignorelist.md) is not read here. Callers per
XrefsTo of 2026-12-17: thirteen sites in nine functions (00412677, 00411922,
0041193e, 0041195a, 00411988, 00411f72, 0041231a, 004124d8, 00412737,
00412787, 00412807, 00412897, 004128b5, plus one more in FUN_00412870 at
004129a0 — fourteen sites, nine functions, counted by the XrefsTo run above).
SMemFree passes its own string ("SMemFree()" at 0x6ced2c, read from the image)
with -1 and codes such as 0x8510007d in ESI; the FUN_00411910 block checks pass
saved registers with their own codes. The answer is not read at the SMemFree
site (it zeroes EAX afterwards), so a bad free is reported, not fatal — the
chat-ignorelist.md reading stands.

## The oracle

`tools/emu/storm_mem_error_report.py` hooks both callees: the setter records its
code word and performs its visible store into DAT_007790f4 (so the stored value
is checked afterwards on both paths), the reporter records its six words and
answers with a random value per case. The gate and the decoy global are set per
case from the inputs, and compared after the run together with EAX, ESI
(the incoming code must survive), ESP, RET_MAGIC and the untouched source block.
Four fixed cases pin the reporting path, the skip path with the decoy set the
other way, zeroed arguments and a second reporting shape; random cases draw
codes, lines and gates over their ranges.

```
cd tools/emu && .venv/bin/python storm_mem_error_report.py --exe /path/to/game.exe --mutation-check
```

The seven mutants (`gate_dropped`, `code_not_forwarded`, `source_and_line_swapped`,
`allow_continue_zeroed`, `exit_code_zeroed`, `gate_reads_decoy_global`,
`code_store_skipped`) are each caught at the default count and at `--count 1`
(run of 2026-12-17).