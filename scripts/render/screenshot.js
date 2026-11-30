// Convierte páginas HTML locales en PNG (deviceScaleFactor 2, página completa).
//   node scripts/render/screenshot.js <carpeta_salida> a.html b.html ...
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const [out, ...files] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 }, deviceScaleFactor: 2 });
  for (const f of files) {
    await page.goto('file://' + path.resolve(f));
    const png = path.join(out, path.basename(f).replace(/\.html$/, '.png'));
    await page.screenshot({ path: png, fullPage: true });
    console.log('→', png);
  }
  await browser.close();
})();
