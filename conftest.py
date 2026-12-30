import os
import sys
from pathlib import Path

import pytest

# Web startup probes/installs DeepSeek Harness (dsh) in the background; unit
# tests must never invoke npm or spawn the automation scheduler sidecar.
os.environ.setdefault("EASEL_AUTO_INSTALL_DSH", "0")
os.environ.setdefault("EASEL_SCHEDULER", "off")


@pytest.fixture(autouse=True)
def isolate_web_outputs(request, tmp_path_factory, monkeypatch):
    if not request.node.path.is_relative_to(Path(__file__).parent / "tests"):
        return
    outputs = tmp_path_factory.mktemp("isolated-web-outputs")
    for name in ("app", "web.app"):
        module = sys.modules.get(name)
        if module is not None and hasattr(module, "OUTPUTS_DIR"):
            monkeypatch.setattr(module, "OUTPUTS_DIR", outputs)
