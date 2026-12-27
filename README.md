# FM Speed Tool

*Version française : [README_FR.md](README_FR.md)*

Speedrun tool for Yu-Gi-Oh! Forbidden Memories (US, 15 Card Mod) on ePSXe.
**Everything comes from analysing the image of the ePSXe window: no memory reading, no input sent
to the game, nothing modified in the game or the emulator.** Everything is shown on a single page.

<img src="docs/images/main_en.png" alt="Main window during a duel">

## Running it

- Download the zip of the latest version (GitHub Releases page), unzip it into a folder (for
  example `C:\FMSpeedTool`) and run `FMSpeedTool.exe`. Or run `python fm_speedtool\app.py`.
- **Game: ePSXe, DuckStation or PS2** (top right). The emulator is found by its program (not by its
  window title); with DuckStation only the game picture is read (no menus or bars).
- The game window must stay **visible and not covered**. If it is covered, the status line says so
  and nothing is read; the tool then looks for the game window again every second. **Recaler** starts
  over: window, black bars and framing.
- **Any ePSXe window size works** (tested from 640×480 to 1280×1024): the image is scaled to
  640×512, and black bars around the game (kept aspect ratio) are detected and removed.
- **DuckStation image formats**: Auto (4:3), 5:4, 3:2, 16:10, 16:9 and 2:1 are recognised, windowed or
  full screen, with DuckStation's messages and "Show Settings" text in the corners. With
  "Crop: None", show the title screen or the deck once so the tool adjusts the framing.
- **Windows HDR**: with HDR on, the fast screen copy gives washed-out colours (fusions and equips
  are then missed). The tool sees it and switches to a slower copy that keeps the real colours
  (about 30 images/s instead of 60). Turning HDR off (Win+Alt+B) during runs gives 60 images/s.
- **Automatic framing**: if your ePSXe settings shift, stretch or zoom the picture a little
  (resolution, cropping, video plugin), the deck digits are no longer where they should be. From the
  title screen (NEW GAME / LOAD...) or the game menu (CAMPAIGN / BUILD DECK...), the tool finds the
  logo, the copyright and the hieroglyphs and corrects the picture by itself ("Framing found" in the
  log); the deck screen is used too (ORDER and DECK words, bottom of the list). The setting is kept and
  watched: if it changes, the framing follows. During duels it is also recalibrated on the FIELD box
  and the COM / YOU labels. Until it is done, the status line shows "framing: title screen or deck".
  "Recalibrate" searches again.
- **Framing window** ("Framing..." button): shows the analysed picture with the areas the tool reads.
  In a duel, the green boxes must sit right on the LP digits and the yellow ones on FIELD and
  COM / YOU. If not, correct it with the arrows (left / right, up / down, width, height) and tick
  "Keep my setting" so the tool leaves it alone.

  <img src="docs/images/framing_en.png" alt="Framing window" width="330">

- **LiveSplit with the `FMSpeedTool.asl` script (recommended)**: see
  [LiveSplit: installing the script](#livesplit-installing-the-fmspeedtoolasl-script) just below.
- **LiveSplit over TCP (fallback)**: right click > Control > Start TCP Server, pick "TCP" in
  **Settings...** > LiveSplit tab, then "Connect LiveSplit".
- **LiveSplit One** (web at one.livesplit.org or desktop; works on Linux and Mac too): pick
  "LiveSplit One" in **Settings...** > LiveSplit tab, then in LiveSplit One: Settings > Server Connection >
  Connect, address `ws://localhost:16835` (shown in the status line). Start, splits, reset and
  undo after a save load are sent by the tool. The first time, Chrome and Firefox ask whether
  one.livesplit.org may "access other apps and services on this device": click Allow (in Chrome,
  then click Connect once more). Close the LiveSplit One settings during the run: it refuses
  commands while they are open.
- **Race mode** (**Settings...** > Timer and splits tab): the tool no longer sends any reset or start to LiveSplit; you
  start and reset the timer yourself. Splits stay automatic.

## LiveSplit: installing the FMSpeedTool.asl script

The script is the most reliable link with LiveSplit (Windows). It does not read the game memory:
it only reads what FM Speed Tool publishes (start, splits, reset). FM Speed Tool must therefore
run during the run.

**Setup (once)**

1. Unzip FM Speed Tool: `FMSpeedTool.asl` sits next to `FMSpeedTool.exe`. You can leave it there.
   **Don't rename `FMSpeedTool.exe`**: the script recognises the tool by that name (a
   `FMSpeedTool (1).exe`, made by a second download, is not seen).
2. In LiveSplit, set up your splits (right click > Edit Splits…): one segment per automatic split,
   that is one per campaign win, plus one for the first loss against Heishin if you keep that split.
3. Right click LiveSplit > **Edit Layout…** > **+** button > **Control** > **Scriptable Auto Splitter**.

   <img src="docs/images/asl_1_add.png" alt="Edit Layout > + > Control > Scriptable Auto Splitter" width="520">

4. Still in the layout editor, select the "Scriptable Auto Splitter" line and click **Layout Settings**
   (or double-click it). In the **Scriptable Auto Splitter** tab, click **Browse…** next to
   *Script Path* and pick `FMSpeedTool.asl`.
5. Tick **Start**, **Split** and **Reset**. Below (*Advanced*), choose the splits:
   - *Split on win (campaign)*: on every campaign win (on);
   - *Split on first loss (Heishin 1)*: on the forced loss against Heishin (on);
   - *Split at end of farm (back to menu)*: when leaving Free Duel (off).

   <img src="docs/images/asl_settings.png" alt="Layout Settings > Scriptable Auto Splitter" width="460">

6. **OK**, then right click > **Save Layout**: otherwise the script is gone the next time LiveSplit starts.

   <img src="docs/images/asl_save.png" alt="Save Layout" width="170">

7. In FM Speed Tool, **Settings...** > **LiveSplit** tab: **Script FMSpeedTool.asl** (the default).
8. If you had turned on another autosplitter for Forbidden Memories (*Activate* button in Edit Splits,
   or another Scriptable Auto Splitter in the layout), turn it off or remove it: otherwise every
   split counts twice.

**Checking it works**: start LiveSplit and FM Speed Tool (in any order), then press NEW GAME in the
game: the timer starts. FM Speed Tool's status line shows "LiveSplit: .asl script".

**If nothing happens**
- The timer does not start: check that `FMSpeedTool.exe` was not renamed, that Start is ticked in
  the script and that "Script FMSpeedTool.asl" is chosen in FM Speed Tool's Settings. Race mode
  also stops the automatic start.
- The timer resets in the middle of a race: tick **Race mode** in FM Speed Tool (or untick Reset in
  the script).
- Every win splits twice: another autosplitter is still active (step 8), or FM Speed Tool is open
  twice (since v1.35 the tool warns and offers to close the other copy).
- No split in Free Duel: that is normal, only campaign duels split (unless the All Duelists or
  "Split at end of farm" option is on).
- To see what the script does: the free DebugView tool (Microsoft) shows its messages
  "[FMSpeedTool] connected to FMSpeedTool.exe" or "waiting for FMSpeedTool.exe".

No Windows, or no script possible? Use **LiveSplit One** (see above).

## Playing on PS2 (capture card)

At the top right, pick **Game: PS2**: a list of the open windows appears, with a preview of the
selected one. Pick the window that shows the game, for example an OBS windowed projector of your
capture card source (right click the source > Windowed Projector), then "Use this window" (the tool
restarts). The "Choose..." button changes it later. This window must stay visible and show only
the game, with no overlay on top.

<img src="docs/images/ps2_window_en.png" alt="PS2 window choice" width="560">

**Capture card read directly (Windows):** the cards and cameras come first in that list ("Card: ...").
The tool then reads the card itself, like OBS does, with no window on screen.
- Many cards open in **only one program at a time**. The tool **never blocks OBS** (or Streamlabs,
  XSplit...): it doesn't open the card while OBS is starting, and if OBS starts while the tool holds
  the card, the tool lets it go at once (OBS takes a few seconds to load its sources). It then
  opens the card again only if the card can be shared: Elgato "Multi App" cards (HD60 S, HD60 Pro,
  4K60 Pro, Cam Link Pro...), or maybe other cards with Windows 11's "Let multiple apps use your
  camera" option. The HD60 S+, HD60 X and Cam Link 4K have no Multi App: with OBS open, take the
  image from an OBS projector.
- **Game sound:** pick the card's audio input under "Game sound" (for example "Game Capture HD60
  S+"). A recording device can be heard by several programs at once, so this works next to OBS
  even when the image comes from an OBS projector. Without it, a card read directly has no sound
  and the image alone tells fusion from equip.
- **Automatic framing**: on the title menu (NEW GAME / LOAD...) or on the first duel, the tool
  sets the full framing (width and height) of your capture setup by itself, like for ePSXe
  ("Framing found" in the log). It is kept;
  "Recalibrate" searches again (after changing a setting).
- **Digits**: the PS2 video output draws the digits slightly differently. PS2 digits are built in.
- Tested on A3r1uS's PS2 run (YouTube video): run followed from start to end, framing found on the
  first duel, 60 fps live, exact rank on 18/27 duels (the others one letter off).

## Automatic

Routes window ("..." button next to the route):

<img src="docs/images/routes_en.png" alt="Routes" width="600">

| Feature | Image signal |
|---|---|
| Reset + start | Pressing NEW GAME: the menu buttons slide away on the very next frame (fade to black as a backup). Moving the cursor or pressing LOAD never starts or resets |
| Win split (campaign) | YOU WIN! / WINNER — YOU, split when RESULTS OF DUEL appears |
| First loss split (Heishin 1) | YOU LOSE / WINNER — COM |
| Free Duel | "FREE DUEL / SELECT OPPONENT" screen: no split for those duels |
| Farm | No split ("Split at end of farm" option off by default) |
| Save loaded | SAVE COMPLETE! remembers how many splits are done, the deck read and the star chip total; LOAD COMPLETE! (after a death, for example) brings the run back to that save, deck and star chips included. Option 1 (default): undo in LiveSplit the splits made since the save. Option 2: don't count the splits of the replayed duels |
| Opponent | All 39 opponents: name written on the Free Duel screen (read letter by letter), or portrait of the dialogue just before a campaign duel. Checked on two All Duelists runs (YouTube and Twitch, two players): every duel gets the right opponent |
| All Duelists | Option "All Duelists (DMK + Heishin in Free Duel)" (off by default): the first Free Duel win against Duel Master K and the first one against Heishin (Heishin 1, lost in the campaign) split like campaign wins instead of being farm duels |
| Rank target | Given by the chosen route (next to the target): Any% (A-TEC against Pegasus), All Duelists (A-TEC against every opponent in Free Duel) or your own routes. The "..." button sets the target rank against each opponent, in the campaign and in Free Duel |

### Live duel stats

| Stat | Signal |
|---|---|
| Turns | The YOU panel lights up |
| Cards used / remaining LP | HUD digits |
| Fusions / Equips | Flash then big card; the game sound decides fusion or equip (see below); without sound: ATK/DEF counting up or purple glow = equip, otherwise fusion |
| Pure magic | Big magic card (green frame) played on your turn (fields included) |
| Trap triggered | On the COM turn, the right card of the battle is a trap (magenta frame) |
| Effective attacks | On your turn, the opponent monster in attack position is destroyed |
| Defensive wins | On the COM turn, your monster in defense survives |
| Face-down plays | Card back shown when confirming the card position |

Score (52 + points, clamped to 0..99) and band (S-TEC to S-POW) update live, with advice to reach
the target. The +/- buttons fix a missed detection (marked with *). A history on the page gives the
final rank of every duel of the run (campaign and Free Duel), with its opponent.

Small screen: the "Show" boxes at the bottom of the window hide the panels you don't use (Rank,
Final 6, History, Options). The window shrinks to the panels left, and the choice is kept.

Checked on a full run video: the estimated rank matches the rank shown by the game on all 34 duels
with a readable rank badge (34/34, including the 5 A-TEC duels against Pegasus).

## Game sound (fusion / equip)

Each action has its own sound: a fusion is a wide whoosh then a held low note, an equip ends with a
sharp rising sweep. The image sees that something happens (flash, big card); the sound decides
fusion or equip. Only the sound of the game program is captured (ePSXe, or the PS2 window's
program), not Discord, music or the microphone; the game sound must be on in ePSXe (it can be muted
in your headset). "Sound (fusion / equip)" turns it off; the status line shows "sound OK". Without
sound, or when the sound is not clear, the image decides as before. Tested on three run videos
(ePSXe, a Twitch stream with voice and music, a PS2 run): it fixes the cases where the image alone
was wrong.

## Deck reading

On the deck building screens the tool reads:
- **DECK screen**: position (01..40) and number of each card, deck counter, card under the cursor;
- **CHEST screen**: only **additions** count (a card whose "in deck" number goes up); removals are
  read on the DECK screen only.

The first deck check sets the base: scroll the deck once with R1, as fast as you like; the deck is
complete when every position up to the displayed counter has been read (40, or fewer right after a
removal). After that only additions and removals change it. Multiple copies are counted. The game
does not scroll faster than about 0.15 s per page, even when R1 is pressed faster: checked live on
ePSXe, 40/40 cards at that top speed (the tool analyses 58 to 60 frames/s on this screen), same
result as a slow read.
Types and ATK come from the YGO-FM-FusionCalc database.

**Lock the deck** (Final 6 panel): nothing read on screen changes the deck any more, not even loading a
save. The counters can still be edited by hand, to compare win rates and decide where to farm;
unlocking brings the deck read back (or the save's deck, if you loaded one meanwhile). If you changed your deck in the game meanwhile, scroll its list
once. A new game unlocks it.

## Final 6

<img src="docs/images/final6_en.png" alt="Final 6 window" width="620">

The useful cards are filled from the deck read ("Read the deck automatically" box), or by hand: the
win % against each opponent and for the whole Final 6 is recomputed live, using the formulas of
Exarion's "FM win rate calculator 2.1" spreadsheet. "Dark Hole" is ticked if you start with Dark
Hole instead of Raigeki; extra Raigeki/Dark Hole count as Crush Card (spreadsheet rule).
Equips have one counter per type, several copies allowed (Megamorph has its own box); the
spreadsheet has 6 equip slots, so with more than 6 the best 6 count.
"Show the Final 6 window" (or the "Final 6 window" box of the "Show" line) shows or hides a separate
window that fills itself: the 6 bosses and the Final 6
with their %, then the deck cards as pictures with their count (greyed at 0). Click the Raigeki tile to
switch to Dark Hole. The window can be captured in OBS; its place is kept and it reopens at launch.
Under the button, the "Final 6 chances", "Stars" and "Duel rank" boxes show or hide those parts of
the window; "Deck only" hides all three at once to keep just the deck.
Right click in the window to customize it: layout (horizontal, wide, square, vertical, narrow column,
bosses left), size from 50 to 150 %, parts shown (bosses, current duel rank, rates,
names, summary, cards), hide cards at 0,
dark or green background (made transparent in OBS with the "Chroma Key" filter), always on top,
hide a tile. The card area always keeps the same size: with cards at 0 hidden, the owned cards gather
at the top while the window (and so the OBS source) keeps its size. Drag a card onto another to move it (bosses keep the game's order). These settings are kept.

The current duel rank can have its own window (right click panel, "Current duel rank" > "In its own
window"), to capture alone in OBS: dark or green background (chroma key), size from 50 to 150 %, your own
colours for the rank, the score and the target reached. Closing that window puts the rank back in the
Final 6 window. With the green background, pick a target colour that is not green.
The card pictures are the game's own, and the portraits come from the pre-duel dialogues.

## Tracker lists

**Lists...** (Final 6 panel, or Settings > Features) chooses what the Final 6 window shows.

- **any%** is the default list: the Final 6 tiles, Raigeki / Dark Hole and the bosses. It cannot be
  changed; **Copy** makes a new list with its content.
- Your own lists hold Final 6 tiles (copied from any%), **categories** (a name, the cards to count
  by number, range "1-10, 25", name, or a whole type with an ATK range, e.g. Dragon 0-1599, and a
  card image as icon) and **single cards** (its picture and the number of copies in the deck).
- Each list also says whether the Raigeki / Dark Hole tile and the bosses part (bosses, win rates,
  recap) are shown.
- Pick the list shown in the window, or with a right click in the Final 6 window ("List").

Tiles move or hide like the others. Display only: the Final 6 calculation ignores them. The
pictures of the 722 cards come with the tool.

## Passwords

On the game's PASSWORD screen, the page is replaced by the codes of useful cards you can buy
(cost ≤ 100: Thunders, dragons < 1600 / 1600+, Umi and Mountain, equips, others) with their price
in stars; the normal page comes back when you leave the screen. The "Useful passwords" button shows
it at any time.

## Star chips

The run's star chip total is shown at the top of the duel history and in a tile of the Final 6
window (can be hidden). Each win adds the stars shown on the RESULTS OF DUEL screen (rank D 1,
C 2, B 3, A 4, S 5; estimated rank if it is not read). On the PASSWORD screen, the total shown by
the game wins: purchases are taken off by themselves. A new game resets it to 0, loading a save
goes back to the save's total; + / − to fix it by hand, **Reset** to put it back to 0.

**New run...** (bottom of the window) resets the star chips, the duel history and the deck at once, for
example between two races if NEW GAME was not seen. LiveSplit is not touched.
In **race mode**, resetting the LiveSplit timer by hand does the same (except in the minute after a NEW
GAME the tool saw). In script mode this needs this version's `FMSpeedTool.asl`.

## Language / translation

Pick the language at the bottom of the page ("Langue / Language"); it applies after a restart.
Languages: French, English, Italian, Brazilian Portuguese. Default: the Windows language if it is
in the list, English otherwise.

**Italian and Brazilian Portuguese were translated with an AI and may contain mistakes.**
Corrections are welcome (`it.json` and `pt_BR.json` files, see below).

To add a language:
1. create a `lang` folder next to `FMSpeedTool.exe`;
2. copy `template.json` (or `en.json`) into it as `<code>.json`, e.g. `de.json`;
3. fill `"language"` (displayed name, e.g. "Deutsch") and every value in `"strings"`; keep the
   `{names}` between braces as they are. An empty value stays in French (the source language).
4. restart the tool and pick your language.

Shipped language files are in `fm_speedtool/lang`.

## Settings

The **Settings...** button (bottom right) opens the settings window, in four tabs, each option with a
line explaining it: **Features** (deck tracker, splitter, Final 6 calculations, duel history and star
chips, each one can be turned off), **Timer and splits** (auto reset and start, race mode, splits, what to do when a save
is loaded: undo or don't count the replayed duels), **LiveSplit** (script, TCP or LiveSplit One, split
test) and **General** (game sound, updates, language, useful passwords).
Your settings go to `%APPDATA%\FMSpeedTool`. If the tool crashes, the `crash.log` file in that
folder says why: send it with your report.

## Before, during and after a run

- **Check before the run...** (bottom right): one line per item, green when ready: game window,
  analysed images per second, framing, LiveSplit (with the script, the tool sees that
  `FMSpeedTool.asl` is really loaded), game sound and version.
- **Game image lost**: if the game window is covered, minimized or gone for more than 2 seconds
  during a run, a red banner says so at the top: nothing is read and no split will be sent.
- **Undo last split** (bottom right): undoes the last split in LiveSplit and in the tool (Duel
  Master K or Heishin can then split again in All Duelists). With the script, it needs the
  `FMSpeedTool.asl` of v1.35 or newer.
- **Only one copy**: FM Speed Tool refuses to run twice (two copies would send every split twice)
  and offers to close the other one.
- **Duel times**: the history shows how long each duel took and, for campaign wins, the gap to
  your best time against that opponent (kept from one run to the next).
- **Bug report...**: creates a zip on the Desktop with the journal (`journal.log`), the errors
  (`crash.log`), the settings, the run history and a picture of the framing. Send it with a short
  description of the problem.
- **Updates**: at startup the tool checks GitHub for a newer version (can be turned off in the
  Options). "Install" downloads it, replaces `FMSpeedTool.exe` and the `FMSpeedTool.asl` next to
  it, then restarts.

## Source code

```
pip install -r requirements.txt
python fm_speedtool\app.py      # run
```

## Credits

Rank formula: game rank table (same as hippochan's FMRankCalc). Final 6 win rate: Exarion's
"FM win rate calculator 2.1". Card data: YGO-FM-FusionCalc.

Thanks to Hippochan, Exarion and lukadev for the information they shared.

Thanks to the players who tried the tool and sent feedback: AEtienne, Aifo0s.

License: MIT.
