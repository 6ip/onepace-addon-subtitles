"""An opening or ending .ass, parsed once and merged whole into an episode."""
import re

STAMP = re.compile(r"^(\d+):(\d\d):(\d\d)\.(\d\d)$")
RESET = re.compile(r"\\r([^\\}]+)")
TAG_BLOCK = re.compile(r"\{[^}]*\}")


def to_ms(stamp):
    m = STAMP.match(stamp.strip())
    if not m:
        return None
    h, mi, s, cs = (int(x) for x in m.groups())
    return ((h * 60 + mi) * 60 + s) * 1000 + cs * 10


def to_stamp(ms):
    cs = int(round(ms / 10.0))
    s, cs = divmod(cs, 100)
    mi, s = divmod(s, 60)
    h, mi = divmod(mi, 60)
    return "%d:%02d:%02d.%02d" % (h, mi, s, cs)


def style_name(line):
    return line.split(":", 1)[1].split(",", 1)[0].strip()


def style_body(line):
    return ",".join(p.strip() for p in line.split(":", 1)[1].split(",")[1:])


def words(text):
    """What a line says, for spotting the same line twice; "" when too short to tell."""
    said = re.sub(r"\W", "", TAG_BLOCK.sub("", text).replace("\\N", " ")).lower()
    return said if len(said) > 7 else ""


class Theme:
    def __init__(self, text, plain=None):
        self.plain = plain            # callable giving text-only lyrics
        self.sync = None
        self.styles = {}
        self.events = []              # (start, end, layer, fields after End)
        self.play_res = [None, None]
        section = None
        for raw in text.replace("\r\n", "\n").split("\n"):
            s = raw.strip()
            low = s.lower()
            if s.startswith("[") and s.endswith("]"):
                section = low
            elif low.startswith("playresx:"):
                self.play_res[0] = low.split(":", 1)[1].strip()
            elif low.startswith("playresy:"):
                self.play_res[1] = low.split(":", 1)[1].strip()
            elif section == "[v4+ styles]" and s.startswith("Style:"):
                self.styles[style_name(s)] = s
            elif section == "[events]" and s.startswith(("Dialogue:", "Comment:")):
                f = raw.split(",", 9)
                if len(f) < 10:
                    continue
                start, end = to_ms(f[1]), to_ms(f[2])
                if start is None or end is None:
                    continue
                if f[4].strip().lower() == "sync":
                    if self.sync is None:
                        self.sync = start
                elif s.startswith("Dialogue:") and end > start:
                    self.events.append((start, end, f[0], f[3:]))

    def window(self, marker):
        """Where the theme lands in the episode, or None if it cannot be placed."""
        if self.sync is None or not self.events:
            return None
        off = marker - self.sync
        return (min(e[0] for e in self.events) + off,
                max(e[1] for e in self.events) + off)

    def fits(self, play_x, play_y):
        return self.play_res == [str(play_x), str(play_y)]

    def merged(self, marker, taken, said):
        """(style lines, event lines) shifted onto the marker. `taken` maps the
        episode's style names to their definitions, `said` its words to when."""
        off = marker - self.sync
        rename = {}
        for name, line in self.styles.items():
            new = name
            while new in taken and taken[new] != style_body(line):
                new += " OP"
            rename[name] = new

        used, events = set(), []
        for start, end, layer, rest in self.events:
            if end + off <= 0:
                continue
            name = rest[0].strip()
            text = rest[6]
            if any(2 * (min(b, end + off) - max(a, start + off)) >= end - start
                   for a, b in said.get(words(text), ())):
                continue                  # the episode shows this line itself
            used.add(name)
            for m in RESET.finditer(text):
                used.add(m.group(1).strip())
            if rename.get(name, name) != name:
                rest = [rename[name]] + rest[1:]
            if "\\r" in text:
                text = RESET.sub(
                    lambda m: "\\r" + rename.get(m.group(1).strip(), m.group(1)), text)
            events.append("%s,%s,%s,%s,%s\n" % (
                layer, to_stamp(max(0, start + off)), to_stamp(end + off),
                ",".join(rest[:6]), text))
        styles = ["Style: %s,%s\n" % (rename[n], line.split(":", 1)[1].split(",", 1)[1])
                  for n, line in self.styles.items()
                  if n in used and rename[n] not in taken]
        return styles, events
