from pathlib import Path

from videovietdub.runtime.paths import data_dir


def model_files(model):
    from huggingface_hub import snapshot_download

    repo, revision, assets = model
    options = dict(repo_id=repo, revision=revision, allow_patterns=assets, cache_dir=data_dir() / "models")
    try:
        cached = Path(snapshot_download(**options, local_files_only=True))
        if all((cached / asset).is_file() for asset in assets):
            return cached
    except OSError:
        pass
    return Path(snapshot_download(**options, max_workers=3))
