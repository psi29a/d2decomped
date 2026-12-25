# The system net queue read thunk, `FUN_0052a8b0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x52a8b0 0x52a8e0`, `Disasm 0x52a890 0x52a8b0`, `Disasm
0x52b820 0x52bd90`, `Disasm 0x44c6e0 0x44c730` and `XrefsTo 0x52a8b0` on
2026-12-22. The oracle is `tools/emu/net_system_queue_read.py`; it runs
game.exe's own code with the reader hooked:

```sh
cd tools/emu && .venv/bin/python net_system_queue_read.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052a8b0` | `net_system_queue_read` | Nineteen bytes: pushes EBP, takes EDX = DAT_0x882cdc (the system queue) and ECX = DAT_0x882ce8 (its critical section), restores EBP and tail-jumps to FUN_0052b820 carrying the caller's return word and stack words; then `cc` padding up to 0x52a8d0 | no counterpart found in d2d (not compared) |

## The nineteen bytes

```
PUSH EBP                       ; 55
MOV EBP,ESP                    ; 8b ec
MOV EDX,0x882cdc               ; ba dc 2c 88 00
MOV ECX,0x882ce8               ; b9 e8 2c 88 00
POP EBP                        ; 5d
JMP 0x0052b820                 ; e9 5d 0f 00 00
```

net-join.md:109 reads "FUN_0052a8b0 reads the system queue and FUN_0052a890 the
game queue. Both go through FUN_0052b820": the sibling thunk at 0x52a890, whose
disassembly on 2026-12-22 shows the same five instructions with EDX =
DAT_0x882ce4, takes the game queue; this one takes DAT_0x882cdc, which
net-join.md:105 names as the system queue that ids of 0xAF and above go to, and
ECX = DAT_0x882ce8, the critical section net-join.md:42 lists. The tail jump
carries the caller's return word and stack words into FUN_0052b820 unchanged;
each RET in it (Disasm 0x52b820..0x52bd90 on 2026-12-22) reads `RET 0x4`,
so the reader pops one stack word itself — net_drain's call at 0x44c6fd pushes a
0x200 capacity word and an output buffer (Disasm 0x44c6e0..0x44c730 on
2026-12-22). The thunk restores the incoming EBP with POP and touches nothing
else, so the answer the reader leaves in EAX stands for its caller.

## The callers

`XrefsTo 0x52a8b0` on 2026-12-22 lists four sites: `0x431ca5` in FUN_00431c90
and `0x44bb41` in FUN_0044bad0, neither named in names.tsv so described by
address; `0x44c6fd` in net_drain (FUN_0044c6e0, names.tsv — "Reads packets until
none (FUN_0052a8b0, 0x200 bytes, then FUN_0045c850), then the second queue
(FUN_0052a890, FUN_0045f7b0)"); and `0x44bd4d` in net_watchdog_check (FUN_0044bd20,
names.tsv).

## The oracle

The rig hooks FUN_0052b820 (the reader pops its one stack word) and records the
event there — the entry-ESP offset (0: the thunk leaves ESP where the call put
it), that return word, EDX and ECX at the jump, and the stack word above them —
while checking EAX on the way out (the case's answer from the hooked reader), a
scratch buffer nothing may touch, the caller's return word at the entry `ESP`,
and the registers, ESP and EIP. Three fixed cases give each stack word apart
from zero and answers apart from the incoming EAX; random cases add colliding
values.

`--mutation-check` plants 15 defects in the model: `target_not_called`,
`esp_off_by_four_at_target`, `ret_word_clobbered`, `system_queue_wrong`,
`lock_word_wrong`, `arg_word_is_zero`, `final_eax_is_zero`,
`answer_is_incoming_eax`, `ebx_is_zero`, `esi_not_kept`, `edi_is_zero`,
`ebp_is_zero_final`, `entry_word_missing`, `esp_off_by_four_after` and
`heap_written`; the run catches each of them at the default count and at
`--count 1` (both runs on 2026-12-22).