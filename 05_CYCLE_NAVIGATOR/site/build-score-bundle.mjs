import { readFile, readdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { isDeepStrictEqual } from "node:util";

const siteDir = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(siteDir, "../..");
const distDir = resolve(siteDir, "dist");
const pointerPath = resolve(repoRoot, "05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json");
const snapshotPath = resolve(distDir, "data/latest.json");
const distIndexPath = resolve(distDir, "index.html");

async function readJson(path) {
  return JSON.parse(await readFile(path, "utf8"));
}

function pick(obj, keys) {
  return Object.fromEntries(
    keys
      .filter((key) => Object.prototype.hasOwnProperty.call(obj || {}, key))
      .map((key) => [key, obj[key]])
  );
}

function sanitizeParameterScores(rows) {
  if (!Array.isArray(rows)) return [];
  return rows
    .filter((row) => row && typeof row === "object")
    .map((row) => pick(row, ["parameter_id", "status", "score", "evidence"]));
}

function sanitizeScorecard(scorecard) {
  return {
    authority: "CYCLE_NAVIGATOR_SCORECARD",
    ...pick(scorecard, [
      "contract",
      "issue_scored",
      "completed_iso_year",
      "completed_iso_week",
      "score_status",
      "structural_score",
      "price_range_score",
      "decision_utility_score",
      "public_continuity_score",
      "parameter_coverage_pct",
      "method_note",
      "strengths",
      "misses"
    ]),
    parameter_scores: sanitizeParameterScores(scorecard?.parameter_scores)
  };
}

function requireNumberOrNull(value, field) {
  if (value === null || value === undefined) return;
  if (!Number.isFinite(Number(value))) throw new Error(`Invalid numeric score field: ${field}`);
  const n = Number(value);
  if (n < 0 || n > 100) throw new Error(`Out-of-bounds score field: ${field}`);
}

// ISO weeks are dated by their Thursday. Reject invalid week 53 and rollovers.
function weekThursday(year, week) {
  if (!Number.isInteger(year) || year < 2000 || year > 2099 ||
      !Number.isInteger(week) || week < 1 || week > 53) {
    throw new Error("CN score authority mismatch: invalid ISO week");
  }
  const jan4 = new Date(Date.UTC(year, 0, 4));
  const day = Date.UTC(year, 0, 8 - (jan4.getUTCDay() || 7) + 7 * (week - 1));
  if (new Date(day).getUTCFullYear() !== year) {
    throw new Error("CN score authority mismatch: invalid ISO week");
  }
  return day;
}

// A previous edition is a lineage link. It can only be scored for its own week.
export function validateScoreBinding(pointer, machine, scorecard, series) {
  const evaluation = Object.fromEntries(
    Object.entries(scorecard).filter(([key]) => !["contract", "issue_scored", "completed_iso_week", "completed_iso_year"].includes(key))
  );
  if (!machine?.evaluation || !isDeepStrictEqual(machine.evaluation, evaluation)) {
    throw new Error("CN score authority mismatch: machine evaluation and scorecard evaluation payload differ");
  }
  const completed = weekThursday(pointer.completed_source_year, pointer.completed_source_week);
  const target = weekThursday(pointer.iso_year, pointer.iso_week);
  const weekMs = 7 * 86400000;
  const targetLabel = pointer.iso_year + "-W" + String(pointer.iso_week).padStart(2, "0");
  if (scorecard.completed_iso_year !== pointer.completed_source_year ||
      scorecard.completed_iso_week !== pointer.completed_source_week || target !== completed + weekMs) {
    throw new Error("CN score authority mismatch: completed week does not match delivery pointer");
  }

  const rows = series?.recent_lineage;
  const prior = rows?.at(-2);
  const current = rows?.at(-1);
  const match = /^(20\d\d)-W(\d\d)$/.exec(prior?.forecast_week);
  if (!Array.isArray(rows) || !match || series.contract !== "CN_PUBLIC_SERIES_INDEX_v1" ||
      scorecard.contract !== "CYCLE_NAVIGATOR_SCORECARD_v1" ||
      !Number.isSafeInteger(machine.previous_issue_number) || machine.previous_issue_number < 1 ||
      !Number.isSafeInteger(machine.public_issue_number) || machine.public_issue_number < 2 ||
      prior.machine_issue_number !== machine.previous_issue_number ||
      prior.public_issue_number !== machine.public_issue_number - 1 ||
      machine.issue_number !== machine.previous_issue_number + 1 ||
      pointer.issue_number !== machine.issue_number || pointer.public_issue_number !== machine.public_issue_number ||
      current?.machine_issue_number !== machine.issue_number || current.public_issue_number !== machine.public_issue_number ||
      current.forecast_week !== targetLabel || machine.forecast_freeze?.daily_price_path?.forecast_week !== targetLabel) {
    throw new Error("CN score authority mismatch: invalid edition lineage");
  }

  const issued = weekThursday(Number(match[1]), Number(match[2]));
  if (issued === completed) {
    if (scorecard.issue_scored !== machine.previous_issue_number || scorecard.score_status === "UNAVAILABLE") {
      throw new Error("CN score authority mismatch: scorecard issue_scored does not match previous issue");
    }
    return;
  }

  // Only a single demonstrably unissued week may carry an explicit empty score.
  const label = pointer.completed_source_year + "-W" + String(pointer.completed_source_week).padStart(2, "0");
  const parameters = scorecard.parameter_scores;
  if (issued !== completed - weekMs || rows.some(row => row.forecast_week === label) ||
      scorecard.issue_scored !== null || scorecard.score_status !== "UNAVAILABLE" ||
      scorecard.parameter_coverage_pct !== 0 ||
      ["structural_score", "price_range_score", "decision_utility_score", "public_continuity_score"]
        .some(field => scorecard[field] !== null) ||
      !Array.isArray(parameters) || parameters.length === 0 ||
      parameters.some(row => !row?.parameter_id || row.status !== "NOT_EVALUABLE" || row.score !== null) ||
      new Set(parameters.map(row => row.parameter_id)).size !== parameters.length) {
    throw new Error("CN score authority mismatch: missing week cannot be scored");
  }
}

async function main() {
  const pointer = await readJson(pointerPath);
  const weekDir = String(pointer.week_dir || "");
  if (!weekDir.startsWith("05_CYCLE_NAVIGATOR/weekly/") || weekDir.includes("..")) {
    throw new Error("Refusing score bundle from invalid week_dir");
  }

  const weekRoot = resolve(repoRoot, weekDir);
  const scorecard = await readJson(resolve(weekRoot, "CYCLE_NAVIGATOR_SCORECARD.json"));
  const machine = await readJson(resolve(weekRoot, "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"));
  const snapshot = await readJson(snapshotPath);

  const series = await readJson(resolve(repoRoot, "05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json"));
  validateScoreBinding(pointer, machine, scorecard, series);
  if (scorecard.issue_scored === null) {
    const year = resolve(repoRoot, "05_CYCLE_NAVIGATOR/weekly", String(pointer.completed_source_year));
    if ((await readdir(year)).includes("W" + String(pointer.completed_source_week).padStart(2, "0"))) {
      throw new Error("CN score authority mismatch: missing week already has an archive");
    }
  }

  for (const field of ["structural_score", "price_range_score", "decision_utility_score", "public_continuity_score", "parameter_coverage_pct"]) {
    requireNumberOrNull(scorecard[field], field);
  }

  snapshot.machine_calibration_bundle = sanitizeScorecard(scorecard);
  snapshot.machine_calibration_note = "This bundle is migration-era machine calibration evidence. Public Cycle Navigator precision is resolved separately through public_series and public_scorecard by forecast-week lineage.";
  await writeFile(snapshotPath, `${JSON.stringify(snapshot, null, 2)}\n`, "utf8");

  // The public product owns completed-score presentation in PROOF.
  // Do not inject the legacy standalone weekly-score widget into the premium shell.

  console.log(`Bound machine calibration snapshot to ${scorecard.contract || "CYCLE_NAVIGATOR_SCORECARD"} for machine issue #${scorecard.issue_scored ?? "?"}`);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    console.error(error);
    process.exitCode = 1;
  });
}
