"""Commands retain the working interpreter and use the host shell's quoting."""
from __future__ import annotations

import os
import shlex
import sys


def shell_quote(value):
    text = str(value)
    return "'" + text.replace("'", "''") + "'" if os.name == 'nt' else shlex.quote(text)


def shell_join(values):
    return ' '.join(shell_quote(value) for value in values)


def command_line(argv):
    argv = list(argv)
    if argv and str(argv[0]) == sys.executable:
        argv[1:1] = ['-X', 'utf8']
    # Windows Director commands target PowerShell, including paths with spaces.
    return ('& ' if os.name == 'nt' else '') + shell_join(argv)


def python_command(script, *args):
    return command_line([sys.executable, str(script), *args])
