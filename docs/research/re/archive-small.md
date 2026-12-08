# Archive-side 0x45b000 cluster — small helpers

Small `SOURCE` functions in the `0x45b000` cluster (between `FUN_0045afb0` and
`FUN_0045c3e0`), read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`).  d2d has
no counterpart of any of them.  The oracle is `tools/emu/archive_small.py`; it
runs game.exe's own code (no MPQs, no files):

```sh
cd tools/emu && .venv/bin/python archive_small.py --exe /path/to/game.exe --mutation-check
```

It checks the executable hash, requires EIP at the return sentinel and the stack
popped by the function's `ret` size, and runs each function over 1000 cases of
random values plus a few fixed edge cases, then plants mutants in the model of
each function and requires each of them to be caught.  The names are
descriptive, chosen by the agent that traced them, not game symbols.  The
`FUN_0045bb30` row has its own oracle, `tools/emu/archive_arg_or_ecx4.py`, which
runs game.exe's own code the same way; its run command is in its section below.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045bb30` | `archive_arg_or_ecx4` | stdcall `ret 0x4`: one stack argument and a register in ECX; returns the argument when it is non-zero, else `ECX + 4` (wrapping).  No dereference and no clamp: it picks the base that `FUN_0045bb50` (`archive_read_pos`) reads at `+ 4`.  The 17 bytes are identical to `FUN_00426ae0` (`sevt_arg_or_ecx4`).  No callers in the image (XrefsTo: 0) | no counterpart |
| `FUN_0045bb50` | `archive_read_pos` | stdcall `ret 0x4`: one stack argument and a register in ECX; let base be the argument when it is non-zero, else ECX + 4; returns the dword at `base + 4` when it is positive as a signed value, else 0 (`SETLE CL; SUB ECX,1; AND EAX,ECX`).  The 32 bytes are identical to `FUN_00426bb0` (`sevt_read_pos`).  No callers in the image (XrefsTo: 0) | no counterpart |
| `FUN_0045bc90` | `ptr_read` | stdcall `ret 0x4`: one stack argument and a register in ECX; if the argument is non-zero it returns the dword at `arg + 4`, else the dword at `ecx + 8`.  No clamp, so a negative value is returned as is.  No callers in the image (XrefsTo: 0) | no counterpart |

## `FUN_0045bb30` (`archive_arg_or_ecx4`)

17 bytes, stdcall `ret 0x4`: `PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0x8]; TEST
EAX,EAX; JNZ 0x45bb3d; LEA EAX,[ECX+0x4]; POP EBP; RET 0x4`.  The first stack
argument is returned when it is not 0; when it is 0, `ECX + 4` is returned, and
that sum wraps (`ECX` 0xffffffff gives 3).  The argument is only compared and
copied, so nothing is read at the base and nothing is clamped.  `ECX` is read by
the `LEA` and not written; `EBP` is saved and popped, so it comes back as it went
in.  No side effects.  No callers in the image (XrefsTo: 0, 2026-12-08).  The 17
bytes are identical to `FUN_00426ae0` (`sevt_arg_or_ecx4` in
[sevt-cpp.md](sevt-cpp.md)).

The oracle `tools/emu/archive_arg_or_ecx4.py` writes the return word and the argument word
above the entry ESP, a sentinel block below it with the saved `EBP` in its last
word, and a heap buffer, then compares `EAX` with the argument or `ECX + 4`, the
six registers, the saved `EBP` word, both stack blocks and the heap buffer, and
requires `EIP` at the return sentinel and the `ESP` the `ret 4` leaves.  The
fixed cases (`ECX` on 0, 1, 0x7fffffff, 0x80000000 and 0xffffffff with the
argument 0, the argument 1, and the argument on both sign edges) are what make
the `always_arg`, `always_ecx4`, `eax_is_ecx`, `eax_is_ecx_plus_8` and
`test_inverted` mutants catchable.  It prints one `caught` line per mutant; the
command is `cd tools/emu && .venv/bin/python archive_arg_or_ecx4.py --exe
/path/to/game.exe --mutation-check`.

## `FUN_0045bb50` (`archive_read_pos`)

32 bytes, stdcall `ret 0x4`: `PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0x8]; TEST
EAX,EAX; JNE 0x45bb5d; LEA EAX,[ECX+0x4]; MOV EAX,[EAX+0x4]; XOR ECX,ECX;
TEST EAX,EAX; SETLE CL; SUB ECX,1; AND EAX,ECX; POP EBP; RET 0x4`.  The first
stack argument is the base when it is non-zero, else the base is ECX + 4.  The
dword at `base + 4` is read into EAX.  `SETLE CL` sets CL to 1 when that value
is less than or equal to zero (signed) and to 0 otherwise; `SUB ECX,1` then
gives 0 or 0xffffffff, and `AND EAX,ECX` keeps the value when it is positive
and gives 0 otherwise.  So the result is the signed value clamped to
non-negative (zero stays zero).  No side effects.  No callers in the image
(XrefsTo: 0).  The 32 bytes are identical to `FUN_00426bb0` (`sevt_read_pos`
in [sevt-cpp.md](sevt-cpp.md)).

The oracle builds two heap buffers, runs both base paths (a non-zero argument
that points at the first buffer, and a zero argument with ECX + 4 pointing at
the second), and writes random words at `base + 4` and random guard words at
`base + 0`.  The fixed cases (positive, zero, 0x7fffffff and the negative
values 0x80000000, 0xdeadbeef and 0xffffffff, each on both paths and in the
value that path reads) are what make the `wrong_offset`, `no_pos`, `wrong_base`
and `always_zero` mutants catchable.


## `FUN_0045bc90` (`ptr_read`)

24 bytes, stdcall `ret 0x4`: `PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0x8]; TEST
EAX,EAX; JE 0x45bca1; MOV EAX,[EAX+0x4]; POP EBP; RET 0x4`, and at `0x45bca1`
`MOV EAX,[ECX+0x8]; POP EBP; RET 0x4`.  If the first stack argument is
non-zero, the dword at `arg + 4` is returned; if it is zero, the dword at
`ecx + 8` is returned.  There is no clamp, so a negative value is returned
as is.  No side effects.  No callers in the image (XrefsTo: 0).

The oracle builds two heap buffers (a guard word at +0 and the value at +4),
runs both paths (a non-zero argument that points at the first buffer, and a
zero argument with ECX = `buf_b - 4` so that `ecx + 8` is the second buffer's
value), and compares EAX with the model.  The fixed cases (positive, zero,
0x7fffffff and the negative values 0x80000000, 0xdeadbeef and 0xffffffff,
each on both paths and in the value that path reads) are what make the
`wrong_offset_a`, `wrong_offset_b`, `wrong_base_a`, `wrong_base_b`, `always_a`
and `always_b` mutants catchable.  On path b the unused buffer holds a decoy
value, so `always_a` and `wrong_base_b` are caught without reading a word at
emulator address 0.
