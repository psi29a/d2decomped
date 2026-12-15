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
| `FUN_0047f950` | `strong_sig_header_copy_check` | Low bound `ECX`, high bound `EDX`, a count-out pointer `ESI` and the buffer base as the first stack argument (`RET 4`, the argument cleaned here): `MOV dword ptr [ESI],EAX` stores `EDX - ECX - 4` (u32 wrap) before any test, then `ADD ECX,0x4` / `CMP EDX,ECX` / `JC` - when `EDX` is below `ECX + 4` unsigned the function returns 0 with the copy and the comparison skipped, `ECX` left at `ECX + 4`. On the other path `ECX` takes the base, the words `4`, `base + offset` and `LEA EDX,[EBP + 0x8]` are pushed in that order and `storm_mem_copy_memcpy` (`FUN_0041d2a0`; arguments on the stack, cleaned by the callee, `ret 0xc`) runs with dst = the address of the argument slot, src = `base + offset` and size 4, so the header dword is copied back over the caller's argument word; `CMP dword ptr [EBP + 0x8],0x5349474e` / `SETZ AL` then returns 1 when those four bytes are `4e 47 49 53` (`MPQ_STRONG_SIGNATURE_ID`, the `NGIS` id) and 0 otherwise. `EAX` is that 0 or 1 - the callee's answer is dropped by `XOR EAX,EAX` - `EDX` is the slot address on the copy path and the high bound on the short path, `ESI` comes back as it went in, and `POP EBP` with `RET 4` leave the entry ESP + 8. The twin `strong_sig_header_check` (`FUN_0041d340`) reads `[a0 + *ESI]` in place and shares one failure label between its two tests; this one copies through the callee and gives each test its own exit. `XrefsTo 0x47f950` on 2026-12-08 lists no reference, and `build/gaps/functions.tsv` on 2026-12-08 counts 0 callers and 1 callee; its neighbours in the image are `rc4_crypt` (`FUN_0047f8c0`) below and `warden_digest` (`FUN_0047f990`) above. Run: `cd tools/emu && .venv/bin/python strong_sig_header_copy_check.py --exe /path/to/game.exe --mutation-check` | not compared |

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

## The feeder itself — `FUN_0041d420` (traced 2026-12-14)

The middle callee of the chain above, traced with `Disasm 0x41d420 0x41d530`
(body 168 bytes, ending `RET 0x4` at `0x41d4c5`) and `XrefsTo` on
2026-12-14 (two calls: the reading loop of `FUN_00415bb0` at `0x415cdf`,
which feeds 0x10000-byte reads, and the builder itself at `0x41d7f0`).
Fastcall ECX the object from `FUN_0041d3b0`, EDX a pointer to N bytes of data
and one stack word N; it has no return value. It reads three words of the
object: `[+8]` the count A staged so far, `[+0xc]` the tail length Q (the word
`FUN_0041d410` returns, built as W0 + 4) and `[+0x10]` the staging buffer B
(capacity Q, allocated by the builder).

With N ≥ Q it hashes the staged bytes through `sha1_update` when A is non-zero,
then the middle N − Q bytes straight from EDX, stages the last Q bytes of the
chunk with `storm_mem_copy_memcpy` and sets A := Q. With N < Q it computes
D = A − Q + N: while D > 0 it hashes D bytes from the buffer start — inside the
valid region here, because N < Q makes D < A — left-shifts the survivors with
`storm_mem_move`, then appends the chunk at B + (A − D), landing on exactly Q
staged bytes; while D ≤ 0 nothing is hashed or moved and the chunk is simply
appended at B + A. Both paths end with `ADD [+8], N` over the post-shift count,
so a run from a fresh object stays inside the buffer: D > 0 normalises to Q and
D ≤ 0 implies A + N ≤ Q. That is why `FUN_0041d6d0` can demand A == Q and a
buffer starting with the `NGIS` dword at finalize time.

The context-chain routines cited by address in the 2026-12-04 note are
`FUN_0041d3b0` (the builder, still without a row), `FUN_0041d420` (the feeder,
`tail_window_feed`) and `FUN_0041d6d0` (the checker, `strong_sig_context_check`).
The feeder's helpers have rows too: `sha1_update` (names.tsv:319),
`storm_mem_move` (`FUN_0041d2e0`, names.tsv:140) and `storm_mem_copy`
(`FUN_0041d2a0`, names.tsv:139). This function is named `tail_window_feed`. The oracle hooks the three callees
(`nstack` 2 for `sha1_update`, 3 for the two copiers) while copy and move
perform the real byte transfer, and checks call order, each hashed source and
count, both copy/move layouts, the final A word and the whole buffer against a
per-case model:

```sh
cd tools/emu && .venv/bin/python tail_window_feed.py --exe /path/to/game.exe --mutation-check
```

`--mutation-check` prints one `caught` line per planted defect (gate
inclusivity on D == 0, the empty-staging skip, the tail source, the move size
and the final count).
d2d has no counterpart of this stager.
## FUN_0041d6d0 — the checker of the built context

Trace date: 2026-12-14. Measured with `Disasm 0x41d6d0..0x41d7d0` and the Ghidra
decompile on that build; 247 bytes, RET 0x4. The persistent oracle is
`tools/emu/strong_sig_context_check.py`:

```sh
cd tools/emu && .venv/bin/python strong_sig_context_check.py --exe /path/to/game.exe --mutation-check
```

With `S` the context (`ECX`, built by `FUN_0041d3b0` + `FUN_0041d420`: 0x78 bytes,
the sha1 state object at `+0x18`), `EDX` and one stack word carried through:

| Step | What the body does | Callee (`nstack`) |
|---|---|---|
| gates | `[S+8] == [S+0xc]` and `*S[4] == 0x5349474e` (the NGIS id); either failing skips to the releases with a zero answer | none run |
| buffer A | alloca of N = `S[0]` bytes, fill with 0xbb, then the body itself writes 0x0b at A+N-1 | probe `FUN_006869d0` (0), `FUN_0041d2c0` RET 0xc (3) |
| hash | runs on `S+0x18` with buffer A as its one stack word; the oracle records it without emulating it, so A keeps the fill pattern in the model | `FUN_00425f00` RET 0x4 (1) |
| buffer B + copy | a second alloca of N bytes; N bytes from `S[4]+4` are copied into it | probe (0), `storm_mem_copy_memcpy` RET 0xc (3) |
| bigints | pair ctor in stack slots `[EBP-0x10]`/`-0xc`; parse `(EDX, N)` and `(stack word, S[1])`; one modpow into buffer B; dtor | `sbig_pair_ctor` (0), `FUN_00426070` RET 0x10 (4), `FUN_004260a0` RET 8 (2), `sbig_pair_dtor` (0) |
| compare | `mem_compare` runs for real — a pure loop returning -1/0/+1; the answer feeds NEG/SBB/ADD so the return is 1 when it is 0, else 0 | `FUN_0041d200`, not hooked |
| releases | both paths free `S[4]` with tag `.\SOURCE\SSignature.cpp` and line 208 (0xd0), then `S` with `"delete"` and -1 | `SMemFree FUN_00412650` RET 0x10 (4) |

N = 0 stays out of the cases: at that size the marker write lands at A-1, inside
a slot the body is about to push an argument into, so its recorded arg does not
survive; the cases below use N ≥ 1. The oracle reserves a private block per probe
so buffers A and B stay disjoint and no push overlaps them, labels stack pointers
by name, and moves the fill/copy bytes itself. The mutants — `size_gate_ignored`,
`magic_gate_ignored`, `fill_value_swapped`, `copy_src_unoffset`, `copy_size_from_s1`,
`parse_counts_swapped`, `dtor_missing`, `ret_on_mismatch`, `free_order_swapped` —
each must disagree on some case; the command prints one `caught` line per mutant.

## FUN_0047f950 — the copy twin of the header check

Trace date: 2026-12-08. Measured with `Disasm 0x47f950 0x47f98a` (24 instructions) and
`DumpBytes 0x47f950 0x47f98a 0x3a` (58 bytes), which give

    55 8b ec 8b c2 2b c1 83 c0 fc 83 c1 04 3b d1 89 06 72 21 8b 4d 08 6a 04 03 c1 50
    8d 55 08 52 e8 2c d9 f9 ff 33 c0 81 7d 08 4e 47 49 53 0f 94 c0 5d c2 04 00 33 c0
    5d c2 04 00

The frame from the entry `ESP` down is the saved `EBP` at the entry ESP - 4, then on
the copy path the three pushed words `4`, `base + offset` and the slot address at the
entry ESP - 8, - 0xc and - 0x10 and the `CALL` return word `0x47f974` at the entry ESP
- 0x14; the short path of the `JC` writes none of those four. `Disasm 0x41d2a0
0x41d2c0` (2026-12-08) reads the callee as a frame that loads `[EBP + 0x10]`,
`[EBP + 0xc]` and `[EBP + 0x8]` and ends on `RET 0xc` at 0x41d2b8, so its three words
are cleaned by the callee and this function's own `RET 0x4` leaves the entry ESP + 8.

`tools/emu/strong_sig_header_copy_check.py` runs it:

```sh
cd tools/emu && .venv/bin/python strong_sig_header_copy_check.py --exe /path/to/game.exe --mutation-check
```

It hooks `FUN_0041d2a0` with the 3 words its `RET 0xc` leaves and moves the bytes the
emulated stack names, so the copy is the one the function asked for and nothing else
runs. Observables: the copy event (`ESP` against the entry `ESP`, the return word the
hook reads, and dst, src and size read with `machine.arg`), the 0x20 bytes of stack
below the entry `ESP`, the 0x40 bytes at and above it (the argument slot at the word
above the entry word, which the copy overwrites), the 0x20 bytes of the count slot
`ESI` names, the whole 0x4000-byte block that holds the buffer, the seven registers,
the `ESP` after the `RET 0x4` and `EIP == emu.RET_MAGIC`. The fixed cases put the two
bounds on both sides of `ECX + 4` inclusive, on the `ADD ECX,0x4` wrap at
`0xfffffffc`, on the offset 0 and on the last dword of the block, and carry the four
source bytes the copy reads; `--mutation-check` plants one defect at a time in the
model and prints one `caught` line per mutant — the count is the number of those lines
the command prints, not a hand count.
