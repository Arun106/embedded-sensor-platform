# Software integration lab | Navigation direction

Synthetic five-second paired captures for one test contract, without OEM data. Open bus.blf with fpk.dbc. Viewer CAN1 (Python channel 0) holds 0x300 IVI_Navigation and 0x100 Bench_Status. CAN2 (Python channel 1) holds 0x310 GW_Navigation and 0x320 FPK_Ack. These are engineering test identifiers. The first two messages are TX-side and receiver-side bus observations, not proof of internal reception.

At 1001 ms the IVI should send request 42, direction left (1). Right is 2 and clear is 0. Check the forwarded value at 1004 ms, the RX and DECISION events in app.dlt, and ACK at 1048 ms. The synthetic DLT messages reuse the portfolio ECU1/ADAS/AEB1 container. observer.csv is a simulated external display observation every 10 ms. With Inhibit=1 the screen must stay clear. Otherwise the first left observation must occur within 100 ms of TX and remain stable. These limits and traces are illustrative. No physical display was measured.

## Replay from the feature branch

Use Python 3.11 or 3.12 from the repository root. Omit generation when using the extracted folder.

```powershell
python -m pip install -r ai/vehicle/requirements.txt
python ai/test_fpk.py
python ai/fpk_lab.py FPK_Lab --generate
python ai/fpk_lab.py FPK_Lab/fpk_decode
python ai/fpk_lab.py FPK_Lab/wrong_logic --model qwen3.5:4b
python ai/fpk_lab.py FPK_Lab/wrong_display
```

Generate into a fresh path. The analyzer follows the fixture timing and shared clocks, request ID, exact message layout and one transition. It stops at the first discrepancy. Read status in the JSON, not the process exit code. AI is advisory and optional. A real team needs synced taps, a valid network mapping, the target-specific logging profile and an independent screen oracle.

## What to inspect

| Folder | First observation or check |
|---|---|
| healthy | First observed left at 1070 ms, 69 ms after TX |
| wrong_tx | Compare IVI encoder against the stimulus |
| gateway_changed | Compare mapping and routing between the two bus taps |
| gateway_missing | Check capture completeness and routing before assigning a fault |
| fpk_decode | Compare FPK unpacking and signal mapping with CAN2 |
| wrong_logic | Check FPK state machine and variant coding after correct RX |
| wrong_ack | Check the response encoder against the correct internal decision |
| wrong_display | Compare UI mapping with the correct ACK |
| late_display | First left at 1180 ms, 179 ms after TX |
| missing_rx_log | Verify trace coverage before diagnosing lost reception |
| stale_ack | ACK still refers to request 41 |
| inhibited | Correct intentional suppression despite a left request |
