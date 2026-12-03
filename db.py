# -*- coding: utf-8 -*-
"""Compat shim — prefer disk_db."""
from disk_db import *  # noqa: F403
from disk_db import open_db, summarize_events, event_delta
