"""Review Q&A with retrieval-augmented generation (docs/plan.md, section 6, pre-registered).

As in session 2 (Part 3): chunk, embed once, index, retrieve, answer only from what was retrieved,
and measure retrieval with hit@k. Differences that the data forces:
- multilingual embeddings (paraphrase-multilingual-MiniLM-L12-v2): 26-29 languages per game;
- one review = one chunk; reviews over 1,000 characters are split with the recursive chunker of
  session 2, and every chunk keeps its review_id, so hit@k is measured on the source review;
- the BM25 tokenizer splits Chinese, Japanese and Korean runs into single characters, otherwise those
  reviews (one whitespace-free "word" each) never match a query;
- hybrid = Reciprocal Rank Fusion of dense and BM25, 1 / (60 + rank), the primary method.

The corpus uses `review_clean` (no URLs, e-mails, @mentions or profile links). When chromadb is not
installed (offline tests), a numpy brute-force index gives the same ranking for normalised vectors.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from radar.config import CORE_GAMES

EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
CHAT_MODEL = "granite4:3b"
REFUSAL = "I don't know"
RAG_SYSTEM = ("You answer questions about Steam reviews. Answer ONLY with information from the REVIEWS below. "
              f"If the answer is not in the reviews, say exactly: {REFUSAL}. "
              "Cite the review ids you used in [brackets], for example [123456789]. Be brief.")
QUESTION_COLUMNS = ["qid", "question", "source_review_id", "answerable"]


# ---------------------------------------------------------------- corpus

def _hard_split(text: str, max_chars: int) -> list[str]:
    """Last level for pieces with no sentence punctuation (ASCII art, run-on text): cut at spaces,
    or every max_chars characters when there are none."""
    out, current = [], ""
    for word in text.split(" "):
        while len(word) > max_chars:
            if current:
                out.append(current)
                current = ""
            out.append(word[:max_chars])
            word = word[max_chars:]
        if current and len(current) + 1 + len(word) > max_chars:
            out.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    if current.strip():
        out.append(current)
    return [c.strip() for c in out if c.strip()]


def chunk_recursive(text: str, max_chars: int = 1000) -> list[str]:
    """Session 2 recursive chunker (paragraphs, then sentences when a paragraph is too long), plus a
    last level that cuts at spaces the pieces still longer than max_chars."""
    chunks = []
    for para in [p.strip() for p in text.split("\n\n") if p.strip()]:
        if len(para) <= max_chars:
            chunks.append(para)
            continue
        current = ""
        for sent in re.split(r"(?<=[.!?])\s+", para):
            if len(current) + len(sent) > max_chars and current:
                chunks.append(current.strip())
                current = ""
            current += sent + " "
        if current.strip():
            chunks.append(current.strip())
    return [piece for c in chunks for piece in (_hard_split(c, max_chars) if len(c) > max_chars else [c])]


def build_corpus(reviews: pd.DataFrame, deep: pd.DataFrame | None = None, n_random: int = 50_000,
                 seed: int = 42, min_chars: int = 20, max_chars: int = 1000, core_only: bool = True) -> pd.DataFrame:
    """Deep samples (all) + n_random reviews of the daily samples, cleaned text >= min_chars.

    Returns one row per chunk: chunk_id, review_id, appid, language, voted_up, created, text."""
    keep = ["review_id", "appid", "language", "voted_up", "created", "review_clean"]

    def usable(df):
        df = df[[c for c in keep if c in df]].copy()
        df = df[df.review_clean.notna() & (df.review_clean.str.len() >= min_chars)]
        if core_only:
            df = df[df.appid.astype(int).isin(list(CORE_GAMES))]
        return df.drop_duplicates("review_id")

    pool = usable(reviews)
    parts = []
    if deep is not None and len(deep):
        d = usable(deep)
        parts.append(d)
        pool = pool[~pool.review_id.isin(d.review_id)]
    rng = np.random.default_rng(seed)
    parts.append(pool.iloc[np.sort(rng.choice(len(pool), size=min(n_random, len(pool)), replace=False))])
    docs = pd.concat(parts, ignore_index=True)

    rows = []
    for r in docs.itertuples(index=False):
        text = r.review_clean
        chunks = [text] if len(text) <= max_chars else chunk_recursive(text, max_chars)
        for i, c in enumerate(chunks):
            rows.append({"chunk_id": str(r.review_id) if len(chunks) == 1 else f"{r.review_id}-{i}",
                         "review_id": int(r.review_id), "appid": int(r.appid), "language": r.language,
                         "voted_up": r.voted_up, "created": r.created, "text": c})
    return pd.DataFrame(rows, columns=["chunk_id", "review_id", "appid", "language", "voted_up", "created", "text"])


# ---------------------------------------------------------------- embeddings

class Embedder:
    """sentence-transformers model loaded on first use (Colab: GPU)."""

    def __init__(self, model: str = EMBED_MODEL, device: str | None = None, batch_size: int = 128):
        self.model_name, self.device, self.batch_size, self._model = model, device, batch_size, None

    def encode(self, texts) -> np.ndarray:
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name, device=self.device)
        return self._model.encode(list(texts), batch_size=self.batch_size, normalize_embeddings=True,
                                  convert_to_numpy=True, show_progress_bar=False).astype("float32")


def embed_corpus(corpus: pd.DataFrame, embedder, folder) -> np.ndarray:
    """Embeddings computed once and stored (embeddings.npy + embedding_ids.parquet in `folder`)."""
    folder = Path(folder)
    vec, ids = folder / "embeddings.npy", folder / "embedding_ids.parquet"
    if vec.exists() and ids.exists():
        stored = pd.read_parquet(ids).chunk_id.tolist()
        if stored == corpus.chunk_id.tolist():
            return np.load(vec)
    emb = np.asarray(embedder.encode(corpus.text.tolist()), dtype="float32")
    folder.mkdir(parents=True, exist_ok=True)
    np.save(vec, emb)
    corpus[["chunk_id"]].to_parquet(ids, index=False)
    return emb


# ---------------------------------------------------------------- indexes

class DenseIndex:
    """Brute-force cosine search over L2-normalised vectors (used offline and as a check of Chroma)."""

    def __init__(self, ids, emb: np.ndarray):
        self.ids, self.emb = list(ids), np.asarray(emb, dtype="float32")

    def search(self, qvec: np.ndarray, k: int = 10) -> list[tuple[str, float]]:
        s = self.emb @ np.asarray(qvec, dtype="float32").ravel()
        top = np.argsort(-s, kind="stable")[:k]
        return [(self.ids[i], float(s[i])) for i in top]


class ChromaIndex:
    """Persistent ChromaDB collection with cosine distance (session 2, 2.4); we pass our own vectors."""

    def __init__(self, ids, emb: np.ndarray, path, name: str = "reviews", metadatas=None, batch: int = 5000):
        import chromadb
        self.client = chromadb.PersistentClient(path=str(path))
        try:
            col = self.client.get_collection(name)
            if col.count() != len(ids):
                self.client.delete_collection(name)
                col = None
        except Exception:
            col = None
        if col is None:
            col = self.client.create_collection(name, metadata={"hnsw:space": "cosine"})
            ids = list(ids)
            for i in range(0, len(ids), batch):
                col.add(ids=ids[i:i + batch], embeddings=emb[i:i + batch].tolist(),
                        metadatas=None if metadatas is None else metadatas[i:i + batch])
        self.col = col

    def search(self, qvec: np.ndarray, k: int = 10) -> list[tuple[str, float]]:
        r = self.col.query(query_embeddings=[np.asarray(qvec).ravel().tolist()], n_results=k)
        return [(i, 1 - d) for i, d in zip(r["ids"][0], r["distances"][0])]


def dense_index(ids, emb: np.ndarray, path=None):
    """ChromaDB if installed and a folder is given, else the numpy index."""
    if path is not None:
        try:
            return ChromaIndex(ids, emb, path)
        except ImportError:
            pass
    return DenseIndex(ids, emb)


_CJK = "぀-ヿ㐀-䶿一-鿿豈-﫿가-힯"   # kana, CJK ideographs, Hangul
_TOKEN = re.compile(rf"[{_CJK}]|[^\W{_CJK}]+")


def tokenize(text: str) -> list[str]:
    """Lower-cased word tokens; Chinese, Japanese and Korean runs split into single characters."""
    return _TOKEN.findall((text or "").lower())


class BM25Index:
    """Keyword search (session 2, 3.5) with the CJK-aware tokenizer."""

    def __init__(self, ids, texts):
        from rank_bm25 import BM25Okapi
        self.ids = list(ids)
        self.bm25 = BM25Okapi([tokenize(t) or ["<empty>"] for t in texts])

    def search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        s = self.bm25.get_scores(tokenize(query))
        top = np.argsort(-s, kind="stable")[:k]
        return [(self.ids[i], float(s[i])) for i in top]


def rrf(rankings, k: int = 60, top: int = 10) -> list:
    """Reciprocal Rank Fusion, as in session 2: score = sum over rankings of 1 / (k + rank), rank from 0."""
    fused: dict = {}
    for ranking in rankings:
        for r, i in enumerate(ranking):
            fused[i] = fused.get(i, 0.0) + 1.0 / (k + r)
    return sorted(fused, key=lambda i: -fused[i])[:top]


class Retriever:
    """Dense, BM25 and hybrid retrieval over one corpus; results are chunk ids."""

    def __init__(self, corpus: pd.DataFrame, emb: np.ndarray, embedder, index_path=None):
        self.corpus = corpus.set_index("chunk_id", drop=False)
        self.embedder = embedder
        self.dense_index = dense_index(corpus.chunk_id, emb, index_path)
        self.bm25_index = BM25Index(corpus.chunk_id, corpus.text)

    def dense(self, question: str, k: int = 10) -> list[str]:
        return [i for i, _ in self.dense_index.search(self.embedder.encode([question])[0], k)]

    def bm25(self, question: str, k: int = 10) -> list[str]:
        return [i for i, _ in self.bm25_index.search(question, k)]

    def hybrid(self, question: str, k: int = 10) -> list[str]:
        return rrf([self.dense(question, 20), self.bm25(question, 20)], top=k)

    def retrieve(self, question: str, k: int = 5, method: str = "hybrid") -> pd.DataFrame:
        return self.corpus.loc[getattr(self, method)(question, k)].reset_index(drop=True)

    def review_ids(self, chunk_ids) -> list[int]:
        return [int(x) for x in self.corpus.loc[list(chunk_ids), "review_id"]]


# ---------------------------------------------------------------- exploratory retrieval (plan section 6, 15 Dec)

GAME_ALIASES = {     # frozen before the dev questions were drafted; matched in the question only
    553850: ("helldivers",), 2357570: ("overwatch", "ow2"), 949230: ("cities: skylines", "cities skylines"),
    1091500: ("cyberpunk",), 1086940: ("baldur", "bg3"), 275850: ("no man's sky", "no mans sky"),
}
EXPLORATORY_EMBED_MODEL = "BAAI/bge-m3"
RERANK_MODEL = "BAAI/bge-reranker-v2-m3"


def game_in_question(question: str) -> int | None:
    """appid of the one game the question names, else None (no game, or more than one: search all)."""
    q = question.lower().replace("\u2019", "'")
    found = [a for a, names in GAME_ALIASES.items() if any(n in q for n in names)]
    return found[0] if len(found) == 1 else None


class Reranker:
    """Cross-encoder that reads the question and the review together; loaded on first use."""

    def __init__(self, model: str = RERANK_MODEL, device: str | None = None, batch_size: int = 32):
        self.model_name, self.device, self.batch_size, self._model = model, device, batch_size, None

    def score(self, question: str, texts) -> np.ndarray:
        if self._model is None:
            from sentence_transformers import CrossEncoder
            self._model = CrossEncoder(self.model_name, device=self.device, max_length=1024)
        return np.asarray(self._model.predict([(question, t) for t in texts], batch_size=self.batch_size,
                                              show_progress_bar=False))


class GameRetriever(Retriever):
    """Exploratory (after the pre-registered result was known): the same searches restricted to the game
    the question names, and `reranked`, a cross-encoder over the top `pool` of each search."""

    def __init__(self, corpus: pd.DataFrame, emb: np.ndarray, embedder, reranker=None, pool: int = 100):
        super().__init__(corpus, emb, embedder)
        self.reranker, self.pool = reranker, pool
        self._appid = corpus.appid.to_numpy()

    def _top(self, scores, question: str, k: int) -> list[str]:
        game = game_in_question(question)
        rows = np.arange(len(scores)) if game is None else np.flatnonzero(self._appid == game)
        return [self.dense_index.ids[i] for i in rows[np.argsort(-scores[rows], kind="stable")[:k]]]

    def dense(self, question: str, k: int = 10) -> list[str]:
        return self._top(self.dense_index.emb @ self.embedder.encode([question])[0], question, k)

    def bm25(self, question: str, k: int = 10) -> list[str]:
        return self._top(self.bm25_index.bm25.get_scores(tokenize(question)), question, k)

    def candidates(self, question: str) -> list[str]:
        """What the reranker reads: if the source review is not here, no reranker can find it."""
        return list(dict.fromkeys(self.dense(question, self.pool) + self.bm25(question, self.pool)))

    def reranked(self, question: str, k: int = 10) -> list[str]:
        ids = self.candidates(question)
        s = np.asarray(self.reranker.score(question, self.corpus.loc[ids, "text"].tolist()))
        return [ids[i] for i in np.argsort(-s, kind="stable")[:k]]


def fresh_questions(corpus: pd.DataFrame, chat, exclude, n: int = 200, seed: int = 7, log=print) -> pd.DataFrame:
    """New questions for the exploratory experiment, drafted like the test ones but used as drafted (nobody
    reads them) and with the game's name given to the drafter, because 23 of the 30 test questions name it.
    Never from the reviews in `exclude` or from a text that appears twice. Even rows: dev; odd rows: holdout."""
    c = corpus[~corpus.review_id.isin(set(exclude)) & ~corpus.text.duplicated(keep=False)]
    cand = question_candidates(c, n=n, seed=seed)
    text = cand.text
    cand["text"] = "Game: " + cand.appid.map(CORE_GAMES) + "\nReview: " + text
    q = draft_questions(cand, chat, log=log).assign(text=text)
    q = pd.DataFrame({"qid": [f"x{i:03d}" for i in range(len(q))], "question": q.draft_question,
                      "source_review_id": q.review_id.astype("Int64"), "answerable": True,
                      "split": np.where(np.arange(len(q)) % 2 == 0, "dev", "holdout")})
    return q[q.question.str.strip() != ""].reset_index(drop=True)


ANSWERS_QUESTION = {"answers": {
    "type": "noul", "instructions": "Does this Steam review answer the question?",
    "criteria": {"true": "The review says something that answers the question, even in part",
                 "false": "The review does not say anything that answers the question"}}}


def answers_question(question: str, texts, decision) -> list[bool]:
    """A local decision model judges each review on its own: it is not told the method, the rank or which
    review is the source."""
    return [float(decision.ask(f"Question: {question}\nSteam review: {t}", ANSWERS_QUESTION)["answers"]["answers"]["noul"]) >= 0.5
            for t in texts]


# ---------------------------------------------------------------- evaluation

def load_questions(path) -> pd.DataFrame:
    """labels/rag_questions.csv: qid, question, source_review_id (empty if unanswerable), answerable."""
    q = pd.read_csv(path, dtype={"qid": str, "question": str})
    missing = set(QUESTION_COLUMNS) - set(q.columns)
    if missing:
        raise ValueError(f"missing columns {sorted(missing)}")
    q["answerable"] = q.answerable.astype(str).str.strip().str.lower().isin(["true", "1", "yes"])
    q["source_review_id"] = pd.to_numeric(q.source_review_id, errors="coerce").astype("Int64")
    bad = q[q.answerable == q.source_review_id.isna()]
    if len(bad):
        raise ValueError(f"answerable questions need a source review and unanswerable ones none: {bad.qid.tolist()}")
    if q.qid.duplicated().any():
        raise ValueError("duplicated qid")
    return q


def hit_at_k(retriever: Retriever, questions: pd.DataFrame, ks=(1, 3, 5),
             methods=("dense", "bm25", "hybrid")) -> pd.DataFrame:
    """Share of answerable questions whose source review is among the top-k retrieved chunks."""
    ans = questions[questions.answerable]
    rows = []
    for m in methods:
        ranked = {q.qid: retriever.review_ids(getattr(retriever, m)(q.question, max(ks))) for q in ans.itertuples()}
        for k in ks:
            hits = [int(q.source_review_id) in ranked[q.qid][:k] for q in ans.itertuples()]
            rows.append({"method": m, "k": k, "questions": len(hits), "hit@k": float(np.mean(hits)) if hits else np.nan})
    return pd.DataFrame(rows)


def is_refusal(answer: str) -> bool:
    a = (answer or "").lower().replace("’", "'")
    return "i don't know" in a or "i do not know" in a


def cited_ids(answer: str) -> list[int]:
    return [int(x) for x in re.findall(r"\[(\d+)\]", answer or "")]


def grounded_answer(question: str, hits: pd.DataFrame, chat) -> dict:
    """Answer only from the retrieved reviews, citing [review_id]; with no reviews, refuse without asking."""
    if hits is None or hits.empty:
        return {"answer": REFUSAL, "cited": [], "retrieved": [], "grounded": True, "refused": True}
    context = "\n\n---\n\n".join(f"[{r.review_id}] {r.text}" for r in hits.itertuples())
    out = chat.chat([{"role": "system", "content": RAG_SYSTEM},
                     {"role": "user", "content": f"REVIEWS:\n{context}\n\nQUESTION: {question}"}], temperature=0)
    retrieved = [int(x) for x in hits.review_id]
    cited = cited_ids(out)
    return {"answer": out, "cited": cited, "retrieved": retrieved,
            "grounded": set(cited) <= set(retrieved), "refused": is_refusal(out)}


def answer_all(questions: pd.DataFrame, retriever: Retriever, chat, k: int = 5, method: str = "hybrid") -> pd.DataFrame:
    """Grounded answers to every question; refusal is measured on the unanswerable ones."""
    rows = []
    for q in questions.itertuples():
        a = grounded_answer(q.question, retriever.retrieve(q.question, k, method), chat)
        rows.append({"qid": q.qid, "answerable": q.answerable,
                     "source_retrieved": (not q.answerable) or int(q.source_review_id) in a["retrieved"]} | a)
    return pd.DataFrame(rows)


def refusal_rate(answers: pd.DataFrame) -> dict:
    """Refusals on unanswerable questions (want 1) and on answerable ones (want 0); citations outside
    the retrieved reviews."""
    un, an = answers[~answers.answerable], answers[answers.answerable]
    return {"unanswerable": len(un), "refused when unanswerable": float(un.refused.mean()) if len(un) else np.nan,
            "answerable": len(an), "refused when answerable": float(an.refused.mean()) if len(an) else np.nan,
            "answerable with the source review retrieved": int(an.source_retrieved.sum()),
            "refused with the source review retrieved": int((an.refused & an.source_retrieved).sum()),
            "answers citing a review not retrieved": int((~answers.grounded).sum())}


def question_candidates(corpus: pd.DataFrame, n: int = 60, seed: int = 42, min_chars: int = 80) -> pd.DataFrame:
    """Reviews to write the 30 test questions from (each question gets its source review_id).
    The sheet has review text: Drive only. Written before the index is queried (plan section 6)."""
    c = corpus.drop_duplicates("review_id")
    c = c[c.text.str.len() >= min_chars]
    rng = np.random.default_rng(seed)
    pick = c.iloc[np.sort(rng.choice(len(c), size=min(n, len(c)), replace=False))]
    return pick[["review_id", "appid", "language", "text"]].reset_index(drop=True)


DRAFT_SYSTEM = ("Write ONE short English question that a player could ask about this game and that this Steam "
                "review answers. Use your own words, do not copy phrases from the review. Answer only with the question.")


def draft_questions(candidates: pd.DataFrame, chat, log=print) -> pd.DataFrame:
    """A local model drafts one paraphrased question per candidate review, so the person only accepts or
    edits (plan section 6; the drafts are model-written, logged in docs/issues.md). Adds `draft_question`,
    `keep` (fill yes for the 30 you accept) and `question` (fill only to replace the draft)."""
    out = candidates.copy()
    drafts = []
    for t in out.text:
        try:
            drafts.append(chat.chat([{"role": "system", "content": DRAFT_SYSTEM}, {"role": "user", "content": t}],
                                    temperature=0, max_tokens=80).strip().splitlines()[0])
        except Exception as e:
            log(f"draft failed ({e!r:.80})")
            drafts.append("")
    out["draft_question"], out["keep"], out["question"] = drafts, "", ""
    return out


def questions_from_sheet(sheet, questions_path, n: int = 30) -> pd.DataFrame:
    """The accepted rows of the candidate sheet (keep = yes) become the answerable questions q01..qNN of
    labels/rag_questions.csv; an edited `question` wins over the draft. Unanswerable rows are kept."""
    s = pd.read_csv(sheet, dtype=str, keep_default_na=False)
    acc = s[s.keep.str.strip().str.lower().isin({"yes", "y", "si", "sí", "1", "true", "x"})]
    if len(acc) != n:
        raise ValueError(f"{len(acc)} questions accepted, need exactly {n}")
    text = acc.question.where(acc.question.str.strip() != "", acc.draft_question).str.strip()
    if (text == "").any():
        raise ValueError("an accepted row has no question")
    new = pd.DataFrame({"qid": [f"q{i:02d}" for i in range(1, n + 1)], "question": text.to_numpy(),
                        "source_review_id": acc.review_id.astype("int64").to_numpy(), "answerable": "true"})
    old = pd.read_csv(questions_path, dtype=str, keep_default_na=False)
    out = pd.concat([new, old[old.answerable.str.lower() != "true"]], ignore_index=True)[QUESTION_COLUMNS]
    out.to_csv(questions_path, index=False)
    load_questions(questions_path)          # same checks as the notebook
    return out
