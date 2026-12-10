# FUN_005bf0c0 — `interact_object_notify`

A frame function with ECX an object pointer and EDX the unit, one stack argument at
[ebp+8] whose +0xc word becomes a new interaction id (−1 when that pointer is null) and
0x14 bytes of stack arguments cleaned on return. XrefsTo for the entry came back empty
(measured 2026-12-10): no recorded call site and no data reference; each path returns
zero, so what the caller reads back carries nothing.

## The disassembly (0x5bf0c0..0x5b169)

| Address  | Instruction                                   | Role                                            |
|----------|-----------------------------------------------|--------------------------------------------------|
| 0x5bf0d1 | `CMP [ESI],0` / `JNZ 0x5bf164`                | runs only while the unit's first dword is zero    |
| 0x5bf0dc | `CALL FUN_00535060(unit)`                     | player_busy; zero skips to the tail               |
| 0x5bf0e9 | `CALL FUN_00554d00(obj, unit)`                | the live interaction record of a busy player      |
| 0x5bf0f2 | two word tests (`2` and `0x10b`) / `JNZ` exit | a missing or other record aborts before the tail  |
| 0x5bf101 | `CALL FUN_00554190(unit)`                     | clears the interaction (+0x64=−1, +0x68=6)        |
| 0x5bf10a | `CALL FUN_0055fa40(obj, unit)`                | rebuilds scroll skill counts                      |
| 0x5bf11b | msg row 0x3b3 of table 0x6e2fe4               | built for the unit, then emitted as scmd 0x77     |
| 0x5bf124 | `MOV DL,0x11` / `CALL FUN_0053cab0`           | subtype 0x11 of that S->C event                   |
| 0x5bf13c | `CALL FUN_00554120(unit, 4, id)`              | the tail sets a new interaction from the arg word |
| 0x5bf14d | msg row 0x3c1                                 | emitted as scmd subtype 0x15 at 0x5bf156          |
| 0x5bf15f | `CALL FUN_0055fa40(obj, unit)`                | counts rebuilt once more in the tail              |

The middle only reaches the tail through a record that matches both words; a busy
player without such a record exits at 0x5bf164 with the tail skipped. The message rows
go through FUN_005531c0 with the table pointer 0x6e2fe4 in EDX and the row on the
stack, and its answer is what FUN_0053cab0 (scmd_0x77, net-packets.md) sends. The two
row numbers are unverified against StringTable data: no MPQ tree was available on this
machine when the entry was traced.

## The oracle

`tools/emu/interact_object_notify.py` hooks the seven callees with their real stack
cleanups (the busy check, record fetch and scmd builder take none; the reset one, the
setter three) plus both message builds, and checks each tuple against the model above.
Mutants `word_gate_inverted`, `record_w0_included`, `record_w4_any`, `busy_gate_open`,
`rec_never_asked`, `id_from_word4` and `row_b_wrong` are each caught at the default
count and at `--count 1`. The case generator covers both unit words, a busy answer of
zero or one, records with matching and mismatching words and a null stack argument.