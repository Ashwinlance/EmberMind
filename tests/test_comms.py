import xml.etree.ElementTree as ET

from fireline.comms import AUTH, Comms
from fireline.grid import synthetic_nilgiris
from fireline.world import World

G = synthetic_nilgiris()
NS = {"cap": "urn:oasis:names:tc:emergency:cap:1.2"}


def run(relay, scenario="wind_shift", seed=0):
    w = World(G, scenario, "optimised", seed=seed)
    w.comms = Comms(w, relay=relay)
    return w.run()


def test_phases_and_chain_of_command():
    w = run(True)
    fd = w.comms.feed()
    assert {"BEFORE", "DURING"} <= set(fd.phase)
    assert (fd.kind == "danger_bulletin").any() and (fd.kind == "detection_alert").any()
    assert (fd.kind == "sitrep").any() and (fd.kind == "dispatch_order").any()
    assert ((fd.to == AUTH) & fd.escalation).sum() >= 2
    assert fd[fd.kind == "danger_bulletin"].t_min.iloc[0] < 0          # before the fire


def test_dead_zones_delay_and_relay_helps():
    off, on = run(False).comms.metrics(), run(True).comms.metrics()
    assert 0 < off["coverage_pct"] < 100
    assert on["offline_unit_min"] < off["offline_unit_min"]
    assert on["mean_delay_min"] <= off["mean_delay_min"]


def test_cap_files_are_valid_exercise_alerts():
    w = run(True)
    assert w.comms.cap_docs
    for xml in w.comms.cap_docs.values():
        root = ET.fromstring(xml.encode())
        assert root.find("cap:status", NS).text == "Exercise"          # never a real alert
        assert root.find("cap:info/cap:category", NS).text == "Fire"
        lat, lon = root.find("cap:info/cap:area/cap:circle", NS).text.split()[0].split(",")
        assert -90 <= float(lat) <= 90 and -180 <= float(lon) <= 180


def test_after_action_report_written(tmp_path):
    w = run(True)
    out = w.comms.save(tmp_path)
    assert (out / "after_action_report.md").read_text(encoding="utf-8").startswith("# After-action report")
    assert len(list((out / "cap").glob("*.xml"))) == w.comms.metrics()["cap_files"]
