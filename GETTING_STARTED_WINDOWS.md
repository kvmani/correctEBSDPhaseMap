# Getting started on Windows (no internet needed)

This guide is for you if you have **never used Python** and work on a **Windows 10 or 11
computer without internet** (an intranet or air-gapped PC). Follow it from top to bottom.
Every step is one action. Nothing here needs administrator rights.

**What the tool does:** you open an EBSD map (`.ctf` or `.ang`), draw outlines around areas
whose true phase you know, say which phase each one is, and save a corrected copy of the
file. **Your original file is never changed.**

| You need | Where it comes from |
| --- | --- |
| `EBSD-Phase-Corrector-0.2.0-windows-offline.zip` (about 45 MB) | from your supervisor (USB stick or shared drive) |
| Your EBSD map: a `.ctf` (Oxford) or `.ang` (EDAX/TSL) file | your microscope data |
| A web browser: Microsoft Edge or Google Chrome | already on every Windows PC |

You do **not** need to install Python yourself: the zip contains its own Python and every
package, in the folder `offline`.

---

## Part A. Install (once, about 3 minutes)

1. **Copy** the zip file to the computer, for example to your *Downloads* folder.
2. **Unblock** it: right-click the zip → **Properties** → if there is an **Unblock**
   checkbox at the bottom, tick it → **OK**. (If there is no such checkbox, skip this.)
3. **Extract** it: right-click the zip → **Extract All…** → type `C:\EBSD` as the
   destination → **Extract**.
   - Use a short folder like `C:\EBSD`. If Windows refuses, use your *Documents* folder.
   - Do **not** double-click files while they are still inside the zip.
4. Open the extracted folder `C:\EBSD\EBSD-Phase-Corrector-0.2.0`. It looks like this:

   ![The extracted folder](docs/guide/00_folder.png)

   Windows may hide the endings `.bat` and `.md`: then the files are shown as `1_INSTALL`,
   `2_START_EDITOR` (with a gear icon) and `GETTING_STARTED_WINDOWS`.

5. **Double-click `1_INSTALL.bat`.** A black window opens.
   - If a blue box says **"Windows protected your PC"**: click **More info** → **Run anyway**.
6. **Wait** until the window says **SUCCESS** (usually under a minute), then press any key.

   ![The installation window](docs/guide/12_install_window.png)

If you see **INSTALLATION FAILED** instead, go to [Part D](#part-d-if-you-are-stuck).

---

## Part B. Start the tool (every time you work)

1. **Double-click `2_START_EDITOR.bat`.** A black window opens and, after a few seconds,
   your web browser shows the editor at `http://127.0.0.1:5080/`.
   - If the browser does not open by itself, open Edge or Chrome and type
     `127.0.0.1:5080` in the address bar.
2. **Keep the black window open** while you work. It is the engine of the tool.
   Minimise it if it is in the way. Closing it stops the tool.

   ![The start window](docs/guide/13_start_window.png)

> **Tip:** you can also drag your `.ctf` file onto `2_START_EDITOR.bat`; the editor then
> opens with that map already loaded.

> **Privacy:** "127.0.0.1" means *this computer*. Nothing is sent over the network.

---

## Part C. Correct a phase map, step by step

**Practise first (10 minutes).** Do steps C1 to C9 once with the practice file
`tests\data\real\si_sic_crop.ctf` (inside the extracted folder). It is a real silicon +
silicon-carbide (SiC) map, the same one shown in these pictures. Then do the same with your
own data.

### C1. Open your map

Click **Open map…** and choose your `.ctf` or `.ang` file, or drag the file from File
Explorer into the browser window.

![Open a map](docs/guide/01_start.png)

### C2. Know the screen

![The screen](docs/guide/02_tour.png)

| # | What it is |
| --- | --- |
| 1 | File name, size and step size of the open map |
| 2 | Tools: Select (`V`), Polygon (`P`), Freehand (`L`), Rectangle (`R`), Pan, Fit (`F`) |
| 3 | Background picture: band contrast (IQ), IPF colours, … |
| 4 | Phase colours: Corrected / Measured / Off, and their opacity |
| 5 | Phase table: measured → corrected fraction, and how many points will change |
| 6 | Rule for all points outside your regions |
| 7 | Your regions |
| 8 | Undo / Redo |
| 9 | **Load session**: continue earlier work |
| 10 | **Save session**: save your work |
| 11 | **Export corrected file**: the result |
| 12 | Help and all shortcuts |
| 13 | Hint for the tool you are using |
| 14 | The point under the mouse: position, phase, band contrast |

**Moving around:** scroll the mouse wheel to zoom, hold **Space** and drag to move the map,
press **F** to fit the whole map in the window.

### C3. Look at the problem

Choose **Phase colours: Measured** to see the phases as the microscope indexed them. Where
two phases are confused, the colours are mixed at random inside one grain or particle.
Use the background (band contrast, IPF) and what you know from chemistry (EDS) to decide
what each area really is.

![The measured phases](docs/guide/03_measured.png)

### C4. Draw a region

Press **P** (Polygon tool). Click around the area: **every click is one corner**. Close the
outline by clicking the **first corner** again (or double-click, or press **Enter**).

- **Backspace** removes the last corner. **Esc** cancels the outline.
- Other tools: **L** = Freehand (hold the button and draw), **R** = Rectangle (drag a box).

![Drawing a region](docs/guide/04_draw.png)

### C5. Choose its phase

When the outline closes, a menu asks **which phase is it?** Click the true phase, or press
its number key.

![Choosing the phase](docs/guide/05_phase_menu.png)

### C6. Adjust the outline

Press **V** (Select tool) and click a region. Then:

- drag a **white corner** to move it;
- drag an **edge** to add a new corner there;
- right-click a corner to remove it;
- drag inside the region to move all of it;
- click the region again to change its phase.

Made a mistake? **Ctrl+Z** undoes it (every step, as often as you like). **Ctrl+Y** redoes.

![Adjusting a region](docs/guide/06_adjust.png)

### C7. Set the rule for the rest of the map, and check the numbers

If one phase is the **matrix** (here: Silicon), set **Outside all regions** to that phase.
Then you only need to draw the *other* phase. Leave **"Also give a phase to non-indexed
points"** unticked: points the microscope could not index stay "not indexed".

Check the **phase table** at the top right: the measured → corrected fractions and how many
points will change. Switch **Phase colours** between *Corrected* and *Measured* (key **M**)
to compare.

![Rules and numbers](docs/guide/07_rules.png)

> When regions overlap, the one **higher in the region list** wins. Use the ▲ ▼ buttons to
> change the order.

### C8. Save your work (session)

Click **Save session** (or **Ctrl+S**). Your browser saves a small file
`<map name>.phasefix.json` in your **Downloads** folder. It contains all your regions and
settings. **Save often**, and always before you stop.

- Move the session file next to your map file, so they stay together.
- Want to keep an intermediate state? Rename the file, e.g.
  `mymap_2026-12-09.phasefix.json`.

![Save session](docs/guide/08_save.png)

### C9. Export the corrected map (result)

Click **Export corrected file** (or **Ctrl+E**). Your browser saves
`<map name>_phasecorrected.ctf` (or `.ang`) in **Downloads**. A message tells you how many
points changed, and from which phase to which.

- The corrected file is identical to your original except for the phase of the changed
  points. Open it in your usual EBSD software (AZtec / Channel 5, OIM, MTEX, …).
- Your original file is untouched. You can export again at any time.

![Export](docs/guide/09_export.png)

### C10. Continue another day

Big maps take more than one sitting. Next time:

1. Start the tool (Part B).
2. Open the **same original** map file (not the `_phasecorrected` one).
3. Click **Load session** and choose your latest `.phasefix.json`.
4. Everything is back. Keep working, then **Save session** again.

![Continue another day](docs/guide/10_continue.png)

> The browser also keeps an automatic copy of your work for each map and offers it back
> when you open the same file again. It is a safety net only: the session file is your
> real record.

### C11. Stop

Save the session, close the browser tab, then close the black window.

### Before you call a map finished

- [ ] Every area whose phase you know has a region with the right phase.
- [ ] *Phase colours: Corrected* looks right everywhere; compare with *Measured* (**M**).
- [ ] The phase table numbers make sense.
- [ ] Session saved (**Ctrl+S**) and moved next to the map file.
- [ ] Corrected file exported (**Ctrl+E**) and opened once in your EBSD software.

### Help inside the tool

Press **?** at any time for the help window with every shortcut.

![Help](docs/guide/11_help.png)

---

## Part D. If you are stuck

### Common problems

| What you see | What to do |
| --- | --- |
| "Windows protected your PC" | Click **More info** → **Run anyway**. To avoid it, unblock the zip before extracting (Part A, step 2). |
| "offline\python\python.exe was not found" | You started the file from inside the zip, or extracted only part of it. Extract the **whole** zip (Part A, step 3) and start again from the extracted folder. |
| "The tool is not installed yet" | Double-click `1_INSTALL.bat` first. |
| The black window opens and closes at once | Start it from a Command Prompt (see below), so the message stays visible. |
| "Address already in use" / "error while attempting to bind" (port 5080) | The tool is already running in another black window. Use that one, or close all black windows and start again. |
| The browser shows "This site can't be reached" | The black window is closed or still starting. Start `2_START_EDITOR.bat` and wait 5 seconds, then reload the page (**F5**). |
| "Not a map this tool can read" | The file is not a `.ctf` or `.ang` text export. Export the map again from your EBSD software as `.ctf` (Oxford) or `.ang` (EDAX/TSL). |
| "hexagonal grid" / "only square grids" | The map was measured on a hexagonal grid. Convert it to a square grid in your EBSD software first. |
| "The session was drawn on a … map; this map is …" | You loaded a session made for a different map. Load the session that belongs to this map. |
| My work is gone after closing the browser | Open the same original file: the browser offers your autosaved work back. Otherwise load your latest `.phasefix.json` (Load session). |
| Access denied / blocked by your organisation | Your IT policy blocks programs in this folder. Ask IT to allow `offline\python\python.exe` in the extracted folder. |

**Start from a Command Prompt** (to see a message that disappears too fast): open the
extracted folder in File Explorer, click the address bar, type `cmd` and press **Enter**.
In the black window that opens, type `1_INSTALL.bat` (or `2_START_EDITOR.bat`) and press
**Enter**.

### Ask an AI assistant (ChatGPT, Copilot, …)

The assistant does not know this tool, so tell it the facts. Copy one of the messages
below, replace the part in `<…>`, and paste it in. If the PC has no internet, type the error
text on another device or take a photo of the black window.

**Never upload your EBSD data files or session files to an online AI tool.** Only paste the
error text.

**If the installation fails:**

```
I am a beginner on Windows (no internet on this PC, no admin rights). I extracted the zip
"EBSD-Phase-Corrector-0.2.0-windows-offline.zip" to <C:\EBSD> and double-clicked
1_INSTALL.bat. This batch file runs a bundled Python:
  offline\python\python.exe -m pip install --no-index --find-links offline\wheelhouse -r requirements-lock.txt
It failed. This is the complete text of the window:
<paste all the text of the black window here>
Explain step by step, in simple words, what I should do. I cannot download anything on this PC.
```

**If the editor does not start or the browser shows an error:**

```
I am a beginner on Windows (no internet on this PC). I use a local tool,
"EBSD Phase Corrector", started by double-clicking 2_START_EDITOR.bat. It runs
  offline\python\python.exe -m ebsd_phasefix serve
which starts a small local web server (FastAPI/uvicorn) at http://127.0.0.1:5080/
and opens it in the browser. The problem: <describe what you see>.
The text in the black window is:
<paste the text here>
Explain step by step, in simple words, how to fix it.
```

**If you do not understand a step of this guide:**

```
I am following a guide for a local Windows tool that corrects phase ids in EBSD maps
(.ctf files). I draw polygons on the map in a web page and choose the true phase for each.
I do not understand this step: <paste the step from GETTING_STARTED_WINDOWS.md>.
Explain it more simply, with an example.
```

Still stuck? Send your supervisor: the text of the black window (or a photo), a
screenshot of the browser, and what you clicked just before.

---

## What the tool guarantees

- Your original file is **never changed**; results are always new files.
- In the corrected file, **only the phase** of the points you changed differs. Orientations,
  band contrast and everything else are kept exactly.
- Points that were **not indexed** stay not indexed, unless you tick the option in C7.
- Everything runs **on your computer**; nothing is uploaded.

For everything else (command line, file formats, how it works) see [README.md](README.md).
