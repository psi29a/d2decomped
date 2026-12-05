# SOURCE strong signature — SSignature.cpp header check

Trace date: 2026-11-28. A small `SOURCE` function in the SSignature.cpp
strong-signature cluster (`build/gaps/functions.tsv`, module `SOURCE/?`). Read
from the local Ghidra decompile and checked against instruction bytes in game.exe
1.14d, SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`.
The persistent oracle is `tools/emu/strong_sig_header.py`:

```sh
cd tools/emu && .venv/bin/python strong_sig_header.py --exe /path/to/game.exe --mutation-check
```

The oracle validates the executable hash, requires EIP at the return sentinel and
a clean stack after the call, and exercises the entry directly with random EDX/ECX
and a buffer that may or may not hold the header. It runs game.exe's own code; no
MPQs or files are used.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d340` | `strong_sig_header_check` | Buffer base `a0` (first stack arg), EDX, ECX (`RET 4`): writes `*ESI = EDX − ECX − 4` (u32 wrap) before any test; if `EDX < ECX + 4` (unsigned) or `[a0 + *ESI] != 0x5349474e` (`MPQ_STRONG_SIGNATURE_ID`, the "NGIS" header), return 0; else return 1. Only caller `FUN_0041d590` (source-ssignature.md) | no counterpart |

The disassembly is `PUSH EBP; MOV EBP,ESP; MOV EAX,EDX; SUB EAX,ECX; ADD EAX,-4;
ADD ECX,4; CMP EDX,ECX; MOV [ESI],EAX; JB fail; MOV ECX,[EBP+8]; CMP
[EAX+ECX],0x5349474e; JNZ fail; MOV EAX,1; POP EBP; RET 4`, then the failure
label `fail: XOR EAX,EAX; POP EBP; RET 4`. The success path returns at its own
`RET 4`; only the two jumps reach the failure label. The offset `EDX - ECX - 4`
is written to `*ESI` before the range branch (so on both paths), then the
unsigned range test (`CMP EDX, ECX` with `ECX += 4`, `JB fail`) and the header
comparison decide the return. The buffer base is `[EBP+8]`, the first stack
argument.

`FUN_0041d340` sits in the SSignature.cpp cluster whose cited members
(`FUN_0041d3b0`, `FUN_0041d410`, `FUN_0041d420`, `FUN_0041d6d0`) are described
in [storm-file.md](storm-file.md) (the `FUN_00415bb0` row). It is the NGIS
header gate that precedes the key-based strong-signature verification.

## FUN_0041d7d0 — the builder, feeder and checker chain

Trace date: 2026-12-04. The same SSignature.cpp cluster, measured with
`tools/ghidra/scripts/Disasm 0x41d7d0 0x41d809` (25 instructions). The
persistent oracle is `tools/emu/strong_sig_context_build.py`:

```sh
cd tools/emu && .venv/bin/python strong_sig_context_build.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d7d0` | `strong_sig_context_build` | ECX (`this`-like), EDX, and four stack words a1..a4 (`RET 0x10`, no branch): calls `FUN_0041d3b0` with `ECX = &a4` (the address of the fourth stack slot, `LEA ECX,[EBP+0x14]`), `EDX = a2` and the word a4; reloads `ESI` from that slot, then calls `FUN_0041d420` with `ECX` = the slot value, `EDX` = the incoming ECX and the word = the incoming EDX; then calls `FUN_0041d6d0` with `ECX` = the same slot value, `EDX = a1` and the word a3, and returns its EAX. XrefsTo: 0 callers (2026-12-04) | no counterpart |

The disassembly is `PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0x14]; PUSH ESI; PUSH
EDI; MOV ESI,EDX; MOV EDX,[EBP+0xc]; MOV EDI,ECX; PUSH EAX; LEA ECX,[EBP+0x14];
CALL FUN_0041d3b0; PUSH ESI; MOV ESI,[EBP+0x14]; MOV EDX,EDI; MOV ECX,ESI;
CALL FUN_0041d420; MOV ECX,[EBP+0x10]; MOV EDX,[EBP+0x8]; PUSH ECX; MOV ECX,ESI;
CALL FUN_0041d6d0; POP EDI; POP ESI; POP EBP; RET 0x10`. Each of the three
callees ends in `RET 0x4`, so the caller's three pushes are removed by the
callees and `RET 0x10` removes the four stack arguments; the `POP` triple leaves
EAX untouched, so the value returned is the one `FUN_0041d6d0` gives.

`FUN_0041d3b0` (`SMemAlloc` of `0x78` bytes through `storm_mem_alloc`
`FUN_00413020`, then `sha1_init` `FUN_00425d90` on the object at `+0x18`)
stores its result through the pointer it receives in `ECX`
(`MOV [ESI],EAX` at `0x41d3ce`), which is the `a4` slot; the `MOV ESI,[EBP+0x14]`
after the call is what makes the second and third callee receive that stored
pointer instead of the incoming a4. `FUN_0041d420` feeds the object
(`sha1_update` `FUN_00425dd0` plus the `storm_mem_copy_memcpy` `FUN_0041d2a0`
copies) and `FUN_0041d6d0` is the larger callee of the cluster. The three
callees have no `names.tsv` row yet, so they are cited by address here.

The oracle hooks the three callees (each `nstack` 1 for its `RET 0x4`), the
builder's hook answering a fresh random value per case and storing it through
its `ECX` pointer like the real one, so the model propagates it into the two
later `ECX` values and into the `a4` slot. The fixed cases put one extreme word
(`0`, `1`, `0x7fffffff`, `0x80000000`, `0xffffffff`) in each of the six input
positions and the extremes into the three answers, since the function has no
branch for the inputs to take. Observables: the three hook events (`ECX`,
`EDX`, `EAX`, `ESI`, `ESP`, incoming stack word), the returned EAX, the ESP
after the `ret`, the four argument slots after the call (only the `a4` slot
changes), and sentinels for a heap buffer and for the caller's words above the
frame. `EIP` must be at the return sentinel.
