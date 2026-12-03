#!/usr/bin/env python3
"""Build a local decision page from a small JSON spec, open it, and read the decision back.

  decision_page.py build SPEC.json [--out-dir DIR] [--no-open] [--shuffle] [--force]
  decision_page.py read PAGE [--file F | --text T | --stdin] [--json]
  decision_page.py open PAGE

build   writes <out-dir>/<id>.html (the page) and <out-dir>/<id>.spec.json (what the page asked, for `read`).
        Pictures are embedded, so the page is one self-contained file. Refuses to overwrite unless --force.
read    finds and checks the user's answer. PAGE is the .html, the .spec.json, or the page id (looked up in the
        output folder). With no --file/--text/--stdin it looks for <id>.decision*.json next to the page, then in
        the inbox folder (your Downloads folder by default), newest first.
        Exit codes: 0 answered, 2 not answered yet, 1 bad input or an answer that doesn't match the page.
open    opens an existing page with the configured opener.

Settings (environment variables):
  DECISION_PAGE_DIR      output folder (default: ./decision-pages in the current folder)
  DECISION_PAGE_OPENER   command used to open the page; the page path is appended (default: `open` on macOS,
                         `xdg-open` on Linux, the default app on Windows)
  DECISION_PAGE_NO_OPEN  set to 1 to never open a page (same as --no-open)
  DECISION_PAGE_INBOX    extra folder `read` searches for downloaded answer files (default: ~/Downloads)
Python standard library only.
"""
import base64, glob, hashlib, html, json, mimetypes, os, random, re, shlex, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "page.template.html")
FORMAT = "decision-page/1"
MAX_BYTES = 10 * 1024 * 1024
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp", ".svg": "image/svg+xml"}
VERDICTS = ("approve", "change", "reject")
LETTERS = "ABCDEFGHIJKL"
MARKER = "[decision-page]"


def die(msg, code=1):
    print("decision-page: " + msg, file=sys.stderr)
    sys.exit(code)


def out_dir(flag):
    return os.path.abspath(flag or os.environ.get("DECISION_PAGE_DIR") or os.path.join(os.getcwd(), "decision-pages"))


# ---------- the spec ----------

def check_spec(spec):
    """Enforce the layout rules. Returns the normalized spec (no image data)."""
    for k in ("id", "question", "options"):
        if not spec.get(k):
            die("spec is missing: " + k)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", spec["id"]):
        die("id must be a lowercase slug (letters, digits, dashes), e.g. 2026-01-15-headline")
    mode = spec.get("mode", "pick")
    if mode not in ("pick", "review"):
        die("mode is 'pick' (choose one) or 'review' (approve/change/reject each)")
    spec["mode"] = mode
    opts = spec["options"]
    lo, hi = (2, 4) if mode == "pick" else (1, 12)
    ids = [o.get("id") for o in opts]
    if not lo <= len(opts) <= hi:
        die("%s mode takes %d to %d options" % (mode, lo, hi))
    if len(set(ids)) != len(ids):
        die("option ids must be distinct")
    for o in opts:
        for k in ("id", "title", "line"):
            if not o.get(k):
                die("an option is missing: " + k)
        if len(o.get("images", [])) > 3:
            die("at most 3 pictures per option")
    extras = spec.get("extras")
    if extras is None and mode == "pick":
        extras = [{"id": "talk", "label": "None of these, let's talk"}]
    spec["extras"] = extras or []
    for x in spec["extras"]:
        if not x.get("id") or not x.get("label"):
            die("each extra needs an id and a label")
        if x["id"] in ids:
            die("an extra's id can't match an option's id")
    if spec.get("blind") and mode == "pick":
        if spec.get("recommend") or spec.get("against"):
            die("a blind comparison has no recommendation or case against (they would give the answer away)")
    elif mode == "pick":
        if (spec.get("recommend") or {}).get("id") not in ids:
            die("recommend.id must name an option (pick mode always carries a recommendation)")
        if not spec["recommend"].get("why"):
            die("recommend.why is required: one or two sentences")
    elif spec.get("recommend"):
        die("review mode has no recommendation; put guidance in context")
    if "against" in spec:
        a = spec["against"]
        if mode != "pick":
            die("the case against belongs to pick mode")
        if len(a.get("reasons", [])) != 3:
            die("the case against is exactly three reasons")
        a.setdefault("of", spec["recommend"]["id"])
        if a["of"] not in ids:
            die("against.of must name an option")
    return spec


def embed_images(spec, base):
    total = 0
    for o in spec["options"]:
        for im in o.get("images", []):
            src = im.get("src", "")
            if re.match(r"^[a-z]+:", src) and not src.startswith("file:"):
                die("pictures must be local files (no web URLs, so the page works offline): " + src)
            p = src[len("file://"):] if src.startswith("file://") else src
            p = os.path.expanduser(p)
            p = p if os.path.isabs(p) else os.path.join(base, p)
            ext = os.path.splitext(p)[1].lower()
            if ext not in IMAGE_TYPES:
                die("unsupported picture type %s (use png, jpg, gif, webp or svg)" % (ext or "?"))
            if not os.path.isfile(p):
                die("picture not found: " + p)
            with open(p, "rb") as f:
                data = f.read()
            total += len(data)
            im["src"] = "data:%s;base64,%s" % (IMAGE_TYPES[ext], base64.b64encode(data).decode())
    if total > MAX_BYTES:
        die("pictures total %.1f MB, over the 10 MB cap: use fewer or smaller pictures, or split the decision" % (total / 1e6))
    return total


def record_of(spec):
    """What `read` needs to check an answer: no picture data."""
    rec = {k: spec[k] for k in ("id", "mode", "question") if k in spec}
    rec["format"] = FORMAT
    rec["options"] = [{"id": o["id"], "letter": o["letter"], "title": o["title"]} for o in spec["options"]]
    rec["extras"] = [{"id": x["id"], "label": x["label"]} for x in spec["extras"]]
    if spec.get("recommend"):
        rec["recommend"] = spec["recommend"]["id"]
    return rec


def sha(rec):
    return hashlib.sha256(json.dumps(rec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


# ---------- build / open ----------

def opener_cmd():
    env = os.environ.get("DECISION_PAGE_OPENER")
    if env:
        return shlex.split(env)
    if sys.platform == "darwin":
        return ["open"]
    if sys.platform.startswith("win"):
        return None  # os.startfile
    return ["xdg-open"]


def open_page(path):
    if os.environ.get("DECISION_PAGE_NO_OPEN") == "1":
        print("not opened (DECISION_PAGE_NO_OPEN=1): " + path)
        return
    cmd = opener_cmd()
    try:
        if cmd is None:
            os.startfile(path)  # noqa: windows only
        else:
            subprocess.Popen(cmd + [path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("opened: " + path)
    except Exception as e:  # opener missing, no display, ...
        print("could not open the page (%s). Open it yourself: %s" % (e, path))


def cmd_build(args):
    flags = {a for a in args if a.startswith("--") and "=" not in a}
    pos, od = [], None
    it = iter(args)
    for a in it:
        if a == "--out-dir":
            od = next(it, None) or die("--out-dir needs a folder")
        elif a.startswith("--out-dir="):
            od = a.split("=", 1)[1]
        elif not a.startswith("--"):
            pos.append(a)
        elif a not in ("--no-open", "--shuffle", "--force"):
            die("unknown flag " + a)
    if len(pos) != 1:
        die("usage: decision_page.py build SPEC.json [--out-dir DIR] [--no-open] [--shuffle] [--force]")
    spec_path = pos[0]
    try:
        with open(spec_path, encoding="utf-8") as f:
            spec = json.load(f)
    except (OSError, ValueError) as e:
        die("can't read the spec: %s" % e)
    spec = check_spec(spec)
    if "--shuffle" in flags or spec.get("blind"):
        random.shuffle(spec["options"])  # ids stay; letters follow the new order
    for i, o in enumerate(spec["options"]):
        o["letter"] = LETTERS[i]
    folder = out_dir(od)
    page = os.path.join(folder, spec["id"] + ".html")
    side = os.path.join(folder, spec["id"] + ".spec.json")
    if "--force" not in flags and (os.path.exists(page) or os.path.exists(side)):
        die("refusing to overwrite %s (an answered page shouldn't change under the user). Use a new id, or --force." % page)
    rec = record_of(spec)
    spec["format"] = FORMAT
    spec["spec_sha"] = sha(rec)
    total = embed_images(spec, os.path.dirname(os.path.abspath(spec_path)))
    blob = json.dumps(spec, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    title = spec.get("page_title") or spec["question"]
    with open(TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()
    out = re.sub(r"__(PAGE_TITLE|SPEC_JSON)__",
                 lambda m: html.escape(title) if m.group(1) == "PAGE_TITLE" else blob, tpl)
    os.makedirs(folder, exist_ok=True)
    with open(page, "w", encoding="utf-8") as f:
        f.write(out)
    with open(side, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    print("wrote %s  (pictures %.2f MB, page %.2f MB)" % (page, total / 1e6, len(out.encode()) / 1e6))
    if "--no-open" in flags:
        print("not opened (--no-open)")
    else:
        open_page(page)
    print("answer file name: %s.decision.json  |  read it back: decision_page.py read %s" % (spec["id"], page))


def cmd_open(args):
    if len(args) != 1:
        die("usage: decision_page.py open PAGE")
    page, _ = locate(args[0])
    open_page(page)


# ---------- read ----------

def locate(ref):
    """PAGE (.html / .spec.json / id) -> (page path, record)."""
    if ref.endswith(".html"):
        side = ref[:-5] + ".spec.json"
    elif ref.endswith(".spec.json"):
        side = ref
    else:
        side = os.path.join(out_dir(None), ref + ".spec.json")
    if not os.path.isfile(side):
        die("no page record at %s (build the page first, or pass the page's path)" % side)
    with open(side, encoding="utf-8") as f:
        rec = json.load(f)
    return side[:-len(".spec.json")] + ".html", rec


def parse_answer(text):
    """An answer is the downloaded JSON, or the copied summary whose last line carries it after the marker."""
    text = text.strip()
    if text.startswith("{"):
        return json.loads(text)
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith(MARKER):
            return json.loads(line[len(MARKER):].strip())
    raise ValueError("no %s line found; paste the whole copied summary, or pass the downloaded file" % MARKER)


def find_answer_file(page, rec):
    dirs = [os.path.dirname(page)]
    inbox = os.environ.get("DECISION_PAGE_INBOX") or os.path.expanduser("~/Downloads")
    if os.path.isdir(inbox):
        dirs.append(inbox)
    hits = []
    for d in dirs:
        hits += glob.glob(os.path.join(glob.escape(d), glob.escape(rec["id"]) + ".decision*.json"))
    return max(hits, key=os.path.getmtime) if hits else None


def check_answer(ans, rec):
    """Return a list of problems; empty means the answer fits this page."""
    bad = []
    if ans.get("format") != FORMAT:
        bad.append("unknown format %r" % ans.get("format"))
    if ans.get("page_id") != rec["id"]:
        bad.append("answer is for page %r, not %r" % (ans.get("page_id"), rec["id"]))
    if ans.get("spec_sha") != sha(rec):
        bad.append("answer was made on a different version of this page")
    opt_ids = {o["id"] for o in rec["options"]}
    if rec["mode"] == "pick":
        if ans.get("pick") not in opt_ids | {x["id"] for x in rec["extras"]}:
            bad.append("pick %r is not one of the page's choices" % ans.get("pick"))
    else:
        items = ans.get("items")
        if not isinstance(items, list):
            bad.append("review answer has no items")
        else:
            for it in items:
                if it.get("id") not in opt_ids:
                    bad.append("unknown item %r" % it.get("id"))
                if it.get("verdict") not in VERDICTS:
                    bad.append("item %r has verdict %r" % (it.get("id"), it.get("verdict")))
            if ans.get("extra") and ans["extra"] not in {x["id"] for x in rec["extras"]}:
                bad.append("unknown extra %r" % ans["extra"])
    return bad


def describe(ans, rec):
    byid = {o["id"]: o for o in rec["options"]}
    xs = {x["id"]: x["label"] for x in rec["extras"]}
    lines = ["Question: " + rec["question"]]
    if rec["mode"] == "pick":
        p = ans["pick"]
        lines.append("Pick: " + ("%s · %s" % (byid[p]["letter"], byid[p]["title"]) if p in byid else xs[p]))
        if p in byid and rec.get("recommend"):
            lines.append("Matches the recommendation: " + ("yes" if p == rec["recommend"] else "no"))
    else:
        done = {it["id"]: it for it in ans["items"]}
        for o in rec["options"]:
            it = done.get(o["id"])
            v = it["verdict"] if it else "no verdict"
            n = (" (%s)" % it["note"]) if it and it.get("note") else ""
            lines.append("%s · %s: %s%s" % (o["letter"], o["title"], v, n))
        if ans.get("extra"):
            lines.append("Also: " + xs[ans["extra"]])
    if ans.get("note"):
        lines.append("Note: " + ans["note"])
    if ans.get("decided_at"):
        lines.append("Decided at: " + ans["decided_at"])
    return "\n".join(lines)


def cmd_read(args):
    as_json = "--json" in args
    rest = [a for a in args if a != "--json"]
    src = None
    if "--file" in rest or "--text" in rest:
        flag = "--file" if "--file" in rest else "--text"
        i = rest.index(flag)
        if i + 1 >= len(rest):
            die(flag + " needs a value")
        val = rest.pop(i + 1); rest.pop(i)
        if flag == "--file":
            with open(val, encoding="utf-8") as f:
                src, origin = f.read(), val
        else:
            src, origin = val, "pasted text"
    elif "--stdin" in rest:
        rest.remove("--stdin")
        src, origin = sys.stdin.read(), "stdin"
    if len(rest) != 1:
        die("usage: decision_page.py read PAGE [--file F | --text T | --stdin] [--json]")
    page, rec = locate(rest[0])
    if src is None:
        found = find_answer_file(page, rec)
        if not found:
            print("No answer yet for %s. Ask the user to make their pick on the page, then press "
                  "\"Save answer file\" or \"Copy answer\" and paste it in the chat." % rec["id"])
            sys.exit(2)
        with open(found, encoding="utf-8") as f:
            src, origin = f.read(), found
    try:
        ans = parse_answer(src)
    except ValueError as e:
        die("can't parse the answer from %s: %s" % (origin, e))
    bad = check_answer(ans, rec)
    if bad:
        die("the answer from %s doesn't fit this page: %s" % (origin, "; ".join(bad)))
    if as_json:
        print(json.dumps(ans, ensure_ascii=False, indent=2))
    else:
        print("Answer from " + origin)
        print(describe(ans, rec))


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) >= 2 else 1)
    cmd, args = sys.argv[1], sys.argv[2:]
    {"build": cmd_build, "read": cmd_read, "open": cmd_open}.get(cmd, lambda a: die("unknown command " + cmd))(args)


if __name__ == "__main__":
    main()
