from __future__ import annotations
from unittest.mock import patch, MagicMock
from bagel.cli.display.doctor import run_diagnostics


def test_cli_doctor_success():
    with patch("os.environ", {"OPENAI_API_KEY": "sk-1234", "GLM_API_KEY": "glm-1234", "COLORTERM": "truecolor"}), \
         patch("subprocess.run") as mock_run, \
         patch("socket.socket") as mock_socket, \
         patch("importlib.metadata.version", return_value="1.0.0"), \
         patch("pathlib.Path.exists", return_value=True):
        
        # Setup mock run for git
        git_mock = MagicMock()
        git_mock.stdout = "git version 2.44.0"
        mock_run.return_value = git_mock
        
        # Setup mock socket connection success
        mock_socket.return_value.connect.return_value = None
        
        exit_code = run_diagnostics()
        assert exit_code == 0


def test_cli_doctor_warnings():
    # Empty environment causing warnings
    with patch("os.environ", {}), \
         patch("subprocess.run", side_effect=Exception("No git")), \
         patch("socket.socket", side_effect=Exception("Offline")), \
         patch("importlib.metadata.version", side_effect=Exception("Not found")), \
         patch("pathlib.Path.exists", return_value=False):
        
        exit_code = run_diagnostics()
        assert exit_code == 1
