# Controller assignment and touch prototype

UX decisions for issue #144, researched 2026-11-09. These are client-side
controls, not claims that stock game.exe supports touch or these bindings.

## References and what they support

| Game | Source and observed design | Decision here |
|---|---|---|
| Diablo II: Resurrected | Blizzard's [console design article](https://news.blizzard.com/en-us/article/23722094/bringing-the-original-diablo-ii-experience-to-console) describes direct skill buttons, an LT bank of six additional skills, a directional targeting cone, and corpse selection appropriate to the ability. It also discusses the difficulty of choosing one drop among many. | Keep direct buttons and LT. Resolve the displayed Attack/Use action once for its press. A held attack does not become pickup when an enemy dies. Corpse abilities seek eligible corpses, not live enemies. |
| Diablo Immortal | The [original Blizzard announcement](https://investor.activision.com/node/32001/pdf) describes dragging a skill to aim and releasing to use it. Blizzard's [accessibility article](https://news.blizzard.com/en-us/article/23805083/making-a-game-for-everyonediablo-immortals-accessibility-features) documents controller remapping, a free UI cursor, and repositionable mobile skill buttons. | Independent movement and skill fingers; tap or drag/release. Lift on a valid preview casts; OS Cancel or a lift outside the logical viewport aborts. Keep assignment identities independent of controller positions. The prototype has fixed positions; configurable positions remain outside this change. |
| Grim Dawn | First-hand reports on the developer-hosted forum describe enabling extra buttons in [Options > Controller](https://forums.crateentertainment.com/t/on-a-controller-how-do-i-assign-more-skills/114059). The [first-hand skill-panel assignment reports](https://www.reddit.com/r/Grimdawn/comments/1m2mysp/) about its radial are community evidence, not a developer specification of exact current glyphs. | Put a visible Assign action in the skill panel. Show actual configured destinations and their occupants. Do not assume every player uses the default controller layout. |
| Path of Exile 2 | GGG's [0.2.0 patch notes](https://www.pathofexile.com/forum/view-thread/3740562) document per-skill controller targeting, corpse-targeting fixes, panel improvements, and pickup interaction fixes. | Auras/self-casts, enemy attacks, corpse abilities and ground placement have different targeting policies. A generic nearest-enemy policy must not cause buffs to walk. |

The right-hand column is our design inference. Other games are UX references;
Diablo II 1.14d remains the evidence for original gameplay.

## Controller

- Highlight a learned, bindable skill in the skill
  panel. Y (the north-position glyph for your controller) opens **Assign to
  button** with that skill selected. The panel returns when Done is pressed.
- View remains the field shortcut. It opens **Skills**; D-pad left/right
  switches **Skills / Actions**, and up/down changes pages. Inventory is in Actions
  and remains available through Start's panel menu.
- The editor shows bank I/II, actual configured destination glyphs, and their
  occupants. Hold LT to preview/assign bank II. A destination assigns and
  shows its resulting binding; the editor stays open for another assignment.
  View or Start is Done. Destinations are consumed until all buttons release.
- The first time a pad plays a character seeds RT from the current left-click ability, RB from the
  right-click ability, then available A/B/X/Y/LB and alternate destinations from
  eligible saved hotkeys in order. Existing sheets are read without adding
  defaults: a saved Clear remains Clear.
  Legacy files with one RT skill still use it for LT+RT until explicitly set.
- Attack/Use shows its binding, verb and target. Only a fresh press can pick
  up, talk or use. Combat may continue while held. Dedicated Interact remains
  available. Any LT skill chord suppresses tap-to-swap, in either release order.
- B (Back's configured button) closes panels. RS (Interact's configured button)
  uses inventory items. Identify prompts for a valid unidentified item; empty
  books and town-only restrictions are reflected in prompts and dispatch.
  Stock shows Buy, sellable bag items show Hold to sell. Transaction rules stay
  in the existing commands; the vague reported shop issue is not treated as a
  diagnosed economic bug.

## Touch prototype

Enable `--touch-controls` or `touch_controls = 1` in d2d.cfg. Android and iOS
builds start with it on; `touch_controls = 0` turns it off. This is an SDL
input prototype, not an Android/iOS packaging or device-support claim. Coordinates
follow the game's existing logical viewport. Use landscape for this prototype.

- On the field: the stick comes up under the left thumb, wherever it lands. At
  the right are the attack button, four skills round it, and above them the life
  and mana globes, which are the potion buttons. Map and Menu are at the top
  right, with the quest line at the top left. The ring on Menu is the way to the
  next level. The figure of worn-out gear, and the sign for low ammo, stand left
  of Chat; they are only to look at. "Touch field UX" says what each does.
- The classic bottom bar, belt strip and mini menu row are hidden (`--toggle
  touch_classic_hud=on` brings them back) while a finger or a pencil is the last
  device. A real key, a mouse or a gamepad puts them back; the next finger hides
  them again. Nothing here runs or draws while touch isn't the last device.
- Menu opens the bag. The other panels keep their classic placement, with Bag,
  Skills, Stats, Quests and Bind at the top left. Shops and trades use the
  classic inventory.
- Per-character `<name>.touchskills` files are separate from `.padskills`;
  touch positions 1–4 on each page do not borrow controller destinations.
  Both sidecars preserve ordinary skill IDs and never modify `.d2s` hotkeys.
- Tap to use the shown target. Drag from an aimed skill to select a direction
  and range, then lift to cast. Teleport previews the existing engine's room,
  line and nearest-free-subtile constraints. Corpse skills preview usable
  corpses and can change their selection by dragging. Auras and self-casts
  stay on the caster. The active aura is labelled on either page.
- Slide a skill's finger back to where it started to cancel. An OS Cancel or a
  lift outside the logical viewport cancels too. There is no cancel strip. Panels and focus loss invalidate
  pending gestures. Only a valid lift commits a cast, including stationary taps,
  so cancellation spends no mana.
- Movement and skill fingers have separate ownership. Lifting either does not
  commit or release the other. Changing page does not release movement or
  retarget an already-held gesture. Attack pickup needs a fresh press.
- At a vendor, tap a sellable bag item or merchant stock for a sheet (Use / Sell /
  Buy as they apply). Buy/Sell commits on an in-button release by its owning
  finger, with no additional Confirm. Drag stock into the inventory grid to buy,
  or a sellable bag item into the vendor grid to sell. A leftover mouse packet
  does not start click-to-walk. Identify: Use then Confirm on the scroll, tap the
  target item, then Confirm. A miss-tap does not identify.

Charged skills granted by items remain a separate design question: an item ID,
remaining charges and save lifetime must be designed before allowing them into
these assignment files. No new art, dependency, network service or launcher is
needed. The new `touch` devctl verb injects ordinary SDL finger events for tests.

## Original-game evidence reused

These citations are existing research/ports, not newly oracle-verified claims.

| Address | Existing evidence |
|---|---|
| `004625b0` | Click dispatch; `docs/research/re/cursor-units.md`. |
| `00462930` | Held-unit gate preserves pending interactions; `docs/research/re/collision.md`. |
| `00487740` | Item use; existing inventory right-click handler. |
| `004917c0` | Inventory right click; existing inventory handler. |
| `005c9480` | Self-state skills; `docs/research/re/skills.md`, `game::self_cast`. |
| `005ca360` | Teleport; existing do-27 port in `fight/strike.cpp`. |
| `005cf010` | Friendly aura pulses including Might; `docs/research/re/skills.md`. |
| `0063a770` | Usable corpse selection; `Monster::usable_corpse`, `docs/research/re/skills.md`. |
| `0064e7b0` | Free subtile for Teleport; existing do-27 port. |

## Maintainer playtest

1. With a pad, open the skill panel,
   highlight Might, choose Assign, and bind it to RB. Remap RB/LB, repeat, and
   check the destination labels. Assign a second-bank skill with LT. Press
   Done, save, quit and reload. Test an old one-RT file and a deliberately empty A.
2. Hold Might near an enemy: it must toggle once without chasing. Change bank:
   its active aura label must stay visible. Tap LT to swap weapons; try both
   release orders of a quick LT+skill chord and confirm neither swaps weapons.
3. Open Character, Inventory, Skills, Quests and Help; B must close/cancel them.
   Assign Inventory through Actions and verify Start still reaches Inventory.
4. Approach a shrine and a drop: check the displayed verb/target, then press A.
   Kill an enemy while holding A over its drop: keep holding, then release and
   press again. Only the new press should pick up the item.
5. Over both empty and charged identify/portal tomes, check availability text.
   Use Identify, select an invalid item, then a valid unidentified item. Use a
   portal outside town. At a merchant, buy one item and sell it separately.
6. Launch with `--touch-controls --view-width 1066`. Assign Teleport and a corpse
   ability on appropriate characters. Keep a movement finger down while aiming,
   cancelling and switching I/II with other fingers. Cancel by lifting off-screen,
   finger interruption and opening a panel: no cast or mana loss. Lift normally and
   check Teleport's shown landing point or the highlighted corpse.
7. Save/reload touch bindings and confirm controller bindings did not change.
   Check the active aura on both touch pages, belt access and the fixed Attack
   button. Repeat tome use and one purchase/sale with touch.

## Validation record

Local validation: the focused controller/touch checks pass using virtual SDL
pads and injected finger events. A temporary-character probe wrote and reloaded
both actual sidecars, including a legacy one-RT controller file and a deliberately
cleared A. The controller input path activated a real generated shrine after
its room was explored, held Attack across a kill without looting, then picked up
on a fresh press. Touch tests used both tomes and bought and sold separately.
A 1066x600 landscape screenshot was inspected. See the handoff for full presubmit
results and any remaining baseline failures. Native controller hardware and a
physical phone are not present in the automated checks. SDL virtual-controller
and injected-finger tests exercise the game input path; screenshots inspect the
prototype layout. Hardware comfort, OS interruption behavior, safe areas and
on-device scaling remain unverified until tested on devices. The full-suite
baseline already has failures in `test_game` and command-driven waypoint travel
in `smoke_d2d`; report these separately from focused controller/touch results.

## Playtest follow-up: selection, Identify and pointer input

D-pad roster navigation owns A confirmation until actual mouse/analog movement.
This intentionally hides and ignores the stale pointer. Identify items are
excluded from modern skill assignment, including old modern bindings becoming
unavailable without rewriting their files. Inventory Use selects Identify; A or Use confirms the target, and B cancels.
Outside Identify mode, A retains normal inventory pickup/movement even for a
usable Identify tome or scroll. Portal skill destinations use a carried charged tome directly in the field.
Missing/empty tomes and town restrictions disable them. These are UX changes, not
newly traced original-game claims.

The opt-in overlay accepts one mouse/Pencil-style pointer as well as independent
SDL fingers. Pointer input cannot emulate two independent thumbs. Sidecar
compatibility requires checking events on the user's actual macOS/iPadOS pair;
no physical Sidecar verification has been performed. No bridge or dependency
is introduced. Rounded skill/attack outlines reuse the existing renderer.

## Radial and movement follow-up

Generic Kick, Identify, Scroll of Identify and Book of Identify are excluded
from modern assignment. Class kick skills remain. Saved excluded entries
are unavailable without overwriting their saved IDs. A portal binding selects
a carried charged tbk and dispatches UseItem once per press. Inventory need
not be open; this supersedes the earlier panel restriction after playtest.

Simulated clean stick release reproduced a facing change from 13 to 8. The
release sends a fresh Move to the player's exact current position. Previously
that requested a new path, whose subtile-centre step could turn the character.
Exact-position fresh Move now clears movement without replanning. This is a
controller UX correction, not newly traced original behavior (not traced).
The configured deadzone and intentional right-stick aiming remain unchanged.

Belt directions are drawn arrows, independent of font arrow support, while
remapped non-direction buttons retain their actual names. Native touch input
cannot currently be tested; Sidecar does not count as independent-finger
validation. Simulated tests remain useful but do not establish device support.

Controller navigation: the run/walk control shows its actual
remapped stick-click binding and current Run/Walk state. With Party, Quests,
Character, Inventory, Skills or Options open, the configured previous/next
shoulder inputs cycle that order with wraparound. A tab strip shows the current
panel. Held items, Identify, Imbue and gold confirmation block switching with
a visible explanation. In a store the shoulders step its tabs. Offline Party is informational.

The radial uses D-pad Up/Down for pages, Left/Right for Skills/Actions and the
aiming stick for selection. A separate 30% centre deadzone (or the user's
larger configured deadzone) preserves selection at rest; a small angular
margin stabilizes wedge boundaries. Destinations and Done remain unchanged.
Skill-tree Up/Down prefers a node in the same column across gaps before
moving sideways. Tree opening focuses a skill rather than a tab button.
These are controller UX decisions, not newly traced original-game claims.

## One-time controller setup and restored controls

A character without a controller sheet gets one the first time a pad plays
it (the Skill Buttons preset was opt-in until 2026-12-11; it is now the pad's
only layout). RT uses the current eligible left-click ability, RB the
right-click ability. Eligible saved hotkeys fill available A/B/X/Y/LB and then
alternate destinations in saved order, without duplicates. An unbound
destination is left empty. No popularity or build assumptions are used.
Charged item entries are excluded from automatic setup.

The sidecar writes `initialized 1`; an existing sidecar, even an empty or
legacy one without that line, also counts as initialized. Reloads and
deliberate clears do not reseed it. Touch assignments stay
independent. These defaults supersede the earlier fresh-A default.

The open mini-panel shortcut strip is no longer hidden by the controller
tray. The skill tree gains a visible, clickable close control using existing
close-button art, with matching drawing and hit coordinates; B remains
available. These are UI fixes, not newly traced original-game claims.

The untraced permanent Character/Stats shortcut has been removed; the original
HUD art and conditional New Stats notification are retained. Character remains
available through its normal key and mini-panel action. The tree close control
now uses retail class/tab placement, rather than the earlier fixed corner.

## Review follow-up: Identify inventory movement

A retains ordinary inventory pickup/movement, including
empty tomes and usable Identify items. Use (RS by default) starts
Identify; A or Use then confirms a target. This avoids stealing the only pickup
input when a tome can identify another carried item. The existing inventory
right-click dispatch is reused; this is an input UX correction, not a new retail
parity claim. `pad_identify_classic_d2d` and `pad_identify_d2d` drive both presets
through actual controller input with and without unidentified targets.

## Touch field UX

Sizes and places are measured on a Galaxy S24 Ultra: 600 rows, 2.4 of its
drawings' pixels to a row (`input/touch/layout.cpp`). A Switch's 16:9 screen has
the same buttons, about 14% larger than its own drawing asks for. Every control
is measured from the safe area, and a tap between two goes to the nearer. The
layout is checked at 0, 20 and 48px insets and with a camera cut-out.

- **Life.** The globe grows from 1 to 1.5 times as life falls, a bar over the
  hero shows it in the fight, and both sides of the screen are a dark red while it's low. A tap
  drinks the strongest healing potion on the belt's top row, through the existing
  UseBelt command. Hold a globe for the whole belt in a fan. A purple globe is
  there while the belt holds a rejuvenation potion. The mana globe grows the same way
  as mana falls, and only with a mana potion in the belt. Neither flashes.
- **Attack** shows the weapon in hand, as large as the button holds it, while it has the plain attack.
- **Get, Use and Talk** are one button, with the name of what it would take above it. A
  chest, a door, a shrine and a waypoint have signs of their own on it, and so has speech;
  the rest has the controller's hand.
- **Names and chat** sit beside Map: one shows or hides the names of what lies about
  (the button's own target keeps its name), the other opens a chat line at the top, which goes as it's sent, or with a tap
  beside it.
- **The weapon button** shows the spare set's weapon and swaps to it.
- **Fading.** Each control fades by its own need: Map and Menu in a fight, the
  mana globe when it's full.
- **Colours** are written as they're to be seen: the painter takes the display's
  brightness out of them first (`touch_paint.cpp`). The game's art isn't touched.

A tap on the world acts on what it lands on, as the mouse's click does: attack a
foe with the big button's skill (a plain attack when that one takes no target),
pick up, talk, use, open or enter, else walk there. A unit counts within 38
logical pixels of its drawn body, half a fingertip on a phone, and a foe wins
over a thing nearly as near (`input/touch/tap.hpp`). A mark shows where the tap
landed, gold or red for an attack. The foe the big button goes at, or the held
skill's, has a broad red outline (a pad's is thin), and items near the hero are
named.

## The flick

Each skill button holds two skills: its first, in blue, and its second, in gold.
A tap or a drag uses the first. A quick flick toward the attack button takes the second, with a
short click, and the same finger goes on dragging to aim it. A thumb that rests or
goes slowly aims the first, so aiming never turns into a flick. The flick is timed
by when the finger moved, not by the frame that saw it, and must still be quick at
the end, so a slow frame doesn't make one of a slide. Taps and
holds are timed the same way: a slow frame makes no hold of a touch, and loses no tap.

II is there until the flick has worked a few times: tap it for one cast,
double-tap to keep the second skills up, or press it and slide onto a skill. Then
the game asks whether to take II away. **Layout**, under More, has the same choice. The rules are plain and tested
without a game (`input/touch/flick.hpp`, `test_touch_flick`).

## The pages

Menu opens a stone panel over the right half; the game goes on at the left, with
the stick and the life globe. Its tabs go down the right edge, where the thumb is:
**Bag**, **Skills**, **Stats**, **More**, and **Close** under them, 13 mm wide and
13.7 mm high each with a sign. More leads to the quests, map, party,
mercenary, Assign Skills, Layout, the options, help, and Save and Exit, which
asks first. The figures are signs of d2d's own after the controller's icons, since
the game's small ones turn ragged at a thumb's size (`input/touch/sign.hpp`). Menu opens the page last used. Close or a tap on the
game shuts it. Beside a page the stick still walks, what lies near is still named, and
Get, Use or Talk stands by the stick (`session/touch_use.cpp`). Every button does its work when it's let go, and none if the finger
has slid off it (`touch::ButtonPress`).

One look throughout (`session/touch_stone.cpp`, `touch_paint.cpp`):

- What you press is a carved stone button with jewelled corners: the game's wide button, its
  corners kept, its rim drawn out, and the panel's marble within in the button's own shades. The chosen one has a gold
  line and gold letters, the main answer gold letters; one that can't be used is dim.
- What you read, titles too, is on a near-black bar with a thin gold line.
- What holds an item is a place lit from its middle.
- What's there in the fight is a round button in one edge (`session/touch_round.cpp`): the menu
  button's stone with a bronze lip, worked out at four times the size so no step shows. Signs and
  skills are in worked silver. In hand the edge lights and glows, blue on a tap, gold on a flick;
  what can't be used is dark red in a dim edge.
  Every other button lights and glows gold while it's pressed.
  An aura that's on has a fainter gold glow all the time, round a plain edge,
  and a pale one while the second skills are up. II is lit only while it's kept on:
  for one skill, just the skills are.
- The stick's ring is the stamina left. It empties from both ends to its top, where the game's
  runner is lit while running is on and red under a quarter; walking, both are faint. It only
  shows the game's own state: a second tap on the stick, a key or the setting all turn it on.
- The game has two speeds, so with running on a slight push walks and a clear one runs. The
  way is as fine as the thumb's: the hero is sent 14 to 17 subtiles along it
  (`input/touch/walk_goal.hpp`), within the 18 where the game looks for a way round things. Where that
  would stop the hero or turn them back, they go on along the wall, the way nearest the thumb's; pushed
  straight into it they stand still. While the thumb keeps its way they don't turn back, so they never
  shake between two ways round. The stick
  comes along with a thumb that goes past its ring. The map, item names, skills and potions don't stop a walk.
- What does more when it's held has broken marks round it, which fill with gold from the top
  (`session/touch_hold.cpp`): Get takes everything near, an item in the bag is put on, sent to the belt or sold.
- The aim line shows only until there's an enemy: then the enemy's own red outline is all.
- Gold is chosen or on a flick, blue on a tap, red only for losing something.

The places are one drawing, 3120 x 1440 (`input/touch/pages.cpp`), made smaller
where the screen is. The stone is the game's own art, cut and scaled at run time
(`session/touch_stone.cpp`): the quest log's marble, the panel border's carving, the
menu buttons, the inventory's squares. The skill tree is the game's own, at its size.
Where there's no room for the thumbs' panels the game's own stand: an item let go on a
slot, tick or offer there is that panel's own click, and one let go beside them stays in the hand: only the game itself takes a drop
(`ClientSession::touch_panel_takes`). The item panel's instructions go under it, clear
of the frame.

- **Waypoint**: the acts, and a button for each place. One tap travels.
- **Hiring**: each mercenary with level, life, defence, skill and cost. A tap asks first.
- **Party**: a row for each player with Invite, Accept or Leave, Loot, and
  Hostile, which asks first; the list slides under a finger. Its own chat line is below, and stays.
- **Mercenary**: its gear over your bag. Drag across, or double-tap to give; a tap on
  its values shows the rest of them. **Heal** gives it the belt's best healing potion.
  In the fight a tap on its portrait opens this page, and a hold gives the potion.
- **Shop**: at the left with the bag at the right, or on a narrow screen one at a time
  (`touch::shop_layout`). A tap shows the price with **Buy**, and **Fill up** where the
  game fills by the stack; a drag across buys or sells. **Sell** marks pieces and
  asks once. **Repair All** asks with its price, and so does the sale of a set, unique,
  rune or the like. Nothing can be dropped on the ground there.
- **Help**, on More, is the game's own screen.

An NPC's menu is a window of stone buttons. What they say is a page of large words over
the game; longer than the page, it goes up at the voice's pace. A tap skips it.

## Skills on buttons

A list over the game, from the Skills page, More, or a tap on an empty button
(`input/touch/skill_list.hpp`, `session/touch_list.cpp`). The skills are one row along the
foot of the screen; the buttons spread for as long as it's open, each with its own second place beside it,
every pair the same way from Attack as in the fight. The stick
isn't shown, but comes up under a thumb put down just above the row, at the left, and goes as it's lifted. What starts on the row, or on the screen's edge beside
and under it, is the row's and never the stick's; a stick touch never takes a skill.

- Sideways slides the row; up, a rest, or past its end to the buttons takes the skill along (`input/touch/strip.hpp`).
- Where it would land is shown before it's let go: that place grows with the skill in it, a
  line leads there from the finger, and a bar says which it is, **Tap** or **Flick**, and
  what it replaces.
- A skill on a button drags to another, and the two change places. Dragged off them all it's
  off: the bar says **Let go to remove**. Attack goes back to the plain attack.
- **Undo** takes the last change back for five seconds. Tapping a skill, then a place, does
  the same as a drag.
- It works in a fight. Blows taken while it's open put a bright red frame all round
  the screen, over the hero's life. It fades two seconds after the last; low life is darker, at the
  two sides only, and stays. With both, the frame keeps to the top and foot. Nothing closes, and
  a drag goes on.
- An empty button is a dashed ring in the fight; holding or dragging it does nothing.
- A skill that wouldn't go is in the game's red, on both of its places, by the status the
  game's own buttons ask (`touch_skill_refused`); so is a town portal with no scrolls or in
  town. Over the hero its name shows while it's aimed and for half a second after, or why it
  wouldn't go. While the press that cast it is held, its
  own cooldown isn't told. A tap's skill is white on a plain plate, a flick's gold with its picture. The plain attack shows nothing.

A button the player has moved to where the row, its words or another button is stands in the
nearest free place while the list is open, and goes back as it closes. `kListPlace` puts the row along the top or the bottom. With 1.5 mm of error either way, 98%
of 3,600 simulated drops land on the place meant: 99% and more on the large ones, 96% on
the small ones.

## The bag

What's worn is where the body has it: the weapon at the left, the shield at the right, the
helmet, armour and belt between them. Under it the belt's potions, **Fill** and the gold, then
the squares. The sets are I and II, as the game's inventory has them, over both hands: the lit
number is in hand, and a tap on the other swaps.

- Tap an item for its card: what it is, and how it differs from what's worn in
  its place. With two rings on, tap the other to compare with that one.
- Double-tap to wear, drink, use or take off. Or drag it: to a place, the belt,
  the stash or the cube. Let go on a slot that won't take it, it goes back.
- Drag it onto the game to drop it. A set, unique, rune or the like is asked
  about, and **Pick up** takes it back for five seconds.
- Drag onto the other number to put a weapon in that set. The hero swaps, puts it on, and
  swaps back: the game's own commands, one at a time.
- **Fill** tops the belt up from the bag, with any size of a column's own kind.
- Tap the gold for an amount to drop, or to put in the stash. Half and All are of
  the purse it comes from.
- The stash and the cube open in a panel of their own beside it, with squares a
  finger can hit. **Stash All** sends what needn't stay in the bag. Where that panel covers the hero, the first hit closes it.
- Imbue, Add Sockets, Personalize and the staff's orifice have a window beside the bag
  (`session/touch_work.cpp`). Drag an item in, double-tap it, hold it, or tap **Place** on its card; those it
  won't take are dark. **Cancel**, Back or a tap on the game puts the item back where it was, and shuts both.

## Points and places

On the Skills and Stats pages, + and - plan points and nothing is spent until
**Apply** (`skills/point_plan.hpp`). Stats shows what each value would become.
Leaving with points planned asks about them, unless a foe is near; then they're
asked about back on the field.

A skill's words are a quarter larger than the game's, or more where all of them fit, and
slide under a finger where they don't.

**Layout**, under More, lets every field control be dragged. One
that would land on another, on the hero or under Layout's own window springs back, and one an older layout
left under it goes back to its standard place as Layout opens, or the nearest free one. **Smaller** and **Larger** change the one last
touched, from 0.8 to 1.4 of its size, and **Default** undoes both. A dashed plus sign stands where
a skill button can be added (`touch::free_places`): up to four, each with a flick skill as the
first four have, none over the hero. **Remove** takes an added one away with its skills, and
**Undo** goes back a step at a time. Places, sizes, the second skills' setting and
the flick's lessons are kept in `touch.settings`, beside the characters.

Where the pages don't fit, NPC menus use a bottom sheet (`layout_npc_menu_touch`). Skill assignment
highlights the four field slots in gold and draws bound icons on those
rings. Bind Done (the Bind chip, relabelled Done, and the existing top-right
Done) is hit-tested before the wheel swallows input. While binding, I/II
still swaps skill set 1 vs 2.

## What the phone lets you feel

A phone shakes when a controller would, as hard and as long (`pad::Rumbler`), while touch was
used last. Fingers have three more signs of their own (`input/touch/feel.hpp`): a tick for a
button or a new target, a click for something that took hold (a flick, an item or a skill
picked up or put down), two for something refused. `input/touch/buzz.cpp` asks Android as a
game does: a vibration without a purpose counts as touch feedback, which many phones have off.
The controller's Rumble setting scales or silences all of it.

## The menus

While a finger was used last, the title screen and Other Multiplayer have the same buttons in
the same order, 10 mm high on the touch pages' stone (`title_ui`). The other menus outside a game
keep their old picture, with their own buttons moved and enlarged
(`frontend/finger_menus.cpp`, places in `input/touch/menus.cpp`); a mouse, a key or a pad brings the
old places back:

- Choosing a character: the old screen as wide as this one (`frontend/wide_select.cpp`), its plain
  parts repeated and its carved ones at their own size. Under the window are its stone buttons,
  15 mm high, with two between Delete and OK. A tap chooses, two play, a slide scrolls.
- A new character: the name, both ticks, Exit and OK stand along the top once a hero is chosen, and a
  tap on the name opens the phone's keyboard. Its Done only puts it away. An address to join is typed in
  the same place. Android says how high its keyboard is (`touch::keyboard_covers`); a very high one presses the row together.
- Chat goes in a line at the top, from the Party page too.
- TCP/IP, the cinematics, the credits and the ending have the same stone buttons, Exit at the top left.

In the game, Options has the game's own words on lines a finger high over a darkened view
(`GameMenu::by_touch`). A tap anywhere on a line switches it, and a slider's drag may begin
anywhere on its own.

### A trade

Another player's question is a window with two large buttons, and the game goes on under it; your own
asking is a smaller one, low between the thumbs, with Cancel (`session/touch_barter.cpp`). In the trade
your offer is over your bag and theirs beside it, all in squares of one size. An item is offered by a
drag up, a hold, a double tap or its card. Your gold opens the gold window, and the line under their
offer turns green when they accept. As with a mouse, only Cancel brings an offered item back, and a worn
item is taken off first. The other pages wait, and nothing can be dropped. Back shuts the gold window
before the trade. Where things are is `input/touch/barter.cpp` alone.

A tap on another player asks them, in town only, so that no tap in a fight can. It has to land on them,
and anything else within a fingertip comes first.

### Help

Over the darkened game and its real buttons, each has its name (`session/touch_help.cpp`). The names
find their own places (`input/touch/help.cpp`): clear of every control, near their own, with a line to it
wherever the player has moved it. Skill buttons the player has added are joined by lines to the nearest
one. The letters are larger than the game's where every name still finds a good place. The stick's
ring is named as the stamina where the screen is wide enough. Aim and Skills point at whichever skill button a line reaches without crossing another. Only
Close, or Back, shuts it.

### Configure Controls

Three tabs, opening on the one used last (`session/touch_controls.cpp`, places in
`input/touch/controls.cpp`). Touch leads to Layout, Assign Skills and Help. Controller and Keyboard are
the same lists as with a mouse, five lines at a time: a tap on a box asks for a key or a button, with
Clear and Cancel; a setting changes at once. The key may come from a keyboard or a controller while the
large panel stays. A mouse or a controller moving over the list brings the usual panel back. As
there, only Accept keeps the changes.

## Held combat and teleport previews

Touch skill taps still cast on release. Repeatable attacks and spells begin
repeating after a 300ms hold, retaining an eligible target and acquiring another
in the same direction when it disappears. A finger that has dragged or flicked is
aiming, however long it rests, and casts once as it lifts; one that drags after
the repeat has begun steers it. A blow is the exception: it has no spot to choose, so
aimed at a foe for 150 ms it walks up and strikes until the lift (`SkillHold::engage`),
and such a drag reaches 9 tiles, as far as its line does. While it's dragged the thumb
picks: a foe nearer its way takes over, and pointed at none the blow lets go. It
aims from the drag's middle to the thumb, as a stick does, and the middle comes along past
12 mm; a straight swipe from a rest that ends nearer in or further out points its own way
(`SkillDrag::point`), so turning round is a short swipe. A button with no skill aims at
nothing. Releasing a hold does not
add another cast, and ends the attack: a finger's skill at a foe goes out marked as a
controller's (`UseSkill::pad`), so the stick's walk isn't taken for its button. The hero steps
off as the swing under way ends, and that swing keeps its blow (`touch_walk`). A tap or a flick
with the stick over gets 400 ms to step up to a foe within 2 tiles, then the stick has it
(`touch_strike`). Once dead, the fight's buttons go, and a second later **Continue** comes up,
away from where the thumbs rest; nothing else goes on (`touch::DeathTap`). Auras, buffs, summons, corpse/ally/pet skills, trap placement,
and Teleport remain release actions rather than repeated casts. Radial casts
resolve at the caster instead of selecting an enemy.

Repetition uses local animation/cooldown readiness, or rate-limited retries for
a remote host. Existing commands and server eligibility/mana checks remain
authoritative. Untargeted casts use the existing stand-still command flag.
A panel, focus loss, character change or input handoff drops touch ownership;
ending a held melee chase also cancels its queued approach.

Teleport shows a gold destination ring or a red invalid-destination cross.
Its preview reuses the current room, warp-spot and line-of-sight validation.
A dragged release must still resolve to the valid destination last displayed;
otherwise it cancels, rather than jumping to an unseen replacement. A quick
un-dragged touch tap retains the existing release behavior.

In the opt-in skill-button controller preset, the primary controller also
previews Teleport while its assigned button is held and commits on release.
The aiming stick's deadzone-adjusted magnitude controls preview distance.
Panels, focus loss, input handoff and controller removal clear its preview.
Other local seats retain their existing immediate controller dispatch.
Markers draw on the world framebuffer, including widescreen, independently of
whether the compact touch HUD is enabled. These are input UX choices, not
claims of original-game touch/controller parity.

Re-check with `test_touch_holds`, `test_teleport_aim`, `test_touch_input`,
`test_gamepad` and the existing `touch_controls_d2d` / `touch_corpse_d2d`
SDL scenarios (the latter need local game data). Physical-device readability
and remote-host timing still need play testing.

## Touch HUD and binding navigation

Menu controls use distinct pictograms with their text captions, including a
curved Back arrow and a More glyph. Their existing hit boxes and gameplay
commands are retained.

The touch binding wheel has explicit 64-unit Prev/Next buttons and a page
counter. Pages wrap, including a short final page; changing pages retains the
destination button and cancels the previous finger's selection. A cancelled
gesture cannot save an assignment. Taps must hit a displayed icon; dragging
from the hub can select a wedge. The controller wheel keeps its existing
sliding-window behavior. This is touch UI work, not traced retail behavior.

## Circular skill artwork

Touch skill and Attack icons scale to their circular controls while retaining
artwork proportions. Palette index zero remains transparent, and clipping stays
inside the visible ring so enlarged artwork does not cover the rim. Wheel icons
and gameplay hit boxes are unchanged. This is a rendering adjustment; physical
readability still needs a device check.


## Loot choice and vendor gestures

A dedicated pickup action with multiple nearby eligible items opens a snapshot
of their IDs and labels, the best first. By touch, holding Get opens them round the button
(`input/touch/loot_wheel.hpp`): slide to one and let go, or let go first and tap. The middle
takes all; once a tap took one, it takes the best one left that fits instead, since a second
tap on Get means one more. The last place of eight turns to the rest, and a tap beside it closes it. The primary controller uses a paged flick radial: release
the aiming stick to neutral to select, D-pad left/right changes page, and Back
cancels. Closing consumes held controller controls until neutral so they cannot
cast or walk through the dismissed chooser. It waits for neutral after opening; changing page disarms an active
flick. A single eligible item keeps direct pickup. The chosen ID must still
exist within pickup reach and the facing cone when committed. The chooser
blocks movement/casting and closes on focus loss, panel changes or input
handoff. Other local controller seats keep direct pickup.

Vendor sheets and drags retain the vendor, tab, gamble mode and stock item ID.
They resolve that ID again before sending the existing buy command. This uses
the existing stock identity support; this input change adds no command fields
or transaction rules. Removing stock or switching context cancels the gesture
instead of selecting the item that moved into its old list position.

A vendor drag highlights its destination grid. Releasing there asks the normal
trade operation, which retains host validation, pricing and item placement.
Releasing elsewhere, cancelling, changing panels, losing focus or handing off
input does not trade. Stock drags do not pick stock up onto the cursor. Bag drags retain normal
cursor placement within inventory and sell when released onto the vendor grid.
An outside release or cancellation leaves a held bag item available for
placement, without emitting a ground drop. Buy/Sell buttons commit only on the owning finger's release
inside the same button; leaving it disarms the press. Use, Fill and Identify
retain their confirmation flows.

Re-check with `test_loot_chooser`, `test_loot_radial`, `test_touch_vendor`,
`test_touch_input`, `test_gamepad`, `test_protocol`, `test_store_buy` and
`test_store_fill`. The `touch_controls_d2d` scenario additionally exercises buying
on release, a cancelled drag, drag buying, selling and panel cancellation;
it needs local game data. These are optional input UX choices, not claims of
original-game touch/controller parity. Device play testing remains required.

## Touch completion batch

- Inventory, Skills and Stats chips toggle their panels on a second tap.
  Back has a circular target and pictogram; the contextual interaction chip
  uses a hand or dialogue bubble. Vendor screens hide the left chip block
  and its hit targets so they cannot intercept stock interactions.
- The touch binding picker includes the controller action shortcuts and Clear,
  with explicit Previous/Next paging. Touch assignments are independent of the
  controller wheel. Saving succeeds before the active sheet changes; failed
  writes preserve the previous binding and show a rejection. A portal binding
  prefers a charged inventory tome, then a loose inventory scroll.
- Accepted menu, page, binding, map, belt, run and Back actions reuse the native
  menu click sound only for touch. Repeated clicks for the same destination are
  throttled; casts and movement do not produce these menu clicks.
- Hold Get to show ordinary ground labels and open the existing multi-item list.
  A tap on Get picks up the item it marks, also with several near. The list is a
  stone window at the left, over the stick, with rows for a thumb; a tap beside
  it closes it.
- Two quick taps on a scroll of Town Portal or Identify in the bag read it; in
  town, or with nothing to identify, the scroll goes to the belt.
  Item IDs and pickup reach are rechecked by the existing chooser and host rules.
- Timed self buffs and shrine effects appear in a paged list beside the quest
  card. Hold an entry for its name, description and remaining time. With the
  host's `--toggle dismiss_effects=on` (off by default), double tap an eligible
  effect, then release the confirming finger inside Confirm to remove it.
  Replaced or expired instances, curses and non-allowlisted effects cannot be
  dismissed. Changing level, character, input device or panel cancels the modal.
  Co-op partners retain their own input. This protocol extension applies to
  native d2d LAN only; D2GS does not implement effect dismissal.

These are optional d2d input/UI decisions, not original-game parity claims.
The iOS port and engine movement-skill changes are outside this batch.

## Optional directed combat

The host may enable `--toggle direct_casts=on` (off by default). Touch and both
controller layouts then explicitly mark their skill commands for direct input.
A ground-aimed Charge runs to the point or a wall; Leap Attack lands at an
unblocked aimed point. Built melee skills may swing in place without a unit,
retaining mana and readiness checks. Accepted location casts discard an old
approach, and caster-centered missile skills retain facing.

Mouse and keyboard commands, including Shift-click, do not carry this flag and
keep the existing retail behavior even while the host enables the option.
The host flag is checked separately for every command, so another player's
controller does not change a mouse player's commands. These are optional d2d
input rules, not new game.exe parity claims.

Native LAN protocol 16 carries the direct-input intent; older peers are refused
by the version handshake. A game.exe/D2GS host receives only its usual packets
and does not implement this d2d-only policy. Re-check with `test_direct_cast`,
`test_protocol` and `test_stand_attack`; device and live LAN play testing remain
necessary.
