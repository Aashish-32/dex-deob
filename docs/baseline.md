# Type-name baseline for fields

Baseline: name a field lowerCamel(its declared type) when the type is a readable class (e.g. `TextView` → `textView`). Model: `qwen3_6_27b`, B2. Exact match on fields.

| App | Fields | Baseline applies | Baseline exact (all fields) | Model exact (all fields) | Baseline exact (where it applies) | Model exact (where it applies) |
|---|---|---|---|---|---|---|
| Markor | 1,099 | 31.4% | 1.5% | 8.6% | 4.6% | 6.7% |
| Aegis | 853 | 35.3% | 0.1% | 7.9% | 0.3% | 5.6% |
| Termux | 139 | 34.5% | 0.0% | 3.6% | 0.0% | 0.0% |
| Simple Keyboard | 879 | 11.9% | 0.0% | 7.6% | 0.0% | 1.9% |
| Catima | 604 | 48.5% | 2.0% | 37.3% | 4.1% | 49.1% |
| Taskbar | 435 | 26.0% | 3.9% | 17.0% | 15.0% | 16.8% |
| Fossify Notes | 406 | 69.7% | 2.5% | 68.7% | 3.5% | 80.6% |
| TODO (Compose) | 138 | 34.1% | 2.2% | 62.3% | 6.4% | 55.3% |
| Notally | 464 | 46.6% | 2.2% | 22.6% | 4.6% | 9.7% |
| Material Files | 2,249 | 46.0% | 7.0% | 51.0% | 15.2% | 60.2% |
| **All apps (pooled)** | 7,266 | 38.3% | 3.1% | 29.6% | 8.1% | 39.6% |
