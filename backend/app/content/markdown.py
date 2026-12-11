"""Extracción conservadora de Markdown/Quartz sin ejecutar ni renderizar contenido."""

from dataclasses import dataclass
from html.parser import HTMLParser
import re


@dataclass(frozen=True)
class Heading:
    level: int
    title: str
    line: int
    start: int
    path: tuple[str, ...]


@dataclass(frozen=True)
class Reference:
    kind: str
    target: str
    line: int
    syntax: str
    unresolved: bool = False


@dataclass(frozen=True)
class Markdown:
    title: str
    text: str
    headings: tuple[Heading, ...]
    references: tuple[Reference, ...]


IMAGE_SUFFIXES = {"png", "jpg", "jpeg", "gif", "svg", "webp", "bmp", "avif", "ico"}


def _destination(value: str) -> str:
    value = value.strip()
    if value.startswith("<") and ">" in value:
        return value[1:value.index(">")]
    return re.sub(r'''\s+["'][^\n]*["']\s*$''', "", value).strip()


def _closing(text: str, start: int, left: str, right: str) -> int | None:
    depth = 0
    escaped = False
    for i in range(start, len(text)):
        char = text[i]
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == left:
            depth += 1
        elif char == right:
            depth -= 1
            if depth == 0:
                return i
    return None


class _HTMLReferences(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.references = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        key = "src" if tag in {"img", "audio", "video", "source", "iframe"} else "href"
        if attributes.get(key):
            self.references.append(Reference(
                "image" if tag == "img" else "resource", attributes[key], self.getpos()[0], "html",
            ))


def _references(masked: str) -> tuple[Reference, ...]:
    definitions = {}
    for match in re.finditer(r"(?m)^ {0,3}\[([^]\n]+)\]:\s*(.+)$", masked):
        definitions[match[1].strip().casefold()] = _destination(match[2])
    refs = []
    i = 0
    while i < len(masked):
        if masked[i] == "\\":
            i += 2
            continue
        image = masked.startswith("![", i)
        start = i + 1 if image else i
        if masked.startswith("[[", start):
            end = masked.find("]]", start + 2)
            if end != -1:
                target = masked[start + 2:end].split("|", 1)[0].strip()
                suffix = target.split("#", 1)[0].rsplit(".", 1)[-1].lower()
                kind = "image" if image and suffix in IMAGE_SUFFIXES else "resource"
                refs.append(Reference(kind, target, masked.count("\n", 0, i) + 1, "wiki"))
                i = end + 2
                continue
        if start < len(masked) and masked[start] == "[":
            end = _closing(masked, start, "[", "]")
            if end is not None:
                after = end + 1
                label = masked[start + 1:end]
                target = None
                finish = after
                unresolved = False
                if after < len(masked) and masked[after] == "(":
                    close = _closing(masked, after, "(", ")")
                    if close is not None:
                        target = _destination(masked[after + 1:close])
                        finish = close + 1
                elif after < len(masked) and masked[after] == "[":
                    close = masked.find("]", after + 1)
                    if close != -1:
                        key = (masked[after + 1:close] or label).strip().casefold()
                        target = definitions.get(key, key)
                        unresolved = key not in definitions
                        finish = close + 1
                elif label.strip().casefold() in definitions:
                    target = definitions[label.strip().casefold()]
                if target is not None:
                    refs.append(Reference("image" if image else "resource", target,
                                          masked.count("\n", 0, i) + 1, "markdown", unresolved))
                    # También conservar imágenes anidadas en enlaces Markdown.
                    if "![" in label:
                        for nested in _references(label):
                            refs.append(Reference(nested.kind, nested.target,
                                                  masked.count("\n", 0, i) + nested.line,
                                                  nested.syntax, nested.unresolved))
                    i = finish
                    continue
        i += 1
    parser = _HTMLReferences()
    parser.feed(masked)
    refs.extend(parser.references)
    for match in re.finditer(r"<(https?://[^>\s]+)>", masked):
        refs.append(Reference("resource", match[1], masked.count("\n", 0, match.start()) + 1, "autolink"))
    return tuple(sorted(refs, key=lambda ref: ref.line))


def parse_markdown(text: str, fallback_title: str) -> Markdown:
    lines = text.splitlines(keepends=True)
    title = None
    skip = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() in {"---", "..."}:
                skip = i + 1
                for line in lines[1:i]:
                    match = re.match(r"^title:\s*(.+?)\s*$", line)
                    if match:
                        title = match[1].strip("\"'")
                break
    body = "".join(lines[skip:])
    body_lines = body.splitlines(keepends=True)
    headings = []
    stack = []
    masks = []
    fence = None
    offset = 0
    for index, line in enumerate(body_lines):
        match_fence = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
        is_code = fence is not None
        if fence is not None:
            if match_fence and match_fence[1][0] == fence[0] and len(match_fence[1]) >= len(fence) and not match_fence[2].strip():
                fence = None
        elif match_fence:
            fence = match_fence[1]
            is_code = True
        heading = None
        if not is_code:
            match = re.match(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*$", line.rstrip("\r\n"))
            if match:
                heading = (len(match[1]), re.sub(r"[ \t]+#+[ \t]*$", "", match[2]), offset, index)
            elif index and re.match(r"^ {0,3}(=+|-+)\s*$", line.rstrip("\r\n")):
                previous = body_lines[index - 1].strip()
                if previous and masks[-1].strip() and not re.match(r"^(#|[-*+]\s|```|~~~)", previous):
                    heading = (1 if line.lstrip().startswith("=") else 2, previous,
                               offset - len(body_lines[index - 1]), index - 1)
        if heading:
            level, name, start, line_index = heading
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, name))
            headings.append(Heading(level, name, skip + line_index + 1, start,
                                    tuple(item[1] for item in stack)))
        if is_code or line.startswith(("    ", "\t")):
            masks.append("".join("\n" if char == "\n" else " " for char in line))
        else:
            # Mask inline code, retaining offsets and line numbers.
            masks.append(re.sub(r"(`+)(.*?)\1", lambda m: " " * len(m[0]), line))
        offset += len(line)
    # Link definitions are declarations, not occurrences in educational prose.
    # Extract definitions before masking their declarations.
    definitions_text = "".join(masks)
    references = _references(definitions_text)
    # _references skips declarations below using their source-line identity.
    declaration_lines = {definitions_text.count("\n", 0, m.start()) + 1
                         for m in re.finditer(r"(?m)^ {0,3}\[[^]\n]+\]:[^\n]*", definitions_text)}
    references = tuple(Reference(r.kind, r.target, r.line + skip, r.syntax, r.unresolved)
                       for r in references if r.line not in declaration_lines)
    return Markdown(title or (headings[0].title if headings else fallback_title), body,
                    tuple(headings), references)
