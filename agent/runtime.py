"""Shared Agent startup/shutdown for full and legacy installations."""
import importlib
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys


def lifecycle(server, identifier, flush):
    started = False
    try:
        started = bool(server.start_up(identifier))
        if not started:
            raise RuntimeError('Unable to start MRA Agent')
        server.join()
    finally:
        try:
            if started:
                server.shut_down()
        finally:
            flush()


class ShortLevelFormatter(logging.Formatter):
    """Same "info:message" console format as logger.py, which the client UI shows."""
    level_map = {'INFO': 'info', 'ERROR': 'err', 'WARNING': 'warn', 'DEBUG': 'debug', 'CRITICAL': 'critical'}

    def format(self, record):
        record.level_short = self.level_map.get(record.levelname, record.levelname.lower())
        return super().format(record)


def configure_logging(folder):
    """Route standard-library logs (e.g. decisive pursuit) to the console and a rotating file.

    logger.py is imported first: with loguru it owns its own sinks; without loguru it
    already installs a root console handler, so no second console handler is added.
    """
    import logger  # noqa: F401  (sets up the shared console format)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    file_handler = RotatingFileHandler(folder/f'mra-agent-{os.getpid()}.log', maxBytes=2_000_000,
                                       backupCount=3, encoding='utf-8')
    file_handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s %(message)s'))
    root.addHandler(file_handler)
    if not any(type(handler) is logging.StreamHandler for handler in root.handlers):
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(ShortLevelFormatter('%(level_short)s:%(message)s'))
        root.addHandler(console)


def run_agent(modules, argv=None):
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'):
            stream.reconfigure(encoding='utf-8',errors='replace')
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        raise SystemExit('Missing Agent socket ID (provided by MRA)')
    root = Path(__file__).resolve().parents[1]
    debug = Path(os.environ.get('MRA_DEBUG_DIR', root/'debug'))
    folder = debug/'custom'
    folder.mkdir(parents=True, exist_ok=True)
    configure_logging(folder)
    from maa.agent.agent_server import AgentServer
    from maa.toolkit import Toolkit
    from pursuit_diagnostics import diagnostics
    Toolkit.init_option('./')
    for module in modules:
        importlib.import_module(module)
    lifecycle(AgentServer, argv[-1], diagnostics.close)
