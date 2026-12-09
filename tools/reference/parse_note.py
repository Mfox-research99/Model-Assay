import re


def parse_note(text: str) -> dict:
    lines = (text or "").split("\n")
    frontmatter: dict = {}
    body_lines = lines

    if lines and lines[0].strip() == "---":
        close = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if close is not None:
            for raw in lines[1:close]:
                if not raw.strip() or ":" not in raw:
                    continue
                key, value = raw.split(":", 1)
                key, value = key.strip(), value.strip()
                if value.startswith("[") and value.endswith("]"):
                    items = [x.strip() for x in value[1:-1].split(",")]
                    frontmatter[key] = [x for x in items if x]
                else:
                    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                        value = value[1:-1]
                    frontmatter[key] = value
            body_lines = lines[close + 1:]

    body = "\n".join(body_lines).strip()

    links: list[str] = []
    in_fence = False
    for line in body.split("\n"):
        if line.lstrip()[:3] == "```":
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for m in re.finditer(r"\[\[([^\]]*?)\]\]", line):
            target = m.group(1).split("|")[0].strip()
            if target and target not in links:
                links.append(target)

    return {"frontmatter": frontmatter, "body": body, "wikilinks": links}
