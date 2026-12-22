"""Decode the ADAS lab's paired binary traces before optional local inference."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

import triage
from vehicle import logs, simulator


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for release in ("R1.1", "R1.2", "setup"):
        target = folder / release
        target.mkdir(exist_ok=True)
        if any((target / name).exists() for name in ("capture.blf", "capture.dlt")):
            raise FileExistsError(f"Existing capture in {target}. Choose a new folder.")
        if release == "setup":
            logs.write_dlt(target / "capture.dlt", [
                (0, "BOOT_OK"), (.01, "KL15_STATUS=OFF"), (.02, "ECU_READY=FALSE"),
                (.03, "HIL_CONNECTION_FLAG=0"), (.04, "XYZ_1045: Simulation interface unavailable"),
                (.05, "CAPTURE_END")])
        else:
            simulator.simulate({"scenario": "brake"}, release, target)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def timing(rows, events, deadline):
    require(len(rows) == 102, "Expected 51 paired Scene and Output frames")
    require([msg for _, msg in events] == [
        "BOOT_OK", "STIMULUS brake", "STATE_UPDATED", "CAPTURE_END"],
        "Expected a complete brake DLT sequence")
    require(events[0][0] == 0 and events[1][0] == .2 and events[-1][0] == .5,
            "DLT timing does not match the lab scenario")
    edges = {}
    for i in range(51):
        t, name, scene = rows[2*i]
        u, output, values = rows[2*i+1]
        require(name == "Scene" and output == "Output" and t == u == i/100,
                "Unexpected CAN sampling or missing pair")
        require(values["Counter"] == i, "Counter discontinuity")
        require(scene == dict(Speed=50, Valid=1, Override=0, Enabled=1, Fault=0,
                              TTC=5 if i < 20 else 1), "Unexpected brake scenario inputs")
        for signal in ("Brake", "Warning"):
            value = values[signal]
            require(value in (0, 1) and not (i < 20 and value), "Invalid or premature output")
            if value:
                edges.setdefault(signal, i*10)
            require(value or signal not in edges, "Unstable signal")
    require(round(events[2][0]*1000, 1) == edges.get("Brake"),
            "DLT state update and CAN brake edge disagree or brake edge is missing")
    facts = []
    for signal in ("Brake", "Warning"):
        edge = edges.get(signal)
        latency = None if edge is None else edge - 200
        facts.append(dict(signal=signal, stimulus_ms=200, response_ms=edge,
                          dlt_state_updated_ms=round(events[2][0]*1000, 1),
                          deadline_ms=deadline, latency_ms=latency,
                          deviation_ms=None if edge is None else latency-deadline,
                          verdict="PASS" if latency is not None and latency <= deadline else "FAIL"))
    return facts


def inspect_capture(dlt, blf, profile, dbc=logs.DBC):
    require(type(profile["deadline_ms"]) is int and 0 < profile["deadline_ms"] <= 300,
            "Invalid deadline")
    paths = [dlt] + ([blf] if blf else [])
    for path in paths:
        require(path.is_file() and path.stat().st_size <= triage.LIMIT, "Missing or oversized trace")
    events = logs.read_dlt(dlt)
    require(events[0] == (0, "BOOT_OK") and events[-1][1] == "CAPTURE_END"
            and all(a[0] <= b[0] for a, b in zip(events, events[1:])), "Incomplete DLT sequence")
    facts = []
    for t, text in events:
        item = {"time_ms": round(t*1000, 1)}
        code = re.match(r"^([A-Z][A-Z0-9_]*_[0-9]+)\b", text)
        flag = re.fullmatch(r"([A-Z][A-Z0-9_]*)\s*=\s*([A-Z0-9_-]+)", text)
        if code:
            rule = profile["errors"].get(code[1])
            item.update(error_code=code[1], known=bool(rule), verdict="FAIL" if rule else "REVIEW")
            if rule:
                item.update(meaning=rule["meaning"], documented_check=rule["check"])
        elif flag:
            expected = profile["flags"].get(flag[1])
            item.update(flag=flag[1], observed=flag[2], expected=expected,
                        verdict="REVIEW" if expected is None else "PASS" if flag[2] == expected else "FAIL")
        elif text not in ("BOOT_OK", "CAPTURE_END", "STIMULUS brake", "STATE_UPDATED"):
            item.update(verdict="REVIEW", issue="Unmapped DLT message")
        else:
            continue
        facts.append(item)
    if blf:
        facts.extend(timing(logs.read_blf(blf, dbc), events, profile["deadline_ms"]))
    else:
        require(facts and not any(msg.startswith("STIMULUS") for _, msg in events),
                "Brake timing requires a matching BLF")
    for i, fact in enumerate(facts, 1):
        fact["id"] = i
    return dict(scope="brake timing" if blf else "setup flags only",
                sha256={p.suffix: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
                evidence=facts, advisory_only=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generate", type=Path)
    parser.add_argument("--dlt", type=Path)
    parser.add_argument("--blf", type=Path)
    parser.add_argument("--profile", type=Path, default=logs.DBC.with_name("profile.json"))
    parser.add_argument("--dbc", type=Path, default=logs.DBC)
    parser.add_argument("--model", help="Opt in to local Ollama, e.g. qwen3.5:4b")
    args = parser.parse_args()
    if args.generate:
        generate(args.generate)
        return 0
    if not args.dlt:
        parser.error("Provide --dlt or --generate")
    try:
        profile = json.loads(args.profile.read_text(encoding="utf-8-sig"))
        report = inspect_capture(args.dlt, args.blf, profile, args.dbc)
    except Exception as exc:
        print(json.dumps(dict(status="invalid_capture_or_profile", error=type(exc).__name__,
                              reason=str(exc) if type(exc) is ValueError else "Check input format and paths")))
        return 2
    findings = [f for f in report["evidence"] if f["verdict"] != "PASS"]
    report["status"] = "review_required" if findings else "checks_passed"
    if args.model and findings:
        report["model"] = args.model
        try:
            report["analysis"] = triage.analyse(report["evidence"][:32], report["scope"], args.model)
            report["inference"] = "model_response_validated"
        except Exception as exc:
            report["inference"] = "manual_review"
            report["model_error"] = str(exc) if type(exc) is ValueError else type(exc).__name__
    print(json.dumps(report, indent=2))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
