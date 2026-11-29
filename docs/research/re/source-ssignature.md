# SOURCE strong signature — SSignature.cpp header check

Trace date: 2026-11-28. A small `SOURCE` function in the SSignature.cpp
strong-signature cluster (`build/gaps/functions.tsv`, module `SOURCE/?`). Read
from the local Ghidra decompile and checked against instruction bytes in game.exe
1.14d, SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`.
The persistent oracle is `tools/emu/strong_sig_header.py`:

```sh
cd tools/emu && .venv/bin/python strong_sig_header.py --exe <game.exe> --mutation-check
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
