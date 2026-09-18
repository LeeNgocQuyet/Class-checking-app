import json
import logging
from contextvars import ContextVar

operation = ContextVar('operation', default={})
logger = logging.getLogger('lectureflow')
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
logger.propagate = False


def event(name: str, **fields):
    # Call sites supply IDs, timings and counters only, never content or secrets.
    logger.info(json.dumps({'event': name, **operation.get(), **fields}, ensure_ascii=False))
