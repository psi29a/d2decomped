# The log-record wrapper `FUN_00410700`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x410700..0x41073e` (22 instructions, Ghidra `Disasm`
script, 2026-12-04).  The oracle is `tools/emu/log_record.py`; it runs
game.exe's own code with the four callees hooked, and compares the result with
a model written from this disassembly:

```sh
cd tools/emu && .venv/bin/python log_record.py --exe /path/to/game.exe --mutation-check
```

The name is descriptive, chosen by the agent that traced it; game.exe has no
symbol for it.  d2d has no counterpart.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00410700` | `log_record_value` | cdecl, one tested argument and varargs: with the first argument zero it reports the internal error of line `0x162` and exits `-1`; otherwise it calls the log queue `FUN_00410340` with ECX `0x6cc837`, EDX 0, EAX that argument and the stack words 0, the argument and `&[EBP+0xc]`.  XrefsTo: 0 (2026-12-04) | no counterpart |

## The disassembly

```text
00410700  PUSH EBP
00410701  MOV EBP,ESP
00410703  MOV EAX,dword ptr [EBP + 0x8]
00410706  TEST EAX,EAX
00410708  JNZ 0x00410729
0041070a  PUSH 0x162
0041070f  CALL 0x00408090
00410714  PUSH EAX
00410715  PUSH 0x6cc837
0041071a  CALL 0x00408a60
0041071f  ADD ESP,0xc
00410722  PUSH -0x1
00410724  CALL 0x00681e09
00410729  LEA ECX,[EBP + 0xc]
0041072c  PUSH ECX
0041072d  PUSH EAX
0041072e  PUSH 0x0
00410730  XOR EDX,EDX
00410732  MOV ECX,0x6cc837
00410737  CALL 0x00410340
0041073c  POP EBP
0041073d  RET
```

The first stack argument is read into EAX and tested.  `JNZ` skips the block at
`0x41070a` when it is non-zero, so that block runs only for the argument 0.

**The zero arm.**  `PUSH 0x162; CALL FUN_00408090` asks for the caller address
(`assert_caller_address` in names.tsv, which returns the address of its own
`CALL`, here `0x410714`); `PUSH EAX; PUSH 0x6cc837; CALL FUN_00408a60` reports
it with the word `0x6cc837`, and `ADD ESP,0xc` removes the three pushed words
of the two calls.  Then `PUSH -0x1; CALL FUN_00681e09` is the fatal exit.  The
real function does not come back from it, so the oracle's hook of `FUN_00681e09`
raises and the case ends there.

**The other arm.**  `LEA ECX,[EBP+0xc]` names the stack word above the tested
argument, that is the caller's second argument slot, and the three words pushed
are that address, the tested argument and 0.  EDX is cleared by `XOR EDX,EDX`
and ECX takes the constant `0x6cc837`, so `FUN_00410340` is entered as a
fastcall with a `this` and two register values plus three stack words.  That
callee returns through `RET 0xc` at `0x410539`, which pops the three words;
`POP EBP; RET` then restores the frame.  EAX is not set before the `RET`, so
the value the function returns is the one `FUN_00410340` left in EAX.

The function itself writes no memory outside its own frame: no heap store, no
global store.  The oracle checks this with a heap buffer and with the caller's
second argument slot, both left untouched on the two arms.

## The callees

- `FUN_00408090`, `assert_caller_address` (names.tsv): 4 bytes, returns its own
  return address; the word `0x162` pushed at the call is not read.
- `FUN_00408a60`: the diagnostic, here with the words `0x6cc837` and
  `0x410714`.
- `FUN_00681e09`: the fatal exit with `-1`.
- `FUN_00410340`: the log queue entry; `RET 0xc` at `0x410539` pops its three
  stack words.  `log-manager.md` leaves it unread, so the oracle hooks it and
  answers a random value per case, which the model has to carry to the `RET`.

## The two siblings

`log_printf` (`FUN_00410610`, names.tsv) tests its format, reports line
`0x12b`, and calls `FUN_00410340` with ECX `0x6cc837`, EDX 1 and the stack
words 1, the format and `&[EBP+0xc]`.  `log_printf_to` (`FUN_00410660`,
names.tsv) tests its format, reports line `0x13c`, takes ECX from its first
argument when that is non-zero and `0x6cc837` when it is zero, passes EDX 1 and
the stack words 1, the format and `&[EBP+0x10]`.

`FUN_00410700` keeps the shape and differs in three places: it tests the first
argument instead of a format, it passes 0 in EDX and as the first stack word,
and it names the varargs at `[EBP+0xc]` like `log_printf`.  The oracle has one
mutant per difference (`edx_from_printf`, `first_stack_one`, `va_offset_0x10`)
plus one for the tested argument (`value_is_entry_eax`), and each is caught.

## Callers

XrefsTo `0x410700` with the Ghidra `XrefsTo` script on 2026-12-04: 0
references in the image.  The oracle calls it directly.