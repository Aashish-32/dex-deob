# Setup

## 1. Python environment

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## 2. External tools

### JADX (Phase 1 — required for real APKs)
Download a release from https://github.com/skylot/jadx/releases, unzip, and either
add `jadx/bin` to your PATH or point the pipeline at it:

```bash
set JADX_BIN=C:\tools\jadx\bin\jadx.bat     # PowerShell: $env:JADX_BIN="...\jadx.bat"
```

### JDK (validation — required for the re-compilability metric)
Install a JDK 17+ (Temurin/Adoptium is fine). Verify `javac -version`. If it is not
on PATH:

```bash
set JAVAC_BIN=C:\Program Files\Eclipse Adoptium\jdk-17\bin\javac.exe
```

### Ollama (Phase 2 — optional, for local inference)
Install from https://ollama.com, then pull a code model and an embedding model:

```bash
ollama pull llama3:8b          # default naming model (any code-capable model works)
ollama pull nomic-embed-text   # embedding model for the similarity metric
```

`OLLAMA_HOST` defaults to `http://localhost:11434`.

## 3. Run with no external tools

The `echo` backend lets you exercise the whole pipeline offline:

```bash
python -m dex_deob --backend echo slice ./samples/obfuscated --class a
```

## 4. Tests

```bash
python -m pytest
```
