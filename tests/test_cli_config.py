from __future__ import annotations
from pathlib import Path
from bagel.cli.config.settings import ConfigSubsystem


def test_config_subsystem(tmp_path):
    sub = ConfigSubsystem(workspace_dir=tmp_path)
    
    # 1. Test set and get
    sub.set_key("models.executor.model", "MiniMax-M2.7", "project")
    assert sub.get_key("models.executor.model") == "MiniMax-M2.7"
    
    # 2. Test deep merge
    sub.set_key("models.executor.temperature", 0.5, "project")
    assert sub.get_key("models.executor.model") == "MiniMax-M2.7"
    assert sub.get_key("models.executor.temperature") == 0.5
    
    # 3. Test local override
    sub.set_key("models.executor.temperature", 0.8, "local")
    assert sub.get_key("models.executor.temperature") == 0.8
    assert sub.get_key("models.executor.model") == "MiniMax-M2.7" # original project key remains
