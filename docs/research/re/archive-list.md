# 0x517xxx cluster — small list-node helpers

Small `SOURCE` functions in the `0x517xxx` cluster (next to `SRC/Archive.cpp`),
read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`).  They are
thiscall/`ret 4` pointer helpers over a two-dword node, no side effects.  d2d
has no counterpart of any of them.  The oracle is
`tools/emu/archive_list_node.py`; it runs game.exe's own code (no MPQs, no
files):

```sh
cd tools/emu && .venv/bin/python archive_list_node.py --exe /path/to/game.exe --mutation-check
```

It checks the executable hash, requires EIP at the return sentinel and a clean
stack, and runs the function over 1000 cases of random values plus a few fixed
edge cases, then plants mutants in the model of the function and requires each
of them to be caught.  The names are descriptive, chosen by the agent that
traced them, not game symbols.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051752f` | `list_node_ptr` | thiscall `ret 0x4`; this = ECX, one stack argument `arg`.  When `arg` is 0 it returns the address 4 bytes past the node (`this + 4`); otherwise it returns the node's first dword plus `arg` (`*this + arg`).  Reads only the node's first dword, no side effects.  Callers `FUN_0051755c`, `FUN_005175cb`, `FUN_005175f1`, `FUN_00517607` | no counterpart |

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
