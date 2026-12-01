// Capturas de páginas públicas (sin login): la corrida del workflow en GitHub Actions y el repo.
//   node scripts/render/web_publico.js docs/capturas/azure nombre=url [nombre=url ...]
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const [out, ...pares] = process.argv.slice(2);
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  for (const par of pares) {
    const i = par.indexOf('=');
    const [name, url] = [par.slice(0, i), par.slice(i + 1)];
    try {
      await p.goto(url, { waitUntil: 'networkidle', timeout: 90000 });
      await p.waitForTimeout(4000);
      await p.screenshot({ path: path.join(out, name + '.png') });
      console.log('→', name);
    } catch (e) { console.log('FALLÓ', name, String(e).slice(0, 150)); }
  }
  await b.close();
})();
