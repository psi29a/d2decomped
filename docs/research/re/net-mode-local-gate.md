# The local-mode gate, `FUN_0052b7e0`

One-line summary: answers 1 exactly when the net mode word `DAT_00882d10` holds 1 or 2 —
the two local modes — and 0 otherwise.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-23 with
`Disasm 0x52b7e0 0x52b800` and `XrefsTo 0x52b7e0` (twelve call sites in nine caller
functions). The oracle is `tools/emu/net_mode_local_gate.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python net_mode_local_gate.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_0052b7e0` | `net_mode_local_gate` | Twenty-two bytes: loads `DAT_00882d10`; mode 1 returns early with EAX 1 and ECX untouched; any other word clobbers ECX with `(mode == 2)` and answers through it, so the answer is 1 for modes 1 and 2 and 0 otherwise | no counterpart (the client-side local-mode test) |

## Disassembly

```
0052b7e0  mov eax,[0x882d10]   ; the net mode word
0052b7e5  cmp eax,1
0052b7e8  jnz 0x52b7eb         ; mode 1 answers here ...
0052b7ea  ret                  ; ... with EAX still 1 and ECX untouched
0052b7eb  xor ecx,ecx
0052b7ed  cmp eax,2
0052b7f0  setz cl              ; mode 2 sets the answer to 1 ...
0052b7f3  mov eax,ecx          ; ... any other mode to 0; ECX carries it too
0052b7f5  ret
```

Stock bytes: `a1 10 2d 88 00 83 f8 01 75 01 c3 33 c9 83 f8 02 0f 94 c1 8b c1 c3` (read
from the image on 2026-12-23). Note the mode-1 early exit: it preserves ECX, while each other
other path overwrites it with the answer.

## The mode word

`net-join.md` documents the client init (`FUN_0052a750`) storing its mode argument into
`DAT_00882d10`: modes 1 and 2 are local, mode 0 is TCP. `packet-split-enqueue.md` calls
this gate on the send path: the mode word is what `net_store_882d10` (`FUN_0052b810`,
names.tsv) writes at init, and mode 2 with local delivery routes through that page's
function. The two documented uses of a 0 answer are in `net-join.md`: the close sequence
(`FUN_0052a7e0`) only calls `closesocket` when the gate answers 0, and `FUN_0052a610`
stores into the connected flag `DAT_00882d04` only outside the local modes.

## The call sites

XrefsTo on 2026-12-23 lists twelve sites in nine functions, each inside the client band
0x52a6xx–0x52b3xx: `FUN_0052a750` (init), `FUN_0052a7e0` (close, quoted above),
`FUN_0052a610`, `FUN_0052a640`, `FUN_0052ae00`, `FUN_0052ae50`, `FUN_0052ab00` (three
sites), `FUN_0052b050` (two sites) and `FUN_0052b330` (the send path, quoted above).

## How the oracle checks it

`tools/emu/net_mode_local_gate.py` reseeds the mode word per case — the fixed words cover
both local modes, the neighbours 0 and 3 and `0xFFFFFFFF`, the random ones sweep the 32-bit
space — runs the stock body natively and compares EAX, ECX, the other registers, ESP and
the word itself against a model transcribed from the twenty-two bytes. Fifteen mutations
cover the two local modes being treated as remote, an inverted or widened comparison, the
early path clearing ECX, EAX keeping the raw mode word, a lost `xor`, dropped registers and
an off-by-one `ret`.