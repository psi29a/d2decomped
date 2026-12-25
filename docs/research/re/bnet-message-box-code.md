# The message-box code forwarder, `FUN_0043BF40`

One-line summary: builds a frame-local `{code, text}` pair out of EAX and ECX and hands it
to `bnet_message_box`, returning its answer through EAX.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-23 with
`Disasm 0x43bf40 0x43bfa0` and `XrefsTo 0x43bf40` (nine call sites). The oracle is
`tools/emu/bnet_message_box_code.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python bnet_message_box_code.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_0043BF40` | `bnet_message_box_code` | Twenty-four bytes: an EBP frame with two locals; saves ECX (text) in the high slot, points ECX at the low slot and stores EAX (code) there, calls `bnet_message_box(&pair)` and leaves through EBP with its answer in EAX | no counterpart (the message-box codes bnet-connect-pump.md forwards) |

## Disassembly

```
0043bf40  push ebp
0043bf41  mov  ebp,esp
0043bf43  sub  esp,8                   ; two frame locals below EBP
0043bf46  mov  [ebp-4],ecx             ; save the text pointer in the high slot
0043bf49  lea  ecx,[ebp-8]             ; the {code, text} pair starts at the low slot
0043bf4c  mov  [ebp-8],eax             ; EAX becomes the pair's code word
0043bf4f  call 0x43b9f0                ; bnet_message_box (names.tsv): ECX a {code, text} pair
0043bf54  mov  esp,ebp                 ; the frame leaves through EBP whatever EAX holds
0043bf56  pop  ebp
0043bf57  ret
```

Stock bytes: `55 8b ec 83 ec 08 89 4d fc 8d 4d f8 89 45 f8 e8 9c fa ff ff 8b e5 5d c3`
(read from the image on 2026-12-23). The pair layout matches bnet_message_box's documented
argument; the body leaves ECX untouched, so it exits pointing at the dead frame-local.

## Call sites and the documented codes

XrefsTo (2026-12-23) lists nine sites within `bnet_connect_pump` (`FUN_0043c180`,
names.tsv), each shaped `mov eax, code; xor ecx,ecx; call FUN_0043bf40`.
bnet-connect-pump.md documents them: block A forwards "a message-box code — 0x14 + (p3 - 2)
for unsigned p3-2 <= 6, else 0x13" and block B forwards `FUN_0043bf40(0xe)` when the client
+0x68 is live. A null text pointer is therefore the usual call shape.

## The oracle

The oracle hooks bnet_message_box with no stack word (the pair travels in ECX), capturing
the address it receives, the two words stored there and their offset from the entry ESP, and
answering with a chosen value. Fixed cases carry codes across the documented range plus a
null text; random cases follow. Sixteen planted model bugs are caught at the default count
and at `--count 1`: a skipped call, swapped pair words, the pair base one word up, the
saved text dropped, the answer lost, cut to its low byte, replaced by a constant or by
either forwarded word, ECX restored to the old text pointer instead of the frame-local,
ESI/EDI clobbered, companion registers cleared, EBP left down and ESP one word short or
long.