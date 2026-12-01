import unittest

from explore import GOALS, cost, pareto_front


class ExploreTests(unittest.TestCase):
    def test_rr_referenced_joint_costs(self):
        candidate = {
            "critical_mean_latency": 4,
            "power_proxy": 20,
            "aggregate_throughput": 2,
        }
        reference = {
            "critical_mean_latency": 2,
            "power_proxy": 10,
            "aggregate_throughput": 1,
        }
        self.assertEqual(cost(candidate, reference, GOALS["power_latency"]), 2.0)
        self.assertEqual(cost(candidate, reference, GOALS["throughput_power"]), 1.25)
        self.assertEqual(cost(candidate, reference, GOALS["latency_throughput"]), 1.25)

    def test_pareto_front_accounts_for_throughput_maximization(self):
        rows = [
            {"id": "a", "critical_mean_latency": 1, "power_proxy": 10, "aggregate_throughput": 1},
            {"id": "b", "critical_mean_latency": 2, "power_proxy": 5, "aggregate_throughput": 2},
            {"id": "c", "critical_mean_latency": 3, "power_proxy": 11, "aggregate_throughput": 0.5},
        ]
        self.assertEqual(
            {row["id"] for row in pareto_front(rows, "power_latency")},
            {"a", "b"},
        )
        self.assertEqual(
            {row["id"] for row in pareto_front(rows, "throughput_power")},
            {"b"},
        )
        self.assertEqual(
            {row["id"] for row in pareto_front(rows, "latency_throughput")},
            {"a", "b"},
        )


if __name__ == "__main__":
    unittest.main()
