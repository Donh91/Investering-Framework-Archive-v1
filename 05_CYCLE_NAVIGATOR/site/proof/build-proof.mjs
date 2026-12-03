/**
 * Public proof page (/proof/) · build step.
 *
 * Writes three files into the public bundle:
 *   dist/proof/index.html   static page, rendered here (no script, no client fetch)
 *   dist/proof/proof.css    the page's stylesheet
 *   dist/data/proof.json    the data behind the page, with each block's source artifact and date
 *
 * Called by build-public.mjs after it has written data/latest.json and
 * data/challenger-a/latest.json, so the page ships inside the existing Pages bundle without
 * any workflow change. It can also be run alone against an existing dist:
 *
 *   node 05_CYCLE_NAVIGATOR/site/proof/build-proof.mjs
 *
 * This step never throws and never blocks the canonical site: a block whose source is
 * missing or malformed is published as "Ikke tilgængelig", and if the whole builder fails the
 * page is still published with every block unavailable (so the root's link is never a 404).
 * The page is rendered fully in memory before any file is written, and the data file is written
 * last, so a render failure writes nothing and a data file never exists without its page. A render
 * or write failure returns status NOT_WRITTEN. The hook in build-public.mjs treats every status
 * other than PUBLISHED and UNAVAILABLE_PAGE_PUBLISHED as a failure, exactly like a module that
 * cannot load (a syntax or import error here or in a module it imports): it names the cause in a
 * warning, removes data/proof.json and publishes the static ./unavailable.html instead. The import
 * there stays dynamic for that reason.
 * Presentation only: authority=false, no score is computed, no market data is fetched.
 */
import {copyFile, mkdir, writeFile} from 'node:fs/promises';
import {dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {buildProofData, unavailableProofData} from './proof-data.mjs';
import {renderProofHtml} from './proof-render.mjs';

const here = dirname(fileURLToPath(import.meta.url));

export async function buildProofPage({repoRoot = resolve(here, '../../..'), outputDir = resolve(here, '../dist'), now = new Date(),
  trailPath = resolve(here, 'scores-repo-trail.json'), log = console, render = renderProofHtml} = {}) {
  let data, failure = null;
  try {
    data = await buildProofData({repoRoot, now, trailPath,
      latestSnapshotPath: resolve(outputDir, 'data/latest.json'),
      challengerPath: resolve(outputDir, 'data/challenger-a/latest.json')});
  } catch (error) {
    failure = String(error && error.message ? error.message : error).split('\n')[0].slice(0, 80);
    data = unavailableProofData(now, 'BUILDER_FAILED');
  }
  const summary = {contract: data.contract, status: failure ? 'UNAVAILABLE_PAGE_PUBLISHED' : 'PUBLISHED', failure,
    completed_weeks: data.completed_weeks.state === 'OK' ? data.completed_weeks.n : data.completed_weeks.state,
    pullback: data.pullback.state, challenger_a: data.challenger_a.state, scores_repository: data.scores_repository.state};
  try {
    // Everything in memory first: a render failure leaves no file behind.
    const html = render(data), json = JSON.stringify(data, null, 2) + '\n';
    await mkdir(resolve(outputDir, 'proof'), {recursive: true});
    await mkdir(resolve(outputDir, 'data'), {recursive: true});
    await writeFile(resolve(outputDir, 'proof/index.html'), html);
    await copyFile(resolve(here, 'proof.css'), resolve(outputDir, 'proof/proof.css'));
    // The data file last: it never exists without the page that it belongs to.
    await writeFile(resolve(outputDir, 'data/proof.json'), json);
  } catch (error) {
    summary.status = 'NOT_WRITTEN';
    summary.failure = String(error && error.message ? error.message : error).split('\n')[0].slice(0, 80);
  }
  if (summary.status !== 'PUBLISHED') log.warn('::warning::CN_PROOF_PAGE_' + summary.status + ': ' + summary.failure);
  log.log('CN proof page: ' + JSON.stringify(summary));
  return summary;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await buildProofPage();
}
