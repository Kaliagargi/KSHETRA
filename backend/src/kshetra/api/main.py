"""Run with: uvicorn kshetra.api.main:app"""

from kshetra.api.app import create_app
from kshetra.bootstrap import make_deps
from kshetra.config import get_settings
from kshetra.logs import set_up_logs

set_up_logs()
app = create_app(get_settings(), make_deps(get_settings()))
