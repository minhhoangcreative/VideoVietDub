class PipelineError(Exception):
    """A failure the user can act on; the text is shown as is."""


class TaskCancelled(Exception):
    pass


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise TaskCancelled()
