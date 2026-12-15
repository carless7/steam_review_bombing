"""Offline tests of radar.labels (fake HTTP session and fake chat client; no Ollama needed).

Run from the repository root:  PYTHONPATH=src python -m unittest discover -s tests -v
"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HAS_DEPS = all(importlib.util.find_spec(m) is not None for m in ("pandas", "sklearn", "requests"))
if HAS_DEPS:
    import numpy as np
    import pandas as pd
    from radar import labels


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body

    def raise_for_status(self):
        pass


class FakeSession:
    """Records the System One request and answers like tev1 would."""

    def __init__(self):
        self.sent = []

    def post(self, url, headers=None, timeout=None, json=None):
        self.sent.append((url, json))
        if url.endswith("/api/show"):
            return FakeResponse({"details": {"parameter_size": "0.8B", "quantization_level": "Q4_K_M"}})
        probs = {t: 0.01 for t in labels.TOPIC_NAMES} | {"account_drm": 0.93}
        return FakeResponse({"answers": {"about_game": {"type": "noul", "noul": 0.12},
                                         "topic": {"type": "choice", "choice": "account_drm", "confidence": 0.93,
                                                   "probabilities": probs}}})

    def get(self, url, timeout=None):
        if url.endswith("/api/version"):
            return FakeResponse({"version": "0.40.0"})
        return FakeResponse({"models": [{"name": "tev1:4b-q8_0", "digest": "abc123", "modified_at": "2026-12-01"}]})


class FakeChat:
    """Stands in for labels.ChatClient: returns canned text, counts calls."""

    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def chat(self, messages, temperature=0, **kwargs):
        self.calls += 1
        return self.reply


@unittest.skipUnless(HAS_DEPS, "needs pandas, scikit-learn and requests")
class KeywordAndMetricTests(unittest.TestCase):
    def test_state_text_leaves_out_missing_game(self):
        self.assertEqual(labels.state_text("crash", float("nan"), None), "Negative Steam review: crash")
        self.assertTrue(labels.state_text("crash", "Helldivers 2", "english").startswith("Game: Helldivers 2\n"))

    def test_keyword_baseline_english_and_spanish(self):
        cases = {"Constant stutter and crashes": "performance",
                 "El juego tiene muchos fallos": "bugs",
                 "Precio abusivo para lo que ofrece": "price_monetisation",
                 "Why do I need a PSN account?": "account_drm",
                 "Servidores caídos todo el día": "servers",
                 "Boring story": "other",
                 "crash after login": "performance",          # the first match in the proposal's order wins
                 None: "other"}
        for text, topic in cases.items():
            self.assertEqual(labels.keyword_topic(text), topic, text)

    def test_macro_f1_and_kappa_on_a_known_case(self):
        f1 = labels.macro_f1(["bugs", "bugs", "servers", "servers"], ["bugs", "servers", "servers", "servers"])
        self.assertAlmostEqual(f1, (2 / 3 + 0.8) / 2)                  # topics without gold labels are not averaged
        self.assertAlmostEqual(labels.kappa([1, 1, 0, 0], [1, 0, 0, 0]), 0.5)

    def test_lowest_threshold(self):
        best = labels.lowest_threshold([0.95, 0.9, 0.8, 0.6, 0.5], [1, 1, 1, 0, 1], target=0.9)
        self.assertAlmostEqual(best["threshold"], 0.61)
        self.assertAlmostEqual(best["coverage"], 0.6)
        self.assertIsNone(labels.lowest_threshold([0.9, 0.8], [0, 0]))

    def test_evaluate_topics_splits_languages(self):
        gold = pd.DataFrame({"review_id": [1, 2, 3, 4], "about_game": [True, False, True, True],
                             "topic": ["bugs", "account_drm", "servers", "bugs"],
                             "language": ["english", "latam", "schinese", "russian"]})
        pred = pd.DataFrame({"review_id": [1, 2, 3, 4], "kw_topic": ["bugs", "account_drm", "other", "other"],
                             "dm_topic": ["bugs", "account_drm", "servers", "bugs"],
                             "dm_p_about_game": [0.9, 0.2, 0.8, 0.7]})
        ev = labels.evaluate_topics(gold, pred).set_index(["subset", "method"])
        self.assertEqual(ev.loc[("english+spanish", "keywords"), "reviews"], 2)   # latam counts as Spanish
        self.assertEqual(ev.loc[("other languages", "keywords"), "macro_f1"], 0.0)
        self.assertEqual(ev.loc[("all", "decision model"), "macro_f1"], 1.0)
        self.assertEqual(ev.loc[("all", "decision model"), "about_game accuracy"], 1.0)


@unittest.skipUnless(HAS_DEPS, "needs pandas, scikit-learn and requests")
class SampleAndSheetTests(unittest.TestCase):
    def setUp(self):
        n = 1000
        rng = np.random.default_rng(0)
        self.reviews = pd.DataFrame({
            "review_id": np.arange(n), "appid": 553850, "language": "english",
            "voted_up": rng.random(n) < 0.6,
            "sample_day": pd.date_range("2024-04-01", periods=50).repeat(20).date,
            "review_clean": [f"text {i}" for i in range(n)]})
        self.inc = pd.DataFrame([{"incident_id": "hd2_psn_2024", "appid": 553850,
                                  "start_day": pd.Timestamp("2024-05-03"), "end_day": pd.Timestamp("2024-05-06")}])

    def test_sample_for_labels(self):
        s = labels.sample_for_labels(self.reviews, self.inc, n_incident=30, n_random=50, n_double=20)
        self.assertEqual((s.stratum == "incident").sum(), 30)
        self.assertEqual((s.stratum == "random").sum(), 50)
        self.assertFalse(s.review_id.duplicated().any())
        self.assertFalse(s.voted_up.any())                             # negatives only
        days = pd.to_datetime(s[s.stratum == "incident"].sample_day)
        self.assertTrue(((days >= "2024-05-02") & (days <= "2024-05-07")).all())    # [S-1, E+1]
        self.assertEqual(int(s.double.sum()), 20)
        self.assertTrue(s.equals(labels.sample_for_labels(self.reviews, self.inc, 30, 50, 20)))   # seed 42
        dev = labels.sample_dev(self.reviews, s.review_id, n=10)
        self.assertFalse(dev.review_id.isin(s.review_id).any())

    def test_incident_stratum_can_use_deep_samples(self):
        deep = pd.DataFrame({"review_id": np.arange(5000, 5100), "appid": 553850, "language": "russian",
                             "voted_up": False, "sample_day": [pd.Timestamp("2024-05-04").date()] * 100,
                             "review_clean": "deep text"})
        s = labels.sample_for_labels(self.reviews, self.inc, n_incident=80, n_random=50, deep=deep)
        self.assertEqual((s.stratum == "incident").sum(), 80)
        self.assertTrue(s[s.stratum == "incident"].review_id.isin(deep.review_id).any())
        self.assertFalse(s[s.stratum == "random"].review_id.isin(deep.review_id).any())   # random: daily samples only

    def test_committed_export_has_no_text(self):
        tmp = Path(tempfile.mkdtemp())
        s = labels.sample_for_labels(self.reviews, self.inc, 3, 3, 2)
        sheet = labels.write_sheet(s, tmp / "sheet_matias.csv", "matias")
        self.assertIn("review_clean", sheet.columns)                   # the sheet for humans has text (Drive only)
        sheet["about_game"] = ["yes", "no", "yes", "si", "false", "true"]
        sheet["topic"] = ["bugs", "account_drm", "servers", "other", "publisher_external", "performance"]
        lab = labels.read_labels([sheet])
        out = labels.export_committed(lab, tmp / "topics_hand.csv")
        self.assertEqual(list(out.columns), labels.COMMITTED_COLUMNS)
        on_disk = pd.read_csv(tmp / "topics_hand.csv")
        self.assertEqual(list(on_disk.columns), labels.COMMITTED_COLUMNS)
        self.assertNotIn("review_clean", on_disk.columns)
        sheet.loc[0, "topic"] = "graphics"                              # not one of the 8 topics
        with self.assertRaises(ValueError):
            labels.read_labels([sheet])

    def test_labeler_agreement(self):
        lab = pd.DataFrame({"review_id": [1, 2, 3, 4, 1, 2, 3, 4, 5], "appid": 1,
                            "labeler": ["a"] * 4 + ["b"] * 4 + ["a"],
                            "about_game": [True, True, False, False, True, False, False, False, True],
                            "topic": ["bugs", "bugs", "other", "servers", "bugs", "bugs", "other", "other", "bugs"]})
        ag = labels.labeler_agreement(lab)
        self.assertEqual(ag["reviews"], 4)
        self.assertAlmostEqual(ag["about_game kappa"], 0.5)
        self.assertAlmostEqual(ag["topic agreement"], 0.75)
        tmp = Path(tempfile.mkdtemp())                                  # agreement on the first pass (.orig)
        lab[lab.labeler == "a"].assign(translated="no").to_csv(tmp / "sheet_a.orig.csv", index=False)
        lab[lab.labeler == "a"].assign(translated="no", topic="bugs", about_game=False).to_csv(tmp / "sheet_a.csv", index=False)
        lab[lab.labeler == "b"].assign(translated="no").to_csv(tmp / "sheet_b.csv", index=False)
        final, ag2 = labels.hand_labels([tmp / "sheet_a.csv", tmp / "sheet_b.csv"], independent=False)
        self.assertEqual(ag2, {**ag, "second labels confirmed as independent": False})
        self.assertEqual(final[final.labeler == "a"].topic.unique().tolist(), ["bugs"])
        lab[lab.labeler == "b"].assign(translated="", topic="", about_game="").to_csv(tmp / "sheet_b.orig.csv", index=False)
        self.assertEqual(labels.hand_labels([tmp / "sheet_a.csv", tmp / "sheet_b.csv"], independent=False)[1], ag2)   # a blank .orig is not a first pass
        gold = labels.gold_labels(lab, primary="b")
        self.assertEqual(gold.set_index("review_id").labeler.tolist(), ["b", "b", "b", "b", "a"])


@unittest.skipUnless(HAS_DEPS, "needs pandas, scikit-learn and requests")
class ClientTests(unittest.TestCase):
    def test_decision_client_sends_typed_questions(self):
        sess = FakeSession()
        out = labels.DecisionClient(session=sess).classify(labels.state_text("Need PSN now?", "Helldivers 2", "english"))
        url, payload = sess.sent[0]
        self.assertTrue(url.endswith("/v1/systemone"))
        self.assertEqual(payload["model"], labels.DECISION_MODEL)
        self.assertEqual(set(payload["questions"]), {"about_game", "topic"})
        self.assertEqual(payload["questions"]["topic"]["criteria"], labels.TOPICS)
        self.assertEqual(out["topic"], "account_drm")
        self.assertAlmostEqual(out["p_about_game"], 0.12)
        self.assertAlmostEqual(out["p_account_drm"], 0.93)

    def test_chat_baseline_validates_the_schema(self):
        ok = FakeChat('Sure: {"about_game": false, "topic": "account_drm"}')
        self.assertEqual(labels.chat_label("x", ok), {"about_game": False, "topic": "account_drm"})
        with self.assertRaises(ValueError):
            labels.chat_label("x", FakeChat('{"about_game": "no", "topic": "graphics"}'))

    def test_classify_frame_records_failures(self):
        df = pd.DataFrame({"review_id": [1, 2], "review_clean": ["fps drops", "lol"], "language": "english",
                           "game": "Helldivers 2"})
        out = labels.classify_frame(df, labels.DecisionClient(session=FakeSession()), FakeChat("not json"),
                                    log=lambda m: None)
        self.assertEqual(out.kw_topic.tolist(), ["performance", "other"])
        self.assertEqual(out.dm_topic.tolist(), ["account_drm", "account_drm"])
        self.assertTrue(out.llm_error.notna().all())

    def test_translate_sheet_only_unread_languages_and_resumable(self):
        sample = pd.DataFrame({"review_id": [1, 2, 3], "appid": 1, "language": ["english", "schinese", "russian"],
                               "review_clean": ["bad", "很差", "плохо"], "stratum": "random", "double": False})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sheet.csv"
            labels.write_sheet(sample, path, "matias")
            chat = FakeChat("bad")
            s = labels.translate_sheet(path, chat, log=lambda m: None)
            self.assertEqual((chat.calls, s.translation_en.tolist()), (2, ["", "bad", "bad"]))
            self.assertEqual(list(s.columns[:5]), ["review_id", "appid", "language", "review_clean", "translation_en"])
            labels.translate_sheet(path, chat, log=lambda m: None)
            self.assertEqual(chat.calls, 2)                              # nothing left to translate
            s = pd.read_csv(path, dtype=str); s["about_game"], s["topic"] = "no", "other"
            self.assertEqual(len(labels.read_labels([s])), 3)            # the extra column does not break reading

    def test_model_versions(self):
        v = labels.model_versions(("tev1:4b-q8_0",), session=FakeSession())
        self.assertEqual((v.digest[0], v.ollama[0], v.quantization[0]), ("abc123", "0.40.0", "Q4_K_M"))


@unittest.skipUnless(HAS_DEPS, "needs pandas, scikit-learn and requests")
class BurstTests(unittest.TestCase):
    def test_burst_on_off_topic_and_agreement(self):
        pred = pd.DataFrame({"burst_id": ["psn"] * 4 + ["perf"] * 3,
                             "dm_p_about_game": [0.1, 0.2, 0.3, 0.9, 0.9, 0.8, 0.2]})
        bt = labels.burst_topic_type(pred).set_index("burst_id")
        self.assertEqual(bt.loc["psn", "predicted"], "off_topic")       # 3 of 4 not about the game
        self.assertEqual(bt.loc["perf", "predicted"], "on_topic")
        bursts = pd.DataFrame({"burst_id": ["psn", "perf"], "truth": ["off_topic", "on_topic"],
                               "source": "incident"})
        ag = labels.burst_agreement(bt.reset_index(), bursts)
        self.assertEqual((ag["bursts"], ag["agreement"], ag["kappa"]), (2, 1.0, 1.0))
        more = pd.concat([bursts, pd.DataFrame({"burst_id": ["empty"], "truth": ["off_topic"], "source": "valve"})])
        ag = labels.burst_agreement(bt.reset_index(), more)
        self.assertEqual((ag["bursts"], ag["bursts without classified negatives"]), (2, 1))
        self.assertEqual(ag["by source"], {"incident": {"bursts": 2, "agreement": 1.0}})
        with self.assertRaises(ValueError):                              # a typo in the hand check is not a disagreement
            labels.burst_agreement(bt.reset_index(), bursts.assign(truth=["off_topic", "On-topic "]))

    def test_corrected_cut_uses_only_the_hand_label_errors(self):
        conf = pd.DataFrame({"method": "decision model", "hand label": ["yes", "no"], "model yes": [90, 60], "model no": [10, 40]})
        cut, tpr, fpr = labels.corrected_cut(conf)
        self.assertEqual((round(cut, 6), tpr, fpr), (0.25, 0.4, 0.1))
        types = pd.DataFrame({"burst_id": ["a", "b"], "share_off": [0.38, 0.12], "reviews": 500})      # under 0.5: both on-topic by the plan's rule
        bursts = pd.DataFrame({"burst_id": ["a", "b"], "truth": ["off_topic", "on_topic"], "source": "incident (news)"})
        out = labels.corrected_agreement(types, bursts, conf)
        self.assertEqual((out["agreement"], out["agreement, news bursts"], out["news bursts"]), (1.0, 1.0, 2))
        self.assertEqual(out["only bursts whose 95% interval excludes one half"]["news"],
                         {"bursts": 2, "undecided": 0, "decided": 2, "decided and right": 2})
        mixed = labels.corrected_agreement(types, bursts.assign(source=["valve", "episode"]), conf)   # checked episodes are not Valve's
        groups = mixed["only bursts whose 95% interval excludes one half"]
        self.assertEqual([groups[g]["bursts"] for g in ("news", "Valve only", "episodes")], [0, 1, 1])
        low, high = labels.corrected_share_interval([0.25, 0.25], [20, 500], 0.4, 100, 0.1, 100)
        self.assertTrue((low < 0.5).all() and (high > 0.5).all())        # a true share of one half is never decided
        self.assertGreater(high[0] - low[0], high[1] - low[1])           # fewer reviews, wider interval
        with self.assertRaises(ValueError):                              # a model that answers at random cannot be corrected
            labels.corrected_cut(conf.assign(**{"model yes": [50, 50], "model no": [50, 50]}))

    def test_bursts_with_the_chat_model(self):
        neg = pd.DataFrame({"review_id": [1, 2], "burst_id": "a", "appid": 1, "sample_day": pd.Timestamp("2024-05-04").date(),
                            "review_clean": "x", "language": "english", "game": "G"})
        with tempfile.TemporaryDirectory() as tmp:
            out = labels.classify_bursts(neg, None, Path(tmp) / "p.parquet", log=lambda m: None,
                                         chat=FakeChat('{"about_game": false, "topic": "other"}'))
        bt = labels.burst_topic_type(out, "llm_about_game")
        self.assertEqual(bt.predicted.tolist(), ["off_topic"])
        ag = labels.burst_agreement(bt, pd.DataFrame({"burst_id": ["a"], "truth": ["off_topic"], "source": "valve"}))
        self.assertEqual(ag["agreement of always answering the commonest type"], 1.0)

    def test_classify_bursts_asks_again_after_a_failed_call(self):
        class Down:
            def classify(self, state):
                raise ConnectionError("down")
        neg = pd.DataFrame({"review_id": [1], "burst_id": "a", "appid": 1, "sample_day": pd.Timestamp("2024-05-04").date(),
                            "review_clean": "x", "language": "english", "game": "G"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pred_bursts.parquet"
            self.assertTrue(labels.classify_bursts(neg, Down(), path, log=lambda m: None).dm_error.notna().all())
            out = labels.classify_bursts(neg, labels.DecisionClient(session=FakeSession()), path, log=lambda m: None)
            self.assertTrue(out.dm_p_about_game.notna().all())

    def test_classify_bursts_is_incremental(self):
        session = FakeSession()
        dc = labels.DecisionClient(session=session)
        day = pd.Timestamp("2024-05-04").date()
        neg = pd.DataFrame({"review_id": [1, 1, 2], "burst_id": ["a", "b", "a"], "appid": 1, "sample_day": day,
                            "review_clean": ["x", "x", "y"], "language": "english", "game": "G"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pred_bursts.parquet"
            out = labels.classify_bursts(neg, dc, path, log=lambda m: None)
            self.assertEqual(len(session.sent), 2)                       # review 1 classified once
            self.assertEqual(sorted(zip(out.burst_id, out.review_id)), [("a", 1), ("a", 2), ("b", 1)])
            mtime = path.stat().st_mtime_ns
            labels.classify_bursts(neg, dc, path, log=lambda m: None)
            self.assertEqual((len(session.sent), path.stat().st_mtime_ns), (2, mtime))   # nothing new: no call, no write
            more = pd.concat([neg, neg.iloc[[2]].assign(review_id=3, burst_id="c")], ignore_index=True)
            out = labels.classify_bursts(more, dc, path, log=lambda m: None)
            self.assertEqual(len(session.sent), 3)                       # round 3: only review 3 goes to the model
            self.assertEqual(set(out.columns) >= {"dm_topic", "appid", "sample_day"}, True)
            self.assertEqual(sorted(out.burst_id), ["a", "a", "b", "c"])

    def test_burst_windows_and_assignment(self):
        inc = pd.DataFrame([{"incident_id": "psn", "appid": 1, "start_day": pd.Timestamp("2024-05-03"),
                             "end_day": pd.Timestamp("2024-05-06"), "topic_type": "off_topic"}])
        eps = pd.DataFrame([{"episode_id": "1_20240504", "appid": 1, "start": pd.Timestamp("2024-05-04"),
                             "end": pd.Timestamp("2024-05-05")},
                            {"episode_id": "1_20240806", "appid": 1, "start": pd.Timestamp("2024-08-06"),
                             "end": pd.Timestamp("2024-08-07")}])
        check = pd.DataFrame({"episode_id": ["1_20240806"], "topic_type": ["on_topic"]})
        d = pd.Timestamp
        valve = pd.DataFrame({"appid": [2, 2, 2, 2, 2, 1],
                              "day": [d("2023-01-02"), d("2023-01-03"), d("2023-01-04"), d("2023-01-09"), d("2023-03-01"),
                                      d("2024-05-04")],
                              "removed": [40, 12, 3, 15, 9, 500]})
        b = labels.burst_windows(inc, eps, check, valve).set_index("burst_id")
        # overlapping episode and Valve days dropped (already the incident); days under 10 removed are not truth
        self.assertEqual(list(b.index), ["psn", "1_20240806", "valve_2_20230102"])
        self.assertEqual(b.loc["valve_2_20230102", "end"], d("2023-01-09"))         # 6 days apart: one period (D13)
        self.assertEqual(b.loc["1_20240806", "truth"], "on_topic")
        self.assertEqual(b.loc["valve_2_20230102", "truth"], "off_topic")
        rev = pd.DataFrame({"review_id": [1, 2, 3], "appid": 1, "voted_up": [False, True, False],
                            "sample_day": [pd.Timestamp("2024-05-04").date(), pd.Timestamp("2024-05-04").date(),
                                           pd.Timestamp("2024-08-07").date()]})
        a = labels.assign_bursts(rev, b.reset_index())
        self.assertEqual(sorted(zip(a.burst_id, a.review_id)), [("1_20240806", 3), ("psn", 1)])


if __name__ == "__main__":
    unittest.main()
