# Full-app evaluation (every class, B2, qwen2.5-coder:32b)

| App | Lang | Classes named | Names scored | Similarity | Exact | Exact, convention-free | Files compiling before | After renaming | With safety net |
|---|---|---|---|---|---|---|---|---|---|
| Markor | Java | 328 | 2,157 | 0.633 | 8.1% | 11.0% | 184 | 91.8% | 95.7% |
| Aegis | Java | 497 | 2,293 | 0.728 | 16.2% | 29.4% | 269 | 84.4% | 87.7% |
| Termux | Java | 64 | 316 | 0.679 | 16.5% | 18.0% | 35 | 100.0% | 100.0% |
| Simple Keyboard | Java | 182 | 1,373 | 0.594 | 5.2% | 5.3% | 159 | 83.7% | 86.2% |
| Catima | Mixed | 239 | 1,060 | 0.716 | 19.1% | 19.8% | 136 | 86.8% | 89.7% |
| Taskbar | Java | 222 | 844 | 0.659 | 12.4% | 12.9% | 145 | 89.0% | 92.4% |
| Fossify Notes | Kotlin | 130 | 825 | 0.801 | 41.7% | 45.1% | 37 | 81.1% | 81.1% |
| TODO (Compose) | Kotlin | 308 | 445 | 0.750 | 35.7% | 38.6% | 60 | 90.0% | 98.3% |
| Notally | Kotlin | 341 | 1,093 | 0.724 | 22.8% | 27.0% | 115 | 95.7% | 95.7% |
| Material Files | Kotlin | 1,886 | 6,650 | 0.728 | 31.7% | 32.2% | 918 | 91.9% | 94.3% |

Total: 10 apps, 4,197 classes, 17,056 names scored.

## By language group (mean of per-app values)

| Group | Apps | Similarity | Exact | Exact, convention-free | After renaming | With safety net |
|---|---|---|---|---|---|---|
| Java | 5 | 0.658 | 11.7% | 15.3% | 89.8% | 92.4% |
| Mixed | 1 | 0.716 | 19.1% | 19.8% | 86.8% | 89.7% |
| Kotlin | 4 | 0.751 | 33.0% | 35.7% | 89.7% | 92.3% |

## Exact match vs string-literal leakage

| App | Lang | Names visible in a literal | Exact on those | Exact on the rest |
|---|---|---|---|---|
| Markor | Java | 52/2157 (2.4%) | 23.1% | 7.7% |
| Aegis | Java | 25/2293 (1.1%) | 36.0% | 16.0% |
| Termux | Java | 19/316 (6.0%) | 73.7% | 12.8% |
| Simple Keyboard | Java | 19/1373 (1.4%) | 52.6% | 4.5% |
| Catima | Mixed | 108/1060 (10.2%) | 49.1% | 15.7% |
| Taskbar | Java | 8/844 (0.9%) | 12.5% | 12.4% |
| Fossify Notes | Kotlin | 96/825 (11.6%) | 71.9% | 37.7% |
| TODO (Compose) | Kotlin | 107/445 (24.0%) | 65.4% | 26.3% |
| Notally | Kotlin | 168/1093 (15.4%) | 46.4% | 18.5% |
| Material Files | Kotlin | 1075/6650 (16.2%) | 54.6% | 27.3% |

## Exact match by source language of the class

| App | Lang | .java classes | .kt classes |
|---|---|---|---|
| Markor | Java | 8.1% (n=2157) | — |
| Aegis | Java | 16.2% (n=2293) | — |
| Termux | Java | 16.5% (n=316) | — |
| Simple Keyboard | Java | 5.2% (n=1373) | — |
| Catima | Mixed | 16.7% (n=753) | 24.8% (n=307) |
| Taskbar | Java | 12.4% (n=844) | — |
| Fossify Notes | Kotlin | 62.4% (n=271) | 31.6% (n=554) |
| TODO (Compose) | Kotlin | 18.0% (n=172) | 46.9% (n=273) |
| Notally | Kotlin | 26.0% (n=227) | 21.9% (n=866) |
| Material Files | Kotlin | 46.6% (n=648) | 30.1% (n=6002) |
