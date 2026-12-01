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
  for (const [name, url] of [['70-airflow-dags', '/dags'], ['71-airflow-orquestador', '/dags/orquestador'],
                             ['72-airflow-orquestador-corridas', '/dags/orquestador/runs'],
                             ['73-airflow-orquestador-tareas-cosmos', '/dags/orquestador/tasks'],
                             ['74-airflow-portal-rs-api', '/dags/portal_RS'], ['75-airflow-portal-tn-sftp', '/dags/portal_TN'],
                             ['76-airflow-portal-ed-mail', '/dags/portal_ED'], ['77-airflow-reclamos-mensajeria', '/dags/reclamos_mensajeria'],
                             ['78-airflow-datos-publicos', '/dags/datos_publicos'], ['79-airflow-assets', '/assets'],
                             ['80-airflow-backfills', '/dags/portal_TN/backfills'], ['81-airflow-conexiones', '/connections']]) {
    await p.goto(base + url, { timeout: 60000 }).catch(() => {});
    await p.waitForTimeout(6000);
    await p.screenshot({ path: path.join(out, name + '.png'), fullPage: false });
    console.log('→', name);
  }
  await b.close();
})();
