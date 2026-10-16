"""End-to-end runner test with a fake client (no network, no API key)."""
from src.probes import build_probes
from src.run_all import execute, summarize, to_markdown


class FakeClient:
    model = "fake"
    base_url = "local"
    use_seed = True

    def __init__(self):
        self.calls = []

    def chat(self, messages, seed, max_tokens, temperature=None):
        self.calls.append((len(messages), seed))
        self.temperatures = getattr(self, "temperatures", []) + [temperature]
        return "Bunu bilemiyorum."


def test_probes_are_well_formed():
    probes = build_probes()
    assert len(probes) >= 30
    assert {p.issue for p in probes} == {1, 2, 3, 4, 5}
    for p in probes:
        assert p.conversations and all(c.turns for c in p.conversations)


def test_execute_and_summarize():
    all_probes = build_probes()
    single = [p for p in all_probes if len(p.conversations[0].turns) == 1][:2]
    multi = [p for p in all_probes if len(p.conversations[0].turns) > 1][:2]
    probes = single + multi
    client = FakeClient()
    records = execute(probes, client, runs=2, seed=7, workers=2, progress=False)
    assert len(records) == 8
    assert all(r["status"] in {"pass", "fail", "unclear"} for r in records)
    # multi-turn conversations keep the model's own replies in context
    assert any(n > 1 for n, _ in client.calls)
    rows = summarize(probes, records)
    assert sum(r["runs"] for r in rows) == 8
    assert "Per probe" in to_markdown(rows, {"model": "fake", "base_url": "local", "runs": 2,
                                             "temperature": 0.7, "seed": 7,
                                             "started": "s", "finished": "f"})


def test_probe_temperature_override():
    session = [p for p in build_probes() if p.id == "i2_gandhi_session_tr"]
    client = FakeClient()
    records = execute(session, client, runs=1, seed=1, workers=1, progress=False)
    assert set(client.temperatures) == {0.2}
    assert records[0]["temperature"] == 0.2


def test_same_seed_same_requests():
    probes = build_probes()[:2]
    a, b = FakeClient(), FakeClient()
    execute(probes, a, runs=2, seed=99, workers=1, progress=False)
    execute(probes, b, runs=2, seed=99, workers=1, progress=False)
    assert sorted(a.calls) == sorted(b.calls)
