
from collector.metrics.process import collect_process_metrics


def test_process_metrics():
    processes = collect_process_metrics()

    assert isinstance(processes, list)
    assert len(processes) > 0

    for process in processes:
        assert process["pid"] > 0
        assert process["name"] is not None

        if process["memory_rss"] is not None:
            assert process["memory_rss"] >= 0

        if process["num_threads"] is not None:
            assert process["num_threads"] >= 1
