"""Read a Net.Coffee IP snapshot or saved rendered report without executing it."""
import ipaddress
import json
from html.parser import HTMLParser


VOID = set("area base br col embed hr img input link meta param source track wbr".split())


class Element:
    def __init__(self, tag, attrs=()):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []

    def has(self, name):
        return name in (self.attrs.get("class") or "").split()

    def nodes(self):
        for child in self.children:
            if isinstance(child, Element):
                yield child
                yield from child.nodes()

    def text(self):
        if self.tag in ("script", "style", "button", "noscript") or self.has("tip-text"):
            return ""
        if self.tag == "svg":
            return self.attrs.get("aria-label") or ""
        parts = [child if isinstance(child, str) else child.text() for child in self.children]
        return " ".join(" ".join(parts).split())

    def first(self, tag):
        return next((n for n in self.nodes() if n.tag == tag), None)


class Tree(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = Element("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Element(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, value):
        self.stack[-1].children.append(value)


def same_ip(text, expected):
    try:
        return ipaddress.ip_address(text) == expected
    except ValueError:
        return False


def read_page(html, ip):
    tree = Tree()
    tree.feed(html)
    ids = {n.attrs["id"]: n for n in tree.root.nodes() if n.attrs.get("id")}
    result = ids.get("result")
    if result is None:
        raise ValueError("No IP report section in this document")
    data = {}
    snapshot = ids.get("ssr-snapshot")
    if snapshot is not None:
        fields = {}
        for row in (n for n in snapshot.nodes() if n.tag == "tr"):
            cells = [c.text() for c in row.children if isinstance(c, Element) and c.tag == "td"]
            if len(cells) == 2:
                fields[cells[0]] = cells[1]
        if not same_ip(fields.get("IP 地址"), ip):
            raise ValueError("Snapshot does not identify the requested IP")
        sections = {}
        title = None
        for n in snapshot.nodes():
            if n.tag == "h3":
                title = n.text()
            elif n.tag == "p" and title:
                sections[title] = n.text()
                title = None
        data["cached_snapshot"] = {"fields": fields, "sections": sections}

    rendered = next((n for n in result.nodes() if n.has("result-body")), None)
    if rendered is not None:
        identity = next((n for n in result.nodes() if n.tag == "a" and n.has("ip")), None)
        if identity is None or not same_ip(identity.text(), ip):
            raise ValueError("Rendered report does not identify the requested IP")
        cards = []
        for n in rendered.nodes():
            if not n.has("card"):
                continue
            title = n.first("h3") or n.first("h2")
            if title is not None:
                cards.append({"heading": title.text(), "content": n.text()[:12000]})
        if cards:
            data["rendered_cards"] = cards
            score = next((n for n in result.nodes() if n.has("score-num")), None)
            if score is not None:
                data["rendered_trust_score"] = score.text()
    for n in tree.root.nodes():
        if n.tag != "script" or n.attrs.get("type") != "application/ld+json":
            continue
        try:
            obj = json.loads("".join(c for c in n.children if isinstance(c, str)))
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("@type") == "Thing" and same_ip(obj.get("identifier"), ip):
            fields = {p["name"]: p["value"] for p in obj.get("additionalProperty", [])
                      if isinstance(p, dict) and isinstance(p.get("name"), str) and "value" in p}
            if fields:
                data["page_metadata"] = fields
    if not data:
        raise ValueError("Page has no populated report for this IP")
    return data
