class PermanentError(Exception):
    """A failure that retrying will not fix (bad payload, wrong template, unsupported text).

    The job is marked failed in cio and Cloud Tasks is told not to retry.
    """
