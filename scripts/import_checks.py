import importlib
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

mods = [
    'app.armoriq.client',
    'app.tools.scholarship_tools',
    'app.tools.gemini_helper',
    'app.tools.live_web_search',
    'app.agent.planner',
    'app.agent.orchestrator',
    'app.mcp_server',
    'app.main',
]
for m in mods:
    try:
        importlib.import_module(m)
        print('OK:', m)
    except Exception as e:
        print('ERROR importing', m, e)
        sys.exit(1)
print('IMPORT CHECKS PASSED')
