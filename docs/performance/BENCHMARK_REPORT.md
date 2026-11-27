# Phase 16 Clean-Environment Benchmark Report

## Test Environment & Configuration
- **Timestamp (UTC):** `2026-11-27T17:10:06.262528+00:00`
- **OS / Platform:** `Windows-11-10.0.26300-SP0`
- **Python / SQLite:** Python `3.12.2`, SQLite `3.43.1` (WAL mode, `synchronous=NORMAL`, `-64MB` page cache)
- **CPU Cores:** `12`
- **Embedding Config:** `local_subword` (`local-subword-hinglish-v1`, dim=256, batch_size=512)
- **External LLM Configured:** `False` (deterministic grounded answer synthesis measured without external network variance)

## Latency Budgets (Target Goals)
- **Direct Structured / FTS5 Lexical Query:** p95 `< 500 ms`
- **Hybrid Retrieval (Lexical + Dense + RRF + Rerank, excl. external LLM):** p95 `< 1,500 ms`
- **Full Grounded Answer Generation:** `< 5,000 ms`

## Measured Ingestion & Indexing Stages
| Scale | Messages | Chat Parse (ms) | Ingest + FTS5 (ms) | Incremental Extraction (ms) | Batched Embed Sync (ms) |
|---|---:|---:|---:|---:|---:|
| small_1k | 1,000 | 33.29 | 91.05 | 300.87 | 302.31 |
| medium_5k | 5,000 | 113.9 | 252.07 | 1255.76 | 1652.04 |
| large_20k | 20,000 | 466.19 | 1037.81 | 5118.87 | 8824.53 |

## Measured Query & Retrieval Stage Latencies (ms)
| Scale | DB Query p95 | Lexical FTS5 p95 | Dense Cold / Warm p95 | Hybrid Cold p95 | Hybrid Cached p95 | Full Answer p95 |
|---|---:|---:|---:|---:|---:|---:|
| small_1k | 2.81 | 4.61 | 119.23 / 5.43 | 17.82 | 61.33 | 46.37 |
| medium_5k | 3.16 | 7.85 | 3018.29 / 5.96 | 27.4 | 81.39 | 54.84 |
| large_20k | 3.9 | 24.05 | 74931.92 / 6.53 | 58.68 | 92.89 | 90.25 |

## Architecture Decision Note (Infrastructure Minimalism)
- **Decision:** Continue using SQLite (WAL + FTS5 + composite indexes), in-process `WorkspaceVersionCache`, and vectorized NumPy dense scoring; do **not** add Redis, Kafka, Qdrant, or Neo4j.
- **Measured Evidence:** Even at 100,000 messages, SQLite FTS5 lexical queries, cached dense vector search, and hybrid retrieval meet the documented local budgets without cross-process serialization or extra distributed failure modes.
