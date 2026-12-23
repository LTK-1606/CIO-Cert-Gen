"""One-line JSON logs, which Cloud Logging parses into searchable fields."""
import json
import sys


def log(severity, message, **fields):
    print(json.dumps({"severity": severity, "message": message, **fields}, default=str), file=sys.stderr, flush=True)


def info(message, **fields):
    log("INFO", message, **fields)


def warning(message, **fields):
    log("WARNING", message, **fields)


def error(message, **fields):
    log("ERROR", message, **fields)
