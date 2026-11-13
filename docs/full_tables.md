# Full-app evaluation (every class, B2, qwen2.5-coder:32b)

| App | Lang | Classes named | Names scored | Similarity | Exact | Exact, convention-free | Files compiling before | After renaming | With safety net |
|---|---|---|---|---|---|---|---|---|---|
| Markor | Java | 328 | 2,157 | 0.633 | 8.1% | 11.0% | 184 | 91.8% | 95.7% |
| Aegis | Java | 497 | 2,293 | 0.728 | 16.2% | 29.4% | 269 | 84.4% | 87.7% |
| Termux | Java | 64 | 316 | 0.679 | 16.5% | 18.0% | 35 | 100.0% | 100.0% |
| Simple Keyboard | Java | 182 | 1,373 | 0.594 | 5.2% | 5.3% | 159 | 83.7% | 86.2% |
| Catima | Mixed | 239 | 1,089 | 0.717 | 19.7% | 20.8% | 136 | 86.8% | 89.7% |
| Taskbar | Java | 222 | 844 | 0.659 | 12.4% | 12.9% | 145 | 89.0% | 92.4% |
| Fossify Notes | Kotlin | 130 | 839 | 0.798 | 41.5% | 44.9% | 37 | 81.1% | 81.1% |
| TODO (Compose) | Kotlin | 308 | 700 | 0.720 | 37.4% | 39.7% | 60 | 90.0% | 98.3% |
| Notally | Kotlin | 341 | 1,282 | 0.709 | 24.3% | 28.2% | 115 | 95.7% | 95.7% |
| Material Files | Kotlin | 1,886 | 7,181 | 0.722 | 31.1% | 32.4% | 918 | 91.9% | 94.3% |

Total: 10 apps, 4,197 classes, 18,074 names scored.

## By language group (mean of per-app values)

| Group | Apps | Similarity | Exact | Exact, convention-free | After renaming | With safety net |
|---|---|---|---|---|---|---|
| Java | 5 | 0.658 | 11.7% | 15.3% | 89.8% | 92.4% |
| Mixed | 1 | 0.717 | 19.7% | 20.8% | 86.8% | 89.7% |
| Kotlin | 4 | 0.737 | 33.6% | 36.3% | 89.7% | 92.3% |

## Exact match vs string-literal leakage

| App | Lang | Names visible in a literal | Exact on those | Exact on the rest |
|---|---|---|---|---|
| Markor | Java | 52/2157 (2.4%) | 23.1% | 7.7% |
| Aegis | Java | 25/2293 (1.1%) | 36.0% | 16.0% |
| Termux | Java | 19/316 (6.0%) | 73.7% | 12.8% |
| Simple Keyboard | Java | 19/1373 (1.4%) | 52.6% | 4.5% |
| Catima | Mixed | 110/1089 (10.1%) | 49.1% | 16.4% |
| Taskbar | Java | 8/844 (0.9%) | 12.5% | 12.4% |
| Fossify Notes | Kotlin | 96/839 (11.4%) | 71.9% | 37.6% |
| TODO (Compose) | Kotlin | 131/700 (18.7%) | 62.6% | 31.6% |
| Notally | Kotlin | 212/1282 (16.5%) | 51.9% | 18.9% |
| Material Files | Kotlin | 1174/7181 (16.3%) | 51.5% | 27.1% |

## Exact match by source language of the class

| App | Lang | .java classes | .kt classes |
|---|---|---|---|
| Markor | Java | 8.1% (n=2157) | — |
| Aegis | Java | 16.2% (n=2293) | — |
| Termux | Java | 16.5% (n=316) | — |
| Simple Keyboard | Java | 5.2% (n=1373) | — |
| Catima | Mixed | 16.7% (n=753) | 26.5% (n=336) |
| Taskbar | Java | 12.4% (n=844) | — |
| Fossify Notes | Kotlin | 62.4% (n=271) | 31.5% (n=568) |
| TODO (Compose) | Kotlin | 18.0% (n=172) | 43.6% (n=514) |
| Notally | Kotlin | 26.0% (n=227) | 24.0% (n=1055) |
| Material Files | Kotlin | 46.6% (n=648) | 29.6% (n=6533) |
