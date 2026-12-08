# Model comparison (full-app, every class, B2)

Baseline: **qwen2.5-coder:32b**. Apps: 10 (Markor, Aegis, Termux, Simple Keyboard, Catima, Taskbar, Fossify Notes, TODO (Compose), Notally, Material Files).

## 1. Per app

| App | Lang | Model | Names scored | Coverage | Similarity | Exact | Exact, strict | Compiling before | After renaming | With safety net |
|---|---|---|---|---|---|---|---|---|---|---|
| Markor | Java | qwen2.5-coder:32b | 2,157 | 100.0% | 0.633 | 8.1% | 8.1% | 184 | 91.8% | 95.7% |
| Markor | Java | qwen3.6:27b | 2,157 | 100.0% | 0.653 | 11.0% | 11.0% | 184 | 91.3% | 94.6% |
| Markor | Java | qwen3-coder:30b | 2,156 | 100.0% | 0.644 | 8.5% | 8.5% | 184 | 91.8% | 96.2% |
| Aegis | Java | qwen2.5-coder:32b | 2,293 | 100.0% | 0.728 | 16.2% | 16.2% | 269 | 84.4% | 87.7% |
| Aegis | Java | qwen3.6:27b | 2,293 | 100.0% | 0.757 | 22.4% | 22.4% | 269 | 84.4% | 87.4% |
| Aegis | Java | qwen3-coder:30b | 2,292 | 100.0% | 0.725 | 16.1% | 16.0% | 269 | 83.3% | 85.5% |
| Termux | Java | qwen2.5-coder:32b | 316 | 100.0% | 0.679 | 16.5% | 16.5% | 35 | 100.0% | 100.0% |
| Termux | Java | qwen3.6:27b | 316 | 100.0% | 0.701 | 16.8% | 16.8% | 35 | 100.0% | 100.0% |
| Termux | Java | qwen3-coder:30b | 316 | 100.0% | 0.690 | 17.7% | 17.7% | 35 | 100.0% | 100.0% |
| Simple Keyboard | Java | qwen2.5-coder:32b | 1,373 | 100.0% | 0.594 | 5.2% | 5.2% | 159 | 83.7% | 86.2% |
| Simple Keyboard | Java | qwen3.6:27b | 1,373 | 100.0% | 0.609 | 9.1% | 9.1% | 159 | 82.4% | 84.9% |
| Simple Keyboard | Java | qwen3-coder:30b | 1,373 | 100.0% | 0.601 | 4.1% | 4.1% | 159 | 81.1% | 83.7% |
| Catima | Mixed | qwen2.5-coder:32b | 1,060 | 100.0% | 0.716 | 19.1% | 19.1% | 136 | 86.8% | 89.7% |
| Catima | Mixed | qwen3.6:27b | 1,060 | 100.0% | 0.756 | 33.9% | 33.9% | 136 | 89.0% | 90.4% |
| Catima | Mixed | qwen3-coder:30b | 1,060 | 100.0% | 0.721 | 23.4% | 23.4% | 136 | 87.5% | 89.0% |
| Taskbar | Java | qwen2.5-coder:32b | 844 | 98.5% | 0.659 | 12.4% | 12.3% | 145 | 89.0% | 92.4% |
| Taskbar | Java | qwen3.6:27b | 857 | 100.0% | 0.701 | 18.3% | 18.3% | 145 | 87.6% | 91.7% |
| Taskbar | Java | qwen3-coder:30b | 856 | 99.9% | 0.688 | 10.9% | 10.9% | 145 | 89.0% | 91.7% |
| Fossify Notes | Kotlin | qwen2.5-coder:32b | 825 | 100.0% | 0.801 | 41.7% | 41.7% | 37 | 81.1% | 81.1% |
| Fossify Notes | Kotlin | qwen3.6:27b | 825 | 100.0% | 0.838 | 55.3% | 55.3% | 37 | 86.5% | 86.5% |
| Fossify Notes | Kotlin | qwen3-coder:30b | 824 | 99.9% | 0.804 | 43.6% | 43.5% | 37 | 83.8% | 83.8% |
| TODO (Compose) | Kotlin | qwen2.5-coder:32b | 445 | 100.0% | 0.750 | 35.7% | 35.7% | 60 | 90.0% | 98.3% |
| TODO (Compose) | Kotlin | qwen3.6:27b | 445 | 100.0% | 0.768 | 41.3% | 41.3% | 60 | 86.7% | 95.0% |
| TODO (Compose) | Kotlin | qwen3-coder:30b | 445 | 100.0% | 0.759 | 38.4% | 38.4% | 60 | 88.3% | 93.3% |
| Notally | Kotlin | qwen2.5-coder:32b | 1,093 | 100.0% | 0.724 | 22.8% | 22.8% | 115 | 95.7% | 95.7% |
| Notally | Kotlin | qwen3.6:27b | 1,092 | 99.9% | 0.770 | 29.3% | 29.3% | 115 | 99.1% | 100.0% |
| Notally | Kotlin | qwen3-coder:30b | 1,092 | 99.9% | 0.715 | 17.9% | 17.8% | 115 | 97.4% | 97.4% |
| Material Files | Kotlin | qwen2.5-coder:32b | 6,650 | 100.0% | 0.727 | 31.7% | 31.7% | 918 | 91.9% | 94.3% |
| Material Files | Kotlin | qwen3.6:27b | 6,650 | 100.0% | 0.768 | 41.1% | 41.1% | 918 | 89.5% | 93.2% |
| Material Files | Kotlin | qwen3-coder:30b | 6,649 | 100.0% | 0.736 | 32.3% | 32.3% | 918 | 89.5% | 92.4% |

Coverage: names this model proposed / names any model proposed. Exact, strict: over that union, a skipped name counts as wrong.

## 2. Averages over apps

| Model | Similarity | Exact | Exact, strict | After renaming | With safety net |
|---|---|---|---|---|---|
| qwen2.5-coder:32b | 0.701 | 20.9% | 20.9% | 89.4% | 92.1% |
| qwen3.6:27b | 0.732 | 27.8% | 27.8% | 89.6% | 92.4% |
| qwen3-coder:30b | 0.708 | 21.3% | 21.3% | 89.2% | 91.3% |

## 3a. qwen3.6:27b minus qwen2.5-coder:32b, paired on names both named

Percentage points, 95% bootstrap CI. Bold: the CI excludes zero.

| App | Lang | Names | Δ exact | 95% CI | Δ similarity ×100 | 95% CI |
|---|---|---|---|---|---|---|
| Markor | Java | 2,156 | **+2.9** | [+1.7, +4.2] | **+2.0** | [+1.4, +2.6] |
| Aegis | Java | 2,292 | **+6.2** | [+4.8, +7.6] | **+2.9** | [+2.3, +3.5] |
| Termux | Java | 316 | +0.3 | [-3.5, +4.1] | **+2.3** | [+0.9, +3.6] |
| Simple Keyboard | Java | 1,373 | **+3.9** | [+2.5, +5.5] | **+1.6** | [+0.9, +2.3] |
| Catima | Mixed | 1,060 | **+14.8** | [+12.3, +17.5] | **+4.0** | [+3.0, +4.9] |
| Taskbar | Java | 843 | **+4.9** | [+3.0, +7.0] | **+3.8** | [+2.9, +4.9] |
| Fossify Notes | Kotlin | 824 | **+13.5** | [+10.4, +16.6] | **+3.7** | [+2.7, +4.8] |
| TODO (Compose) | Kotlin | 445 | **+5.6** | [+2.2, +9.2] | **+1.8** | [+0.2, +3.4] |
| Notally | Kotlin | 1,091 | **+6.6** | [+4.3, +9.0] | **+4.6** | [+3.6, +5.7] |
| Material Files | Kotlin | 6,649 | **+9.4** | [+8.5, +10.3] | **+4.0** | [+3.6, +4.4] |
| **All apps (pooled)** | | 17,049 | **+7.6** | [+7.0, +8.1] | **+3.3** | [+3.1, +3.6] |
| **Pooled without TODO (Compose)** | | 16,604 | **+7.6** | [+7.0, +8.2] | **+3.4** | [+3.1, +3.6] |

Agreement with qwen2.5-coder:32b: same name on 36.8% of names. Both right 19.4%, only qwen2.5-coder:32b right 3.1%, only qwen3.6:27b right 10.7%; either right (oracle) 33.2%.

## 3b. qwen3-coder:30b minus qwen2.5-coder:32b, paired on names both named

Percentage points, 95% bootstrap CI. Bold: the CI excludes zero.

| App | Lang | Names | Δ exact | 95% CI | Δ similarity ×100 | 95% CI |
|---|---|---|---|---|---|---|
| Markor | Java | 2,156 | +0.4 | [-0.6, +1.5] | **+1.0** | [+0.4, +1.7] |
| Aegis | Java | 2,292 | -0.2 | [-1.4, +1.1] | -0.3 | [-0.9, +0.4] |
| Termux | Java | 316 | +1.3 | [-1.3, +4.1] | **+1.1** | [+0.1, +2.1] |
| Simple Keyboard | Java | 1,373 | **-1.1** | [-2.1, -0.2] | **+0.8** | [+0.1, +1.4] |
| Catima | Mixed | 1,060 | **+4.3** | [+2.3, +6.4] | +0.5 | [-0.3, +1.3] |
| Taskbar | Java | 843 | -1.4 | [-3.4, +0.4] | **+2.5** | [+1.4, +3.5] |
| Fossify Notes | Kotlin | 824 | +1.8 | [-1.5, +5.0] | +0.3 | [-0.8, +1.3] |
| TODO (Compose) | Kotlin | 445 | +2.7 | [-0.9, +6.1] | +0.8 | [-0.7, +2.4] |
| Notally | Kotlin | 1,091 | **-4.9** | [-7.0, -2.8] | -0.8 | [-1.7, +0.1] |
| Material Files | Kotlin | 6,649 | +0.5 | [-0.3, +1.4] | **+0.9** | [+0.5, +1.3] |
| **All apps (pooled)** | | 17,049 | **+0.2** | [-0.3, +0.7] | **+0.7** | [+0.4, +0.9] |
| **Pooled without TODO (Compose)** | | 16,604 | **+0.2** | [-0.3, +0.6] | **+0.7** | [+0.4, +0.9] |

Agreement with qwen2.5-coder:32b: same name on 38.0% of names. Both right 17.4%, only qwen2.5-coder:32b right 5.1%, only qwen3-coder:30b right 5.4%; either right (oracle) 27.9%.

## 4. Exact match by identifier kind (names all models named, pooled)

| Model | class | field | method |
|---|---|---|---|
| qwen2.5-coder:32b | 19.1% (n=2,052) | 22.4% (n=7,251) | 23.5% (n=7,746) |
| qwen3.6:27b | 24.7% (n=2,052) | 29.5% (n=7,251) | 32.1% (n=7,746) |
| qwen3-coder:30b | 18.4% (n=2,052) | 23.2% (n=7,251) | 23.4% (n=7,746) |

## 5. By language group (mean of per-app exact match, names all models named)

| Model | Java | Mixed | Kotlin |
|---|---|---|---|
| qwen2.5-coder:32b | 11.7% | 19.1% | 33.0% |
| qwen3.6:27b | 15.3% | 33.9% | 41.8% |
| qwen3-coder:30b | 11.5% | 23.4% | 33.0% |

## 6. Leakage: exact match on names visible in a string literal vs the rest (pooled)

| Model | Visible in a literal | Never visible |
|---|---|---|
| qwen2.5-coder:32b | 52.1% (n=1,771) | 19.1% (n=15,278) |
| qwen3.6:27b | 63.3% (n=1,771) | 26.2% (n=15,278) |
| qwen3-coder:30b | 51.3% (n=1,771) | 19.4% (n=15,278) |

## 7. Calibration: does the model's stated confidence predict a correct name?

Exact match rate per confidence bin (all names each model scored). A calibrated model's accuracy matches its confidence; ECE = expected calibration error (lower is better).

| Model | conf 0.00–0.70 | conf 0.70–0.80 | conf 0.80–0.90 | conf 0.90–0.95 | conf 0.95–1.00 | conf 1.00 | ECE |
|---|---|---|---|---|---|---|---|
| qwen2.5-coder:32b | 0% (n=17) | 3% (n=92) | 4% (n=853) | 10% (n=1,706) | 18% (n=3,816) | 28% (n=10,572) | 0.74 |
| qwen3.6:27b | 1% (n=352) | 3% (n=422) | 6% (n=3,062) | 19% (n=4,869) | 44% (n=7,606) | 85% (n=757) | 0.60 |
| qwen3-coder:30b | 0% (n=4) | 2% (n=175) | 12% (n=6,137) | 28% (n=7,951) | 31% (n=2,792) | 25% (n=4) | 0.66 |

Using confidence as a filter: keep only names with confidence ≥ 0.95.

| Model | Names kept | Exact match on kept names | Exact match on the rest |
|---|---|---|---|
| qwen2.5-coder:32b | 84% (14,388) | 25.3% | 7.5% |
| qwen3.6:27b | 49% (8,363) | 47.7% | 13.3% |
| qwen3-coder:30b | 16% (2,796) | 31.2% | 21.0% |
