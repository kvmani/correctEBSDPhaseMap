// End-to-end journey through the editor in Chromium (Playwright).
// Usage: node tests/browser/e2e.cjs <base-url> <output-dir> <reference-image> [<map.ang>]
// Writes exported/saved files into <output-dir> and prints a JSON summary; exits 1 on failure.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const [base, outDir, refImage, angFile] = process.argv.slice(2);
const results = [];
let failed = 0;

function check(name, cond, detail = "") {
  results.push({ name, ok: !!cond, detail: cond ? "" : String(detail) });
  if (!cond) failed++;
}

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 860 }, acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("dialog", (d) => d.accept());

  const S = () => page.evaluate(() => JSON.parse(JSON.stringify(window.__phasefix.state.session)));
  const regions = async () => (await S()).regions;
  const changed = () => page.evaluate(() => {
    const { measured, corrected } = window.__phasefix.state;
    let n = 0;
    for (let i = 0; i < measured.length; i++) if (measured[i] !== corrected[i]) n++;
    return n;
  });
  let box, view;
  const refreshView = async () => {
    box = await page.locator("canvas.viewer-canvas").boundingBox();
    view = await page.evaluate(() => { const v = window.__phasefix.viewer; return { s: v.scale, ox: v.ox, oy: v.oy }; });
  };
  const at = (x, y) => [box.x + view.ox + x * view.s, box.y + view.oy + y * view.s];
  const click = async (x, y, opts) => { await page.mouse.click(...at(x, y), opts); await page.waitForTimeout(40); };
  const drag = async (from, to, steps = 8) => {
    await page.mouse.move(...at(...from));
    await page.mouse.down();
    await page.mouse.move(...at(...to), { steps });
    await page.mouse.up();
    await page.waitForTimeout(60);
  };
  const pickerVisible = () => page.locator("#picker").isVisible();

  await page.goto(base);
  await page.waitForFunction(() => window.__phasefix && window.__phasefix.state.corrected);
  await page.waitForTimeout(300);
  await refreshView();
  check("map loads", (await page.textContent("#file-name")).includes("240 × 180"));
  check("starts with no regions", (await regions()).length === 0);

  // --- polygon tool, picker by mouse
  await page.keyboard.press("p");
  for (const [x, y] of [[20, 20], [100, 25], [110, 90], [30, 100]]) await click(x, y);
  await click(20, 20); // click first corner closes
  check("picker opens after closing a polygon", await pickerVisible());
  await page.locator("#picker button", { hasText: "Cu-rich FCC" }).click();
  let r = await regions();
  check("polygon region created", r.length === 1 && r[0].points.length === 4, JSON.stringify(r));
  check("phase assigned from picker", r[0].phase === 2, r[0].phase);
  check("picker closes after choosing", !(await pickerVisible()));
  const changedAfterPoly = await changed();
  check("corrected map changes", changedAfterPoly > 1000, changedAfterPoly);

  // --- undo / redo
  await page.keyboard.press("Control+z");
  check("undo reverts phase", (await regions())[0].phase === null);
  await page.keyboard.press("Control+z");
  check("undo removes region", (await regions()).length === 0);
  check("nothing changes with no regions", (await changed()) === 0);
  await page.keyboard.press("Control+y");
  await page.keyboard.press("Control+Shift+z");
  r = await regions();
  check("redo restores region and phase", r.length === 1 && r[0].phase === 2);
  check("redo restores corrected map", (await changed()) === changedAfterPoly);

  // --- select tool: drag vertex
  await page.keyboard.press("v");
  await click(60, 60); // inside: selects and opens picker
  check("click inside region opens picker", await pickerVisible());
  await page.keyboard.press("Escape");
  check("Esc closes picker", !(await pickerVisible()));
  await drag([110, 90], [130, 110]);
  r = await regions();
  check("vertex drag moves corner", Math.abs(r[0].points[2][0] - 130) < 0.6 && Math.abs(r[0].points[2][1] - 110) < 0.6, JSON.stringify(r[0].points));
  await page.keyboard.press("Control+z");
  r = await regions();
  check("undo vertex drag", r[0].points[2][0] === 110 && r[0].points[2][1] === 90, JSON.stringify(r[0].points));

  // --- drag edge adds a corner; right-click removes it
  await drag([60, 22.5], [60, 10]);
  r = await regions();
  check("edge drag inserts corner", r[0].points.length === 5 && Math.abs(r[0].points[1][1] - 10) < 0.6, JSON.stringify(r[0].points));
  await click(60, 10, { button: "right" });
  r = await regions();
  check("right-click removes corner", r[0].points.length === 4, JSON.stringify(r[0].points));
  await page.keyboard.down("Alt");
  await click(20, 20);
  await page.keyboard.up("Alt");
  check("Alt+click removes a corner", (await regions())[0].points.length === 3);
  await page.keyboard.press("Control+z");
  check("undo corner removal", (await regions())[0].points.length === 4);

  // --- move region and nudge
  const before = (await regions())[0].points.map((p) => p.slice());
  await drag([60, 60], [70, 65], 10);
  r = await regions();
  const dx = r[0].points[0][0] - before[0][0], dy = r[0].points[0][1] - before[0][1];
  check("region drag moves all corners", Math.abs(dx - 10) < 0.6 && Math.abs(dy - 5) < 0.6, `${dx},${dy}`);
  const undoDepth = await page.evaluate(() => window.__phasefix.state.undo.length);
  for (let k = 0; k < 3; k++) await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Shift+ArrowDown");
  await page.waitForTimeout(500);
  r = await regions();
  check("arrow keys nudge", Math.abs(r[0].points[0][0] - before[0][0] - 13) < 0.6 && Math.abs(r[0].points[0][1] - before[0][1] - 15) < 0.6, JSON.stringify(r[0].points[0]));
  check("a burst of nudges is one undo step", (await page.evaluate(() => window.__phasefix.state.undo.length)) === undoDepth + 1);
  await page.keyboard.press("Control+z");
  await page.keyboard.press("Control+z");
  r = await regions();
  check("undo move and nudge", JSON.stringify(r[0].points) === JSON.stringify(before), JSON.stringify(r[0].points));

  // --- rectangle tool, keyboard phase
  await page.keyboard.press("r");
  await drag([150, 20], [220, 70]);
  check("rectangle opens picker", await pickerVisible());
  await page.keyboard.press("1");
  r = await regions();
  check("rectangle region with phase 1", r.length === 2 && r[1].points.length === 4 && r[1].phase === 1, JSON.stringify(r[1]));
  check("picker closes on key", !(await pickerVisible()));

  // --- freehand
  await page.keyboard.press("l");
  await page.mouse.move(...at(170, 120));
  await page.mouse.down();
  for (let a = 0; a <= 2 * Math.PI + 0.01; a += 0.15) await page.mouse.move(...at(170 + 30 * Math.cos(a), 140 + 25 * Math.sin(a)));
  await page.mouse.up();
  await page.waitForTimeout(60);
  await page.keyboard.press("2");
  r = await regions();
  check("freehand region simplified to editable corners", r.length === 3 && r[2].points.length >= 8 && r[2].points.length < 60 && r[2].phase === 2, r[2] && r[2].points.length);

  // --- polygon editing keys: Backspace and Esc
  await page.keyboard.press("p");
  await click(10, 150);
  await click(40, 150);
  await click(40, 170);
  await page.keyboard.press("Backspace");
  check("Backspace removes last draft corner", (await page.evaluate(() => window.__phasefix.viewer.draft.length)) === 2);
  await page.keyboard.press("Escape");
  check("Esc cancels draft", (await page.evaluate(() => window.__phasefix.viewer.draft)) === null && (await regions()).length === 3);
  // Double-click closes; Enter closes.
  await click(10, 150);
  await click(40, 150);
  await page.mouse.dblclick(...at(40, 175));
  await page.waitForTimeout(60);
  check("double-click closes polygon", (await regions()).length === 4 && (await regions())[3].points.length === 3, JSON.stringify((await regions())[3]));
  await page.keyboard.press("k");
  check("K sets measured (restore)", (await regions())[3].phase === "measured");

  // --- z-order: overlapping region on top of R1 restores measured inside overlap
  await page.keyboard.press("r");
  await drag([30, 30], [60, 60]);
  await page.keyboard.press("1");
  r = await regions();
  const overlapPx = await page.evaluate(() => {
    const { corrected, map } = window.__phasefix.state;
    return corrected[45 * map.width + 45];
  });
  check("top region wins in overlap", r.length === 5 && overlapPx === 1, overlapPx);
  await page.keyboard.press("[");
  await page.keyboard.press("[");
  await page.keyboard.press("[");
  await page.keyboard.press("[");
  r = await regions();
  const overlap2 = await page.evaluate(() => {
    const { corrected, map, measured } = window.__phasefix.state;
    const i = 45 * map.width + 45;
    return measured[i] === 0 ? 0 : corrected[i];
  });
  check("[ lowers priority so R1 wins", r[0].phase === 1 && r[0].points.length === 4 && (overlap2 === 2 || overlap2 === 0), `${overlap2} ${JSON.stringify(r.map((q) => q.name))}`);
  await page.keyboard.press("]");
  check("] raises priority", (await regions())[1].phase === 1 && (await regions())[1].points[0][0] === 30);

  // --- Delete and undo
  const n0 = (await regions()).length;
  await page.keyboard.press("Delete");
  check("Delete removes selected region", (await regions()).length === n0 - 1);
  await page.keyboard.press("Control+z");
  check("undo delete", (await regions()).length === n0);

  // --- region list: click selects, delete button and up/down exist
  await page.locator("#region-list li").first().click();
  const sel = await page.evaluate(() => window.__phasefix.state.selectedId);
  const last = (await regions()).at(-1).id;
  check("region list top entry is the highest-priority region", sel === last, `${sel} vs ${last}`);

  // --- rules
  await page.selectOption("#sel-unannotated", "1");
  check("outside-region rule stored", (await S()).options.unannotated === 1);
  const outsideIdx = await page.evaluate(() => {
    const { measured, corrected, map } = window.__phasefix.state;
    const i = 175 * map.width + 230;
    return [measured[i], corrected[i]];
  });
  check("outside-region rule applied", outsideIdx[0] === 0 ? outsideIdx[1] === 0 : outsideIdx[1] === 1, JSON.stringify(outsideIdx));
  await page.check("#chk-unindexed");
  check("non-indexed rule stored", (await S()).options.include_unindexed === true);
  await page.keyboard.press("Control+z");
  await page.keyboard.press("Control+z");
  check("rules undo", (await S()).options.unannotated === null && (await S()).options.include_unindexed === false);
  await page.selectOption("#sel-unannotated", "1");

  // --- display toggles
  await page.selectOption("#sel-layer", "ipf");
  await page.keyboard.press("m");
  check("M shows measured", (await page.evaluate(() => window.__phasefix.state.overlayMode)) === "measured");
  await page.keyboard.press("m");
  await page.keyboard.press("o");
  check("O hides colours", (await page.evaluate(() => window.__phasefix.state.overlayMode)) === "off");
  await page.keyboard.press("o");
  await page.keyboard.press("h");
  check("H hides outlines", (await page.evaluate(() => window.__phasefix.viewer.showOutlines)) === false);
  await page.keyboard.press("h");
  await page.locator("#file-ref").setInputFiles(refImage);
  await page.waitForTimeout(400);
  check("reference image becomes background", (await page.inputValue("#sel-layer")).startsWith("ref:"));
  await page.mouse.move(...at(50, 50));
  await page.waitForTimeout(400);
  const readout = await page.textContent("#readout");
  check("cursor readout shows phases and BC", readout.includes("measured:") && readout.includes("BC"), readout);
  await page.screenshot({ path: path.join(outDir, "editor.png") });

  // --- save session and export
  const [sessDl] = await Promise.all([page.waitForEvent("download"), page.keyboard.press("Control+s")]);
  const sessPath = path.join(outDir, "session.json");
  await sessDl.saveAs(sessPath);
  const [ctfDl] = await Promise.all([page.waitForEvent("download"), page.click("#btn-export")]);
  const ctfPath = path.join(outDir, await ctfDl.suggestedFilename());
  await ctfDl.saveAs(ctfPath);
  check("export filename", ctfPath.endsWith("simulated_two_fcc_phasecorrected.ctf"), ctfPath);
  await page.waitForTimeout(300);
  check("export toast reports changes", (await page.textContent("#toast")).includes("rows changed"));
  const savedRegions = await regions();

  // --- reload: autosave is offered and restored
  await page.waitForTimeout(600);
  await page.reload();
  await page.waitForFunction(() => window.__phasefix && window.__phasefix.state.corrected);
  await page.waitForTimeout(300);
  check("autosave restored after reload", JSON.stringify(await regions()) === JSON.stringify(savedRegions));

  // --- fresh browser profile: load the session file, export again
  const ctx2 = await browser.newContext({ viewport: { width: 1400, height: 860 }, acceptDownloads: true });
  const p2 = await ctx2.newPage();
  p2.on("pageerror", (e) => errors.push(String(e)));
  p2.on("dialog", (d) => d.accept());
  await p2.goto(base);
  await p2.waitForFunction(() => window.__phasefix && window.__phasefix.state.corrected);
  check("fresh profile starts empty", (await p2.evaluate(() => window.__phasefix.state.session.regions.length)) === 0);
  await p2.locator("#file-session").setInputFiles(sessPath);
  await p2.waitForTimeout(300);
  const loaded = await p2.evaluate(() => window.__phasefix.state.session.regions.map((r) => [r.phase, r.points]));
  check("session file restores regions", JSON.stringify(loaded) === JSON.stringify(savedRegions.map((r) => [r.phase, r.points])));
  await p2.keyboard.press("Control+z");
  check("loading a session is undoable", (await p2.evaluate(() => window.__phasefix.state.session.regions.length)) === 0);
  await p2.keyboard.press("Control+y");
  const [dl2] = await Promise.all([p2.waitForEvent("download"), p2.keyboard.press("Control+e")]);
  const ctfPath2 = path.join(outDir, "second_export.ctf");
  await dl2.saveAs(ctfPath2);
  check("second export is byte-identical", fs.readFileSync(ctfPath).equals(fs.readFileSync(ctfPath2)));

  // --- continue the work in a later sitting: add a region to the loaded session and save again
  {
    const b2 = await p2.locator("canvas.viewer-canvas").boundingBox();
    const v2 = await p2.evaluate(() => { const v = window.__phasefix.viewer; return { s: v.scale, ox: v.ox, oy: v.oy }; });
    const at2 = (x, y) => [b2.x + v2.ox + x * v2.s, b2.y + v2.oy + y * v2.s];
    await p2.keyboard.press("r");
    await p2.mouse.move(...at2(200, 140));
    await p2.mouse.down();
    await p2.mouse.move(...at2(230, 170), { steps: 6 });
    await p2.mouse.up();
    await p2.waitForTimeout(60);
    await p2.keyboard.press("1");
    const [sessDl2] = await Promise.all([p2.waitForEvent("download"), p2.keyboard.press("Control+s")]);
    const sessPath2 = path.join(outDir, "session_continued.json");
    await sessDl2.saveAs(sessPath2);
    const cont = JSON.parse(fs.readFileSync(sessPath2, "utf8"));
    const first = JSON.parse(fs.readFileSync(sessPath, "utf8"));
    const ids = cont.regions.map((r) => r.id);
    check("continued session keeps earlier regions and adds the new one",
      cont.regions.length === first.regions.length + 1 &&
      JSON.stringify(cont.regions.slice(0, -1)) === JSON.stringify(first.regions) &&
      new Set(ids).size === ids.length, JSON.stringify(ids));
    check("continued session keeps the rules", JSON.stringify(cont.options) === JSON.stringify(first.options));
    await p2.reload();
    await p2.waitForFunction(() => window.__phasefix && window.__phasefix.state.corrected);
    await p2.waitForTimeout(300);
    const restored = await p2.evaluate(() => window.__phasefix.state.session.regions.length);
    check("autosave of the continued work is offered back after reload", restored === cont.regions.length, restored);
  }

  // --- an EDAX/TSL .ang map: open, draw a rectangle, export in the same format
  let angExport = null, angSession = null;
  if (angFile) {
    await p2.locator("#file-ctf").setInputFiles(angFile);
    await p2.waitForFunction(() => window.__phasefix.state.map && /\.ang$/i.test(window.__phasefix.state.map.name));
    await p2.waitForTimeout(400);
    check(".ang map opens", (await p2.textContent("#file-name")).includes(".ang"));
    check(".ang map shows image quality by default", (await p2.inputValue("#sel-layer")) === "iq");
    const b2 = await p2.locator("canvas.viewer-canvas").boundingBox();
    const v2 = await p2.evaluate(() => { const v = window.__phasefix.viewer; return { s: v.scale, ox: v.ox, oy: v.oy }; });
    const at2 = (x, y) => [b2.x + v2.ox + x * v2.s, b2.y + v2.oy + y * v2.s];
    await p2.keyboard.press("r");
    await p2.mouse.move(...at2(30, 30));
    await p2.mouse.down();
    await p2.mouse.move(...at2(120, 100), { steps: 8 });
    await p2.mouse.up();
    await p2.waitForTimeout(60);
    await p2.keyboard.press("2");
    const n = await p2.evaluate(() => window.__phasefix.state.session.regions.length);
    check(".ang region drawn and assigned", n === 1, n);
    angSession = path.join(outDir, "ang_session.json");
    fs.writeFileSync(angSession, JSON.stringify(await p2.evaluate(() => window.__phasefix.state.session)));
    const [dl3] = await Promise.all([p2.waitForEvent("download"), p2.keyboard.press("Control+e")]);
    check(".ang export keeps the format", dl3.suggestedFilename().endsWith("_phasecorrected.ang"), dl3.suggestedFilename());
    angExport = path.join(outDir, dl3.suggestedFilename());
    await dl3.saveAs(angExport);
  }

  // --- open another file through the Open button (the truth image is not a CTF: refused)
  await p2.locator("#file-ctf").setInputFiles(refImage);
  await p2.waitForTimeout(500);
  check("non-CTF file refused with message", (await p2.textContent("#toast")).includes("Could not open"));

  check("no console or page errors", errors.length === 0, errors.join(" | "));
  await browser.close();
  console.log(JSON.stringify({ failed, results, session: sessPath, exported: ctfPath, angExport, angSession }, null, 1));
  process.exit(failed ? 1 : 0);
})().catch((e) => {
  console.log(JSON.stringify({ failed: failed + 1, results, crash: String(e && e.stack || e) }, null, 1));
  process.exit(1);
});
