# d2d

The game: Diablo II + Lord of Destruction, rebuilt from game.exe (1.14d),
running on your own game files.

## Run it

```sh
build/apps/d2d/d2d --data ~/Workspace/private/diablo2
```

`--data` is the folder holding your MPQs (`d2data.mpq` and friends).
Or use [the launcher](../launcher/README.md), which finds them for you.

## Why it exists

- It's the point of the project: d2d replaces game.exe and plays the
  same, on macOS, Linux and Windows.
- It also joins games hosted by the original game.exe.

## More uses

| You want | Command |
|---|---|
| Join an original game.exe host (your network only) | `d2d --join 192.168.50.68` |
| Skip the intro movies | `--no-video` |
| Bigger window | Esc, Options, D2D Options, Window, Window size, or the launcher's **Game options...** (`scale = 2` in `d2d.cfg`). For one run: `--scale 2` |
| See more of the world on a wide screen | D2D Options, Window, Widescreen, and Widescreen width to fix how wide (`widescreen = 1`, `view_width = 1066`). For one run: `--widescreen`, `--view-width 1066` |
| game.exe's 640x480 game screen: a bigger HUD and panels, as on a phone | Video Options' Resolution in game, the launcher's Resolution, or `resolution = 0` in `d2d.cfg` |
| Upscale filter (default `pixelart`; also in the launcher) | `--toggle scalemode=nearest` (or `linear`) |
| Let the graphics card draw the game (default `software`; also in the launcher). Direct3D 12 and Metal are untested: tell us how they do | `--renderer vulkan`, `direct3d12` or `metal` (or `renderer =` in `d2d.cfg`); `--list-renderers` prints what your computer can use |
| Straight into a new character | `--start-screen charcreate --start-class 1 --start-name Test` (class 0..6: Amazon, Sorceress, Necromancer, Paladin, Barbarian, Druid, Assassin) |
| Don't touch your saves | `--no-save` |
| A txt mod unpacked into the game folder (`data\global\excel\*.txt`), read before the MPQs as game.exe's `-direct -txt` | `--direct --txt` (or `-direct -txt`); without `--txt` each table is read from its `.bin`, as game.exe does |
| Turn a d2d extra on or off | Esc, Options, D2D Options in game, or the launcher's **Game options...** (kept in `d2d.cfg`, `autoloot = 0`). For one run: `--toggle autoloot=off,trans_roof=off,autoparty=off` |
| The look of the original's Glide and Direct3D: coloured light, smooth floors, struck monsters that flash, Perspective (with a graphics card renderer) and Glide's brighter nights. A Contrast or Perspective you've picked in Video Options stays yours | D2D Options, Display, 3D graphics card look (or `--toggle look_3d=on`; without one of them: `look_3d=on,hit_flash=off`) |
| Don't allow the ladder's runewords (Spirit, Insight and the rest), as the original outside a ladder game | D2D Options, Gameplay, Ladder runewords, or the launcher's **Game options...** (`ladder_runewords = 0` in `d2d.cfg`). It counts in games you host. In someone else's game their host decides: an original game.exe host uses up the runes and makes no runeword |
| Don't light up magic items on the ground | `--toggle item_glow=off` |
| See the waypoints you already have lit in a new game, and open them with one click | D2D Options, Display, Keep waypoints lit (or `--toggle lit_waypoints=on`). The one click counts in games you host; in someone else's their host decides |
| Draw the hand into the frame, as game.exe (not the OS cursor) | `--toggle hwcursor=off` |
| Walk with W, A, S, D (they stop firing Swap Weapons, Character and Skill Speed Bar) | D2D Options, Controls, Walk with W A S D (or `--toggle wasd_move=on`) |
| Attack or cast from a mouse's extra buttons | Configure Controls' first two rows, Attack / Use and Right-hand Skill (`--toggle click_keys=off` hides them) |
| Step the game one 40 ms tick a frame, not by the wall (headless) | `--headless --devctl /tmp/d2d.sock --frame-clock stepping` (channel: [docs/control_channel.md](../../docs/control_channel.md); the script must enter a game for World ticks to advance) |
| Cap the frame rate (default: the display's refresh; 60 where no refresh is known) | D2D Options, Picture, Frames a second, or the launcher's **Game options...** (`fps_cap = 60` in `d2d.cfg`). For one run: `--fps-cap 60` |
| More log detail | `--log-level debug` |
| Drive it from a script, no window | `--headless --devctl /tmp/d2d.sock` (verbs: [docs/control_channel.md](../../docs/control_channel.md)) |
| Every switch | `d2d --help` |

In game, Alt+Enter switches window / borderless fullscreen. On the menus,
Ctrl+M turns their music off or on, and d2d remembers it (`menu_music`).

## Gamepad

Any pad SDL knows (Xbox, PlayStation, Switch, Steam Deck) plays with one
layout, by button position. The first pad connected plays. Its buttons are
shown by the names printed on that pad. In the field the face buttons and
shoulders cast the skills put on them; in a panel they click and step.

| Pad | In game | In the menus |
|---|---|---|
| Left stick | Walk, with a panel open too; with the run toggle on, a slight tilt walks and a fuller one runs. In an NPC's or the game menu: steps the choices | Steps the choices |
| Right stick | Aim: turn to the thing to hit or use, without walking; with a panel open, step the choices as the D-pad does; in the wheel, pick. Click: Interact, to talk, pick up or use what's highlighted (in a panel or a store: use the item you're on). Hold it near an enemy: lock on to that one (a gold line and arrow); flick the stick to lock the next one that way, hold again to let go. With LT held, swap weapons | Steps the choices |
| A / B / X / Y, LB / RB | The skill on that button (LT held: the second bank). In a panel A clicks and B backs out; X moves the item to the other page, buys it or marks it to sell; Y compares; the shoulders step the panels or the store's tabs | A clicks, B backs out; the shoulders step the screen's buttons. In character select A plays, X makes a new character, Y deletes the one picked and View converts it, each asking first |
| Right trigger | The main skill (Attack until you assign one): a fresh press also picks up, talks or uses | Left click |
| Left trigger | Held: the second bank, whose skills show small above the first's. With a panel open: to the other side | |
| View (back) | Let go early: the automap. Held: the skill wheel, to assign skills and actions. In a panel: the skill wheel | — |
| Menu (start) | The panel last open, the inventory at first; in a panel, closes it. Held: the game menu (options, save and exit) | Enter |
| D-pad | Belt slots 1–4, with LT held for the mercenary; with a panel open, from box to box: items, slots and the panel's buttons | From button to button; the one it's on lights. In character select, from character to character |
| Left stick click | Walk / run toggle; in a repair vendor's store: repair the item you're on, or hold it to repair everything. Both ask first, with the price. At the stash, hold it to send everything there but the Cube, charms, potions, tomes, scrolls, keys, arrows and quest items. With LT held in the field: chat | |

A name, an address to join and a chat line (LT held and the left
stick's click, or X on the party screen) are typed
on an on-screen keyboard, laid out as the Steam Deck's. The d-pad and A pick a
key; or push either stick: its dot goes over that side's half of the board as far
as the stick is pushed, the key under it lights and that side's trigger types it.
Let go and the dot is back in the middle. X deletes, Y is space, a click of the left stick is Caps,
Start is Enter and B closes it (Y opens it again on a name or an address). LB is
Shift, held or tapped for one letter. While no stick points, LT is Shift and RT
Enter, as on the Deck. Where the system has a keyboard of its own (Steam's in
Game Mode, a phone's), that one opens instead.

Change it in game: Menu, Options, Configure Controls; opened with a pad it
starts on the pad's page, else press Gamepad there. It
keeps every button, left-handed sticks (the right stick walks),
swapped confirm and back (a Nintendo pad's A and B), the dead zone and
how fast a stick held in a menu steps, as `pad_*` lines in `d2d.cfg`. The same screen sets
the keyboard's keys, as game.exe does (kept beside the saves as
`<name>.key` and `default.key`). A `d2d.cfg` from before this layout
(no `pad_skill_buttons = 1`) has its button lines ignored: they were
for the old layout, whose A was Attack / Use.

**D2 Resurrected layout**, a row on the same page, puts the field's buttons
where Diablo II: Resurrected has them: A interacts (LT + A is still a skill),
LB held names every drop, View is the automap and the right stick's click swaps
weapons. LB's two skills go. Skills are assigned from the skill panel, with Y.

**Ground spells** (Blizzard, Meteor, Fire Wall, Hydra, the curses, bone walls,
traps, Volcano, Decoy) are placed: hold the button, move the ring with the right
stick, let go to cast. A tap casts at once at the target it finds itself.

**Comfort rows** on the page, each a step per press:

| Row | Values | `d2d.cfg` |
|---|---|---|
| Text size | Standard, Handheld or TV: larger prompts, drop names and descriptions while a pad plays, each as large as its place allows | `pad_text_size` 0–2 |
| Play with | Automatic: whichever was used last. A click or a key takes the screen from the pad; moving the mouse alone doesn't. Controller: only a pad, while one is in. Mouse: a pad does nothing but answer this page | `pad_input_mode` 0–2 |
| Holds in panels | Hold, or Press twice: every "Hold" on an item screen is two quick presses, and one press acts a moment later | `pad_holds` 0–1 |
| Attack buttons | Hold, or Press to start, stop: a press keeps the skill going and the next ends it, Show Items too. Buffs, auras and Teleport stay as they are | `pad_held_skills` 0–1 |
| Second skill set | Hold, or Press to switch: LT changes the set and it stays. Weapons then swap by the Swap Weapons button only | `pad_second_set` 0–1 |
| Ground spells | Hold to place (Blizzard and its like, Leap, Leap Attack, Whirlwind, Charge), or Hold to repeat, as the other skills do | `pad_ground_spells` 0–1 |
| Aim assist | Standard, Strong (takes foes further off the stick's line, and a placed spell jumps to one from further) or Light (only those near the line; a placed spell stays where it's put) | `pad_aim_assist` 0–2 |
| First-use hints | On: a line at the top the first time a screen opens, once each (`pad_hints_seen`). Off, or Show again | `pad_hints` 0–2 |
| Rumble | Off, Standard, Light or Strong: the pad shakes at a hit that takes a twentieth of your life or more, as your life runs low (under 30%), and when a unique drops | `pad_rumble` 0–3 |

A character's buttons are set up the first time a pad plays it: the
current left-click ability goes to RT and the right-click ability to RB (or
their remapped destinations). Saved
skill hotkeys fill available A/B/X/Y/LB positions, then alternate-bank positions,
in saved order, skipping duplicates and unavailable skills. Existing files and
explicit clears are preserved; a restart never reseeds them. LT holds the
alternate bank; with it held, the right stick's click swaps weapons and the left
stick's opens the chat line. A skill repeats while its button is held and stops
when it's let go, whether or not the left stick still walks.

In the skill panel, highlight a learned skill and press the north button
(Y on Xbox) for **Assign to button**. View held opens the editor from the field.
D-pad left/right selects Skills or Actions; up/down changes pages. The editor is
a stone wheel round the character, the picked slice lit. It shows
actual destination glyphs, current occupants and bank I/II. Hold LT to preview
bank II. Press a destination to assign; the resulting binding is shown and
the editor stays open. View or Start finishes; held buttons cannot cast on exit.
Inventory is available in Actions and through Start's panel menu.

B closes panels; RS uses the item you're on. Tome prompts reflect
charges and availability. Identify waits for an unidentified target; B cancels.
Labels follow remapped bindings.

A controller shows no cursor: what it's on lights. In a game the hand comes
back with a mouse click or a key, not when the mouse moves; with Play with on
Controller, only when no pad is connected. An NPC's lines each have a button by
their place in the list, drawn beside them: X, Y, RB, LB, RT, LT, and B for
Cancel; the D-pad or a stick and A pick one too. On the character screen it
also stops on the attack ratings and defense, for the chance to hit.

On every item screen a frame marks the box you're on and a bar at the bottom
lists what its buttons do there; a ring round a button means hold it:

- **Tap X** moves an item to the open stash or Cube and back, takes a worn item
  off, gives one to the mercenary, buys in a store or marks a carried item to
  sell. **Hold X** drops it, or in a store buys to fill the tome, the keys or
  the belt.
- **Hold A** wears the item: an empty slot first, then the slot whose item
  Compare shows. On a potion it fills the belt. In a store it sells the
  item, or every marked one. On a stat's button it spends all the points,
  after a Yes.
- **Tap RT** on a potion in the bag holds it over the belt: left and right pick
  its place, A or RT puts it there and what was in it goes to the bag, B puts it
  back. **Hold RT** belts it in the first free place.
- **Y** shows the worn item beside the one you're on; again for the
  second ring or hand. **LT** jumps to the other side.
- The mercenary's screen is one of the shoulders' panels, with the bag beside it.

The gold box takes the d-pad (held, it speeds up) and **RB** for all of it.

An icon with an arrow pressing onto a line beside it is a stick's click; arrows
to both sides are a tilt. While a controller plays, the mini-panel's buttons are
hidden, the buttons with no skill show only in the skill wheel, and the foe an attack would go for has a red outline.

A move that can't happen says why (a full page, an item you can't wear yet).

Attack / Use shows its action
and target: a fresh press can use or pick up, while a held attack stays combat.
Loot under a dead enemy requires a fresh press. Auras and self-buffs do not
chase enemies; the active aura stays labelled across banks.

Assignments remain `<name>.padskills` beside the save. Older files with only
one RT skill use it on LT+RT until assigned separately. Item-granted charged
skills stay on the mouse fan. The mouse fan,
keyboard bindings and `.d2s` hotkeys retain their existing behavior.

For the touch prototype, pass `--touch-controls` (or set `touch_controls = 1`).
Android and iOS builds start with it on; `touch_controls = 0` turns it off.
It has a movement area, fixed Attack / Use, four assigned skills, a latching
I/II page switch and belt access on both pages. In Skills, tap a learned skill,
then Assign, then a destination; Done returns. Touch assignments use separate
`<name>.touchskills` files. Tap for the previewed target, or drag an aimed skill
and lift to cast. Drag to Cancel, interrupt the finger, or open a panel to
cancel without casting. Movement and skill fingers are independent. Teleport
shows its landing point; corpse skills preview eligible corpses. Tap a usable
tome to use it; tap stock to buy and hold a sellable carried item to sell.

See [design, sources and the playtest script](../../docs/design/controller-touch.md).
This is a landscape input prototype; physical phone/controller testing remains
necessary before claiming device support.

Settings live in `d2d.cfg`: `~/Library/Preferences/d2d` (macOS),
`~/.config/d2d` (Linux), `Documents\My Games\d2d` (Windows). The log,
`d2d.log`, is in the same folder. So is `ignorelist`, the names you squelched in a game.exe
host's game (`--join`): leave the game, delete a line and join again to hear that player. A d2d LAN game doesn't keep one.

## When it breaks

| You see | Fix |
|---|---|
| Can't find the game data | Pass `--data`, or run the launcher once; it writes `data =` into `d2d.cfg` |
| A wrong `--data` stops it with an error | It doesn't fall back: fix or drop the path |
| Join fails: game.exe tables | `--join` needs your own 1.14d game.exe: `--game-exe`, or `D2_GAME_EXE` |
| Join drops after ~20 s of silence | The host's PC slept or quit; d2d returns to character select on purpose |
| Anything else | Run with `--log-level debug` and read `d2d.log` |

Where d2d differs from game.exe on purpose: `docs/research/re/deviations.md`.

Controller follow-up: D-pad character selection hides the pointer until mouse or
analog movement; A confirms the highlighted character. In Inventory, the remapped Use input (RS by default)
activates an Identify tome/scroll. A or Use confirms an unidentified target;
A otherwise picks up or moves inventory items, including usable tomes. B cancels. Identify items are not controller spell
bindings. A bound Town Portal uses a charged tome carried in inventory directly from the field; opening the Inventory panel is unnecessary. An empty/missing tome or town restriction disables it.

The touch prototype also accepts a single mouse/Pencil-style pointer over its
controls, including drag/release aiming. This does not provide simultaneous
movement and aiming: that requires independent SDL finger events. Sidecar
hardware and OS-specific event delivery remain unverified. Skill and attack
buttons use rounded outlines; the larger rectangular hit regions remain forgiving.

The controller radial excludes generic Kick and Identify scroll/tome entries.
Dragon Talon and other class kick skills remain assignable. Potion labels use
drawn D-pad arrows when mapped to directions, and actual button names when
remapped. Releasing movement stops without planning a new walk to a subtile
centre, preserving facing. Physical touch tests are unavailable; Sidecar is
not a native multitouch validation device.

Controller navigation: with Party, Quests,
Character, Inventory, Mercenary, Skills, Help or the Game Menu open, the configured previous/next
shoulder inputs cycle that order with wraparound. The store's stone tabs along
the top show them all, the open one lit. Held items, Identify, Imbue and gold confirmation block switching with
a visible explanation. In a store the shoulders step its tabs. Offline Party is informational.

Interact with two or more items at your feet opens the loot wheel: the skill
wheel's ring with the items on it, the best first and lit. The aiming stick or the
D-pad's Left / Right chooses, Up / Down turns the page, A picks up and lights the
next one, X takes everything that fits, B or walking off closes it. A taken item's
place stays empty, and an item the bag can't take says No room.

The radial uses D-pad Up/Down for pages, Left/Right for Skills/Actions and the
aiming stick for selection. A separate 30% centre deadzone (or the user's
larger configured deadzone) preserves selection at rest; a small angular
margin stabilizes wedge boundaries. Destinations and Done remain unchanged.
Skill-tree Up/Down prefers a node in the same column across gaps before
moving sideways. Tree opening focuses a skill rather than a tab button.
These are controller UX decisions, not newly traced original-game claims.

First-time setup is stored in `<name>.padskills` with `initialized 1`. Existing
files, including old one-RT layouts and deliberately cleared slots, count as
already initialized and are never reseeded. Touch bindings remain separate.
The skill tree has a clickable close button as well as controller B-to-close.

The untraced permanent Character/Stats shortcut has been removed; the original
HUD art and conditional New Stats notification are retained. Character remains
available through its normal key and mini-panel action. The tree close control
now uses retail class/tab placement, rather than the earlier fixed corner.
