# Local Ollama failure triage

Run from the repository root with Python 3.10+ and a local Ollama service on the same host as the Jenkins agent. Use only a trusted job on an isolated agent. No Python dependencies. Pull the model once with `ollama pull qwen2.5-coder:7b`. Start the service with `ollama serve` if needed.

## Jenkins

Enable OLLAMA_TRIAGE on a test build. The unsuccessful post action skips aborted builds and runs after checkout initialization. Open reports/ollama-triage.json in archived artifacts. The two main Docker builds temporarily buffer console output when enabled. The original console still receives the full log. Only matched phrases and the exit marker go to reports/build-signals.log. A timeout may leave an incomplete report. Existing release decisions remain authoritative.

## Local examples

```sh
python3 ai/test_triage.py
python3 ai/triage.py --stage host reports/pytest.xml
python3 ai/triage.py --stage deploy reports/deployment.log
curl -fsSL https://raw.githubusercontent.com/Arun106/portfolio/main/adas-validation/data/demo-results.json -o /tmp/adas-demo.json
python3 ai/triage.py --stage ADAS --release R1.1 /tmp/adas-demo.json
```

Add --offline to extract facts without a model, or --model NAME to choose an installed model. R1.1 has five failed cases. R1.0 and R1.2 have none. This reads decoded result exports, not binary BLF/DLT. For local text logs only known diagnostic phrases and TRIAGE_EXIT markers are extracted. XML supports unnamespaced JUnit and Robot test status. Jenkins collects workspace reports, not the full controller console. Stage is the latest entered stage and can differ from the original failure for unstable runs.

## Review

The HTTP client contacts only 127.0.0.1:11434/api/chat. Use a local model and disable cloud features on your Ollama server. Review report access permissions. Stage names and selected ADAS fields including IDs and signal names go to the model. Test names stay in the local report. Treat model text as untrusted. Verify the cited evidence ID before acting. Validation checks structure, not accuracy. There is no shell execution from model output, automated remediation, email, rollback or verdict override.

Only the first 32 facts are included. Check omitted and unreadable. Input limit 8 MiB per file except streamed Docker filtering. Exit 2 indicates unreadable inputs. No matching evidence never means a test passed. The fingerprint matches identical normalized facts and stage, not semantic similarity. Missing models or invalid responses leave evidence for manual review.
