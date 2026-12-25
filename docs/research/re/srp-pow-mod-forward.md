# The SRP pow/mod forwarder, `FUN_0052a590`

One-line summary: forwards `(out, base, a, m)` from `ECX`, `EDX` and the two stack words to
the stack-4 SBig wrapper at `0x425330`, which computes `g^a mod m`, and returns its answer.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-23 with
`Disasm 0x52a590 0x52a5b0`, `Disasm 0x425330 0x425360` and `XrefsTo 0x52a590` (five call
sites). The oracle is `tools/emu/srp_pow_mod_forward.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python srp_pow_mod_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_0052a590` | `srp_pow_mod_forward` | Twenty-two bytes: pushes the second stack word (the modulus m), then the first (the exponent a), then EDX (the base g) and ECX (the output A), calls the wrapper at `0x425330`, pops EBP, `ret 8`. The four values reach the wrapper as its stack arguments in that order | no counterpart (the SRP module's power step) |

## Disassembly

```
0052a590  push ebp
0052a591  mov ebp,esp
0052a593  mov eax,[ebp+0xc]  ; the modulus m
0052a596  push eax          ; forwarded fourth
0052a597  mov eax,[ebp+8]   ; the exponent a
0052a59a  push eax          ; forwarded third
0052a59b  push edx          ; forwarded second (the base g)
0052a59c  push ecx          ; forwarded first (the output A)
0052a59d  call 0x425330
0052a5a2  pop ebp
0052a5a3  ret 8             ; the two stack words are its own
```

Stock bytes: `55 8b ec 8b 45 0c 50 8b 45 08 50 52 51 e8 8e ad ef ff 5d c2 08 00` (read
from the image on 2026-12-23).

## The callee

`Disasm 0x425330 0x425360` (2026-12-23) shows the stack-4 wrapper documented in
[source-module.md](source-module.md): it reloads its four words, pushes them again after
`lea eax,[ecx+0x14]`, and calls `FUN_00425150` (`sbig_pow_mod`, names.tsv) with the
scratch state in EAX; it pops its four words itself (`ret 0x10`). The answer of the
wrapper is whatever `sbig_pow_mod` returns, and the forwarder passes that answer through.

## The call sites

XrefsTo on 2026-12-23 lists five sites, in the SRP module band: `0x528730` inside
`srp_client_start` (`FUN_005286d0`, names.tsv), which powers an empty number into
g^a mod N with g and N read from the context structure (srp-client-start.md), plus
`0x528025` in `FUN_00528010`, `0x528199` in `FUN_005280c0`, `0x528280` in `FUN_005281d0`
and `0x528a43` in `FUN_005289f0`. The contract each site uses is the one
[srp-client-start.md](srp-client-start.md) documents: the output A in ECX, the base g in
EDX and the pair (a, m) on the stack.

## How the oracle checks it

`tools/emu/srp_pow_mod_forward.py` hooks `0x425330` to record the four words that reach
it, then runs the forwarder over the image and compares the recorded call, the registers
on the way out and ESP against a model transcribed from the twenty-two bytes. Fifteen
mutations cover a dropped or doubled helper call, swapped words, a lost answer, cleared
or un-restored caller registers and an off-by-one `ret`.