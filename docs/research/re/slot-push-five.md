# The five-slot push, `FUN_0044b440`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x44b440 0x44b479` on 2026-12-14.  The oracle is
`tools/emu/slot_push_five.py`; it runs game.exe's own code against the game's own
globals, with no files and no MPQs:

```sh
cd tools/emu && .venv/bin/python slot_push_five.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044b440` | `slot_push_five` | ECX a value: stores it at `0x7a0424 + count * 4` (the count is `DAT_007a044c`) and writes `DAT_007a044c + 1`; at a count of 5 or more it reports and does not return | not ported |

## `FUN_0044b440` (`slot_push_five`)

57 bytes:

```
0044b440  MOV  EAX,[0x007a044c]           ; the count
0044b445  CMP  EAX,0x5
0044b448  JL   0x0044b469                 ; below 5: straight to the store
0044b44a  PUSH 0xaa                       ; the line
0044b44f  CALL 0x00408090                 ; assert_caller_address -> the address 0x44b454
0044b454  PUSH EAX
0044b455  PUSH 0x6cc837                   ; the name
0044b45a  CALL 0x00408a60
0044b45f  ADD  ESP,0xc                    ; the caller cleans the three words
0044b462  PUSH -0x1
0044b464  CALL 0x00681e09                 ; does not return
0x44b469  MOV  dword ptr [EAX*0x4 + 0x7a0424],ECX
0044b470  ADD  EAX,0x1
0044b473  MOV  [0x007a044c],EAX
0044b478  RET
```

The value arrives in `ECX` and the slot is `count * 4`, so the table at
`0x7a0424` holds five dwords (offsets `0x00`..`0x13`, addresses
`0x7a0424`..`0x7a0437`).  The count at `0x7a044c` is at `0x7a0424 + 0x28`, not
right behind the slots: there is a gap of `0x14` bytes.  On the store path the
function answers the new count in `EAX` and touches nothing else.

The report path is the overflow guard: a count already at 5 means the table holds
its five entries, so the function reports and stops.  `FUN_00408090` is
`assert_caller_address` (names.tsv:17, runtime-support.md "The internal-e..."),
which answers its own return address, so the pair `PUSH 0xaa; CALL` hands `0xaa`
(170) to the assert and the address `0x44b454` on to the reporter.  `FUN_00408a60`
takes the name at `0x6cc837` and that caller address `0x44b454`.  `DumpBytes 0x6cc837 0x6cc870` on
2026-12-14 shows the byte at `0x6cc837` is `00` and `"Diablo II.EXE"` starts at
`0x6cc838`, so the name the reporter is handed is the empty string: the pointer
sits on the NUL in front of the text.  Then `PUSH -1; CALL 0x681e09`; Ghidra
marks `FUN_00681e09` as not returning, so the store and the count write are only
reached from the `JL`.

## The pop beside it

`0x0044b480` is the counterpart, and it reads the same two globals:

```
0044b480  CMP  dword ptr [0x007a044c],0x0   ; the count
0044b487  JNZ  0x0044b4a8
0044b489  PUSH 0xb4 / CALL 0x00408090 / PUSH EAX / PUSH 0x6cc837 / CALL 0x00408a60
0044b4a1  PUSH -0x1 / CALL 0x00681e09       ; the same report, on line 0xb4 (180)
0x44b4a8  MOV  ECX,[0x007a0428] / MOV EAX,[0x007a0424] / MOV EDX,[0x007a042c]
0044b4b9  SUB  dword ptr [0x007a044c],0x1
0044b4c0  MOV  [0x007a0424],ECX / MOV ECX,[0x007a0430]
0044b4cc  MOV  [0x007a0428],EDX / MOV [0x007a042c],ECX
0044b4d8  RET
```

An empty table is the same guard with a different line, and otherwise the
listed instructions load slots 1, 2 and 3, drop the count by 1 at `0x44b4b9`
(before the shifted slots are written), then copy slot 1 into slot 0, slot 2
into slot 1 and slot 3 into slot 2.  The pop does not write slot 3, so it keeps its
own original value: with A..E in the five slots the four counted slots become
B, C, D, D.  The pop is therefore queue-like (FIFO) rather than a stack pop:
after pushing A then B, it returns A.  At the five-entry limit, successive pops
return A, B, C, D, D, not A, B, C, D, E.

Callers of `FUN_0044b440` (XrefsTo, 2026-12-14): `FUN_0044f360` at `0x44f753`
and `FUN_0044d080` at `0x44d08d`.  [net-join.md](net-join.md):413 records the
second: "`FUN_0044d080`: no args: when `DAT_0070ef18` is 5, `FUN_0044b440` with
ECX 2".

## The oracle

`tools/emu/slot_push_five.py` fills the 64 bytes at `0x7a0424` with `0x5a`, puts
the count in place and calls the function with a value in `ECX`.  The three
callees of the report path are hooked: `FUN_00408090` records the line it is
given and answers the return address it reads at `[ESP]`, `FUN_00408a60` records
the name and the line, and `FUN_00681e09` records its code and stops the run, so
the path that does not return stays observable.  Each case then compares the
whole 64 bytes with the model, which path ran, and on the store path `EAX` (the
new count) plus `EBX`, `ESI`, `EDI` and `EDX` coming back as they went in.

The eight fixed cases are the counts 0 to 7, which cover five counts that take
the store path and three that take the report path, and the random cases draw
a count in that range with a random value.  Eight mutants are planted in the
model: `bound_off_by_one`, `counter_not_incremented`, `store_slot_not_written`,
`wrong_table_base`, `index_stride_wrong`, `report_line_wrong`,
`report_name_wrong` and `fatal_code_wrong`.  The run prints
`ok: 32 cases for FUN_0044b440 slot_push_five`, one
`caught FUN_0044b440.<claim>` line per mutant and `mutants ok`; `--count 1`
gives the eight fixed cases with the same eight mutants.