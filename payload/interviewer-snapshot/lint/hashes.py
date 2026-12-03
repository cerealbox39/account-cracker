import hashlib


def draft_hash(draft):
    blob = f"{draft.get('subject') or ''}\n{draft.get('text') or ''}"
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]
