import unittest

from model import MemorySystem, QuirkFlags


def idle_inputs():
    inputs = {"rst_n": 1, "cfg_en": 0, "cfg_wr": 0, "cfg_addr": 0, "cfg_wdata": 0}
    for port in range(4):
        for field in ("en", "wr", "addr", "wdata", "priority", "burst_len"):
            inputs["p%d_%s" % (port, field)] = 0
    return inputs


class MemorySystemModelTests(unittest.TestCase):
    def test_fifo_head_is_registered_after_acceptance(self):
        model = MemorySystem()
        request = idle_inputs()
        request.update({"p0_en": 1, "p0_addr": 0x155, "p0_wdata": 0x12345678})

        outputs = model.step(request)
        self.assertEqual(outputs["req_valid_0"], 0)
        outputs = model.step(idle_inputs())
        self.assertEqual(outputs["req_valid_0"], 1)
        self.assertEqual(outputs["req_addr_0"], 0x155)
        self.assertEqual(outputs["req_wdata_0"], 0x12345678)

    def test_priority_ties_choose_highest_valid_port(self):
        model = MemorySystem()
        for port in model.ports:
            port.req_valid = 1
            port.req_priority = 2
        outputs = model.step(idle_inputs())
        self.assertEqual(outputs["selected_port"], 3)
        self.assertEqual(outputs["bram_en"], 1)

    def test_undefined_mode_falls_back_to_port_zero(self):
        model = MemorySystem()
        model.config.arbiter_mode = 3
        model.ports[2].req_valid = 1
        model.ports[3].req_valid = 1
        outputs = model.step(idle_inputs())
        self.assertEqual(outputs["selected_port"], 0)
        self.assertEqual(outputs["bram_en"], 1)

    def test_quirk_flags_can_disable_mode_fallback_and_change_ties(self):
        flags = QuirkFlags(
            priority_ties_choose_highest_port=False,
            weighted_ties_choose_lowest_port=False,
            undefined_mode_falls_back_to_port0=False,
        )
        model = MemorySystem(flags)
        for port in model.ports:
            port.req_valid = 1
        model.config.arbiter_mode = 0
        self.assertEqual(model.step(idle_inputs())["selected_port"], 0)
        model.scheduler.weight_credits = [0] * 4
        for port in model.ports:
            port.req_valid = 1
        model.config.arbiter_mode = 2
        self.assertEqual(model.step(idle_inputs())["selected_port"], 3)
        for port in model.ports:
            port.req_valid = 1
        model.config.arbiter_mode = 3
        outputs = model.step(idle_inputs())
        self.assertEqual(outputs["bram_en"], 0)

    def test_response_handshake_uses_current_selection(self):
        model = MemorySystem()
        model.config.arbiter_mode = 1
        model.scheduler.rr_last_grant = 1
        model.scheduler.selected_port = 1
        model.scheduler.bram_en = 1
        model.scheduler.bram_addr = 0
        model.scheduler.bram_wdata = 0
        model.ports[2].req_valid = 1
        outputs = model.step(idle_inputs())
        self.assertEqual(outputs["selected_port"], 2)
        self.assertEqual(outputs["req_ready_2"], 1)
        self.assertEqual(outputs["req_ready_1"], 0)

    def test_burst_is_inclusive_and_address_wraps_at_ten_bits(self):
        model = MemorySystem()
        port = model.ports[0]
        port.req_valid = 1
        port.req_addr = 0x3FF
        port.req_burst_len = 2
        first = model.step(idle_inputs())
        second = model.step(idle_inputs())
        third = model.step(idle_inputs())
        self.assertEqual(first["bram_addr"], 0x3FF)
        self.assertEqual(second["bram_addr"], 0)
        self.assertEqual(third["bram_addr"], 1)


if __name__ == "__main__":
    unittest.main()
