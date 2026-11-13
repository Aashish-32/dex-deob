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
| Catima | Mixed | qwen2.5-coder:32b | 1,089 | 100.0% | 0.717 | 19.7% | 19.7% | 136 | 86.8% | 89.7% |
| Catima | Mixed | qwen3.6:27b | 1,089 | 100.0% | 0.759 | 34.4% | 34.4% | 136 | 89.0% | 90.4% |
| Catima | Mixed | qwen3-coder:30b | 1,089 | 100.0% | 0.721 | 23.9% | 23.9% | 136 | 87.5% | 89.0% |
| Taskbar | Java | qwen2.5-coder:32b | 844 | 98.5% | 0.659 | 12.4% | 12.3% | 145 | 89.0% | 92.4% |
| Taskbar | Java | qwen3.6:27b | 857 | 100.0% | 0.701 | 18.3% | 18.3% | 145 | 87.6% | 91.7% |
| Taskbar | Java | qwen3-coder:30b | 856 | 99.9% | 0.688 | 10.9% | 10.9% | 145 | 89.0% | 91.7% |
| Fossify Notes | Kotlin | qwen2.5-coder:32b | 839 | 100.0% | 0.798 | 41.5% | 41.5% | 37 | 81.1% | 81.1% |
| Fossify Notes | Kotlin | qwen3.6:27b | 839 | 100.0% | 0.839 | 55.2% | 55.2% | 37 | 86.5% | 86.5% |
| Fossify Notes | Kotlin | qwen3-coder:30b | 838 | 99.9% | 0.803 | 43.6% | 43.5% | 37 | 83.8% | 83.8% |
| TODO (Compose) | Kotlin | qwen2.5-coder:32b | 700 | 100.0% | 0.720 | 37.4% | 37.4% | 60 | 90.0% | 98.3% |
| TODO (Compose) | Kotlin | qwen3.6:27b | 700 | 100.0% | 0.847 | 61.0% | 61.0% | 60 | 86.7% | 95.0% |
| TODO (Compose) | Kotlin | qwen3-coder:30b | 699 | 99.9% | 0.766 | 46.2% | 46.1% | 60 | 88.3% | 93.3% |
| Notally | Kotlin | qwen2.5-coder:32b | 1,282 | 100.0% | 0.709 | 24.3% | 24.3% | 115 | 95.7% | 95.7% |
| Notally | Kotlin | qwen3.6:27b | 1,281 | 99.9% | 0.799 | 38.1% | 38.1% | 115 | 99.1% | 100.0% |
| Notally | Kotlin | qwen3-coder:30b | 1,281 | 99.9% | 0.727 | 24.9% | 24.9% | 115 | 97.4% | 97.4% |
| Material Files | Kotlin | qwen2.5-coder:32b | 7,181 | 100.0% | 0.722 | 31.1% | 31.1% | 918 | 91.9% | 94.3% |
| Material Files | Kotlin | qwen3.6:27b | 7,181 | 100.0% | 0.774 | 42.2% | 42.2% | 918 | 89.5% | 93.2% |
| Material Files | Kotlin | qwen3-coder:30b | 7,180 | 100.0% | 0.739 | 33.3% | 33.3% | 918 | 89.5% | 92.4% |

Coverage: names this model proposed / names any model proposed. Exact, strict: over that union, a skipped name counts as wrong.

## 2. Averages over apps

| Model | Similarity | Exact | Exact, strict | After renaming | With safety net |
|---|---|---|---|---|---|
| qwen2.5-coder:32b | 0.696 | 21.2% | 21.2% | 89.4% | 92.1% |
| qwen3.6:27b | 0.744 | 30.8% | 30.8% | 89.6% | 92.4% |
| qwen3-coder:30b | 0.710 | 22.9% | 22.9% | 89.2% | 91.3% |

## 3a. qwen3.6:27b minus qwen2.5-coder:32b, paired on names both named

Percentage points, 95% bootstrap CI. Bold: the CI excludes zero.

| App | Lang | Names | Δ exact | 95% CI | Δ similarity ×100 | 95% CI |
|---|---|---|---|---|---|---|
| Markor | Java | 2,156 | **+2.9** | [+1.7, +4.0] | **+2.0** | [+1.4, +2.6] |
| Aegis | Java | 2,292 | **+6.2** | [+4.8, +7.5] | **+2.9** | [+2.2, +3.6] |
| Termux | Java | 316 | +0.3 | [-3.5, +4.1] | **+2.3** | [+0.9, +3.6] |
| Simple Keyboard | Java | 1,373 | **+3.9** | [+2.5, +5.4] | **+1.6** | [+0.9, +2.3] |
| Catima | Mixed | 1,089 | **+14.7** | [+12.0, +17.2] | **+4.2** | [+3.2, +5.2] |
| Taskbar | Java | 843 | **+4.9** | [+2.8, +7.0] | **+3.8** | [+2.9, +4.8] |
| Fossify Notes | Kotlin | 838 | **+13.6** | [+10.6, +16.7] | **+4.1** | [+3.0, +5.3] |
| TODO (Compose) | Kotlin | 699 | **+23.6** | [+20.2, +27.3] | **+12.8** | [+10.9, +14.8] |
| Notally | Kotlin | 1,280 | **+13.8** | [+11.3, +16.3] | **+9.0** | [+7.8, +10.2] |
| Material Files | Kotlin | 7,180 | **+11.1** | [+10.2, +12.0] | **+5.3** | [+4.8, +5.7] |
| **All apps (pooled)** | | 18,066 | **+9.5** | [+8.9, +10.0] | **+4.6** | [+4.4, +4.9] |
| **Pooled without TODO (Compose)** | | 17,367 | **+8.9** | [+8.3, +9.5] | **+4.3** | [+4.0, +4.5] |

Agreement with qwen2.5-coder:32b: same name on 36.8% of names. Both right 19.8%, only qwen2.5-coder:32b right 3.1%, only qwen3.6:27b right 12.6%; either right (oracle) 35.5%.

## 3b. qwen3-coder:30b minus qwen2.5-coder:32b, paired on names both named

Percentage points, 95% bootstrap CI. Bold: the CI excludes zero.

| App | Lang | Names | Δ exact | 95% CI | Δ similarity ×100 | 95% CI |
|---|---|---|---|---|---|---|
| Markor | Java | 2,156 | +0.4 | [-0.6, +1.5] | **+1.0** | [+0.5, +1.7] |
| Aegis | Java | 2,292 | -0.2 | [-1.4, +1.1] | -0.3 | [-0.9, +0.4] |
| Termux | Java | 316 | +1.3 | [-1.6, +4.1] | **+1.1** | [+0.1, +2.1] |
| Simple Keyboard | Java | 1,373 | **-1.1** | [-2.0, -0.1] | **+0.8** | [+0.1, +1.4] |
| Catima | Mixed | 1,089 | **+4.1** | [+2.1, +6.1] | +0.4 | [-0.4, +1.2] |
| Taskbar | Java | 843 | -1.4 | [-3.3, +0.4] | **+2.5** | [+1.4, +3.6] |
| Fossify Notes | Kotlin | 838 | +2.0 | [-1.2, +5.3] | +0.5 | [-0.7, +1.6] |
| TODO (Compose) | Kotlin | 699 | **+8.9** | [+5.9, +11.9] | **+4.7** | [+3.1, +6.3] |
| Notally | Kotlin | 1,280 | +0.6 | [-1.5, +2.9] | **+1.9** | [+0.8, +3.0] |
| Material Files | Kotlin | 7,180 | **+2.3** | [+1.4, +3.1] | **+1.7** | [+1.3, +2.1] |
| **All apps (pooled)** | | 18,066 | **+1.5** | [+1.0, +2.0] | **+1.3** | [+1.1, +1.6] |
| **Pooled without TODO (Compose)** | | 17,367 | **+1.2** | [+0.8, +1.7] | **+1.2** | [+0.9, +1.4] |

Agreement with qwen2.5-coder:32b: same name on 38.0% of names. Both right 17.9%, only qwen2.5-coder:32b right 5.0%, only qwen3-coder:30b right 6.5%; either right (oracle) 29.5%.

## 4. Exact match by identifier kind (names all models named, pooled)

| Model | class | field | method |
|---|---|---|---|
| qwen2.5-coder:32b | 19.1% (n=2,052) | 23.2% (n=7,907) | 23.6% (n=8,107) |
| qwen3.6:27b | 24.7% (n=2,052) | 32.6% (n=7,907) | 34.2% (n=8,107) |
| qwen3-coder:30b | 18.4% (n=2,052) | 25.5% (n=7,907) | 24.9% (n=8,107) |

## 5. By language group (mean of per-app exact match, names all models named)

| Model | Java | Mixed | Kotlin |
|---|---|---|---|
| qwen2.5-coder:32b | 11.7% | 19.7% | 33.6% |
| qwen3.6:27b | 15.3% | 34.4% | 49.1% |
| qwen3-coder:30b | 11.5% | 23.9% | 37.0% |

## 6. Leakage: exact match on names visible in a string literal vs the rest (pooled)

| Model | Visible in a literal | Never visible |
|---|---|---|
| qwen2.5-coder:32b | 50.7% (n=1,944) | 19.6% (n=16,122) |
| qwen3.6:27b | 63.8% (n=1,944) | 28.6% (n=16,122) |
| qwen3-coder:30b | 52.7% (n=1,944) | 21.0% (n=16,122) |

## 7. Calibration: does the model's stated confidence predict a correct name?

Exact match rate per confidence bin (all names each model scored). A calibrated model's accuracy matches its confidence; ECE = expected calibration error (lower is better).

| Model | conf 0.00–0.70 | conf 0.70–0.80 | conf 0.80–0.90 | conf 0.90–0.95 | conf 0.95–1.00 | conf 1.00 | ECE |
|---|---|---|---|---|---|---|---|
| qwen2.5-coder:32b | 0% (n=18) | 3% (n=98) | 4% (n=921) | 11% (n=1,999) | 20% (n=4,251) | 28% (n=10,787) | 0.74 |
| qwen3.6:27b | 1% (n=364) | 3% (n=422) | 6% (n=3,140) | 21% (n=5,104) | 48% (n=8,294) | 85% (n=762) | 0.58 |
| qwen3-coder:30b | 0% (n=4) | 2% (n=175) | 12% (n=6,299) | 31% (n=8,700) | 33% (n=2,898) | 25% (n=4) | 0.64 |

Using confidence as a filter: keep only names with confidence ≥ 0.95.

| Model | Names kept | Exact match on kept names | Exact match on the rest |
|---|---|---|---|
| qwen2.5-coder:32b | 83% (15,038) | 25.8% | 8.6% |
| qwen3.6:27b | 50% (9,056) | 50.9% | 13.9% |
| qwen3-coder:30b | 16% (2,902) | 33.2% | 22.8% |
