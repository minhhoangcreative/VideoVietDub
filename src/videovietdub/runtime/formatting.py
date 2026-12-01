def format_timestamp(seconds):
    hours, remaining = divmod(max(0, round(seconds * 10)), 36000)
    minutes, remaining = divmod(remaining, 600)
    whole_seconds, tenths = divmod(remaining, 10)
    prefix = f"{hours:02}:" if hours else ""
    return f"{prefix}{minutes:02}:{whole_seconds:02}.{tenths}"
