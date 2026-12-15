"""Offline tests of radar.rag with a fake embedder (no sentence-transformers, chromadb or Ollama needed).

Run from the repository root:  PYTHONPATH=src python -m unittest discover -s tests -v
"""
import importlib.util
import tempfile
import unittest
import zlib

HAS_DEPS = all(importlib.util.find_spec(m) is not None for m in ("pandas", "rank_bm25", "pyarrow"))
if HAS_DEPS:
    import numpy as np
    import pandas as pd
    from radar import rag


class FakeEmbedder:
    """Hashed bag of tokens, L2-normalised: similar wording -> similar vectors. Counts calls."""

    def __init__(self, dim=256):
        self.dim, self.calls = dim, 0

    def encode(self, texts):
        self.calls += 1
        out = np.zeros((len(texts), self.dim), dtype="float32")
        for i, t in enumerate(texts):
            for tok in rag.tokenize(t):
                out[i, zlib.crc32(tok.encode()) % self.dim] += 1
        n = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(n == 0, 1, n)


class FakeChat:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def chat(self, messages, temperature=0, **kwargs):
        self.calls += 1
        self.last = messages
        return self.reply


def reviews():
    texts = {101: "Sony forces a PSN account to play, refunded the game because of the PSN requirement",
             102: "Servers are down every evening and matchmaking never finds a squad",
             103: "Great game with friends, spreading democracy all weekend long",
             104: "好玩的游戏但是服务器太差了经常掉线，真的很失望，希望官方尽快修复",
             105: "too short",
             106: " ".join(["The patch broke the balance of every weapon."] * 60),
             201: "A review of a game that is not one of our six core games at all"}
    return pd.DataFrame({"review_id": list(texts), "appid": [553850] * 6 + [49520],
                         "language": ["english", "english", "english", "schinese", "english", "english", "english"],
                         "voted_up": [False, False, True, False, False, False, True],
                         "created": pd.Timestamp("2024-05-04", tz="UTC"), "review_clean": list(texts.values())})


@unittest.skipUnless(HAS_DEPS, "needs pandas, pyarrow and rank_bm25")
class CorpusTests(unittest.TestCase):
    def test_tokenizer_splits_cjk(self):
        self.assertEqual(rag.tokenize("好玩的游戏 great GAME!"), ["好", "玩", "的", "游", "戏", "great", "game"])
        self.assertEqual(rag.tokenize("ゲーム最高 PSN"), ["ゲ", "ー", "ム", "最", "高", "psn"])

    def test_corpus_filters_and_chunks_keep_review_ids(self):
        c = rag.build_corpus(reviews(), n_random=10)
        self.assertNotIn(105, set(c.review_id))                       # under 20 characters
        self.assertNotIn(201, set(c.review_id))                       # not a core game
        long = c[c.review_id == 106]
        self.assertGreater(len(long), 1)
        self.assertTrue((long.text.str.len() <= 1000).all())
        self.assertEqual(long.chunk_id.tolist(), [f"106-{i}" for i in range(len(long))])
        self.assertFalse(c.chunk_id.duplicated().any())

    def test_chunker_cuts_text_without_punctuation(self):
        text = " ".join(["word"] * 600) + " " + "x" * 2500          # no sentence ends, one 2,500-char token
        chunks = rag.chunk_recursive(text, 1000)
        self.assertTrue(all(len(c) <= 1000 for c in chunks))
        self.assertEqual("".join(chunks).replace(" ", ""), text.replace(" ", ""))   # nothing lost

    def test_random_part_is_seeded_and_deep_is_kept(self):
        r = reviews()
        deep = r[r.review_id == 102]
        a = rag.build_corpus(r, deep=deep, n_random=2)
        self.assertIn(102, set(a.review_id))
        self.assertEqual(a.review_id.nunique(), 3)
        self.assertTrue(a.equals(rag.build_corpus(r, deep=deep, n_random=2)))

    def test_embeddings_are_computed_once(self):
        c = rag.build_corpus(reviews())
        folder = tempfile.mkdtemp()
        emb = FakeEmbedder()
        a = rag.embed_corpus(c, emb, folder)
        b = rag.embed_corpus(c, emb, folder)
        self.assertEqual(emb.calls, 1)
        np.testing.assert_array_equal(a, b)


@unittest.skipUnless(HAS_DEPS, "needs pandas, pyarrow and rank_bm25")
class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.corpus = rag.build_corpus(reviews())
        self.emb = FakeEmbedder()
        self.r = rag.Retriever(self.corpus, self.emb.encode(self.corpus.text), self.emb)

    def test_rrf_order(self):
        self.assertEqual(rag.rrf([["a", "b", "c"], ["c", "a", "d"]]), ["a", "c", "b", "d"])

    def test_methods_find_the_source(self):
        q = "PSN account requirement"
        for m in ("dense", "bm25", "hybrid"):
            self.assertEqual(self.r.review_ids(getattr(self.r, m)(q, 1)), [101], m)
        self.assertEqual(self.r.review_ids(self.r.bm25("服务器 掉线", 1)), [104])   # only thanks to the CJK split

    def test_hit_at_k(self):
        q = pd.DataFrame({"qid": ["q1", "q2", "q3"], "question": ["PSN account", "matchmaking servers", "price of DLC"],
                          "source_review_id": pd.array([101, 102, pd.NA], dtype="Int64"),
                          "answerable": [True, True, False]})
        h = rag.hit_at_k(self.r, q, ks=(1, 5)).set_index(["method", "k"])
        self.assertEqual(h.loc[("hybrid", 1), "questions"], 2)          # unanswerable questions excluded
        self.assertEqual(h.loc[("bm25", 1), "hit@k"], 1.0)

    def test_game_filter_reads_only_the_question(self):
        self.assertEqual(rag.game_in_question("Is Baldur\u2019s Gate 3 good?"), 1086940)
        self.assertIsNone(rag.game_in_question("Why does the game crash?"))
        self.assertIsNone(rag.game_in_question("Is Cyberpunk better than Overwatch 2?"))
        c = self.corpus.assign(appid=[275850 if r == 101 else 553850 for r in self.corpus.review_id])
        r = rag.GameRetriever(c, self.emb.encode(c.text), self.emb)
        for m in ("dense", "bm25", "hybrid"):
            self.assertNotIn(101, r.review_ids(getattr(r, m)("PSN account in Helldivers 2", 5)), m)
            self.assertEqual(r.review_ids(getattr(r, m)("PSN account requirement", 1)), [101], m)

    def test_reranker_orders_the_candidates(self):
        class Longest:
            def score(self, question, texts):
                return [len(t) for t in texts]
        r = rag.GameRetriever(self.corpus, self.emb.encode(self.corpus.text), self.emb, Longest(), pool=20)
        ids = r.reranked("PSN", 3)
        n = self.corpus.set_index("chunk_id").text.str.len()
        self.assertEqual([n[i] for i in ids], sorted(n, reverse=True)[:3])

    def test_fresh_questions_avoid_the_test_reviews(self):
        c = self.corpus.assign(text=self.corpus.text + "." * 80)
        chat = FakeChat("Is it good?")
        q = rag.fresh_questions(c, chat, exclude=[101], n=4)
        self.assertNotIn(101, q.source_review_id.tolist())
        self.assertIn("Game: Helldivers 2", chat.last[1]["content"])
        self.assertEqual(set(q.split), {"dev", "holdout"})
        self.assertNotIn("text", q)

    def test_load_questions(self):
        path = tempfile.mktemp(suffix=".csv")
        pd.DataFrame({"qid": ["q1", "q2"], "question": ["a?", "b?"], "source_review_id": [101, None],
                      "answerable": [True, False]}).to_csv(path, index=False)
        q = rag.load_questions(path)
        self.assertEqual(q.answerable.tolist(), [True, False])
        pd.DataFrame({"qid": ["q1"], "question": ["a?"], "source_review_id": [None], "answerable": [True]}).to_csv(path, index=False)
        with self.assertRaises(ValueError):
            rag.load_questions(path)


@unittest.skipUnless(HAS_DEPS, "needs pandas, pyarrow and rank_bm25")
class AnswerTests(unittest.TestCase):
    def test_refuses_without_context_and_without_calling_the_model(self):
        chat = FakeChat("Because of PSN [101].")
        a = rag.grounded_answer("Why?", pd.DataFrame(columns=["review_id", "text"]), chat)
        self.assertEqual((a["answer"], a["refused"], chat.calls), (rag.REFUSAL, True, 0))

    def test_answer_cites_retrieved_reviews(self):
        hits = pd.DataFrame({"review_id": [101, 102], "text": ["PSN needed", "servers down"]})
        chat = FakeChat("Players were angry because Sony required PSN [101].")
        a = rag.grounded_answer("Why are players angry?", hits, chat)
        self.assertEqual((a["cited"], a["grounded"], a["refused"]), ([101], True, False))
        self.assertIn("[101] PSN needed", chat.last[1]["content"])
        self.assertFalse(rag.grounded_answer("x", hits, FakeChat("Yes [999]."))["grounded"])

    def test_refusal_rate(self):
        corpus = rag.build_corpus(reviews())
        emb = FakeEmbedder()
        r = rag.Retriever(corpus, emb.encode(corpus.text), emb)
        q = pd.DataFrame({"qid": ["q1", "q2"], "question": ["PSN account", "What is the CEO's salary?"],
                          "source_review_id": pd.array([101, pd.NA], dtype="Int64"), "answerable": [True, False]})
        ans = rag.answer_all(q, r, FakeChat("I don’t know."))
        rr = rag.refusal_rate(ans)
        self.assertEqual((rr["refused when unanswerable"], rr["refused when answerable"]), (1.0, 1.0))
        self.assertTrue(ans.source_retrieved.all())



@unittest.skipUnless(HAS_DEPS, "needs pandas, pyarrow and rank_bm25")
class QuestionSheetTests(unittest.TestCase):
    def test_drafts_then_accepted_rows_become_the_answerable_questions(self):
        cand = pd.DataFrame({"review_id": [11, 12, 13], "appid": 553850, "language": "english",
                             "text": ["a", "b", "c"]})
        sheet = rag.draft_questions(cand, FakeChat("Does the game need a PSN account?\nextra line"))
        self.assertEqual(sheet.draft_question.tolist(), ["Does the game need a PSN account?"] * 3)
        sheet["keep"] = ["yes", "", "x"]
        sheet.loc[2, "question"] = "Are the servers stable?"
        with tempfile.TemporaryDirectory() as tmp:
            path, qpath = f"{tmp}/cand.csv", f"{tmp}/rag_questions.csv"
            sheet.to_csv(path, index=False)
            pd.DataFrame({"qid": ["u01"], "question": ["What is the share price?"], "source_review_id": [""],
                          "answerable": ["false"]}).to_csv(qpath, index=False)
            with self.assertRaises(ValueError):
                rag.questions_from_sheet(path, qpath, n=3)          # only 2 accepted
            out = rag.questions_from_sheet(path, qpath, n=2)
            self.assertEqual(out.qid.tolist(), ["q01", "q02", "u01"])
            self.assertEqual(out.question.tolist()[:2], ["Does the game need a PSN account?", "Are the servers stable?"])
            q = rag.load_questions(qpath)
            self.assertEqual(q[q.answerable].source_review_id.tolist(), [11, 13])

if __name__ == "__main__":
    unittest.main()
