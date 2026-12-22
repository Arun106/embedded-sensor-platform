"""One-command IVI/GW/FPK integration fixture and read-only analyzer."""
import argparse
import csv
import json
from pathlib import Path
import can
import cantools
import triage
from vehicle import logs

DB = cantools.database.load_file(Path(__file__).with_name("vehicle") / "fpk.dbc")
CASES = ["healthy", "wrong_tx", "gateway_changed", "gateway_missing",
         "fpk_decode", "wrong_logic", "wrong_ack", "wrong_display",
         "late_display", "missing_rx_log", "stale_ack", "inhibited"]
# Direction 0 = clear, 1 = left, 2 = right. Request 42 starts at 1 s.


def generate(root):
    root.mkdir(parents=True, exist_ok=False)
    for run, case in enumerate(CASES, 1):
        d = root / case
        d.mkdir()
        inhibit = int(case == "inhibited")
        tx = 2 if case == "wrong_tx" else 1
        gw = 2 if case == "gateway_changed" else tx
        missing = case == "gateway_missing"
        rx = 2 if case == "fpk_decode" else gw
        logic = 0 if inhibit else 2 if case == "wrong_logic" else rx
        ack = 2 if case == "wrong_ack" else logic
        screen = 0 if missing else 2 if case == "wrong_display" else logic
        with can.BLFWriter(str(d/"bus.blf")) as writer:
            for n in range(250):
                for offset, channel, mid, val in [(0, 0, 256, 0), (1, 0, 768, tx),
                                                   (4, 1, 784, gw), (8, 1, 800, ack)]:
                    if mid == 784 and missing and n >= 50:
                        continue
                    active = n >= (52 if mid == 800 else 50)
                    if mid == 800 and (missing or case == "stale_ack"):
                        active = False
                    fields = (dict(Ignition=1, Inhibit=inhibit, Speed=50, Run=run)
                              if mid == 256 else dict(Direction=val if active else 0,
                                                       Request=42 if active else 41, Alive=n))
                    writer.on_message_received(can.Message(
                        timestamp=1700000000 + (20*n+offset)/1000,
                        channel=channel, arbitration_id=mid, is_extended_id=False,
                        data=DB.encode_message(mid, fields)))
        events = [(0, f"RUN {run}")]
        if not missing:
            if case != "missing_rx_log":
                events.append((1.006, f"RX 42 {rx}"))
            events.append((1.025, f"DECISION 42 {logic}"))
        logs.write_dlt(d/"app.dlt", events + [(5, "END")])
        with (d/"observer.csv").open("w", newline="") as out:
            w = csv.writer(out)
            w.writerow(["run", "ms", "direction"])
            for ms in range(0, 5000, 10):
                w.writerow([run, ms, screen if ms >= (1180 if case == "late_display" else 1070) else 0])


def require(ok):
    if not ok:
        raise ValueError("Invalid, incomplete or mismatched lab captures")


def inspect(d):
    buses = {k: [] for k in (256, 768, 784, 800)}
    with can.BLFReader(str(d/"bus.blf")) as reader:
        for m in reader:
            mid = m.arbitration_id
            require(mid in buses and m.channel == int(mid >= 784) and len(m.data) == 8
                    and not (m.is_extended_id or m.is_remote_frame or m.is_error_frame))
            buses[mid].append((round((m.timestamp-1700000000)*1000),
                                DB.decode_message(mid, m.data, decode_choices=False)))
    run = buses[256][0][1]["Run"]
    inhibit = buses[256][0][1]["Inhibit"]
    for mid, offset in zip(buses, (0, 1, 4, 8)):
        rows = buses[mid]
        require(len(rows) == 250 or (mid == 784 and len(rows) == 50))
        for i, (ts, v) in enumerate(rows):
            require(ts == 20*i+offset)
            if mid == 256:
                require(v["Run"] == run and v["Ignition"] and v["Inhibit"] == inhibit)
            else:
                require(v["Alive"] == i and v["Direction"] in (0, 1, 2))
    events = logs.read_dlt(d/"app.dlt")
    require(events[0] == (0, f"RUN {run}") and events[-1] == (5, "END"))
    stages = {}
    for ts, msg in events[1:-1]:
        name, seq, val = msg.split()
        require(seq == "42" and name in ("RX", "DECISION") and name not in stages and val in "012" and len(val)==1)
        stages[name] = (round(ts*1000), int(val))
    with (d/"observer.csv").open() as f:
        samples = list(csv.DictReader(f))
    require(len(samples) == 500 and all(int(r["run"]) == run and int(r["ms"]) == i*10
            and r["direction"] in ("0","1","2") for i, r in enumerate(samples)))
    facts = []

    def check(stage, actual, expected, issue):
        facts.append(dict(id=len(facts)+1, checkpoint=stage, observed=actual, expected=expected))
        if actual != expected:
            return issue
        return None

    def trace():
        for mid, name, issue in [(768, "IVI TX", "wrong_tx"), (784, "FPK bus", "gateway_changed")]:
            rows = buses[mid][50:]
            found = sorted({v["Direction"] for _, v in rows if v["Request"] == 42})
            problem = check(name, found, [1], issue if rows else "gateway_missing")
            if problem:
                return problem
            require(all(v["Request"] == 42 for _, v in rows))
        target = 0 if inhibit else 1
        previous = 1004
        for key, expected, issue in [("RX", 1, "fpk_decode"), ("DECISION", target, "wrong_logic")]:
            ts, actual = stages.get(key, (None, None))
            problem = check(key, actual, expected, issue if ts else "missing_log")
            if problem:
                return problem
            require(previous <= ts <= 1048)
            previous = ts
        rows = buses[800][52:]
        if check("ACK request", sorted({v["Request"] for _,v in rows}), [42], "stale_ack"):
            return "stale_ack"
        if check("ACK value", sorted({v["Direction"] for _,v in rows}), [target], "wrong_ack"):
            return "wrong_ack"
        screen = [int(r["direction"]) for r in samples]
        require(not any(screen[:101]))
        if target == 0:
            return check("inhibit active", sorted(set(screen)), [0], "wrong_display") or "suppression_ok"
        if check("observer final", screen[-1], 1, "wrong_display"):
            return "wrong_display"
        edge = screen.index(1)*10
        require(all(v == 1 for v in screen[edge//10:]))
        facts.append(dict(id=len(facts)+1, checkpoint="display latency", latency_ms=edge-1001, deadline_ms=100))
        return "late_display" if edge-1001 > 100 else "healthy"

    finding = trace()
    status = ("PASS" if finding in ("healthy","suppression_ok") else
              "REVIEW" if finding in ("missing_log","gateway_missing") else "FAIL")
    return dict(run=run, status=status, first_finding=finding, evidence=facts, inhibit=inhibit)


CHECKS = {
    "fpk_decode": ["Compare CAN2 Direction with the FPK unpacked signal for request 42.",
                   "Verify the FPK enum mapping against the active DBC and software variant."],
    "wrong_display": ["Compare the HMI input and selected arrow asset for request 42.",
                      "Verify the simulated observer mapping against an independent screen capture."],
    "wrong_logic": ["Trace the application state transition after RX.", "Check suppression and variant rules."],
    "wrong_tx": ["Compare IVI stimulus and encoder input.", "Check IVI enum serialization."],
    "gateway_changed": ["Compare gateway input and output mapping.", "Verify gateway routing variant."],
    "gateway_missing": ["Check CAN2 capture completeness.", "Verify gateway routing."],
    "wrong_ack": ["Compare the ACK encoder with the decision.", "Check the ACK signal mapping."],
    "stale_ack": ["Trace request identity propagation.", "Inspect ACK update timing."],
    "missing_log": ["Verify DLT trace configuration.", "Check DLT capture completeness."],
    "late_display": ["Inspect UI scheduling after the ACK.", "Verify observer clock alignment."],
}


def decoded(report):
    def label(value):
        if isinstance(value, list):
            return [label(v) for v in value]
        return {0: "CLEAR", 1: "LEFT", 2: "RIGHT", None: "MISSING"}[value]

    facts = []
    for row in report["evidence"]:
        fact = row.copy()
        point = row["checkpoint"]
        if point == "ACK request":
            fact["signal"] = "request identifier"
        elif "observed" in row:
            fact["signal"] = "navigation arrow direction"
            for field in ("observed", "expected"):
                fact[field] = label(row[field])
        fact["checkpoint"] = {"RX": "FPK decoded input (DLT)",
            "observer final": "simulated display observation (CSV)",
            "DECISION": "FPK application decision (DLT)"}.get(point, point)
        facts.append(fact)
    return facts


def recommend(report, model):
    options = CHECKS[report["first_finding"]]
    facts = report["decoded"]
    index = facts[-1]["id"]
    choices = {"A": options[0], "B": options[1], "review": "Manual review"}
    schema = {"type": "object", "additionalProperties": False,
              "required": ["choice", "evidence_id"], "properties": {
                  "choice": {"type": "string", "enum": list(choices)},
                  "evidence_id": {"type": "integer", "enum": [index]}}}
    result = triage.chat_json({"model": model, "stream": False, "format": schema,
        "options": {"temperature": 0, "num_predict": 100},
        "messages": [{"role": "system", "content":
            "Select the most useful next investigation for the final discrepancy. "
            "Cite the final evidence id. Select review if uncertain."},
            {"role": "user", "content": json.dumps({"facts": facts, "checks": choices,
                "inhibit_active": bool(report["inhibit"])})}]})
    if (not isinstance(result, dict) or set(result) != {"choice", "evidence_id"}
            or type(result["evidence_id"]) is not int or result["evidence_id"] != index
            or result["choice"] not in list(choices)):
        raise ValueError("Invalid investigation selection")
    return dict(next_check=choices[result["choice"]], evidence_id=index)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--generate", action="store_true")
    p.add_argument("--model")
    args = p.parse_args()
    if args.generate:
        generate(args.folder)
    else:
        report = inspect(args.folder)
        report["decoded"] = decoded(report)
        if args.model and report["status"] != "PASS":
            try:
                report["ai_suggestion"] = recommend(report, args.model)
            except Exception as exc:
                report["manual_review"] = type(exc).__name__
        print(json.dumps(report, indent=2))
