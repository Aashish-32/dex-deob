# Final evaluation tables

## Per app (mean ± std over repeats)

| App | Lang | Setup | Scored (n) | Semantic sim | Exact match |
|---|---|---|---|---|---|
| Markor | Java | B1 | 826 | 0.641 ± 0.000 | 8.2% ± 0.0% | *(1 repeat excluded: class failed to return)*
| Markor | Java | B2 | 826 | 0.645 ± 0.000 | 8.0% ± 0.0% |
| Markor | Java | B3 | 826 | 0.641 ± 0.000 | 6.8% ± 0.0% |
| Aegis | Java | B1 | 673 | 0.764 ± 0.000 | 21.1% ± 0.0% |
| Aegis | Java | B2 | 673 | 0.762 ± 0.000 | 20.5% ± 0.0% |
| Aegis | Java | B3 | 673 | 0.767 ± 0.000 | 21.7% ± 0.0% |
| Catima | Mixed | B1 | 550 | 0.721 ± 0.000 | 18.6% ± 0.0% | *(1 repeat excluded: class failed to return)*
| Catima | Mixed | B2 | 550 | 0.725 ± 0.001 | 18.2% ± 0.1% |
| Catima | Mixed | B3 | 550 | 0.718 ± 0.000 | 18.6% ± 0.0% |
| Fossify Notes | Kotlin | B1 | 405 | 0.769 ± 0.000 | 32.6% ± 0.0% |
| Fossify Notes | Kotlin | B2 | 405 | 0.791 ± 0.000 | 42.7% ± 0.0% |
| Fossify Notes | Kotlin | B3 | 405 | 0.764 ± 0.000 | 32.1% ± 0.0% |
| TODO (Compose) | Kotlin | B1 | 208 | 0.813 ± 0.000 | 51.0% ± 0.0% |
| TODO (Compose) | Kotlin | B2 | 208 | 0.811 ± 0.000 | 52.9% ± 0.0% |
| TODO (Compose) | Kotlin | B3 | 208 | 0.811 ± 0.000 | 52.4% ± 0.0% |

## Recompilability (per app; identical across setups/repeats, so one run each)

| App | Lang | Decompiled files compiling | After renaming (raw) | After safety net | Renames rolled back | Run |
|---|---|---|---|---|---|---|
| Markor | Java | 184 | 182/184 (98.9%) | 183/184 (99.5%) | 85/870 | B3_r1 |
| Aegis | Java | 269 | 258/269 (95.9%) | 259/269 (96.3%) | 50/760 | B3_r2 |
| Catima | Mixed | 136 | 122/136 (89.7%) | 126/136 (92.7%) | 71/629 | B3_r1 |
| Fossify Notes | Kotlin | 37 | 34/37 (91.9%) | 35/37 (94.6%) | 26/520 | B3_r3 |
| TODO (Compose) | Kotlin | 60 | 60/60 (100.0%) | 60/60 (100.0%) | 0/303 | B2_r2 |

## Exact match ignoring naming convention (leading/inner underscores, case)

| App | Lang | B1 | B2 | B3 |
|---|---|---|---|---|
| Markor | Java | 8.2% → 10.5% | 8.0% → 10.4% | 6.8% → 9.9% |
| Aegis | Java | 21.1% → 34.3% | 20.5% → 33.3% | 21.7% → 34.3% |
| Catima | Mixed | 18.5% → 19.1% | 18.2% → 18.8% | 18.5% → 18.9% |
| Fossify Notes | Kotlin | 32.6% → 38.5% | 42.7% → 46.9% | 32.1% → 38.0% |
| TODO (Compose) | Kotlin | 51.0% → 51.4% | 52.9% → 52.9% | 52.4% → 52.9% |

## Ablation steps: exact-match change with 95% CI (paired over identifiers, bootstrap)

| App | Lang | B2 − B1 (AST slicing) | B3 − B2 (SDK anchors) | B3 − B1 |
|---|---|---|---|---|
| Markor | Java | -0.2% [-1.1%, +0.6%] | -1.2% [-2.2%, -0.4%] * | -1.5% [-2.5%, -0.5%] * |
| Aegis | Java | -0.6% [-2.1%, +0.9%] | +1.2% [+0.1%, +2.4%] * | +0.6% [-0.4%, +1.8%] |
| Catima | Mixed | -0.2% [-0.9%, +0.5%] | +0.2% [-0.5%, +1.1%] | +0.0% [-0.9%, +0.9%] |
| Fossify Notes | Kotlin | +10.1% [+6.7%, +13.6%] * | -10.6% [-14.1%, -7.4%] * | -0.5% [-2.5%, +1.5%] |
| TODO (Compose) | Kotlin | +1.9% [+0.5%, +3.8%] * | -0.5% [-1.4%, +0.0%] | +1.4% [+0.0%, +3.4%] |

\* the 95% interval excludes zero.

## Exact match vs string-literal leakage (B2)

True names visible in a string literal of the decompiled class (e.g. Kotlin data-class `toString()`); R8 never rewrites strings, so real release APKs carry them too.

| App | Lang | Identifiers visible in a literal | Exact on those | Exact on the rest |
|---|---|---|---|---|
| Markor | Java | 26/826 (3.1%) | 26.9% | 7.4% |
| Aegis | Java | 14/673 (2.1%) | 42.9% | 20.0% |
| Catima | Mixed | 72/550 (13.1%) | 52.8% | 13.2% |
| Fossify Notes | Kotlin | 52/405 (12.8%) | 67.3% | 39.1% |
| TODO (Compose) | Kotlin | 90/208 (43.3%) | 64.4% | 44.1% |

## By language group (mean of per-app means)

| Group | Setup | Apps | Semantic sim | Exact match |
|---|---|---|---|---|
| Java | B1 | 2 | 0.703 | 14.7% |
| Java | B2 | 2 | 0.704 | 14.3% |
| Java | B3 | 2 | 0.704 | 14.2% |
| Mixed | B1 | 1 | 0.721 | 18.6% |
| Mixed | B2 | 1 | 0.725 | 18.2% |
| Mixed | B3 | 1 | 0.718 | 18.6% |
| Kotlin | B1 | 2 | 0.791 | 41.8% |
| Kotlin | B2 | 2 | 0.801 | 47.8% |
| Kotlin | B3 | 2 | 0.787 | 42.2% |

## Exact match by source language of the class (B3, mean over repeats)

| App | .java classes | .kt classes |
|---|---|---|
| Markor | 6.8% (n=2 runs) | — |
| Aegis | 21.7% (n=2 runs) | — |
| Catima | 17.6% (n=3 runs) | 20.4% (n=3 runs) |
| Fossify Notes | 27.0% (n=3 runs) | 33.0% (n=3 runs) |
| TODO (Compose) | 18.2% (n=1 runs) | 56.5% (n=1 runs) |
