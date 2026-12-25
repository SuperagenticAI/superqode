"""Local HTML tree checks. Input content and page scripts never enter the receipt."""

import re
from html.parser import HTMLParser

from .store import digest, directory, read, safe, save


class Structure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = [("", {})]
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        parent, counts = self.stack[-1]
        counts[tag] = counts.get(tag, 0) + 1
        path = (parent + ">" if parent else "") + f"{tag}:nth-of-type({counts[tag]})"
        self.paths.add(path)
        if (
            tag
            not in "area base br col embed hr img input link meta param source track wbr".split()
        ):
            self.stack.append((path, {}))

    def handle_endtag(self, tag):
        if len(self.stack) > 1 and self.stack[-1][0].split(">")[-1].startswith(tag + ":"):
            self.stack.pop()


def check(root, p):
    path = safe(root, p["file"])
    if not path or path.suffix.lower() not in (".html", ".htm"):
        raise ValueError("Select a tracked project HTML file.")
    from .store import git

    git(root, "ls-files", "--error-unmatch", "--", p["file"])
    selector = p["selector"]
    if len(selector) > 800 or not re.fullmatch(
        r"[a-z0-9-]+:nth-of-type\([1-9]\d*\)(>[a-z0-9-]+:nth-of-type\([1-9]\d*\))*", selector
    ):
        raise ValueError("Pin a structural element.")
    tree = Structure()
    source = path.read_text()
    tree.feed(sanitize(source))
    matched = (
        selector in tree.paths
        or selector.removeprefix("html:nth-of-type(1)>body:nth-of-type(1)>") in tree.paths
    )
    key = digest([p["file"], selector])
    record = directory(root) / "elements" / (key + ".json")
    before = read(record, {})
    result = dict(
        file=p["file"],
        selector=selector,
        matched=matched,
        revision=digest(source),
        previous=before.get("revision"),
    )
    if p.get("confirm") and matched:
        save(record, result)
    return result


class StaticPage(HTMLParser):
    """Keep layout and text while excluding subresources, scripts and private controls."""

    dropped = {
        "textarea",
        "select",
        "iframe",
        "script",
        "object",
        "video",
        "audio",
        "template",
        "svg",
        "math",
        "noscript",
        "title",
    }
    void = set("area base br col embed hr img input link meta param source track wbr".split())
    allowed = set(
        "html head body header footer div span main nav section article aside form input textarea select label button a ul ol li img figure figcaption strong em b i u s p small h1 h2 h3 h4 h5 h6 code pre blockquote table thead tbody tfoot th tr td col colgroup caption hr br time address dl dt dd details summary style fieldset legend dialog progress meter sub sup".split()
    )

    def __init__(self):
        super().__init__()
        self.parts = []
        self.mask = []
        self.in_style = False

    def handle_starttag(self, tag, attrs):
        from html import escape

        if self.mask:
            if tag not in self.void:
                self.mask.append(tag)
            return
        attrs = dict(attrs)
        hidden = tag in self.dropped or "contenteditable" in attrs
        if hidden and tag not in self.void:
            self.mask.append(tag)
        if tag not in self.allowed:
            return
        values = ""
        if not hidden and tag != "input":
            values = "".join(
                " " + name + '="' + escape(val, quote=True) + '"'
                for name, val in attrs.items()
                if name in ("class", "id", "style", "width", "height", "colspan", "rowspan", "open")
                and val
                and "url(" not in val.lower()
            )
        elif hidden and tag not in ("textarea", "select"):
            values = " hidden"
        self.parts.append("<" + tag + values + ">")
        if tag == "style":
            self.in_style = True

    def handle_endtag(self, tag):
        if self.mask:
            if tag != self.mask[-1]:
                return
            self.mask.pop()
            if self.mask:
                return
        if tag == "style":
            self.in_style = False
        if tag in self.allowed and tag not in self.void:
            self.parts.append("</" + tag + ">")

    def handle_data(self, data):
        from html import escape

        if self.mask:
            return
        if self.in_style:
            if not re.search(r"@import|url\s*\(|[<>]", data, re.I):
                self.parts.append(data)
        else:
            self.parts.append(escape(data, quote=False))


def sanitize(html):
    parser = StaticPage()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)
