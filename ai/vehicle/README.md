# Binary ADAS log lab

From the repository root in PowerShell, use a Python 3.11 or 3.12 virtual environment. The two optional packages are isolated from the existing triage command.

```powershell
python -m pip install -r ai/vehicle/requirements.txt
python ai/test_vehicle.py
python ai/vehicle_triage.py --generate reports/vehicle
$lab = "reports/vehicle"
python ai/vehicle_triage.py --dlt "$lab/R1.1/capture.dlt" --blf "$lab/R1.1/capture.blf" --model qwen3.5:4b
python ai/vehicle_triage.py --dlt "$lab/R1.2/capture.dlt" --blf "$lab/R1.2/capture.blf"
python ai/vehicle_triage.py --dlt "$lab/setup/capture.dlt" --model qwen3.5:4b
```

Generate once. Use a fresh directory to regenerate. The simulator makes actual binary files with synthetic traffic. The brake fixture follows [ADAS Validation Lab](https://github.com/Arun106/portfolio/tree/main/adas-validation) framework/logs.py, framework/simulator.py and data/adas.dbc. The R1.1 fixture matches the published ADAS-TC-003 hashes in data/demo-results.json on the tested Linux setup. It demonstrates one brake scenario with two output signals, not the full regression suite.

* R1.1 stimulus 200 ms, response 340 ms, latency 140 ms, 40 ms late. R1.2 latency 40 ms.
* setup intentionally contains no CAN trace. Three flags disagree with the example expectations and XYZ_1045 maps to a simulation interface error. Edit a copy of profile.json and use --profile my-profile.json. Unknown codes such as ABC_9999 require review. Flag checks apply to each occurrence in this setup profile.
* Exit 0 means these narrow checks passed, 1 means findings require review, 2 means invalid input. Check $LASTEXITCODE. The optional model cannot change these results. No Jenkins release gate changes.
* Omit --model to stay offline. For findings, --model sends up to 32 decoded facts, including profile descriptions, to local Ollama. Only use approved data and a local model. Raw binaries are not sent. Use the original evidence to verify any suggested explanation.

## Scope

Use trusted lab files only. Each file is limited to 8 MiB. BLF must match the lab DBC and exact 51 paired 10 ms samples, standard IDs, single brake stimulus. --dbc supplies a compatible DBC. DLT requires stored V1 HTYP 0x37, ECU1, ADAS/AEB1, one verbose string and lab markers. The time comparison assumes a common capture origin. This is not a general clock synchronization tool. A missing brake edge or disagreement with STATE_UPDATED requires manual inspection. Setup logs use an independent DLT-only path.

For another bench first map its CAN IDs, scaling, sampling, clocks, stimulus and measurement criteria. Adapt DLT profile and message encoding, including any non-verbose message dictionary. Editing error rules alone cannot decode an unrelated capture format.
