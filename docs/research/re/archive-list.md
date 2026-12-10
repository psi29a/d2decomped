# 0x517xxx cluster — small list-node helpers

Small `SOURCE` functions in the `0x517xxx` cluster (next to `SRC/Archive.cpp`),
read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`).  They are
thiscall/`ret 4` pointer helpers over a list node: the two readers have no
side effects, `FUN_00517546` writes the node's three dwords.  d2d has no
counterpart of any of them.  Each row is run by its own oracle on game.exe's
own code (no MPQs, no files): `FUN_0051752f` by
`tools/emu/archive_list_node.py`, `FUN_005174c0` by
`tools/emu/archive_list_pos.py`, `FUN_00517546` by
`tools/emu/archive_list_init.py`.

```sh
cd tools/emu
.venv/bin/python archive_list_node.py --exe /path/to/game.exe --mutation-check
.venv/bin/python archive_list_pos.py --exe /path/to/game.exe --mutation-check
.venv/bin/python archive_list_init.py --exe /path/to/game.exe --mutation-check
```

Each oracle checks the executable hash, requires EIP at the return sentinel and
a clean stack, and runs its function over 1000 cases of random values plus a
few fixed edge cases, then plants mutants in the model and requires each of
them to be caught.  The names are descriptive, chosen by the agent that
traced them, not game symbols.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005174c0` | `list_pos` | thiscall `ret 0x4`; this = ECX, one stack argument `arg`.  `next` = `[this+4]`, `prev` = `[this]`.  When `next` is negative (signed) it returns `~next` (EDX and `arg` are unused on that path); when `arg` is negative it returns `next + (this - [prev+4])`; otherwise it returns `next + arg`.  Reads `[this+4]`, and on the negative-`arg` path `[this]` and `[prev+4]`; no side effects.  Callers `FUN_005174e2`, `FUN_0051755c` | no counterpart |
| `FUN_0051752f` | `list_node_ptr` | thiscall `ret 0x4`; this = ECX, one stack argument `arg`.  When `arg` is 0 it returns the address 4 bytes past the node (`this + 4`); otherwise it returns the node's first dword plus `arg` (`*this + arg`).  Reads only the node's first dword, no side effects.  Callers `FUN_0051755c`, `FUN_005175cb`, `FUN_005175f1`, `FUN_00517607` | no counterpart |
| `FUN_00517546` | `list_node_init` | thiscall `ret 0x4`; this = ECX, one stack argument `arg`.  Writes the node's three dwords: `[this] = arg`, `[this + 4] = this + 4` (the address of the second field itself) and `[this + 8] = ~(this + 4)`.  EAX leaves holding `~(this + 4)`, ECX keeps `this`, the other registers keep their values and the only memory read is the argument word.  `XrefsTo 0x517546` on 2026-12-09 lists no reference. | no counterpart |

## `FUN_005174c0` (`list_pos`)

34 bytes, thiscall `ret 0x4`: `PUSH EBP; MOV EBP,ESP; MOV EAX,[ECX+0x4]; TEST
EAX,EAX; JGE 0x5174ce; NOT EAX; JMP 0x5174de` (the negative-`next` path, which
lands on `POP EBP; RET 0x4`); else `MOV EDX,[EBP+0x8]; TEST EDX,EDX; JGE
0x5174dc; MOV EDX,[ECX]; SUB ECX,[EDX+0x4]; MOV EDX,ECX; ADD EAX,EDX; POP
EBP; RET 0x4`.  `this` is in ECX; the one stack argument is `arg`.  EAX is
loaded from the node's `[this+4]` (`next`).  When that value is negative
(signed test `TEST`/`JGE`), `NOT EAX` complements it and the function returns
`~next` immediately: it does not add EDX or `arg`.  Otherwise the argument is
tested for sign: when it is negative, `EDX = [this]` (the prev pointer) and
`ECX = this - [prev+4]`, so EAX becomes `next + (this - [prev+4])`; when it
is non-negative, EAX is `next + arg`.  The negative-`arg` path is the only one
that reads `[prev+4]`.  Two callers in the image: `FUN_005174e2` and
`FUN_0051755c`.

The oracle allocates a fresh node per case (and a prev node for the
negative-`arg` path), writes random values to its dwords, drives a non-zero
EDX, and compares EAX with the model.  The fixed cases include `next` and
`arg` equal to 0, `0xffffffff` and `0x80000000`, with a non-zero EDX on the
negative-`next` path so a model that adds EDX is caught.

## `FUN_0051752f` (`list_node_ptr`)

23 bytes, thiscall `ret 0x4`: `PUSH EBP; MOV EBP,ESP; CMP [EBP+0x8],0; JE
0x51753f; MOV EAX,[ECX]; ADD EAX,[EBP+0x8]; JMP 0x517542`, and at `0x51753f`
`LEA EAX,[ECX+0x4]`, then `POP EBP; RET 0x4`.  `this` is in ECX; the one stack
argument is `arg`.  When `arg` is 0, EAX is set to `this + 4`; otherwise EAX
is set to `*this + arg`.  The only read is the node's first dword on the
non-zero path; there are no writes.  Four callers in the image:
`FUN_0051755c`, `FUN_005175cb`, `FUN_005175f1`, `FUN_00517607`.

The oracle allocates a fresh 8-byte node per case, writes a random value to its
first dword, runs the function over fixed cases (arg 0 and 1 for several node
values, including 0, `0xffffffff` and `0x80000000`) plus random cases (biased
toward non-zero arg), and compares EAX with the model.  The `arg == 0` branch
needs fixed cases because a random word is 0 only with probability 1 in 2^32.

## `FUN_00517546` (`list_node_init`)

22 bytes, `558bec8b450889018d41048900f7d08941085dc20400` (`DumpBytes 0x517546
0x517560 0x10`; the next function starts at `0x51755c`): `PUSH EBP; MOV
EBP,ESP; MOV EAX,[EBP+0x8]; MOV [ECX],EAX; LEA EAX,[ECX+0x4]; MOV [EAX],EAX;
NOT EAX; MOV [ECX+0x8],EAX; POP EBP; RET 0x4`.  `this` is in ECX; the one
stack argument is `arg`.  The three writes: the node's first dword takes the
argument, the second takes the address of the second field itself
(`this + 4`) and the third takes the complement of that address
(`~(this + 4)`).  EAX leaves holding the complement, ECX keeps `this`, the
other registers keep their values and the only memory the function reads is
the argument word.  `XrefsTo 0x517546` on 2026-12-09 lists no reference, so
the consumers of the three words are unknown from the image.

The oracle allocates a fresh 16-byte node per case (filled with a pattern
that carries no zero byte), drives the function with the node in ECX and
compares the node's 16 bytes, the seven registers, the 0x40 bytes below and
at the entry `ESP` and the stack the function left with the model.  The
fixed cases walk twelve arg values (0, 1, -1, the word edges, the float
patterns 1.0 and 2.0 and mixed byte patterns); the random cases draw any
dword and carry a zero arg now and then.  The 25 mutants cover the three
node words, the registers and the stack the `RET 0x4` leaves.  The run:
2026-12-09, `--count 1000` ok and `--mutation-check` exit 0 with 25 caught
lines.
