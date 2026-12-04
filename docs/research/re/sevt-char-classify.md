# SEVT.CPP char classifiers — classify a byte into 0/1

Trace date: 2026-12-03. Two byte-identical `SOURCE/SEVT.CPP` functions
(`build/gaps/functions.tsv`, module `SOURCE/SEVT.CPP`) that classify a byte
into 0/1. Read from the local Ghidra disassembly and checked against instruction
bytes in game.exe 1.14d, SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`.
The persistent oracle is `tools/emu/sevt_char_classify.py`:

```sh
cd tools/emu && .venv/bin/python sevt_char_classify.py --exe /path/to/game.exe --mutation-check
```

The oracle validates the executable hash, requires EIP at the return sentinel
and a clean stack after the call, and exercises the classifier directly on every
byte value 0..0xff (the table's zero entries, the [0x21, 0x7e] boundary bytes and
the table/identity threshold bytes among them), then random bytes up to
`--count` (1000 by default).  It runs
game.exe's own code; no MPQs or files are used.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0042fde0` | `sevt_char_classify` | stdcall `ret 0xc`: three stack arguments, only the third (a pointer, read as `*ptr` at `EBP+0x10`) is used.  Classify the pointed-to byte into 0/1: let `c` be the byte and `idx = c - 0x22`; if `idx <= 0x3a` (unsigned) and `TABLE[idx] == 0` return 0, else take the identity path (0 when `c <= 0x20`, else 1 when `c < 0x7f`).  The 64-byte `TABLE` at `0x42fe20` remaps a subset of `[0x22, 0x5c]`.  No return side effects.  Jumped to only from the 9-byte trampoline `FUN_0042fef0` (`PUSH EBP; MOV EBP,ESP; POP EBP; JMP 0x42fde0`).  A data xref points at it from `FUN_00435330` (at `0x435460`) | no counterpart |
| `FUN_0042fe70` | `sevt_char_classify_twin` | stdcall `ret 0xc`: three stack arguments, only the third (a pointer, read as `*ptr` at `EBP+0x10`) is used.  Classify the pointed-to byte into 0/1: let `c` be the byte and `idx = c - 0x22`; if `idx <= 0x3a` (unsigned) and `TABLE[idx] == 0` return 0, else take the identity path (0 when `c <= 0x20`, else 1 when `c < 0x7f`).  The 64-byte `TABLE` at `0x42feb0` remaps a subset of `[0x22, 0x5c]`.  No return side effects.  Two data xrefs (from `FUN_00432100` at `0x4321e7` and from code at `0x43027c`); no call sites | no counterpart |

## `FUN_0042fde0` (`sevt_char_classify`)

Twenty-one instructions with a frame: `PUSH EBP; MOV EBP,ESP; MOV EAX,dword
ptr [EBP+0x10]; MOV AL,byte ptr [EAX]; MOVSX ECX,AL; ADD ECX,-0x22; CMP
ECX,0x3a; JA 0x42fe07; MOVZX ECX,byte ptr [ECX + 0x42fe20]; JMP dword ptr
[ECX*0x4 + 0x42fe18]` (the table path); else at `0x42fe07`: `CMP AL,0x20;
JLE 0x42fe01; XOR EDX,EDX; CMP AL,0x7f; SETL DL; MOV EAX,EDX; POP EBP; RET
0xc`.  The pointer is the third stack argument (at `EBP+0x10`); the pointed-to
byte is `c`.  `idx = c - 0x22` (signed via `MOVSX`, then an unsigned `JA`
against 0x3a).  If `idx` is in range, the byte `TABLE[idx]` selects the target:
index 0 jumps to the zero-return label (`0x42fe01`) and index 1 jumps to the
identity path (`0x42fe07`).  The table path's jump is through the two-entry
table at `0x42fe18` (`[0]=0x42fe01`, `[1]=0x42fe07`).  The identity path returns
0 when `c <= 0x20`, else 1 when `c < 0x7f`.  So the result is 1 exactly when
the byte is in [0x21, 0x7e] and, for bytes in [0x22, 0x5c], `TABLE[c - 0x22]`
is non-zero.  No return side effects.

The only jump to it is from the 9-byte trampoline `FUN_0042fef0` (`PUSH EBP; MOV
EBP,ESP; POP EBP; JMP 0x42fde0`), and there is a data xref to this function from
`FUN_00435330` (at `0x435460`).  The oracle drives it directly with a random
pointer to a heap byte and checks the returned EAX.  The all-bytes baseline (it
includes the table's zero entries at indices 1, 3, 8, 10, 13, 26, 28, 29, 58,
the [0x21, 0x7e] boundaries and the table/identity threshold bytes) is what
makes the planted mutants catchable.

This function is a twin of `FUN_0042fe70`: byte-identical logic, differing only
in the base addresses of its local tables (this one's byte table at `0x42fe20`
and jump table at `0x42fe18`; the twin's at `0x42feb0` and `0x42fea8`).  Both
share the same byte table content.

## `FUN_0042fe70` (`sevt_char_classify_twin`)

Twenty-one instructions with a frame: `PUSH EBP; MOV EBP,ESP; MOV EAX,dword
ptr [EBP+0x10]; MOV AL,byte ptr [EAX]; MOVSX ECX,AL; ADD ECX,-0x22; CMP
ECX,0x3a; JA 0x42fe97; MOVZX ECX,byte ptr [ECX + 0x42feb0]; JMP dword ptr
[ECX*0x4 + 0x42fea8]` (the table path); else at `0x42fe97`: `CMP AL,0x20;
JLE 0x42fe91; XOR EDX,EDX; CMP AL,0x7f; SETL DL; MOV EAX,EDX; POP EBP; RET
0xc`.  The pointer is the third stack argument (at `EBP+0x10`); the pointed-to
byte is `c`.  `idx = c - 0x22` (signed via `MOVSX`, then an unsigned `JA`
against 0x3a).  If `idx` is in range, the byte `TABLE[idx]` selects the target:
index 0 jumps to the zero-return label (`0x42fe91`) and index 1 jumps to the
identity path (`0x42fe97`).  The table path's jump is through the two-entry
table at `0x42fea8` (`[0]=0x42fe91`, `[1]=0x42fe97`).  The identity path returns
0 when `c <= 0x20`, else 1 when `c < 0x7f`.  So the result is 1 exactly when
the byte is in [0x21, 0x7e] and, for bytes in [0x22, 0x5c], `TABLE[c - 0x22]`
is non-zero.  No return side effects.

There are no call sites to this function; the only references are two data xrefs,
one from `FUN_00432100` (at `0x4321e7`) and one from code at `0x43027c`.  The
oracle drives it directly with a random pointer to a heap byte and checks the
returned EAX.  The all-bytes baseline (it includes the table's zero entries at
indices 1, 3, 8, 10, 13, 26, 28, 29, 58, the [0x21, 0x7e] boundaries and the
table/identity threshold bytes) is what makes the planted mutants catchable.
