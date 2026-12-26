"""Offline contract tests for scripts/power.py using a fake serial port.

No hardware or serial port is accessed. Tests cover CRLF framing, channel-1
commands, the voltage safety window and output restoration paths.
"""

import contextlib
import importlib.util
import io
import pathlib
import re
import sys
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
POWER_PATH = ROOT / "scripts" / "power.py"


class FakeSerial:
    created = []
    responder = None
    injections = {}

    def __init__(self, port, baud, bytesize=8, parity="N", stopbits=1, timeout=1.5):
        self.port = port
        self.writes = []
        self.commands = []
        self.input = bytearray()
        self.closed = False
        FakeSerial.created.append(self)

    def reset_input_buffer(self):
        self.input.clear()

    def write(self, data):
        assert isinstance(data, bytes)
        self.writes.append(data)
        command = data.decode("ascii").removesuffix("\r\n")
        if command in FakeSerial.injections:
            raise FakeSerial.injections[command]
        self.commands.append(command)
        if "?" in command and FakeSerial.responder:
            response = FakeSerial.responder(self, command)
            if response is not None:
                self.input.extend(str(response).encode("ascii") + b"\r\n")
        return len(data)

    def readline(self):
        end = self.input.find(b"\n")
        if end < 0:
            result = bytes(self.input)
            self.input.clear()
            return result
        result = bytes(self.input[: end + 1])
        del self.input[: end + 1]
        return result

    def close(self):
        self.closed = True


serial_module = types.ModuleType("serial")
serial_module.Serial = FakeSerial
serial_module.VERSION = "fake"
tools_module = types.ModuleType("serial.tools")
list_ports_module = types.ModuleType("serial.tools.list_ports")
list_ports_module.comports = lambda: []
serial_module.tools = tools_module
tools_module.list_ports = list_ports_module
sys.modules["serial"] = serial_module
sys.modules["serial.tools"] = tools_module
sys.modules["serial.tools.list_ports"] = list_ports_module

spec = importlib.util.spec_from_file_location("itech_power_under_test", POWER_PATH)
power = importlib.util.module_from_spec(spec)
spec.loader.exec_module(power)

DEFAULT_RESPONSES = {
    "*IDN?": "ITECH Electronics,IT-N6323A,<serial>,1.01.1501-1.01.1301",
    "VOLT?": "24.000",
    "VOLT? (@1)": "24.000",
    "CURR? (@1)": "3.000",
    "OUTP:STAT? (@1)": "1",
    "MEAS:VOLT? (@1)": "23.999",
    "MEAS:CURR? (@1)": "0.500",
    "SYST:REM?": "1",
    "SYST:ERR?": '0,"No error"',
}


class PowerContractTests(unittest.TestCase):
    def setUp(self):
        FakeSerial.created = []
        FakeSerial.injections = {}
        FakeSerial.responder = lambda _p, command: DEFAULT_RESPONSES.get(command, "")

    def run_main(self, *args):
        output = io.StringIO()
        original_argv = sys.argv
        sys.argv = ["power.py", *args]
        try:
            with contextlib.redirect_stdout(output), mock.patch("time.sleep", return_value=None):
                try:
                    code = power.main()
                except SystemExit as exc:
                    code = exc.code
        finally:
            sys.argv = original_argv
        return code, output.getvalue()

    def assert_framing_and_no_setpoint_writes(self):
        for port in FakeSerial.created:
            for raw in port.writes:
                self.assertTrue(raw.endswith(b"\r\n"), raw)
                self.assertNotIn(b"\n\r\n", raw)
            for command in port.commands:
                self.assertIsNone(re.match(r"^(?:VOLT|CURR)\s", command, re.I), command)
                self.assertNotEqual(command.strip().upper(), "*RST")

    @mock.patch("time.sleep", return_value=None)
    def test_query_returns_empty_string_when_no_bytes_arrive(self, _sleep):
        FakeSerial.responder = lambda _port, _command: None
        psu = power.PSU("COM22")
        self.addCleanup(psu.close)
        self.assertEqual(psu.query("*IDN?"), "")

    @mock.patch("time.sleep", return_value=None)
    def test_query_returns_partial_line_on_timeout_then_reads_next_reply(self, _sleep):
        def respond(port, command):
            if command == "*IDN?":
                port.input.extend(b"ITECH Elec")
                return None  # No terminating CRLF before the timeout.
            return DEFAULT_RESPONSES[command]

        FakeSerial.responder = respond
        psu = power.PSU("COM22")
        self.addCleanup(psu.close)
        self.assertEqual(psu.query("*IDN?"), "ITECH Elec")
        self.assertEqual(psu.query("SYST:ERR?"), DEFAULT_RESPONSES["SYST:ERR?"])

    def test_status_uses_channel_queries_and_returns_local(self):
        code, output = self.run_main("--port", "COM22", "--status")
        self.assertEqual(code, 0)
        port = FakeSerial.created[-1]
        self.assertEqual(port.commands, [
            "*IDN?", "VOLT? (@1)", "CURR? (@1)", "OUTP:STAT? (@1)",
            "MEAS:VOLT? (@1)", "MEAS:CURR? (@1)", "SYST:ERR?", "SYST:LOC",
        ])
        self.assertIn("IT-N6323A", output)
        self.assertIn("23.999 V", output)
        self.assertIn("0.500 A", output)
        self.assertIn("ON", output)
        self.assertTrue(port.closed)
        self.assert_framing_and_no_setpoint_writes()

    def test_on_uses_remote_channel_and_restores_local(self):
        code, output = self.run_main("--on")
        self.assertEqual(code, 0)
        port = FakeSerial.created[-1]
        self.assertEqual(port.commands, [
            "SYST:REM", "VOLT?", "OUTP ON,(@1)", "OUTP:STAT? (@1)", "SYST:LOC",
        ])
        self.assertIn("OUTP ON,(@1)", output)
        self.assertTrue(port.closed)
        self.assert_framing_and_no_setpoint_writes()

    def test_off_keeps_output_off_and_restores_local(self):
        code, _ = self.run_main("--port", "COM7", "--off")
        self.assertEqual(code, 0)
        port = FakeSerial.created[-1]
        self.assertEqual(port.port, "COM7")
        self.assertEqual(port.commands, [
            "SYST:REM", "VOLT?", "OUTP OFF,(@1)", "OUTP:STAT? (@1)", "SYST:LOC",
        ])
        self.assertNotIn("OUTP ON,(@1)", port.commands)
        self.assertTrue(port.closed)
        self.assert_framing_and_no_setpoint_writes()

    def test_voltage_window_rejects_outside_values(self):
        for voltage in ("4.9", "30.1"):
            with self.subTest(voltage=voltage):
                self.setUp()
                FakeSerial.responder = lambda _p, command, v=voltage: v if command == "VOLT?" else DEFAULT_RESPONSES.get(command, "")
                code, output = self.run_main("--on")
                self.assertEqual(code, 3)
                port = FakeSerial.created[-1]
                self.assertEqual(port.commands, ["SYST:REM", "VOLT?", "SYST:LOC"])
                self.assertIn("拒绝执行", output)
                self.assert_framing_and_no_setpoint_writes()

    def test_voltage_window_accepts_boundaries(self):
        for voltage in ("5.0", "30.0"):
            with self.subTest(voltage=voltage):
                self.setUp()
                FakeSerial.responder = lambda _p, command, v=voltage: v if command == "VOLT?" else DEFAULT_RESPONSES.get(command, "")
                code, _ = self.run_main("--on")
                self.assertEqual(code, 0)
                self.assertIn("OUTP ON,(@1)", FakeSerial.created[-1].commands)
                self.assert_framing_and_no_setpoint_writes()

    def test_cycle_restores_on_then_local(self):
        code, output = self.run_main("--cycle", "--on-sec", "0", "--off-sec", "0", "-n", "2")
        self.assertEqual(code, 0)
        port = FakeSerial.created[-1]
        expected = ["SYST:REM", "VOLT?"]
        for _ in range(2):
            expected += ["OUTP ON,(@1)", "MEAS:VOLT? (@1)", "MEAS:CURR? (@1)", "OUTP OFF,(@1)"]
        expected += ["OUTP ON,(@1)", "SYST:LOC"]
        self.assertEqual(port.commands, expected)
        self.assertEqual(port.commands[-2:], ["OUTP ON,(@1)", "SYST:LOC"])
        self.assertIn("全部轮次完成", output)
        self.assertTrue(port.closed)
        self.assert_framing_and_no_setpoint_writes()

    def test_cycle_exception_restores_on_and_local(self):
        FakeSerial.injections["OUTP OFF,(@1)"] = RuntimeError("mock link lost")
        code, output = self.run_main("--cycle", "--on-sec", "0", "--off-sec", "0", "-n", "1")
        self.assertEqual(code, 2)
        port = FakeSerial.created[-1]
        self.assertEqual(port.commands[-2:], ["OUTP ON,(@1)", "SYST:LOC"])
        self.assertIn("异常", output)
        self.assertTrue(port.closed)
        self.assert_framing_and_no_setpoint_writes()

    def test_cycle_keyboard_interrupt_restores_on_and_local(self):
        FakeSerial.injections["MEAS:CURR? (@1)"] = KeyboardInterrupt()
        code, output = self.run_main("--cycle", "--on-sec", "0", "--off-sec", "0", "-n", "1")
        self.assertEqual(code, 1)
        port = FakeSerial.created[-1]
        self.assertEqual(port.commands[-2:], ["OUTP ON,(@1)", "SYST:LOC"])
        self.assertIn("用户中断", output)
        self.assertTrue(port.closed)
        self.assert_framing_and_no_setpoint_writes()

    def test_remote_intentionally_stays_remote(self):
        code, _ = self.run_main("--remote")
        self.assertEqual(code, 0)
        port = FakeSerial.created[-1]
        self.assertEqual(port.commands, ["SYST:REM", "SYST:REM?"])
        self.assertTrue(port.closed)
        self.assert_framing_and_no_setpoint_writes()

    def test_unlock_sends_local(self):
        FakeSerial.responder = lambda _p, command: "0" if command == "SYST:REM?" else DEFAULT_RESPONSES.get(command, "")
        code, output = self.run_main("--unlock")
        self.assertEqual(code, 0)
        port = FakeSerial.created[-1]
        self.assertEqual(port.commands, ["SYST:LOC", "SYST:REM?"])
        self.assertIn("面板已解锁", output)
        self.assertTrue(port.closed)
        self.assert_framing_and_no_setpoint_writes()

    def test_query_does_not_enter_remote_but_still_returns_local(self):
        code, output = self.run_main("--query", "MEAS:VOLT? (@1)")
        self.assertEqual(code, 0)
        port = FakeSerial.created[-1]
        self.assertEqual(port.commands, ["MEAS:VOLT? (@1)", "SYST:LOC"])
        self.assertNotIn("SYST:REM", port.commands)
        self.assertEqual(output.strip(), "23.999")
        self.assertTrue(port.closed)
        self.assert_framing_and_no_setpoint_writes()


if __name__ == "__main__":
    unittest.main(verbosity=2)
