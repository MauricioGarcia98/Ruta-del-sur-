// Capturas de la UI de Airflow 3: login (usuario admin del chart, solo durante `up`), lista de DAGs, grafo del orquestador.
//   node scripts/render/airflow_ui.js http://IP:8080 docs/capturas/azure
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const [base, out] = process.argv.slice(2);
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  await p.goto(base + '/auth/login/', { timeout: 60000 }).catch(() => {});
  try {
    await p.fill('input[name="username"]', process.env.AIRFLOW_USER || 'admin', { timeout: 8000 });
    await p.fill('input[name="password"]', process.env.AIRFLOW_PASS || 'admin');
    await p.keyboard.press('Enter');
    await p.waitForTimeout(5000);
  } catch (e) { console.log('login:', e.message); }
  for (const [name, url] of [['50-airflow-dags', '/dags'], ['51-airflow-orquestador', '/dags/orquestador'],
                             ['52-airflow-portal-rs', '/dags/portal_RS'], ['53-airflow-assets', '/assets']]) {
    await p.goto(base + url, { timeout: 60000 }).catch(() => {});
    await p.waitForTimeout(6000);
    await p.screenshot({ path: path.join(out, name + '.png'), fullPage: true });
    console.log('→', name);
  }
  await b.close();
})();
