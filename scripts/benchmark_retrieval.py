import sys
import time
import tempfile
import shutil
import psutil
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.backend.config import settings
from src.backend.database import init_db
from src.backend.models.workspace import WorkspaceCreate
from src.backend.services.workspace_service import WorkspaceService
from src.backend.services.ingestion_service import IngestionService
from src.backend.retrieval.query_parser import QueryParser
from src.backend.retrieval.lexical import LexicalRetriever
from src.backend.retrieval.dense import DenseRetriever, LocalSubwordHinglishEmbedder, LocalTransformerEmbedder
from src.backend.retrieval.router import RoutedRetriever

BENCHMARK_QUERIES = [
    # (dataset_key, query, expected_substrings_in_relevant_lines)
    ("sample", "Who owns authentication now and did they finish?", ["auth done, merged", "auth bhi le leta hoon"]),
    ("sample", "Payments ka kaam khatm hua kya ya kuch baaki hai?", ["payments webhook bacha hai", "Razorpay test mode"]),
    ("sample", "What did we decide about Razorpay payments, and did it change?", ["Razorpay test mode final", "QR wala scrap", "no Razorpay"]),
    ("sample", "Abhi kaunsa kaam kisi ke paas nahi hai?", ["search ka kya? abhi bhi koi nahi le raha", "search koi aur le lo"]),
    ("sample", "What is the latest demo deadline and why did it shift?", ["Demo day 26 Nov", "Notice mein typo tha"]),
    ("sample", "Rohan DB schema mein kya add kiya aur tests ka kya hua?", ["schema v2 ready. Added 'orders' table", "tests ab bhi pending"]),
    ("sample", "Why did the team avoid AWS for hosting?", ["free tier ka bill aa jata hai", "Render"]),
    ("sample", "What happened on 16 October with the domain?", ["Namecheap pe Rs 650", "campuscart.in"]),
    ("unseen", "What did Vikram finish?", ["MQTT ingestion khatam ho gaya"]),
    ("unseen", "Twilio drop karke kya decide hua?", ["Telegram bot alerts use karte hain"]),
    ("unseen", "Kaunsa module kisi ke paas nahi hai?", ["calibration module kaun karega", "calibration abhi unassigned hai"]),
    ("unseen", "Dashboard charts kitna percent complete hua?", ["dashboard charts 50% hue hain"]),
]

def evaluate_hits(candidates, expected_substrings, k=5):
    top_k = candidates[:k]
    if not top_k:
        return 0.0, 0.0
    relevant_hits = 0
    matched_expected = set()
    for c in top_k:
        low = c.excerpt.lower()
        is_rel = False
        for exp in expected_substrings:
            if exp.lower() in low:
                is_rel = True
                matched_expected.add(exp)
        if is_rel:
            relevant_hits += 1
    recall = 1.0 if len(matched_expected) > 0 else 0.0
    precision = relevant_hits / len(top_k)
    return recall, precision

def main():
    tmp_dir = Path(tempfile.mkdtemp(prefix="pm_bench_"))
    try:
        settings.DATA_DIR = tmp_dir
        settings.DATABASE_PATH = tmp_dir / "bench.db"
        settings.init_storage()
        init_db()

        ws_sample = WorkspaceService.create_workspace(WorkspaceCreate(name="Bench Sample"))
        IngestionService.ingest_file(ws_sample.id, "team_chat.txt", Path("data/team_chat.txt").read_bytes())

        ws_unseen = WorkspaceService.create_workspace(WorkspaceCreate(name="Bench Unseen"))
        IngestionService.ingest_file(ws_unseen.id, "unseen.txt", Path("data/fixtures/unseen_hinglish_chat.txt").read_bytes())

        ws_map = {"sample": ws_sample.id, "unseen": ws_unseen.id}
        proc = psutil.Process(os.getpid())

        def run_suite(label, fn):
            recalls, precisions, latencies = [], [], []
            ram_before = proc.memory_info().rss / (1024 * 1024)
            for ds, q, exp in BENCHMARK_QUERIES:
                t0 = time.perf_counter()
                cands = fn(ws_map[ds], q)
                latencies.append((time.perf_counter() - t0) * 1000)
                r, p = evaluate_hits(cands, exp, k=5)
                recalls.append(r)
                precisions.append(p)
            ram_after = proc.memory_info().rss / (1024 * 1024)
            print(f"{label:<36} | Recall@5: {sum(recalls)/len(recalls):.2f} | Prec@5: {sum(precisions)/len(precisions):.2f} | Avg Lat: {sum(latencies)/len(latencies):>6.1f} ms | RSS: {ram_after:>6.1f} MB (delta {ram_after-ram_before:+.1f} MB)")

        print("\n=== Retrieval & Multilingual Embedding Benchmark (k=5, n=12 English+Hinglish queries) ===")
        # 1. Lexical FTS5 only
        run_suite("1. SQLite FTS5 BM25 Only", lambda wid, q: LexicalRetriever.retrieve(wid, QueryParser.parse(wid, q), top_k=5))

        # 2. Subword Hinglish Dense only
        sub_emb = LocalSubwordHinglishEmbedder(dim=256)
        DenseRetriever.sync_workspace_embeddings(ws_sample.id, sub_emb)
        DenseRetriever.sync_workspace_embeddings(ws_unseen.id, sub_emb)
        run_suite("2. Local Subword-Hinglish Dense", lambda wid, q: DenseRetriever.retrieve(wid, QueryParser.parse(wid, q), top_k=5, embedder=sub_emb))

        # 3. Hybrid Routed (FTS5 + Subword Dense + RRF + Selective Rerank)
        run_suite("3. Routed Hybrid (FTS5+Dense+RRF)", lambda wid, q: RoutedRetriever.retrieve(wid, q, top_k=5).candidates)

        # 4. Local Cached Transformer (Qwen2.5-0.5B-Instruct mean-pooling)
        try:
            t_load = time.perf_counter()
            qwen_emb = LocalTransformerEmbedder("Qwen/Qwen2.5-0.5B-Instruct")
            load_ms = (time.perf_counter() - t_load) * 1000
            DenseRetriever.sync_workspace_embeddings(ws_sample.id, qwen_emb)
            DenseRetriever.sync_workspace_embeddings(ws_unseen.id, qwen_emb)
            print(f"   [Transformer load time: {load_ms:.1f} ms, dim={qwen_emb.dim}]")
            run_suite("4. Local Qwen2.5-0.5B MeanPool Dense", lambda wid, q: DenseRetriever.retrieve(wid, QueryParser.parse(wid, q), top_k=5, embedder=qwen_emb))
        except Exception as e:
            print(f"4. Local Transformer benchmark skipped: {e}")

    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

if __name__ == "__main__":
    main()
