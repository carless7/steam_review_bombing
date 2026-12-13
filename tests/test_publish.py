"""What goes into results/, release/ and labels/ of the repository must be safe to publish (README section 4).

Run: PYTHONPATH=src python -m unittest discover -s tests -v"""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HAS_PANDAS = importlib.util.find_spec("pandas") is not None
if HAS_PANDAS:
    import pandas as pd
    from radar import publish, results


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@unittest.skipUnless(HAS_PANDAS, "needs pandas")
class PublishTests(unittest.TestCase):
    def test_committed_files_are_safe(self):
        self.assertEqual(publish.check_tree(), [],
                         "a committed file in results/, release/ or labels/ is not safe to publish: remove it")

    def setUp(self):
        self.data, self.repo = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        write(self.data / "results" / "detection_summary.json", '{"recall (causal)": 0.8}')
        write(self.data / "results" / "vote_comparison.csv", "features,model,test_auc\nlegal,lr,0.7\n")
        write(self.data / "release" / "dp_daily_counts.csv", "appid,game,day,n_dp,negative_dp\n1,x,2024-05-03,10,2\n")
        write(self.data / "labels_work" / "topics_hand.csv", "review_id,appid,labeler,about_game,topic,translated\n1,2,m,True,bugs,False\n")
        write(self.data / "labels_work" / "sheet_matias.csv", "review_id,review_clean\n1,text\n")   # has text: never copied

    def test_safe_outputs_are_copied(self):
        self.assertEqual(publish.publish(self.data, self.repo, log=lambda m: None), [])
        copied = sorted(p.relative_to(self.repo).as_posix() for p in self.repo.rglob("*") if p.is_file())
        self.assertEqual(copied, ["labels/topics_hand.csv", "release/dp_daily_counts.csv",
                                  "results/detection_summary.json", "results/vote_comparison.csv"])

    def test_unsafe_files_stop_everything(self):
        for name, text in [("release/exact.csv", "appid,day,n,negative\n1,2024-05-03,10,2\n"),
                           ("results/leak.csv", "author_pid,x\nab12,1\n"),
                           ("results/ids.csv", "review_id,score\n5,1\n"),
                           ("results/steamid.json", '{"who": "76561198000000001"}')]:
            data = Path(tempfile.mkdtemp())
            write(data / name, text)
            with self.subTest(name):
                self.assertTrue(publish.publish(data, self.repo, log=lambda m: None))
        self.assertEqual(list(self.repo.rglob("*")), [])                        # nothing written

    def test_big_csv_is_gzipped_and_still_loads(self):
        with mock.patch.object(publish, "GZIP_ABOVE", 10):
            publish.publish(self.data, self.repo, log=lambda m: None)
        self.assertTrue((self.repo / "results" / "vote_comparison.csv.gz").exists())
        with mock.patch.object(results, "REPO_RESULTS", self.repo / "results"):
            empty = Path(tempfile.mkdtemp())                                     # a clone without the data folder
            self.assertEqual(results.load("vote_comparison", empty).test_auc.tolist(), [0.7])
            self.assertEqual(results.load("detection_summary", empty)["recall (causal)"], 0.8)


if __name__ == "__main__":
    unittest.main()
