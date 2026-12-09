import re


def chunk_text(text: str, max_chars: int, overlap: int = 0) -> list:
    if max_chars < 1 or overlap < 0 or overlap >= max_chars:
        raise ValueError("bad arguments")
    if not text or not text.strip():
        return []

    parts = re.findall(r".*?[.!?](?=\s|$)|.+$", text, re.S)
    sentences = [p.strip() for p in parts if p.strip()]

    chunks: list = []
    current = ""
    for s in sentences:
        candidate = s if not current else current + " " + s
        if current and len(candidate) > max_chars:
            chunks.append(current)
            current = s
        else:
            current = candidate
    if current:
        chunks.append(current)

    if overlap:
        stitched = [chunks[0]]
        for prev, chunk in zip(chunks, chunks[1:]):
            stitched.append(prev[-overlap:] + " " + chunk)
        chunks = stitched
    return chunks
