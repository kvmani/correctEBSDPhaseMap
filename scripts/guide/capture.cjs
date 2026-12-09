// Takes the screenshots of the beginner guide from the real editor (Playwright for Node).
// Usage: node scripts/guide/capture.cjs <base-url> <map-file> <out-dir> <device-scale>
// Writes <out-dir>/<shot>.png and <out-dir>/boxes.json (CSS-pixel boxes of the things the
// guide points at). Called by scripts/make_guide_figures.py, which adds the arrows and labels.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const [base, mapFile, outDir, scaleArg] = process.argv.slice(2);
const W = 1500, H = 900;
// Two particles of the practice map (tests/data/real/si_sic_crop.ctf), as a person would trace them.
// Corners are kept inside the map (0..76 x 0..83), where a click on the first corner closes the outline.
const PARTICLE_A = [[75.6, 0.4], [71.7, 0.4], [57.5, 11.9], [41.3, 20.5], [31.1, 29.5], [37.5, 30.5], [36.5, 39.5],
  [27.8, 40.5], [39.5, 48.9], [44.5, 48.8], [56.5, 55.0], [75.6, 49.3]];
const PARTICLE_B = [[75.6, 56.7], [61.5, 66.9], [48.1, 82.6], [75.6, 82.6]];

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: Number(scaleArg || 1), acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("dialog", (d) => d.accept());
  const boxes = {};
  const box = async (sel) => {
    const b = await page.locator(sel).first().boundingBox();
    return b && [b.x, b.y, b.width, b.height];
  };
  const shot = async (name, sels, extra = {}) => {
    await page.waitForTimeout(350);
    await page.screenshot({ path: path.join(outDir, `${name}.png`) });
    boxes[name] = { ...extra };
    for (const [k, sel] of Object.entries(sels)) boxes[name][k] = await box(sel);
  };
  let view, cbox;
  const refresh = async () => {
    cbox = await page.locator("canvas.viewer-canvas").boundingBox();
    view = await page.evaluate(() => { const v = window.__phasefix.viewer; return { s: v.scale, ox: v.ox, oy: v.oy }; });
  };
  const at = (x, y) => [cbox.x + view.ox + x * view.s, cbox.y + view.oy + y * view.s];
  const ptBox = (x, y, r = 8) => { const [a, b] = at(x, y); return [a - r, b - r, 2 * r, 2 * r]; };
  const click = async (x, y) => { await page.mouse.click(...at(x, y)); await page.waitForTimeout(60); };

  // 01: start page, nothing open yet
  await page.goto(base);
  await page.waitForTimeout(500);
  await shot("01_start", { open: "#btn-open", drop: "#dropzone" });

  // 02: the practice map opened
  await page.locator("#file-ctf").setInputFiles(mapFile);
  await page.waitForFunction(() => window.__phasefix.state.map && window.__phasefix.state.corrected);
  await page.waitForTimeout(600);
  await page.evaluate(() => document.getElementById("toast").classList.remove("show"));
  await refresh();
  await page.mouse.move(...at(20, 60));
  await shot("02_tour", {
    file: "#file-name", tools: "#toolbar", layer: "#sel-layer", overlay: "#overlay-mode", phases: "#phase-table",
    rules: "#sel-unannotated", regions: "#region-list", undo: "#btn-undo", save: "#btn-save-session",
    load: "#btn-load-session", export: "#btn-export", help: "#btn-help", status: "#hint", readout: "#readout",
  });

  // 03: look at the measured phases on band contrast
  await page.check("input[name=ov][value=measured]");
  await shot("03_measured", { overlay: "#overlay-mode", layer: "#sel-layer", phases: "#phase-table" },
    { speckle: ptBox(60, 30, 60) });
  await page.check("input[name=ov][value=corrected]");

  // 04: draw a polygon around particle A (stop before closing)
  await page.keyboard.press("p");
  for (const [x, y] of PARTICLE_A.slice(0, 8)) await click(x, y);
  await page.mouse.move(...at(...PARTICLE_A[8]));
  await shot("04_draw", { polygonTool: "#toolbar button[data-tool=polygon]", status: "#hint" },
    { first: ptBox(...PARTICLE_A[0]), last: ptBox(...PARTICLE_A[7]) });

  // 05: close it by clicking the first corner: the phase menu opens
  for (const [x, y] of PARTICLE_A.slice(8)) await click(x, y);
  await click(...PARTICLE_A[0]);
  await page.waitForTimeout(200);
  await shot("05_phase_menu", { picker: "#picker", sic: "#picker button:nth-of-type(2)" });
  await page.keyboard.press("2");

  // second particle, same way
  for (const [x, y] of PARTICLE_B) await click(x, y);
  await click(...PARTICLE_B[0]);
  await page.waitForTimeout(150);
  await page.keyboard.press("2");

  // 06: adjust: Select tool, click the region, drag a corner
  await page.keyboard.press("v");
  await click(60, 30);
  await page.keyboard.press("Escape"); // close the phase menu, keep the selection
  await page.waitForTimeout(100);
  const [cx, cy] = PARTICLE_A[4];
  await page.mouse.move(...at(cx, cy));
  await page.mouse.down();
  await page.mouse.move(...at(cx - 1.5, cy + 0.8), { steps: 6 });
  await page.mouse.up();
  await page.waitForTimeout(100);
  const sel = await page.evaluate(() => window.__phasefix.state.selectedId);
  if (!sel) await click(60, 30);
  await shot("06_adjust", { selectTool: "#toolbar button[data-tool=select]", regions: "#region-list", undo: "#btn-undo" },
    { corner: ptBox(cx - 1.5, cy + 0.8, 12), edge: ptBox((PARTICLE_A[5][0] + PARTICLE_A[6][0]) / 2, (PARTICLE_A[5][1] + PARTICLE_A[6][1]) / 2, 12) });
  await page.keyboard.press("Escape");

  // 07: rule for the rest of the map, and the numbers to check
  await page.selectOption("#sel-unannotated", "1");
  await page.waitForTimeout(300);
  await page.mouse.move(...at(20, 60));
  await shot("07_rules", { rules: "#sel-unannotated", phases: "#phase-table", unindexed: "#chk-unindexed", regions: "#region-list" });

  // 08: save the session (the work)
  const [dl] = await Promise.all([page.waitForEvent("download"), page.click("#btn-save-session")]);
  const sessionPath = path.join(outDir, dl.suggestedFilename());
  await dl.saveAs(sessionPath);
  await shot("08_save", { save: "#btn-save-session", toast: "#toast" }, { savedAs: dl.suggestedFilename() });

  // 09: export the corrected file (the result)
  await page.waitForTimeout(400);
  const [dl2] = await Promise.all([page.waitForEvent("download"), page.click("#btn-export")]);
  await dl2.saveAs(path.join(outDir, dl2.suggestedFilename()));
  await page.waitForTimeout(300);
  await shot("09_export", { export: "#btn-export", toast: "#toast" }, { savedAs: dl2.suggestedFilename() });

  // 10: another day: fresh browser, open the same file, load the session
  const ctx2 = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: Number(scaleArg || 1) });
  const p2 = await ctx2.newPage();
  p2.on("pageerror", (e) => errors.push(String(e)));
  p2.on("dialog", (d) => d.accept());
  await p2.goto(base);
  await p2.locator("#file-ctf").setInputFiles(mapFile);
  await p2.waitForFunction(() => window.__phasefix.state.map && window.__phasefix.state.corrected);
  await p2.locator("#file-session").setInputFiles(sessionPath);
  await p2.waitForFunction(() => window.__phasefix.state.session.regions.length > 0);
  await p2.waitForTimeout(400);
  await p2.screenshot({ path: path.join(outDir, "10_continue.png") });
  boxes["10_continue"] = {};
  for (const [k, s] of Object.entries({ load: "#btn-load-session", toast: "#toast", regions: "#region-list" })) {
    const b = await p2.locator(s).first().boundingBox();
    boxes["10_continue"][k] = b && [b.x, b.y, b.width, b.height];
  }

  // 11: the help dialog
  await page.keyboard.press("?");
  await page.waitForTimeout(300);
  await shot("11_help", { dialog: "#help-dialog", help: "#btn-help" });

  fs.writeFileSync(path.join(outDir, "boxes.json"), JSON.stringify({ size: [W, H], boxes, errors }, null, 1));
  await browser.close();
  if (errors.length) { console.error(errors.join("\n")); process.exit(1); }
})().catch((e) => { console.error(e); process.exit(1); });
