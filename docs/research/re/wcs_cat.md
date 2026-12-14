# FUN_00526700 — `wcs_cat`

Fastcall: ECX the destination buffer of 16-bit units, EDX the source, plain `RET`.
Measured 2026-12-14 over `0x526700..0x526735`: it walks the destination to its
terminator and copies the source there, terminator included. chatdlg-panel-build.md:105
and unnamed-frontier.md:16 describe it in prose as the wide append; its bounded
sibling `FUN_00526740` is `wcs_ncat` in names.tsv, and `FUN_005267e0` is `wide_copy`.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x526700..0x526709 | `MOV EAX,ECX` / `CMP word ptr [EAX],0x0` / `PUSH ESI` / `MOV ESI,EAX` / `JZ 0x00526720` | the destination pointer stays in EAX for the return; an empty destination starts the copy at unit 0 |
| 0x526710..0x526717 | `ADD ESI,0x2` / `CMP word ptr [ESI],0x0` / `JNZ 0x00526710` | the walk: from unit 1 on, while the units stay nonzero, it stops on the first zero |
| 0x526720..0x526732 | `MOVZX ECX,word ptr [EDX]` / `MOV word ptr [ESI],CX` / `MOVZX ECX,word ptr [EDX]` / `ADD ESI,0x2` / `ADD EDX,0x2` / `TEST CX,CX` / `JNZ 0x00526720` | one unit at a time; the second load reads the same word before EDX moves, so the test is on the unit just written and the loop ends after the terminator |
| 0x526734..0x526735 | `POP ESI` / `RET` | ESI comes back as the caller left it, EAX still the destination |

## The callers

`XrefsTo 0x526700` on 2026-12-14 lists 710 unconditional call sites in 112 functions,
which makes this the UI text layer's workhorse. The busiest are:

| Caller | Call sites |
|---|---|
| `FUN_004e4d80` | 68 |
| `d2d_skill_text_desc_line` (`FUN_004edea0`, names.tsv) | 41 |
| `FUN_00485410` | 36 |
| `FUN_0048dd90` | 32 |
| `FUN_004b5c60` | 28 |

## The oracle

`tools/emu/wide_concat.py` fills a destination buffer with text of its own followed by
filler units, so a missing terminator shows, and a source buffer with the units to
append. It checks the whole destination block, that the source is untouched, the
pointer EAX carries and ESI across the `PUSH`/`POP`. The mutants `scan_starts_at_zero`,
`scan_stops_at_first`, `copy_index_off_by_one`, `terminator_not_written`,
`source_offset_wrong` and `returns_source` are caught at the default count and at
`--count 1`.

```sh
cd tools/emu
.venv/bin/python wide_concat.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00526700` | `wcs_cat` | Fastcall (ECX the destination buffer, EDX the source), plain `RET`: the destination is walked to its first zero unit — unit 0 when that unit is already zero — then the source is copied unit by unit with its terminator, and EAX keeps the destination. 710 call sites in 112 functions | matches in spirit: d2d builds its UI strings with `std::wstring` appends |
