# SOURCE: the hex token triple decode at `FUN_0051ddd0` — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range `0x51ddd0..0x51df8d` and `XrefsTo` over the
function (three call sites in two functions, measured 2026-12-13). It checks a
byte the encoder folded into a sixteen character token and then hands back three
parsed dwords through pointers. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051ddd0` | `hex_token_triple_decode` | 446 bytes, `PUSH EBP` / `SUB ESP,0x48` with a `/GS` cookie at `[ebp-0x4]`, two stack words and `RET 0x8`. The token string is `[ebp+8]`, the third out pointer is `[ebp+0xc]`, and ECX and EDX carry the first two out pointers. The three dwords are zeroed on entry, a null token answers 0 at once, otherwise `FUN_004135d0` copies the token into a frame buffer, `FUN_0051dd50` (`table_hex_encode`) rewrites its first sixteen bytes as hex digits and leaves a mask byte in its output dword, a sixteen pass fold checks that mask against the digits, and a match permutes the digits, mixes them against a second frame constant and parses three frame strings with `_strtoul` base 0x10 into the three out pointers, answering 1. A mismatch answers 0 with the dwords left at zero (hex-token-triple-decode.md) | not compared |

## `FUN_0051ddd0` (`hex_token_triple_decode`)

446 bytes with `cc` padding past the `RET`. The frame holds the three saved out
pointers at `[ebp-0x44]`, `[ebp-0x48]` and `[ebp-0x40]`, the encoder's output
dword at `[ebp-0x3c]`, two string areas at `[ebp-0x2c]` and `[ebp-0x38]` and the
thirty-two byte buffer at `[ebp-0x24]`. `EBX`, `EDI` and `ESI` are saved below
the frame once the token test passes, and `FUN_004135d0` removes its own three
words with `RET 0xc` while the three `_strtoul` calls are cdecl and are cleaned
together by `ADD ESP, 0x24` at `0x51df71`.

1. `FUN_004135d0(&[ebp-0x24], token, 0x20)` copies the token string. That helper
   is a bounded string copy: it writes at most `n-1` characters and closes them
   with a NUL at `dst+n-1`, or stops on a source NUL and writes that byte
   instead, so the frame tail past the string keeps its previous contents.
2. `FUN_0051dd50(&[ebp-0x3c], &[ebp-0x24])` (`table_hex_encode`,
   [frontier-ring.md](frontier-ring.md)) rewrites buffer bytes 0..15 as hex
   digits and ORs a pass bit into the output dword for each of its eight passes,
   so the dword is a byte in 0..0xff.
3. The fold starts `EBX = 3` and walks the sixteen digits: `_tolower`
   (`FUN_0068523e`) the byte, subtract 0x57 when it reads at or past 0x61 else
   0x30, then `EDX = 2*EBX`, `EDX ^= value`, `EBX += EDX`. `MOVZX EAX,BL` is
   compared with the encoder's dword and a mismatch pops the registers, zeroes
   EAX and returns 0.
4. On a match `EDI = 0x16 - [ebp-0x15]` cancels `EBP` in the loop, so each index
   `i` trades `buf[i]` with `buf[(i+7) & 0xf]` walking `i` down from 0xf.
5. `[ebp-0x3c]` is reloaded with `0x13ac9741` and the buffer is walked down from
   index 0xf: `_toupper` (`FUN_00685385`) the byte and store it, then at or
   below 0x37 signed take `(hash & 7) ^ byte` and `SHR` the hash by 3, between
   0x38 and 0x40 take `(index & 1) ^ byte`, and 0x41 and up keep the byte. The
   encoder emits upper case digits, so `_toupper` leaves them as they are here.
6. Three `FUN_004135d0` calls lay out three strings: two characters plus a NUL
   over the low three bytes of the mask dword, characters 2..7 plus a NUL at
   `[ebp-0x2c]`, and characters 8..15 plus a NUL at `[ebp-0x38]`.
7. Three `_strtoul` (`FUN_006867b2`) calls with base 0x10 and a null end
   pointer parse those strings; the answers land in `[ebp-0x44]`, `[ebp-0x48]`
   and `[ebp-0x40]` in that order, and EAX is 1.

Callers are `FUN_0051dfc0` (`length_keyed_entry_build`) at `0x51e043` and
`FUN_0051e270` at `0x51e2c7` and `0x51e323`; both pick the route on `strlen` of
the token being 0x10, so the token reaches this function as sixteen characters.
[length-keyed-entry-build.md](length-keyed-entry-build.md) and
[slot-string-pair-check.md](slot-string-pair-check.md) describe the same call
from the caller side.

The oracle is `tools/emu/hex_token_triple_decode.py`, with `_strtoul` hooked and
`FUN_004135d0`, `FUN_0051dd50`, `_tolower`, `_toupper` and
`__security_check_cookie` running from game.exe:

```
cd tools/emu
.venv/bin/python hex_token_triple_decode.py --exe "$D2_GAME_EXE" --mutation-check
.venv/bin/python hex_token_triple_decode.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The observables of a case are the three out dwords (preset to garbage, so the
zeroing on the two short exits is visible), the `_strtoul` call record (the
sixteen bytes at each string pointer plus the end pointer and base), EAX, the
ESP the `RET 0x8` leaves and the whole 0x48 byte frame window, which the case
pre-fills with 0x5a so the bytes the function leaves alone stay visible. Fixed
cases search for two tokens whose fold lands on the mask, keep one that does
not, and add a four character token, an empty string and a null token pointer.
The mutants cover the encoder's mask bit, the fold's start, bound, case fold and
accumulate order, the permutation step and direction, the mix walk, both bound
tests, the parity, the hash width, shift and seed, the copy character budget,
the out pointer order and slots, and the null exit. The `ok:` line prints the
case count and each mutant prints a `caught` line, so the totals are the ones
the commands above print, not a hand count.