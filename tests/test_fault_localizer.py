from __future__ import annotations

from pathlib import Path
from bagel.aci.traceback_parser import TracebackParser
from bagel.aci.fault_localizer import FaultLocalizer


def test_traceback_parser():
    sample_output = """
============================= test session starts ==============================
collected 1 item

tests/test_parser.py F                                                    [100%]

=================================== FAILURES ===================================
_________________________________ test_parse_row ________________________________

    def test_parse_row():
>       assert parse_row([1]) == 2

tests/test_parser.py:5: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

row = [1]

    def parse_row(row):
        # assume len >= 2
>       return row[0] + row[1]
E       IndexError: list index out of range

parser.py:42: IndexError
=========================== short test summary info ============================
FAILED tests/test_parser.py::test_parse_row - IndexError: list index out of range
============================== 1 failed in 0.12s ===============================
"""

    parser = TracebackParser()
    trace = parser.parse(sample_output)

    # We should have captured parser.py at line 42 with IndexError
    assert len(trace.errors) >= 1
    err = next(e for e in trace.errors if e.file == "parser.py")
    assert err.line == 42
    assert "IndexError" in err.message

    # Format check
    formatted = parser.format_for_model(trace)
    assert "parser.py" in formatted
    assert "42" in formatted
    assert "IndexError" in formatted


def test_fault_localizer(tmp_path):
    # Setup dummy directory
    parser_py = tmp_path / "parser.py"
    parser_py.write_text("def parse_row(row):\n    return row[0]\n", encoding="utf-8")

    utils_py = tmp_path / "utils.py"
    utils_py.write_text("import parser\ndef helper():\n    return 42\n", encoding="utf-8")

    localizer = FaultLocalizer()
    
    # 1. Without trace, search via keywords
    desc = "We have a bug inside the parse_row method in parser.py when row is empty."
    candidates = localizer.localize(desc, tmp_path)
    
    assert len(candidates) >= 1
    # parser.py should be top ranked due to filename and symbol matches
    assert candidates[0]["file"] == "parser.py"
    assert candidates[0]["confidence"] > 0.5

