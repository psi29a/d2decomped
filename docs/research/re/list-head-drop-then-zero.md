# FUN_00540f30 — `list_head_drop_then_zero`

The SUnit.cpp timer-routine forwarder (collision.md batch 29 cluster) that drops
the event list behind a unit's head word and then zeroes the word itself.
Fastcall: ECX a pointer a0 and EDX a unit pointer a1, no stack word; it tail-jumps
into `FUN_00553970`, so its answer is that setter's (the hook answers carry out).
Its five callers per XrefsTo of 2026-12-17 — FUN_005348c0 (0x53493d),
FUN_0054f5d0 (0x54f667), FUN_00555d20 (0x555d8b), FUN_00574250 (0x574272),
FUN_0059f8a0 (0x59f8c4) — pass a pointer in ECX and a unit in EDX; the two call
sites read by disasm (0x534920..0x534945 and 0x59f8a0..0x59f8d0) show the same
shape, and none of the five callers has a names.tsv row yet.

## The disassembly (0x540f30..0x540f55)

| Address  | Instruction                       | Role                                              |
|----------|-----------------------------------|---------------------------------------------------|
| 0x540f30 | `push esi; push edi`              | saves the incoming registers                       |
| 0x540f32 | `mov esi,edx; mov edi,ecx`        | a1 into ESI, a0 into EDI                           |
| 0x540f38 | `call FUN_00553980`               | the null-safe head getter (unit+0xdc or 0), collision.md batch 29 |
| 0x540f3f | `test eax,eax; jz`                | a null head skips the drop                         |
| 0x540f45 | `call FUN_00540ee0`               | `owner_event_list_drop` (a0 in ECX, a1 in EDX), its answer ignored |
| 0x540f4a | `pop edi; mov ecx,esi; xor edx,edx; pop esi` | restores, then arms the tail call with (a1, 0) |
| 0x540f50 | `jmp FUN_00553970`                | the setter writes unit+0xdc = 0 unless a1 is null (re-read 2026-12-17: `test ecx,ecx; jz; mov [ecx+0xdc],edx`, bare `ret`) |

The setter runs on both paths, so the head word ends at 0 on either. This is the
gated member of the timer routine family around 0x540d..0x540f: the same getter
and setter appear at the other call sites collision.md lists for them
(00540e07, 00540ea8, 00540ef0).

## The oracle

`tools/emu/list_head_drop_then_zero.py` hooks the three callees — the getter,
the drop and the setter — each answering with its own random value per case; the
setter hook also performs the real store so the head word can be checked in the
unit block after the run. The model compares the three call tuples, EAX (the
setter's answer, which comes back on both paths), the incoming-EBX/ESI/EDI values at exit, ESP and
EIP at RET_MAGIC, plus the sentinel-filled unit window with +0xdc zeroed. Five
fixed cases pin the gated path, the null head, a small a0, the null-unit/null-a0
pair and a boundary head word; random pointers fill out to `--count`.

```
cd tools/emu && .venv/bin/python list_head_drop_then_zero.py --exe /path/to/game.exe --mutation-check
```

The eight mutants (`head_gate_dropped`, `drop_args_swapped`,
`tail_head_not_zeroed`, `tail_args_swapped`, `edi_restore_dropped`,
`esi_restore_dropped`, `drop_answer_returned_early`, `tail_cleans_a_word`) are
each caught at the default count and at `--count 1` (run of 2026-12-17).