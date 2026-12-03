# Ingestion Timing & Corpus Telemetry Report

**Generated:** 2026-12-03 00:55:23  
**Target Collection:** `agentic_rag` (`cloud_grpc`)  
**Files Scanned:** `28` (`514.01 MB`, `27` text-bearing + `1` scanned handwritten PDF)  
**Total Qdrant Points Indexed:** `37,699` (all 27 text-bearing books live & green)  
**Main Bulk Pass + DeGroot Wall Time:** `1019.75s` (`824.47s` + `195.28s`)  
**Stage Totals (Tracked Batch):** Parse `44.31s` | Embed `929.12s` | Qdrant Upsert `249.66s` (pipelined)

## Per-File Breakdown

| File | Size (MB) | Pages (Text/Total) | Chunks | Parse (s) | Embed (s) | Upsert (s) | Total (s) | Status |
|:---|---:|---:|---:|---:|---:|---:|---:|:---|
| `pydantic guide.pdf` | 0.24 | - | - | 0.00 | 0.00 | 0.00 | 0.00 | SKIPPED (already indexed) |
| `ml system design.pdf` | 0.53 | - | - | 0.00 | 0.00 | 0.00 | 0.00 | SKIPPED (already indexed) |
| `probability-and-mathematical-statistics-sahoo.pdf` | 1.26 | - | - | 0.00 | 0.00 | 0.00 | 0.00 | SKIPPED (already indexed) |
| `Designing Large Language Model Applications A Holistic ` | 4.31 | - | - | 0.00 | 0.00 | 0.00 | 0.00 | SKIPPED (already indexed) |
| `Building LLMs for Production.pdf` | 5.27 | - | - | 0.00 | 0.00 | 0.00 | 0.00 | SKIPPED (already indexed) |
| `pattern recoginition and machine learning.pdf` | 7.13 | 746/746 | 2311 | 2.70 | 33.86 | 20.36 | 38.47 | OK |
| `Hands-on-Machine-Learning.pdf` | 7.35 | 501/510 | 1328 | 0.90 | 12.81 | 8.80 | 15.49 | OK |
| `Statistics (1).pdf` | 7.43 | 152/152 | 211 | 0.56 | 1.40 | 1.11 | 3.09 | OK |
| `DeGroot M., Schervish M. - Probability and statistics-A` | 9.96 | 1363/1364 | 4620 | 5.74 | 187.85 | 32.74 | 195.28 | OK |
| `System Design Interview by Alex Xu.pdf` | 9.97 | 264/269 | 440 | 0.39 | 3.79 | 4.64 | 7.14 | OK |
| `handsonllms.pdf` | 10.63 | 296/299 | 478 | 0.38 | 5.41 | 3.96 | 7.22 | OK |
| `A Hands-On Guide to Fine-Tuning Large Language Models w` | 11.32 | 299/300 | 722 | 0.77 | 27.81 | 5.16 | 30.05 | OK |
| `The Elements of Statistical Learning - Data Mining, Inf` | 12.16 | 758/758 | 2512 | 3.13 | 107.75 | 19.69 | 112.14 | OK |
| `Practical Statistics for Data Scientists.pdf` | 13.54 | 554/562 | 851 | 1.14 | 20.85 | 5.39 | 23.16 | OK |
| `Probability and Statistical Inference.pdf` | 14.73 | 690/690 | 1702 | 1.77 | 60.56 | 11.66 | 63.56 | OK |
| `O-riley-Introducing-MLOps-1649392767.pdf` | 14.77 | 173/185 | 531 | 1.17 | 6.83 | 4.43 | 10.17 | OK |
| `[1] Data Mining - Concepts and Techniques (3rd Ed).pdf` | 15.33 | 739/740 | 2511 | 3.51 | 52.88 | 17.21 | 57.78 | OK |
| `Designing Machine Learning Systems.pdf` | 15.49 | 382/389 | 1145 | 0.80 | 23.90 | 7.60 | 25.57 | OK |
| `Build a Large Language Model (From Scratch) (Sebastian ` | 17.29 | 367/370 | 969 | 1.05 | 36.87 | 7.17 | 39.12 | OK |
| `RAG SYSTEMS.pdf` | 19.08 | 50/50 | 171 | 1.23 | 11.76 | 1.20 | 14.20 | OK |
| `intro to statistical learning.pdf` | 19.13 | 613/613 | 1971 | 3.52 | 62.97 | 13.54 | 67.58 | OK |
| `Designing Data Intensive Applications - Martin Kleppman` | 23.82 | 591/613 | 1951 | 1.41 | 43.68 | 14.11 | 46.16 | OK |
| `ML Machine Learning-A Probabilistic Perspective.pdf` | 25.69 | 1075/1098 | 3238 | 5.98 | 116.44 | 21.43 | 123.44 | OK |
| `Generative AI in Action (Amit Bahree) (Z-Library).pdf` | 29.33 | 466/466 | 1369 | 1.37 | 22.72 | 11.79 | 27.64 | OK |
| `AI Engineering by Chip Huyen.pdf` | 29.84 | 988/991 | 1638 | 0.80 | 9.35 | 10.26 | 12.68 | OK |
| `FUNDAMENTAL OF MATHEMATICAL STATISTICS-S C GUPTA & V K ` | 50.62 | 1301/1303 | 3101 | 5.00 | 64.68 | 19.00 | 71.11 | OK |
| `stats-handwritten-notes.pdf` | 62.47 | 0/155 | 0 | 0.28 | 0.00 | 0.00 | 0.29 | EMPTY/SCANNED_PDF |
| `Practical MLOps_ Operationalizing Machine Learning Mode` | 75.32 | 451/461 | 1078 | 0.68 | 14.94 | 8.42 | 16.64 | OK |
