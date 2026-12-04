# SEVT.CPP trampolines — forward to another function

Trace date: 2026-12-03. Two 4-instruction, 9-byte `SOURCE/SEVT.CPP` trampolines
(`build/gaps/functions.tsv`, module `SOURCE/SEVT.CPP`), read from the local Ghidra
disassembly and checked against instruction bytes in game.exe 1.14d, SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`.  The persistent
oracle is `tools/emu/sevt_trampolines.py`:

```sh
cd tools/emu && .venv/bin/python sevt_trampolines.py --exe /path/to/game.exe --mutation-check
```

The oracle validates the executable hash, executes exactly four instructions (a budget
that lands EIP on the jump target), and checks that EIP equals the target, that ESP
is unchanged (base - 4, the return-sentinel slot) and that EBP is restored to 0.  It
runs game.exe's own code; no MPQs or files are used.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0042e5b0` | `sevt_jmp_686900` | 4 instructions, 9 bytes: `PUSH EBP; MOV EBP,ESP; POP EBP; JMP 0x686900`; the PUSH/POP restores EBP and leaves ESP unchanged, so EIP becomes the jump target and nothing else changes.  No arguments, no return.  The target `0x686900` (`FUN_00686900`, 139 bytes) is in the CRT region; it reads two string pointers from the stack and was not traced further.  No callers in the image (XrefsTo: 0) | no counterpart |
| `FUN_0042fef0` | `sevt_jmp_char_classify` | 4 instructions, 9 bytes: `PUSH EBP; MOV EBP,ESP; POP EBP; JMP 0x42fde0`; the PUSH/POP restores EBP and leaves ESP unchanged, so EIP becomes the jump target and nothing else changes.  No arguments, no return.  The target `0x42fde0` is the byte-classifier `sevt_char_classify` (stdcall ret 0xc, remaps [0x22, 0x5c] through a 64-byte table at 0x42fe20).  No call sites; its address is loaded as an immediate (`MOV EDX,0x42fef0`) at `0x436fee` in `FUN_00436eb0` and at `0x437385` in `FUN_004371e0` | no counterpart |

## `FUN_0042e5b0` (`sevt_jmp_686900`)

Four instructions, nine bytes: `PUSH EBP; MOV EBP,ESP; POP EBP; JMP 0x686900`.  The
first three build and immediately tear down an EBP frame, so EBP and ESP are both
restored to their entry values; the fourth is a near relative jump to `0x686900`.  The
only observable effect is that EIP becomes `0x686900`.  No arguments, no return, no
side effects.

The target `0x686900` (`FUN_00686900`, 139 bytes) is in the CRT region.  It reads
two string pointers from the stack (no length argument); it was not traced further.

The oracle executes exactly four instructions (a budget that lands EIP on the jump
target) and checks that EIP equals `0x686900`, that ESP is unchanged and EBP is
restored to 0.  The fixed budget is what makes the `wrong_target`, `no_jump` and
`short` mutants catchable.

## `FUN_0042fef0` (`sevt_jmp_char_classify`)

Four instructions, nine bytes: `PUSH EBP; MOV EBP,ESP; POP EBP; JMP 0x42fde0`.  The
first three build and immediately tear down an EBP frame, so EBP and ESP are both
restored to their entry values; the fourth is a near relative jump to `0x42fde0`.  The
only observable effect is that EIP becomes `0x42fde0`.  No arguments, no return, no
side effects.

The target `0x42fde0` is the byte-classifier `sevt_char_classify`: stdcall ret 0xc,
reads a pointed-to byte and returns 0 or 1, remapping the printable range [0x22, 0x5c]
through a 64-byte table at 0x42fe20.

There is no call or jump to `FUN_0042fef0`; its address is loaded as an immediate
(`MOV EDX,0x42fef0`) at `0x436fee` in `FUN_00436eb0` and at `0x437385` in
`FUN_004371e0`.  The two names are descriptive: each says where the jump goes.

The oracle executes exactly four instructions (a budget that lands EIP on the jump
target) and checks that EIP equals `0x42fde0`, that ESP is unchanged and EBP is
restored to 0.  The fixed budget is what makes the `wrong_target`, `no_jump` and
`short` mutants catchable.
