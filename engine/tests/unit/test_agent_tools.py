from blastwave_engine.agent.tools import InjectionLog


def test_injection_log_filters_by_project_and_window():
    log = InjectionLog()
    log.record("drill-a", "rate-svc", 100)
    log.record("drill-b", "rate-svc", 100)
    log.record("drill-a", "ledger-cache", 500)

    hits = log.since("drill-a", 50, 200)
    assert len(hits) == 1
    assert hits[0].target_service == "rate-svc"
