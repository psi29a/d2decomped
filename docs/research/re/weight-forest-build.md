# FUN_0041ef20 — `weight_forest_build`

A four-phase pass over a fixed arena of nodes inside an SLog record block, driven by
weights read out of a static table in `.rdata`. Thiscall with ECX = the record and one
stack word (RET 4) whose low byte picks an entry: `MOVZX EAX, byte [EBP+8]` reads the
byte stored in the argument slot itself, then `IMUL EAX, EAX, 0x102` and
`LEA ECX, [EAX+0x6cf3a0]` land on one of 256 entries of stride 0x102 at 0x6cf3a0,
where the leading 0x100 bytes are weights. Two callers push a value rather than a
pointer: FUN_0041f740 moves a byte through AL at 0x41f77f before the call at 0x41f78b,
and FUN_0041f850 loads a dword from `[EBP+0x14]` at 0x41f854 before the call at
0x41f85b. The record is the block FUN_0041f980 allocates with size 0x3488 and hands to
the initialiser FUN_0041f4a0; the function returns the node it last placed.

## The record block

Size 0x3488, initialised by FUN_0041f4a0: a CRT array constructor at 0x6869fc with
ctor 0x41ee80 and dtor 0x41ee90, the pair of sentinels at +0x3054 (self) and +0x3058,
the bias word at +0x3050 set to 0, the second chain head at +0x3064 and tail at +0x3060
pointing at themselves, the second bias at +0x305c set to 0, the exit flag at +4 set to
1 and the bump counter at +0x3068 set to 0. Between +8 and +0x3050 sits an arena of 515
nodes of stride 0x18, so node k lives at record + 8 + 24k. A node is
`{prev @+0, next @+4, weight index @+8, weight @+0xc, children @+0x10 and @+0x14}`, and
a `next` that reads negative is an encoded direct target: `target = ~next`. The buffer
at +0x306c is 0x408 bytes wide.

| Field   | Name           | Role                                                       |
|---------|----------------|------------------------------------------------------------|
| +0x4    | exit flag      | set to 1 on the returns that leave through the flag store   |
| +0x3050 | bias           | read by phase 0, left at 0 by the initialiser               |
| +0x3054 | slist tail     | the sentinel the drain re-links nodes into                  |
| +0x3058 | slist head     | the free-node source for phases 1 and 2                     |
| +0x305c | bias 2         | read by phase 2                                             |
| +0x3060 | chain tail     | the tail node the appends hang off                          |
| +0x3064 | chain head     | the node the phases insert at the front                     |
| +0x3068 | bump counter   | arena cursor when the slist is dry                          |
| +0x306c | buffer         | 0x408 bytes, zeroed by the memset the function itself calls |

## The disassembly (0x41ef20..0x41f34d)

Phase 0 drains the +0x3064 chain into the +0x3054 sentinel list, unlinking each node
with the record's own idiom and re-inserting it at the tail.

| Address    | Instruction                             | Role                                            |
|------------|-----------------------------------------|-------------------------------------------------|
| 0x41ef30…  | `W = [rec+0x3064]`, `TEST`/`JLE` on W   | the drain runs while the head reads positive     |
| 0x41ef3…   | unlink idiom on W                       | `[target] = prev`, `[prev+4] = next`            |
| 0x41ef5…   | `[W] = [rec+0x3054]`, pv = `[tail+4]`   | the node is spliced behind the sentinel          |
| 0x41ef6…   | `pv >= 0` branch: `bias = [rec+0x3050]` | a positive pv takes the bias word as delta       |
| 0x41ef7…   | `[pv + bias] = W`, `[rec+0x3058] = W`   | the slist head moves to W                        |
| 0x41ef8…   | `W = [rec+0x3064]`                      | next node of the drained chain                   |

The bias fallback in the `pv < 0` arm computes `rec + 0x3054 - *(*(rec+0x3054) + 4)`;
it stays unreachable because the initialiser leaves +0x3050 at 0 and nothing in the
function writes it, so the signed test on the bias takes the other arm on the cases seen here.

Then the buffer is cleared through the wrapper at 0x41d300 with `PUSH 0x408`,
`LEA ESI, [rec+0x306c]`, `PUSH ESI` and `CALL 0x41d300`.

Phase 1 walks the 0x100 weights of the chosen entry and rebuilds the +0x3060/+0x3064
chain in weight order.

| Address    | Instruction                                  | Role                                              |
|------------|----------------------------------------------|---------------------------------------------------|
| 0x41efe…   | `wt = byte [table + i]`, skip when 0         | an empty weight slot is skipped                    |
| 0x41f0…    | `F = [rec+0x3058]`, positive F taken, else the bump counter | node acquisition: `N = rec + 8 + 24*C`, C += 1 |
| 0x41f1…    | unlink N when `[N] != 0`, then append at the tail | `[cur] = N`, `cur += 4`                    |
| 0x41f1…    | `[N+8] = i`, `[N+0xc] = wt`, `[N+0x10] = 0`, `[N+0x14] = 0` | the node fields                    |
| 0x41f2…    | `CMP wt, mx`, `JAE` past the search          | the search runs when wt is below the running max  |
| 0x41f2…    | walk `[rec+0x3064]`, `pos` = first node with `u32([W2+0xc]) >= wt` | the insertion point      |
| 0x41f2…    | unlink N, insert before `pos`, or append when `pos == 0` | the node slides into order        |
| 0x41f2…    | `mx = wt` on the `JAE` arm                   | the running max moves up                          |

Phase 2 handles the two entries at index 0x100 and 0x101, which the first 0x100 bytes
do not cover. Each one takes a node, splices it at the front of the +0x3060 chain with
the encoded-target resolution against +0x305c, clears its two children, stores the node
into the record slot at `rec + 0x306c + i*4`, sets its weight index and its weight of 1,
and hands the node back in EAX.

Phase 3 consumes the front chain and folds each pair of nodes into a fresh one whose
weight is the sum of the two, re-inserting it by the same weight-order search.

| Address    | Instruction                             | Role                                                 |
|------------|-----------------------------------------|------------------------------------------------------|
| 0x41f30…   | `W = [rec+0x3064]`, `TEST`/`JLE`        | a chain that reads non-positive sets the exit flag    |
| 0x41f31…   | `X = [W+4]`, `TEST`/`JLE` on X          | a lone tail node is the live return                   |
| 0x41f31…   | acquire a node, unlink it, append at the tail | the fold node comes from the same pool          |
| 0x41f32…   | `s = [X+0xc] + [W+0xc]`, `[N+0xc] = s`, `[N+0x14] = W` | the sum and its right child        |
| 0x41f32…   | `[W+0x10] = N`, `[X+0x10] = N`          | the two children point at the fold node               |
| 0x41f32…   | `CMP s, mx` unsigned, search and re-insert when below | the same order rule as phase 1         |
| 0x41f33…   | `nxt = [X+4]`, positive nxt becomes the next W, else the return | the walk advances  |

Four exits store the flag or hand back a node: 0x41f32b returns the last phase-2 node
when the chain is empty on entry, 0x41f33b returns the encoded target of a lone tail
node, 0x41f31b returns the freshly folded node, and the plain `RET 4` at the bottom.

## The oracle

`tools/emu/weight_forest_build.py` runs game.exe on a record laid out exactly as
FUN_0041f4a0 leaves it, hooks the memset wrapper at 0x41d300 so the 0x408-byte clear is
modelled, loads the 256 table entries straight out of the game.exe image and compares
the returned nodes with the 0x3488 bytes of the record afterwards. The table is read
rather than synthesised because the fixed cases are picked from its real shape: entry
148 carries no weight, entry 0 has two (indices 0 and 0xff), entry 2 has 98,
entry 44 has 256, entry 128 has 249 and entry 255 has 235. Thirteen fixed cases cover
those shapes plus a flag-0 record and multi-entry sequences, and the remaining random
cases draw between one and two entry selectors with a one-in-five chance of a flag-0
record. Each of the 30 mutants — index scaling, the four phase-level skips, the node
field writes, the unsigned weight comparisons, the re-insertion of the searched nodes,
the child links of the fold, the chain advance and the stride or bump variants — is
caught at the default count and at `--count 1`.