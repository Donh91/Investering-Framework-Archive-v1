"""Public intraday prices must match the receipt-bound Monday freeze before scoring."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from contextlib import chdir

from scripts.cycle_navigator import build_public_live_precision as builder


class TestPublicRangeFreezeBinding(unittest.TestCase):
    def test_selected_original_prices_only(self):
        cn = Path("05_CYCLE_NAVIGATOR")
        week = cn / "weekly/2026/W51"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(week, root / week)
            series = root / cn / "public_series/CN_PUBLIC_SERIES_INDEX.json"
            series.parent.mkdir(parents=True)
            series.write_text(json.dumps({"current_public_projection": {
                "forecast_week": "2026-W51", "public_issue_number": 38,
                "binding_path": (week / "CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json").as_posix(),
            }}))
            latest = root / cn / "site/dist/data/latest.json"
            latest.parent.mkdir(parents=True)
            ledger = root / builder.LEDGER
            ledger.parent.mkdir(parents=True)
            rows = builder.load_range_rows(Path.cwd(), 38, "2026-W51")
            self.assertEqual(len(rows), 6)
            with chdir(root):
                for i, original in enumerate(rows):
                    for key in ("forecast_low", "forecast_high"):
                        with self.subTest(asset=original["asset"], window=original["window"], key=key):
                            changed = rows.copy()
                            changed[i] = {**original, key: original[key] + 0.01}
                            ledger.write_text("".join(json.dumps(r) + "\n" for r in changed))
                            latest.write_text("{}")
                            with self.assertRaisesRegex(SystemExit, "public_live_precision_range_freeze_mismatch"):
                                builder.main()
                            self.assertEqual(latest.read_text(), "{}")
                ledger.write_text("".join(json.dumps(r) + "\n" for r in reversed(rows)))
                builder.main()
                self.assertEqual(len(json.loads(latest.read_text())["public_live_precision"]["rows"]), 6)

    def test_only_one_complete_price_pair_for_the_exact_asset(self):
        row = dict(asset="BTC", window="day_1_2", forecast_low=46752.67, forecast_high=49000.11)
        original = "BTC $46752.67–$49000.11"
        other = "WBTC $50000-$52000."
        for text in (original + "; " + other, other + " " + original, "btc 46,752.67-49,000.11."):
            with self.subTest(valid=text):
                builder.verify_intraday_prices([row], {"day_1_2": text})
        for text in (
            "W" + original, "_" + original, [original], {"value": original}, None,
            original + "e3", original + ".1", original + ",34", original + "USD",
            original.replace("46752", "467,52"), original.replace("49000", "4,9000"),
            original + "; " + original,
        ):
            with self.subTest(invalid=text):
                with self.assertRaisesRegex(SystemExit, "public_live_precision_range_freeze_mismatch"):
                    builder.verify_intraday_prices([row], {"day_1_2": text})

    def test_archive_rechecks_every_original_before_writing_any_json(self):
        cn = Path("05_CYCLE_NAVIGATOR")
        weekly = cn / "weekly/2026"
        binding = "CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json"
        freeze = "CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for week in range(40, 52):
                folder = weekly / f"W{week}"
                (root / folder).mkdir(parents=True)
                for name in (builder.RECEIPT, binding, freeze):
                    shutil.copyfile(folder / name, root / folder / name)
            ledger = root / builder.LEDGER
            ledger.parent.mkdir(parents=True)
            shutil.copyfile(builder.LEDGER, ledger)
            series = root / cn / "public_series/CN_PUBLIC_SERIES_INDEX.json"
            series.parent.mkdir(parents=True)
            lineage = [{
                "forecast_week": f"2026-W{week}",
                "site_publication_receipt": (weekly / f"W{week}" / builder.RECEIPT).as_posix(),
                "public_issue_number": week - 13, "machine_issue_number": week - 12,
            } for week in range(40, 52)]
            series.write_text(json.dumps({"recent_lineage": lineage, "current_public_projection": {
                **lineage[-1], "binding_path": (weekly / "W51" / binding).as_posix(),
            }}))
            dist = root / cn / "site/dist/data"
            dist.mkdir(parents=True)
            latest = dist / "latest.json"
            with chdir(root):
                latest.write_text("{}")
                builder.main()
                self.assertEqual(len(json.loads((dist / "public-freezes/index.json").read_text())["records"]), 12)
                outputs = {path: path.read_bytes() for path in dist.rglob("*.json")}
                w50 = weekly / "W50"
                rows = [json.loads(line) for line in ledger.read_text().splitlines() if line.strip()]
                row = next(r for r in rows if r["forecast_week"] == "2026-W50"
                           and r["asset"] == "BTC" and r["window"] == "day_1_2")
                current = json.loads(series.read_text())["current_public_projection"]

                no_path = {k: v for k, v in current.items() if k != "site_publication_receipt"}

                def change_ledger(**fields):
                    return "".join(json.dumps({**r, **fields} if r is row else r) + "\n" for r in rows)

                for path, replacement in (
                    (ledger, change_ledger(forecast_low=row["forecast_low"] + 1)),
                    (ledger, change_ledger(public_issue_number=37.9)),
                    (ledger, change_ledger(machine_issue_number=99)),
                    (ledger, change_ledger(source="REPLAY")),
                    (ledger, change_ledger(contract="OTHER")),
                    (w50 / builder.RECEIPT, None),
                    (w50 / builder.RECEIPT, {"status": "FAILED"}),
                    (w50 / builder.RECEIPT, {"public_site_is_valid_distribution_channel": False}),
                    (series, {"current_public_projection": {**current, "public_issue_number": 38.9}}),
                    (series, {"current_public_projection": {**no_path, "machine_issue_number": 38}}),
                    (series, {"current_public_projection": {**no_path, "machine_issue_number": 39.0}}),
                    (series, {"current_public_projection": {**no_path, "site_publication_status": "FAILED"}}),
                    (series, {"recent_lineage": [{**no_path, "site_publication_status": "SITE_FROZEN_SOURCE_OF_RECORD"}]}),
                    (series, {"current_public_projection": {**current, "machine_issue_number": 38}}),
                    (series, {"current_public_projection": {**current, "site_publication_receipt": (w50 / builder.RECEIPT).as_posix()}}),
                    (series, {"current_public_projection": {**current, "site_publication_status": "FAILED"}}),
                    (series, {"recent_lineage": [{**lineage[-2], "public_issue_number": 38}]}),
                    (w50 / freeze, (w50 / freeze).read_text() + " "),
                    (w50 / binding, {"machine_issue_number": 39}),
                    (w50 / builder.RECEIPT, {"scoring_valid_from_utc": "2026-12-08T00:00:00Z"}),
                    (weekly / "W51" / builder.RECEIPT, {"source_forecast_freeze_path": (w50 / freeze).as_posix()}),
                ):
                    original = path.read_bytes()
                    if isinstance(replacement, dict):
                        replacement = json.dumps({**json.loads(original), **replacement})
                    with self.subTest(path=path):
                        try:
                            if replacement is None:
                                path.unlink()
                            else:
                                path.write_text(replacement)
                            with self.assertRaises(SystemExit):
                                builder.main()
                            self.assertEqual({p: p.read_bytes() for p in dist.rglob("*.json")}, outputs)
                        finally:
                            path.write_bytes(original)

    def test_week_outside_recent_lineage_still_requires_its_bound_receipt(self):
        cn = Path("05_CYCLE_NAVIGATOR")
        weekly = cn / "weekly/2026"
        binding = "CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for week in ("W40", "W51"):
                folder = weekly / week
                (root / folder).mkdir(parents=True)
                for name in (builder.RECEIPT, binding, "CYCLE_NAVIGATOR_FORECAST_FREEZE.json"):
                    shutil.copyfile(folder / name, root / folder / name)
            ledger = root / builder.LEDGER
            ledger.parent.mkdir(parents=True)
            shutil.copyfile(builder.LEDGER, ledger)
            # Earlier X-only publications had no site receipt and must remain valid.
            prior = root / weekly / "W39" / binding
            prior.parent.mkdir()
            shutil.copyfile(weekly / "W39" / binding, prior)
            item = {"forecast_week": "2026-W51", "public_issue_number": 38,
                    "machine_issue_number": 39, "site_publication_receipt": (weekly / "W51" / builder.RECEIPT).as_posix()}
            series = {"recent_lineage": [item], "current_public_projection": item}
            data = root / "dist"
            self.assertEqual(builder.copy_public_freeze_archive(root, data, series), 2)
            before = {p: p.read_bytes() for p in data.rglob("*.json")}
            (root / weekly / "W40" / builder.RECEIPT).unlink()
            with self.assertRaisesRegex(SystemExit, "public_freeze_archive_receipt_missing:2026-W40"):
                builder.copy_public_freeze_archive(root, data, series)
            self.assertEqual({p: p.read_bytes() for p in data.rglob("*.json")}, before)
