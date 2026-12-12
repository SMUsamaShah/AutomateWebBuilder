#!/usr/bin/env python3
"""Generate .flo serialization schema + block catalog from jadx-decompiled Automate APK. v2

    python3 tools/generate_schema.py <jadx-output-dir> [out-dir]

<jadx-output-dir> is where jadx wrote the APK. It must hold both the Java
sources and the resources, so decompile *without* `--no-res`. Two separate jadx
runs also work: pass the directory that contains them both.

The APK is not in this repo. It is LlamaLab's, so it is not redistributed here.
Get it from a device or from APKMirror, then decompile it yourself. Nothing in
`src/`, `docs/` or the tests needs it — the generated JSON in `src/data/` is
committed, and that is what the library reads.

[out-dir] defaults to `src/data/`, which is what the library loads. Point it
somewhere else to inspect a new release before overwriting the committed files.
"""
import re, os, sys, json
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def find_dir(root, wanted, marker):
    """Locate `wanted` under `root`, wherever jadx happened to put it.

    jadx's layout shifts between versions and between resource-only runs, so
    the directory is searched for rather than assumed. `marker` is a file that
    must be inside it, which tells the real one from a same-named decoy.
    """
    if os.path.isfile(os.path.join(root, wanted, marker)):
        return os.path.join(root, wanted)
    for dirpath, dirnames, _ in os.walk(root):
        dirnames.sort()
        for d in dirnames:
            cand = os.path.join(dirpath, d)
            if d == os.path.basename(wanted) and os.path.isfile(os.path.join(cand, marker)):
                return cand
    sys.exit(
        f"could not find {wanted}/ (containing {marker}) under {root}\n"
        "Decompile the APK with jadx and without --no-res, then pass the output "
        "directory. See docs/INTERNALS.md section 3."
    )


if len(sys.argv) < 2:
    sys.exit(__doc__.strip().splitlines()[2].strip())

ROOT = os.path.abspath(sys.argv[1])
if not os.path.isdir(ROOT):
    sys.exit(f"no such directory: {ROOT}")

SRC = find_dir(ROOT, "sources", "com/llamalab/automate/AutomateApplication.java")
RESV = find_dir(ROOT, "res/values", "public.xml")
RESL = os.path.join(os.path.dirname(RESV), "layout")
if not os.path.isdir(RESL):
    sys.exit(f"no layout/ beside {RESV}")

OUT = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.join(REPO, "src", "data")
os.makedirs(OUT, exist_ok=True)
print(f"sources: {SRC}\nresources: {RESV}\noutput: {OUT}", file=sys.stderr)

# ---------------- resources ----------------
public = {}  # int id -> (type, name)
for m in re.finditer(r'<public type="(\w+)" name="([\w.]+)" id="0x([0-9a-f]+)" />',
                     open(os.path.join(RESV, "public.xml")).read()):
    public[int(m.group(3), 16)] = (m.group(1), m.group(2))

strings = {}
for m in re.finditer(r'<string name="([\w.]+)"[^>]*>(.*?)</string>',
                     open(os.path.join(RESV, "strings.xml")).read(), re.S):
    strings[m.group(1)] = m.group(2)

integers = {}
for m in re.finditer(r'<integer name="([\w.]+)">(0x[0-9a-fA-F]+|\d+)</integer>',
                     open(os.path.join(RESV, "integers.xml")).read()):
    integers[m.group(1)] = int(m.group(2), 0)

def clean_string(s):
    s = s.replace("\\'", "'").replace('\\"', '"').replace("\\n", "\n")
    return re.sub(r"<[^>]+>", "", s)  # strip html tags


def res_string(rid):
    t = public.get(rid)
    if t and t[0] == "string":
        return clean_string(strings.get(t[1], ""))
    return None

def res_integer(rid):
    t = public.get(rid)
    if t and t[0] == "integer":
        return integers.get(t[1])
    return None

def res_name(rid):
    t = public.get(rid)
    return t[1] if t else None


# jadx inlined resource ids as integers in the 1.51 decompile and leaves them
# as `C2541R.string.stmt_delay_title` in the 1.53 one. Accept either: the
# symbolic form is better anyway, since it names the resource outright.
R_REF = re.compile(r"^[\w.$]*R\.(\w+)\.(\w+)$")


def res_value(tok, kind):
    """Resolve an annotation value to a string, an int, or a resource name."""
    if tok is None:
        return None
    tok = tok.strip()
    m = R_REF.match(tok)
    if m:
        rtype, name = m.group(1), m.group(2)
        if kind == "name":
            return name
        if kind == "string":
            return clean_string(strings.get(name, "")) if name in strings else None
        if kind == "integer":
            return integers.get(name)
        return None
    if tok.startswith('"'):
        return tok.strip('"')
    if re.fullmatch(r"-?\d+", tok):
        rid = int(tok)
        return {"name": res_name, "string": res_string, "integer": res_integer}[kind](rid)
    return None


# layout -> ports (side -> kind)
LAYOUT_PORTS = {}
for f in os.listdir(RESL):
    if f.startswith("block_"):
        src = open(os.path.join(RESL, f)).read()
        ports = {}
        for m in re.finditer(r'android:id="@\+?id/(\w+)"[^>]*?style="@style/Widget\.Flowchart\.Connector\.(\w+)\.(\w+)"', src, re.S):
            ports[m.group(1)] = {"side": m.group(2).lower(), "kind": m.group(3)}
        LAYOUT_PORTS[f[:-4]] = ports

# ---------------- constants ----------------
constants = {}
with open(os.path.join(SRC, "com/llamalab/android/system/MoreOsConstants.java")) as f:
    for m in re.finditer(r"public static final int (\w+) = (-?\d+);", f.read()):
        constants[m.group(1)] = int(m.group(2))

def resolve_int(tok):
    tok = tok.strip()
    if re.fullmatch(r"-?\d+", tok):
        return int(tok)
    # jadx writes the reference qualified or bare depending on the imports.
    m = re.fullmatch(r"(?:com\.llamalab\.android\.system\.)?MoreOsConstants\.(\w+)", tok)
    if m:
        return constants[m.group(1)]
    raise ValueError(f"cannot resolve {tok}")

# ---------------- registry ----------------
# Obfuscated names are not stable across releases. Between 1.51 and 1.53 the
# registry moved from Q3.g to R3.g, expressions from K3 to L3, values from I3
# to J3, and jadx renumbered its own synthetic names (K3.C1036d -> L3.C1039d)
# on top of that. Nothing below hardcodes those letters: the registry is found
# by what it contains, and everything keyed off it is keyed by wire type id,
# which cannot drift because it is what the file format stores.

def find_registry():
    """The class holding the type-id table."""
    for dirpath, dirnames, files in os.walk(SRC):
        dirnames.sort()
        for f in sorted(files):
            if not f.endswith(".java"):
                continue
            path = os.path.join(dirpath, f)
            with open(path, errors="replace") as fh:
                text = fh.read()
            if all(s in text for s in ("Delay.class", "Interact.class", "FlowBeginning.class")):
                return path, text
    sys.exit(f"could not find the type registry under {SRC}")


REG_PATH, reg_src = find_registry()
print(f"registry: {os.path.relpath(REG_PATH, SRC)}", file=sys.stderr)

# Simple name -> fully qualified, from the registry's own imports. jadx writes
# the entries unqualified, so without this every class is ambiguous.
imports = {}
for m in re.finditer(r"^import ([\w.$]+);", reg_src, re.M):
    imports[m.group(1).rsplit(".", 1)[1]] = m.group(1)
reg_pkg = (re.search(r"^package ([\w.]+);", reg_src, re.M) or [None, ""])[1]


def resolve_cls(tok):
    """`Delay` -> `com.llamalab.automate.stmt.Delay`, `J3.l` -> `J3.l`."""
    tok = tok.strip()
    head, _, rest = tok.partition(".")
    if head in imports:
        return imports[head] + ("." + rest if rest else "")
    if "." in tok:
        return tok  # already qualified, or an unimported package like J3.l
    return f"{reg_pkg}.{tok}" if reg_pkg else tok


# The initializer runs to the end of a very long single statement.
init = re.search(r"new (?:[\w.]+\.)?g\((new [ac]\(1?\d\d.*?)\);\n", reg_src, re.S)
if not init:
    sys.exit(f"could not read the type table out of {REG_PATH}")
init = init.group(1)

# Both jadx emission styles: qualified (`new Q3.g.a(`) and bare (`new a(`).
Q = r"(?:[\w.]+\.g\.)?"
registry = {}
for m in re.finditer(rf"new {Q}a\(([^,]+), ([\w.$]+)\.class\)", init):
    registry[resolve_int(m.group(1))] = {"kind": "struct", "cls": resolve_cls(m.group(2))}
for m in re.finditer(rf"new {Q}b\(([^,]+), ([\w.$\[\]]+)\.class\)", init):
    registry[resolve_int(m.group(1))] = {"kind": "objarray", "cls": resolve_cls(m.group(2))}
for m in re.finditer(rf"new {Q}c\(([^,]+), ([\w.$]+)\.f\d+\w*\)", init):
    registry[resolve_int(m.group(1))] = {"kind": "singleton", "cls": resolve_cls(m.group(2))}

# Scalars are registered by no-argument inner classes, so they carry their id
# in a super() call rather than in the table. Read those directly: assuming
# them would be assuming the wire layout.
PRIMS = {}
for m in re.finditer(r"super\((\d+), ([\w.$\[\]]+)\.class\)", reg_src):
    tid, cls = int(m.group(1)), m.group(2)
    if cls.startswith(("boolean", "byte", "char", "double", "float", "int", "long", "short")):
        PRIMS[tid] = cls
    elif cls in ("Boolean", "Byte", "Character", "Double", "Float", "Integer", "Long", "Short", "String"):
        PRIMS[tid] = "java.lang." + cls
for want in (1, 16, 25):
    if want not in PRIMS:
        sys.exit(f"no scalar registered at type id {want} — the registry parse is wrong")
# The bignum scalar sits one id below its own array, which the table does name.
for tid, ent in list(registry.items()):
    if ent["kind"] == "objarray" and not ent["cls"].startswith("java."):
        PRIMS.setdefault(tid - 1, ent["cls"])
for pid, pcls in sorted(PRIMS.items()):
    registry.setdefault(pid, {"kind": "prim", "cls": pcls})

# The annotation package carrying titles, icons and connector ids. Renamed too
# (E3 -> F3 between 1.51 and 1.53), so read it off a block that has to have one.
_delay_src = open(os.path.join(SRC, "com/llamalab/automate/stmt/Delay.java"), errors="replace").read()
_ann = re.search(r'@(\w+)\.f\("[\w./-]+\.html"\)', _delay_src)
if not _ann:
    sys.exit("could not find the annotation package on stmt/Delay.java")
ANN = _ann.group(1)
print(f"annotations: @{ANN}.*", file=sys.stderr)

# These four are referenced below by name but obfuscated, so bind them to
# whatever this APK calls the class registered at their (stable) type id.
UNSTABLE = {
    133: "K3.F",  # dictionary literal
    1275: "com.llamalab.automate.stmt.RunnableC1535o0",
    1360: "com.llamalab.automate.stmt.N",
    1419: "com.llamalab.automate.stmt.X",
}


# ---------------- format version ----------------
# The version the app itself accepts, read from its flow reader rather than
# guessed from the highest gate in the schema. Those are not the same number:
# 1.53.1 accepts v114 but its newest field gate is v113, so inferring from the
# gates would have set this one too low and refused files the app writes.
FLO_MAGIC = str(0x4C41466C)  # "LAFl", as jadx renders the int literal


def find_format_version():
    for dirpath, dirnames, files in os.walk(SRC):
        dirnames.sort()
        for f in sorted(files):
            if not f.endswith(".java"):
                continue
            with open(os.path.join(dirpath, f), errors="replace") as fh:
                text = fh.read()
            if FLO_MAGIC not in text:
                continue
            m = re.search(r"\.n\((\d+)\)", text)
            if m:
                return int(m.group(1))
    sys.exit("could not find the accepted format version (the .n(N) call in the flow reader)")


def find_app_version():
    manifest = os.path.join(os.path.dirname(os.path.dirname(RESV)), "AndroidManifest.xml")
    if os.path.isfile(manifest):
        m = re.search(r'versionName="([^"]+)"', open(manifest, errors="replace").read())
        if m:
            return m.group(1)
    return None


FORMAT_VERSION = find_format_version()
APP_VERSION = find_app_version()
print(f"format version: v{FORMAT_VERSION} (Automate {APP_VERSION or 'unknown'})", file=sys.stderr)

# ---------------- scope-aware java parsing ----------------
class Scope:
    def __init__(self, name, start, end, header):
        self.name = name
        self.start = start
        self.end = end
        self.header = header
        self.children = []

def parse_scopes(src):
    """Return list of top-level class scopes with nested children (by brace matching)."""
    scopes = []
    stack = []
    for m in re.finditer(r"(?:public |protected |private |static |final |abstract )*(?:class|interface|enum) (\w+)[^{;]*\{|\{|\}", src):
        tok = m.group(0)
        if tok.endswith("{") and m.group(1):
            sc = Scope(m.group(1), m.start(), None, tok)
            if stack and isinstance(stack[-1], Scope):
                stack[-1].children.append(sc)
            elif not stack:
                scopes.append(sc)
            stack.append(sc)
        elif tok == "{":
            stack.append("{")
        else:
            if stack:
                top = stack.pop()
                if isinstance(top, Scope):
                    top.end = m.end()
    return scopes

def scope_source(src, scope, exclude_children=True):
    """Source text of scope with child class bodies removed."""
    text = src[scope.start:scope.end]
    if exclude_children:
        pieces = []
        pos = 0
        for ch in scope.children:
            s = ch.start - scope.start
            e = (ch.end or scope.end) - scope.start
            pieces.append(text[pos:s])
            pos = e
        pieces.append(text[pos:])
        text = "\n".join(pieces)
    return text

JAVA_LANG = {
    "Boolean", "Byte", "Character", "CharSequence", "Class", "Double", "Float",
    "Integer", "Long", "Number", "Object", "Short", "String", "StringBuilder",
    "Throwable",
}


def qualify_type(name, raw):
    if not name:
        return name
    # java.lang is imported implicitly, so it is never in the import list.
    if name.split("<")[0].strip() in JAVA_LANG:
        return "java.lang." + name.split("<")[0].strip()
    """Qualify a type name the way the declaring file's imports do.

    jadx writes `extends IntermittentAction` where an older build wrote the
    package too. Left bare, the superclass walk stops at the first hop and
    every inherited field is lost.
    """
    name = name.split("<")[0].strip()
    head = name.split(".")[0]
    m = re.search(rf"^import ([\w.$]*\.{re.escape(head)});", raw, re.M)
    if m:
        return m.group(1) + name[len(head):]
    if "." in name:
        return name
    pkg = re.search(r"^package ([\w.]+);", raw, re.M)
    return f"{pkg.group(1)}.{name}" if pkg else name


class JavaClass:
    def __init__(self, fqcn, path, inner=None):
        self.fqcn = fqcn
        self.path = path
        raw = open(path).read()
        scopes = parse_scopes(raw)
        target = scopes[0] if scopes else None
        if inner:
            # walk to inner class (dot-separated)
            for part in inner.split("."):
                nxt = None
                for ch in (target.children if target else []):
                    if ch.name == part or ch.name.endswith(part):
                        nxt = ch
                        break
                target = nxt
                if target is None:
                    break
        self.src = scope_source(raw, target) if target else raw
        self.raw = raw
        self.extends = None
        m = re.search(r"(?:class|interface) \w+(?:<[^>]*>)? extends ([\w.$]+)", self.src)
        if m:
            self.extends = qualify_type(m.group(1), raw)
        self.annotations = {}
        # class-level annotations appear before class decl in raw (may precede scope start)
        head = raw[: raw.find("class ")] if not inner else self.src[:200]
        for am in re.finditer(rf"@{ANN}\.(\w)\((\d+|\"[^\"]*\"|[\w.$]*R\.\w+\.\w+)\)", raw[:raw.index("public") + 100] if False else raw.split("class " + (inner or fqcn.split(".")[-1]))[0]):
            self.annotations[am.group(1)] = am.group(2)
        # fields with optional connector annotation
        self.fields = OrderedDict()
        self.field_conn = {}
        for fm in re.finditer(rf"(?:@{ANN}\.d\((\d+|[\w.$]*R\.\w+\.\w+)\)\s+)?public (?:final )?([\w.$\[\]<>]+) (\w+)(?: = [^;]+)?;", self.src):
            self.fields[fm.group(3)] = fm.group(2)
            if fm.group(1):
                self.field_conn[fm.group(3)] = fm.group(1)

    def method_body(self, name, nargs=None):
        lines = self.src.split("\n")
        for i, ln in enumerate(lines):
            m = re.search(rf"(?:public|protected|private)?\s*(?:static )?(?:final )?(?:void|[\w.$\[\]<>]+) {re.escape(name)}\((.*?)\)", ln)
            if m and "{" in ln:
                args = [a.strip() for a in m.group(1).split(",") if a.strip()]
                if nargs is not None and len(args) != nargs:
                    continue
                depth = ln.count("{") - ln.count("}")
                body, j = [], i + 1
                while j < len(lines) and depth > 0:
                    depth += lines[j].count("{") - lines[j].count("}")
                    if depth > 0 or lines[j].strip() != "}":
                        body.append(lines[j].strip())
                    j += 1
                # jadx gives up on some large methods and emits a stub. The
                # body then says nothing about the wire layout, so parsing it
                # would invent one. Refuse, and let the manual spec take over.
                if any("Method not decompiled" in b for b in body):
                    raise ParseFail(f"jadx could not decompile {name}()")
                # Its own notes, though, are just comments in the way.
                body = [
                    b for b in body
                    if not b.startswith(("/*", "*", "//")) and not b.endswith("*/")
                ]
                return body, args
        return None, None

CLASS_CACHE = {}
def load_class(fqcn):
    if fqcn in CLASS_CACHE:
        return CLASS_CACHE[fqcn]
    parts = fqcn.split(".")
    jc = None
    for i in range(len(parts), 0, -1):
        p = os.path.join(SRC, *parts[:i]) + ".java"
        if os.path.exists(p):
            inner = ".".join(parts[i:]) or None
            jc = JavaClass(fqcn, p, inner)
            break
    CLASS_CACHE[fqcn] = jc
    return jc

# ---------------- op builder ----------------
READ_OPS = {
    "b()": "svar64", "a()": "svar32", "d()": "uvar32",
    "readUTF()": "utf", "i()": "utf_null", "m()": "utf_null",
    "readDouble()": "f64", "readFloat()": "f32",
    "readInt()": "i32", "readLong()": "i64", "readShort()": "i16",
    "readBoolean()": "u8", "readUnsignedByte()": "u8", "readByte()": "u8",
}

class ParseFail(Exception):
    pass

DECL_RE = re.compile(r"^(?:boolean|int|long|float|double|short|byte|char|java\.lang\.\w+|[\w.$\[\]<>]+) \w+;$")

_discovered = {}


def _anchor_type(fqcn, field, what):
    """Read an obfuscated name off a class that must declare it."""
    jc = load_class(fqcn)
    t = jc.fields.get(field) if jc else None
    if not t:
        sys.exit(f"could not read {what}: {fqcn}.{field} is not there")
    return resolve_fq(t, jc)


def STMT_REF():
    """Interface a statement's successor fields are typed as (1.51: InterfaceC1482k2)."""
    if "stmt_ref" not in _discovered:
        _discovered["stmt_ref"] = _anchor_type(
            "com.llamalab.automate.stmt.Action", "onComplete", "the statement-reference interface"
        )
        print(f"statement refs: {_discovered['stmt_ref']}", file=sys.stderr)
    return _discovered["stmt_ref"]


def VARARGS_BASE():
    """The class that declares the variadic read (1.51: K3.a0, 1.53: L3.a0).

    Not the nearest named superclass: 1.53 has an intermediate
    (expr.func.VariadicFunction) that declares nothing. The check downstream
    asks whether a class inherits the variadic read, so this has to name the
    class the read is actually on.
    """
    if "varargs" not in _discovered:
        # Start above Max: 1.53 has Max declaring its own copy of the read, so
        # Max is not the class the other variadic functions share.
        anchor = load_class("com.llamalab.automate.expr.func.Max")
        if anchor is None:
            sys.exit("no source for expr/func/Max.java")
        cur = anchor.extends
        while cur:
            jc = load_class(cur)
            if jc is None:
                break
            body, args = jc.method_body(READ_NAME(), nargs=1)
            if body is not None:
                cvar = args[0].split()[-1]
                joined = " ".join(l for l in body if l)
                if re.fullmatch(rf"(?:this\.)?[bc]\({cvar}\);", joined):
                    _discovered["varargs"] = cur
                    print(f"variadic base: {cur}", file=sys.stderr)
                    break
            cur = jc.extends
        else:
            sys.exit("could not find the variadic base class from expr/func/Max.java")
        if "varargs" not in _discovered:
            sys.exit("could not find the variadic base class from expr/func/Max.java")
    return _discovered["varargs"]


def resolve_fq(name, jc):
    return qualify_type(name, jc.raw)


def find_decoder():
    """The stream class a read method takes (1.51: Q3.c, 1.53: R3.c)."""
    for dirpath, dirnames, files in os.walk(SRC):
        dirnames.sort()
        for f in sorted(files):
            if not f.endswith(".java"):
                continue
            path = os.path.join(dirpath, f)
            with open(path, errors="replace") as fh:
                text = fh.read()
            if "InvalidVersionException" in text and "readUnsignedShort" in text:
                pkg = re.search(r"^package ([\w.]+);", text, re.M)
                name = os.path.splitext(f)[0]
                return f"{pkg.group(1)}.{name}" if pkg else name
    sys.exit("could not find the decoder class (the one that throws InvalidVersionException)")


def READ_NAME():
    """Name of the method that reads a statement's fields (1.51: z0, 1.53: o0).

    Obfuscated, so it is found by shape: the one method taking the decoder.
    Every statement overrides the same interface method, so one lookup does.
    """
    if "read" not in _discovered:
        decoder = find_decoder()
        jc = load_class("com.llamalab.automate.stmt.AbstractStatement")
        if jc is None:
            sys.exit("no source for stmt/AbstractStatement.java")
        found = None
        for m in re.finditer(r"public (?:final )?void (\w+)\(([\w.$]+) \w+\) \{", jc.src):
            if qualify_type(m.group(2), jc.raw) == decoder:
                found = m.group(1)
                break
        if not found:
            sys.exit(f"no method on AbstractStatement takes {decoder}")
        _discovered["read"] = found
        print(f"decoder: {decoder}, read method: {found}()", file=sys.stderr)
    return _discovered["read"]


def VERSION_FIELD():
    """Field on the decoder holding the file's format version (1.51: f6067x0).

    Read off the method that validates the version: it stores the value it just
    read, then throws if it is too new.
    """
    if "vfield" not in _discovered:
        decoder = find_decoder()
        path = os.path.join(SRC, *decoder.split(".")) + ".java"
        text = open(path, errors="replace").read()
        m = re.search(r"readUnsignedShort\(\);\s*this\.(\w+) = ", text)
        if not m:
            sys.exit(f"could not find the version field on {decoder}")
        _discovered["vfield"] = m.group(1)
        print(f"version field: {decoder}.{m.group(1)}", file=sys.stderr)
    return _discovered["vfield"]


def helper_reads_one_object(cls_token, method, jc):
    """True when `cls_token.method(stream)` consumes exactly one object.

    Anything else — two reads, a primitive read, no read at all — would shift
    every later field, so an unrecognised helper is a parse failure rather than
    a guess.
    """
    fq = qualify_type(cls_token, jc.raw)
    helper = load_class(fq)
    if helper is None:
        return False
    body, args = helper.method_body(method, nargs=1)
    if body is None or not args:
        return False
    var = args[0].split()[-1]
    reads = re.findall(rf"{re.escape(var)}\.(\w+)\(", " ".join(body))
    return reads.count("readObject") == 1 and all(
        r == "readObject" or not r.endswith(("Int", "Byte", "Short", "Long", "UTF", "Object"))
        for r in reads
    )


def build_ops(fqcn, body, cvar, jc, depth=0, valias=None, derived=None):
    if depth > 12:
        raise ParseFail("recursion")
    derived = derived or fqcn
    valias = set(valias or ())
    ops = []
    has_transform = False
    lines = [l for l in body if l]
    # Normalize decompiler's `this` aliasing: `Foo bar = this;` (or bare `bar = this;`)
    # followed by `bar.field = ...`. Rewrite alias uses to `this.` and drop the alias lines.
    aliases = set()
    for ln in lines:
        am = re.fullmatch(r"(?:[\w.$]+ )?(\w+) = this;", ln)
        if am:
            aliases.add(am.group(1))
    for alias in aliases:
        lines = [re.sub(rf"\b{alias}\.", "this.", l) for l in lines]
    if aliases:
        lines = [l for l in lines
                 if not re.fullmatch(r"(?:[\w.$]+ )?(\w+) = this;", l)
                 or re.fullmatch(r"(?:[\w.$]+ )?(\w+) = this;", l).group(1) not in aliases]
    locals_read = {}
    i = 0
    ceiling = None  # max version constraint after a min-gate block ended with return

    def push(op):
        if ceiling is not None:
            op["max"] = min(op.get("max", 10 ** 9), ceiling)
        ops.append(op)

    def vgate(expr):
        """Match version comparison expr, return (kind,N) or None."""
        for va in list(valias) + [f"{cvar}.{VERSION_FIELD()}"]:
            m = re.fullmatch(rf"(\d+) <= {re.escape(va)}", expr)
            if m:
                return ("min", int(m.group(1)))
            m = re.fullmatch(rf"(\d+) > {re.escape(va)}(?: && .*)?", expr)
            if m:
                return ("max", int(m.group(1)) - 1)
        return None

    while i < len(lines):
        ln = lines[i]
        if DECL_RE.fullmatch(ln) and cvar not in ln:
            i += 1
            continue
        # version alias
        m = re.fullmatch(rf"int (\w+) = {cvar}\.{VERSION_FIELD()};", ln)
        if m:
            valias.add(m.group(1))
            i += 1
            continue
        if re.fullmatch(rf"super\.{READ_NAME()}\({cvar}\);", ln):
            sops, st = spec_for(jc.extends, derived)
            has_transform |= st
            [push(dict(o)) for o in sops]
            i += 1
            continue
        m = re.fullmatch(rf"(?:this\.)?(\w+)\({cvar}(?:, ([\w.]+|\d+))?\);", ln)
        if m and m.group(1) not in ("f", "readFully"):
            hname, harg = m.group(1), m.group(2)
            # Virtual dispatch: resolve the override starting from the most-derived
            # class, not from the class whose body we are currently inlining.
            cur = load_class(derived) or jc
            hb = None
            while cur is not None:
                hb, hargs = cur.method_body(hname, nargs=2 if harg else 1)
                if hb is not None:
                    break
                cur = load_class(cur.extends) if cur.extends else None
            if hb is None:
                raise ParseFail(f"helper {hname} not found")
            hcvar = hargs[0].split()[-1]
            hbody = hb
            if harg is not None:
                pname = hargs[1].split()[-1]
                val = str(resolve_int(harg))
                hbody = [re.sub(rf"\b{pname}\b", val, l) for l in hb]
            hops, ht = build_ops(cur.fqcn, hbody, hcvar, cur, depth=depth + 1, derived=derived)
            has_transform |= ht
            [push(_o) for _o in hops]
            i += 1
            continue
        # if gates
        m = re.fullmatch(r"if \((.*?)\) \{", ln)
        if m:
            g = vgate(m.group(1))
            if g:
                # gather branch chain: [(lo,hi,block), ...]
                lo1, hi1 = (g[1], 10**9) if g[0] == "min" else (0, g[1])
                block, i2 = collect_block(lines, i)
                branches = [(lo1, hi1, block)]
                # accumulated "not any previous branch" constraint
                acc_lo, acc_hi = 0, 10**9
                def inv(lo, hi):
                    # inverse of [lo,hi] within [0,inf): only valid for half-bounded ranges
                    if lo > 0 and hi >= 10**9:
                        return (0, lo - 1)
                    if lo <= 0 and hi < 10**9:
                        return (hi + 1, 10**9)
                    return (0, 10**9)
                acc_lo, acc_hi = inv(lo1, hi1)
                while i2 < len(lines) and lines[i2].startswith("} else"):
                    em = re.fullmatch(r"\} else if \((.*?)\) \{", lines[i2])
                    if em:
                        g2 = vgate(em.group(1))
                        blk, i2 = collect_block(lines, i2)
                        if g2:
                            l2, h2 = (g2[1], 10**9) if g2[0] == "min" else (0, g2[1])
                            branches.append((max(acc_lo, l2), min(acc_hi, h2), blk))
                            nl, nh = inv(l2, h2)
                            acc_lo, acc_hi = max(acc_lo, nl), min(acc_hi, nh)
                        else:
                            if any(cvar in b for b in blk):
                                raise ParseFail(lines[i2 - 1] if i2 else ln)
                            has_transform = True
                    elif lines[i2] == "} else {":
                        blk, i2 = collect_block(lines, i2)
                        branches.append((acc_lo, acc_hi, blk))
                    else:
                        i2 += 1
                had_return = False
                ret_lo, ret_hi = None, None
                for blo, bhi, blk in branches:
                    if blk and blk[-1] == "return;":
                        blk = blk[:-1]
                        # after the whole if-chain, execution continues only when NOT in this branch
                        rl, rh = inv(blo, bhi)
                        ret_lo = rl if ret_lo is None else max(ret_lo, rl)
                        ret_hi = rh if ret_hi is None else min(ret_hi, rh)
                        had_return = True
                    gops, gt = build_ops(fqcn, blk, cvar, jc, depth + 1, valias, derived)
                    has_transform |= gt
                    for op in gops:
                        if blo > 0:
                            op["min"] = max(op.get("min", 0), blo)
                        if bhi < 10**9:
                            op["max"] = min(op.get("max", 10**9), bhi)
                        push(op)
                        if op.get("_local"):
                            locals_read[op["_local"]] = len(ops) - 1
                if had_return:
                    if ret_hi is not None and ret_hi < 10**9:
                        ceiling = ret_hi if ceiling is None else min(ceiling, ret_hi)
                    if ret_lo is not None and ret_lo > 0:
                        rest, rt = build_ops(fqcn, lines[i2:], cvar, jc, depth + 1, valias, derived)
                        has_transform |= rt
                        for op in rest:
                            op["min"] = max(op.get("min", 0), ret_lo)
                            push(op)
                        return ops, has_transform
                i = i2
                continue
            # instanceof / transform-only condition blocks without stream reads inside
            block, i2 = collect_block(lines, i)
            allb = block[:]
            while i2 < len(lines) and lines[i2].startswith("} else"):
                if lines[i2].rstrip().endswith("{"):
                    b2, i2 = collect_block(lines, i2)
                    allb += b2
                else:
                    i2 += 1
            if any(cvar in b for b in allb):
                raise ParseFail(ln)
            has_transform = True
            i = i2
            continue
        # ternary gated reads
        m = re.fullmatch(rf"this\.(\w+) = (\d+) <= {cvar}\.{VERSION_FIELD()} \? (?:\([\w.$\[\]]+\) )?{cvar}\.(readObject\(\)|\w+\(\)) : (.*);", ln)
        if m and (m.group(3) == "readObject()" or m.group(3) in READ_OPS):
            op = {"f": m.group(1), "op": "obj" if m.group(3) == "readObject()" else READ_OPS[m.group(3)], "min": int(m.group(2))}
            push(op)
            # legacy alternative reads from stream?
            if cvar in m.group(4):
                am = re.search(rf"{cvar}\.(\w+\(\))", m.group(4))
                if am and am.group(1) in READ_OPS:
                    push({"f": m.group(1), "op": READ_OPS[am.group(1)], "max": int(m.group(2)) - 1})
                else:
                    raise ParseFail(ln)
            has_transform = True
            i += 1
            continue
        # ConversionType.readObject(cVar)
        m = re.fullmatch(rf"this\.(\w+) = (?:com\.llamalab\.automate\.expr\.)?ConversionType\.readObject\({cvar}\);", ln)
        if m:
            push({"f": m.group(1), "op": "convtype"})
            i += 1
            continue
        m = re.fullmatch(rf"[\w.$\[\]<>]+ (\w+) = (?:com\.llamalab\.automate\.expr\.)?ConversionType\.readObject\({cvar}\);", ln)
        if m:
            push({"f": None, "op": "convtype", "_local": m.group(1)})
            locals_read[m.group(1)] = len(ops) - 1
            has_transform = True
            i += 1
            continue
        # A static helper that reads for us (the icon-uri one: stmt.M in 1.51,
        # stmt.N in 1.53). Its own body says how many bytes that costs, so it
        # is checked rather than assumed.
        m = re.fullmatch(rf"this\.(\w+) = ([\w.$]+)\.(\w+)\({cvar}\);", ln)
        if m and helper_reads_one_object(m.group(2), m.group(3), jc):
            push({"f": m.group(1), "op": "obj"})
            has_transform = True
            i += 1
            continue
        # reads
        m = re.fullmatch(rf"this\.(\w+) = (?:\(([\w.$\[\]]+)\) )?{cvar}\.readObject\(\);", ln)
        if m:
            push({"f": m.group(1), "op": "obj", "cast": qualify_type(m.group(2), jc.raw)})
            i += 1
            continue
        m = re.fullmatch(rf"this\.(\w+) = (?:\([\w.$\[\]]+\) )?{cvar}\.(\w+\(\));", ln)
        if m and m.group(2) in READ_OPS:
            push({"f": m.group(1), "op": READ_OPS[m.group(2)]})
            i += 1
            continue
        m = re.fullmatch(rf"this\.(\w+) = (?:\(([\w.$\[\]]+)\) )?{cvar}\.g\([^)]*\);", ln)
        if m:
            push({"f": m.group(1), "op": "objarray", "cast": qualify_type(m.group(2), jc.raw)})
            i += 1
            continue
        m = re.fullmatch(rf"this\.(\w+) = (?:\([\w.$\[\]]+\) )?{cvar}\.h\([^)]*\);", ln)
        if m:
            push({"f": m.group(1), "op": "parcel"})
            i += 1
            continue
        m = re.fullmatch(rf"{cvar}\.l\(this\.(\w+), [^)]*\);", ln)
        if m:
            push({"f": m.group(1), "op": "parcel"})
            i += 1
            continue
        m = re.fullmatch(rf"{cvar}\.(\w+\(\));", ln)
        if m and m.group(1) in READ_OPS:
            push({"f": None, "op": READ_OPS[m.group(1)]})
            i += 1
            continue
        m = re.fullmatch(rf"[\w.$\[\]<>]+ (\w+) = (?:\(([\w.$\[\]]+)\) )?{cvar}\.readObject\(\);", ln)
        if m:
            push({"f": None, "op": "obj", "cast": qualify_type(m.group(2), jc.raw), "_local": m.group(1)})
            locals_read[m.group(1)] = len(ops) - 1
            has_transform = True
            i += 1
            continue
        # bare (pre-declared) local read: `foo = (Cast) cVar.readObject();`
        m = re.fullmatch(rf"(\w+) = (?:\(([\w.$\[\]]+)\) )?{cvar}\.readObject\(\);", ln)
        if m and m.group(1) != "this":
            push({"f": None, "op": "obj", "cast": qualify_type(m.group(2), jc.raw), "_local": m.group(1)})
            locals_read[m.group(1)] = len(ops) - 1
            has_transform = True
            i += 1
            continue
        # a local built from a read nested in a call chain, e.g.
        # `build = C1827a.h.a((char) cVar.readShort()).build();` — the legacy
        # half of a gated pair. Only when the line reads exactly once.
        m = re.fullmatch(rf"(\w+) = .*{cvar}\.(\w+)\(\).*;", ln)
        if (
            m
            and m.group(1) != "this"
            and ln.count(f"{cvar}.") == 1
            and f"{m.group(2)}()" in READ_OPS
        ):
            push({"f": None, "op": READ_OPS[f"{m.group(2)}()"], "_local": m.group(1)})
            locals_read[m.group(1)] = len(ops) - 1
            has_transform = True
            i += 1
            continue
        # the same for a primitive: `i8 = cVar.readInt();`
        m = re.fullmatch(rf"(\w+) = (?:\([\w.$\[\]]+\) )?{cvar}\.(\w+\(\));", ln)
        if m and m.group(1) != "this" and m.group(2) in READ_OPS:
            push({"f": None, "op": READ_OPS[m.group(2)], "_local": m.group(1)})
            locals_read[m.group(1)] = len(ops) - 1
            has_transform = True
            i += 1
            continue
        m = re.fullmatch(r"this\.(\w+) = (\w+);", ln)
        if m and m.group(2) in locals_read:
            idx = locals_read[m.group(2)]
            if ops[idx]["f"] is None:
                ops[idx]["f"] = m.group(1)
            i += 1
            continue
        if is_ignorable(ln, cvar):
            has_transform = True
            i += 1
            continue
        raise ParseFail(ln)
    # Reads whose value the app discards (or keeps only in a local) still occupy
    # bytes on the wire. Give them synthetic names so a round-trip preserves
    # them — but only once the whole method is parsed. Naming inside a branch
    # runs before the `this.field = local;` that would have named the slot
    # properly, and restarts the numbering, so two slots end up called _anon0.
    if depth == 0:
        for n, op in enumerate(ops):
            if op.get("f") is None:
                op["f"] = f"_anon{n}"
        for op in ops:
            op.pop("_local", None)
    return ops, has_transform

def collect_block(lines, i):
    """lines[i] opens a block. Returns (body, next_index). next_index points at the
    line AFTER the closing '}' — or AT the '} else...' line if the block ends with one."""
    depth = 1
    block = []
    j = i + 1
    while j < len(lines):
        ln = lines[j]
        if depth == 1 and ln.startswith("}"):
            if ln == "}":
                return block, j + 1
            if ln.startswith("} else"):
                return block, j
            # '}' followed by something unusual: treat as close, keep rest
            return block, j + 1
        depth += ln.count("{") - ln.count("}")
        if depth <= 0:
            # closing brace merged in this line (shouldn't happen with jadx style)
            return block, j + 1
        block.append(ln)
        j += 1
    return block, j

IGNORABLE = [
    re.compile(r"^this\.\w+ = (?!.*readObject|.*read)"),
    re.compile(r"^\} else if \(.*\) \{$"),
    re.compile(r"^\} else \{$"),
    re.compile(r"^[\w.$\[\]<>]+ \w+ = (?!.*read)"),
    re.compile(r"^\w+ = (?!.*read)"),  # pre-declared local given a default
    re.compile(r"^java\.util\.regex\.Pattern pattern"),
    re.compile(r"^return;$"),
    re.compile(r"^\}$"),
]
def is_ignorable(ln, cvar):
    if cvar in ln:
        return False
    for rex in IGNORABLE:
        if rex.match(ln):
            return True
    return False

# variadic base detection
def extends_chain(fqcn):
    chain = []
    cur = load_class(fqcn)
    while cur is not None:
        chain.append(cur.fqcn)
        cur = load_class(cur.extends) if cur.extends else None
    return chain

SPEC_CACHE = {}


def check_read_windows(ops):
    """Reject decompiler output that reads one field twice at the same version.

    jadx can duplicate a shared tail into a legacy branch without reconstructing
    its jump. The Java still looks parseable, but its two tails overlap. Refuse
    that extraction so an existing, superclass-checked manual spec can be used;
    without a spec the type remains unresolved instead of corrupting files.
    """
    windows = {}
    for op in ops:
        field = op.get("f")
        if not field:
            continue
        lo, hi = op.get("min", 0), op.get("max", 10**9)
        if lo > hi:
            continue  # an impossible historical branch occupies no wire slot
        for previous_lo, previous_hi in windows.get(field, []):
            if lo <= previous_hi and previous_lo <= hi:
                raise ParseFail(f"overlapping reads of {field} at version {max(lo, previous_lo)}")
        windows.setdefault(field, []).append((lo, hi))


def spec_for(fqcn, derived=None):
    derived = derived or fqcn
    key = (fqcn, derived)
    if key in SPEC_CACHE:
        r = SPEC_CACHE[key]
        if isinstance(r, ParseFail):
            raise r
        return r
    jc = load_class(fqcn)
    if jc is None:
        e = ParseFail(f"no source for {fqcn}")
        SPEC_CACHE[key] = e
        raise e
    body, args = jc.method_body(READ_NAME(), nargs=1)
    if body is None:
        if jc.extends:
            try:
                r = spec_for(jc.extends, derived)
                SPEC_CACHE[key] = r
                return r
            except ParseFail as e:
                SPEC_CACHE[key] = e
                raise
        e = ParseFail(f"no {READ_NAME()}() anywhere for {fqcn}")
        SPEC_CACHE[key] = e
        raise e
    cvar = args[0].split()[-1]
    # a0-variadic z0 = b(cVar) / c(cVar)
    joined = " ".join(l for l in body if l)
    if VARARGS_BASE() in extends_chain(fqcn):
        if re.fullmatch(rf"(?:this\.)?b\({cvar}\);", joined):
            r = ([{"f": "args", "op": "varargs", "legacy2": 47}], False)
            SPEC_CACHE[key] = r
            return r
        if re.fullmatch(rf"(?:this\.)?c\({cvar}\);", joined):
            r = ([{"f": "args", "op": "varargs"}], False)
            SPEC_CACHE[key] = r
            return r
    try:
        r = build_ops(fqcn, body, cvar, jc, derived=derived)
        check_read_windows(r[0])
        SPEC_CACHE[key] = r
        return r
    except ParseFail as e:
        SPEC_CACHE[key] = e
        raise

# ---------------- manual specs ----------------
S = lambda **kw: kw
MANUAL_SPECS = {
    # K3.F: dictionary-literal expr: count + (key expr, value expr, convtype)*
    "K3.F": [{"f": "pairs", "op": "kvpairs"}],
    # UrlDecode (K3.U ternary base): modern >=109: 3 objs; legacy: obj + obj->Z
    "com.llamalab.automate.expr.func.UrlDecode": [
        {"f": "f4643X", "op": "obj"},
        {"f": "f4644Y", "op": "obj", "min": 109},
        {"f": "f4645Z", "op": "obj", "min": 109},
        {"f": "f4645Z", "op": "obj", "max": 108},
    ],
    # These three carry an Android Parcel we cannot model as fields, so their
    # layout is hand-written in the codec. They do NOT share a base class, and
    # getting that wrong shifts every later object by one:
    #   PlugInCondition  extends StatefulIntermittentDecision  (2 ports + continuity)
    #   PlugInEvent      extends Action                        (1 port)
    #   PlugInSetting    extends IntermittentAction            (1 port + continuity)
    "com.llamalab.automate.stmt.PlugInCondition": "PLUGIN_DECISION",
    "com.llamalab.automate.stmt.PlugInEvent": "PLUGIN_ACTION",
    "com.llamalab.automate.stmt.PlugInSetting": "PLUGIN_ACTION_CONTINUITY",
    "com.llamalab.automate.stmt.Interact": [
        {"op": "super", "cls": "com.llamalab.automate.stmt.IntermittentDecision", "gate": 59},
        {"f": "action", "op": "obj"},
        {"f": "argX", "op": "obj"},
        {"f": "argY", "op": "obj", "min": 94},
        {"f": "packageName", "op": "obj", "min": 75},
        {"f": "displayId", "op": "obj", "min": 105},
        {"f": "schema", "op": "obj", "min": 105},
        {"f": "xpath", "op": "obj", "min": 90},
        {"f": "_legacy1", "op": "obj", "max": 89},
        {"f": "_legacy2", "op": "obj", "max": 89},
        {"f": "_legacy3", "op": "obj", "max": 89},
    ],
    "com.llamalab.automate.stmt.NotificationShow": [
        {"op": "super", "cls": "com.llamalab.automate.stmt.Decision", "gate": 68},
        {"f": "continuity", "op": "obj"},
        {"f": "title", "op": "obj"},
        {"f": "message", "op": "obj"},
        {"f": "shortCriticalText", "op": "obj", "min": 110},
        {"f": "pictureUri", "op": "obj", "min": 79},
        {"f": "personUri", "op": "obj", "min": 79},
        {"f": "smallIconUri", "op": "obj", "min": 47},
        {"f": "largeIconUri", "op": "obj", "min": 99},
        {"f": "color", "op": "obj", "min": 99},
        {"f": "cancellable", "op": "obj"},
        {"f": "ongoing", "op": "obj", "min": 17},
        {"f": "_legacyTicker", "op": "obj", "max": 76},
        {"f": "visibility", "op": "obj", "min": 35},
        {"f": "category", "op": "obj", "min": 35},
        {"f": "groupKey", "op": "obj", "min": 110},
        {"f": "channelId", "op": "obj", "min": 77},
        {"f": "_legacyPriority", "op": "obj", "max": 76},
        {"f": "_legacySound", "op": "obj", "max": 76},
        {"f": "_legacyVibrate", "op": "obj", "max": 76},
        {"f": "actionNames", "op": "obj", "min": 50},
        {"f": "varActionClicked", "op": "obj", "min": 50},
        {"f": "varInteracted", "op": "obj", "min": 110},
    ],
    "com.llamalab.automate.stmt.NotificationPosted": [
        # jadx cannot decompile this method: without --show-bad-code it emits a
        # stub, and with it the modern branch comes back with empty if bodies.
        # So the layout is written out here, from what 1.51 extracted plus the
        # readable half of the 1.53 dump. super is IntermittentDecision, not
        # Decision: the class extends it and the method starts with super.o0,
        # so continuity is on the wire.
        {"op": "super", "cls": "com.llamalab.automate.stmt.IntermittentDecision"},
        {"f": "packageName", "op": "obj"},
        {"f": "channelId", "op": "obj", "min": 106},
        {"f": "title", "op": "obj"},
        {"f": "visibility", "op": "obj", "min": 87},
        # Up to v102 the tail is read inside the legacy branch...
        {"f": "flagsExclude", "op": "obj", "max": 102},
        {"f": "picturePath", "op": "obj", "min": 97, "max": 102},
        {"f": "index", "op": "obj", "min": 97, "max": 102},
        {"f": "varPackageName", "op": "obj", "max": 102},
        {"f": "varChannelId", "op": "obj", "min": 106, "max": 102},
        {"f": "varTitle", "op": "obj", "max": 102},
        {"f": "varMessage", "op": "obj", "max": 102},
        {"f": "varTicker", "op": "obj", "max": 102},
        {"f": "varAdditional", "op": "obj", "min": 45, "max": 102},
        {"f": "varPersonUris", "op": "obj", "min": 45, "max": 102},
        {"f": "varCategory", "op": "obj", "min": 35, "max": 102},
        {"f": "varWhen", "op": "obj", "max": 102},
        {"f": "varExtras", "op": "obj", "min": 94, "max": 102},
        {"f": "varActions", "op": "obj", "min": 50, "max": 102},
        {"f": "varKey", "op": "obj", "max": 102},
        {"f": "varRemoveReason", "op": "obj", "min": 81, "max": 102},
        # ...and from v103 it is read again after it. Both sets carry a gate:
        # leaving the second ungated makes an old file read every field twice.
        {"f": "flagsExclude", "op": "obj", "min": 103},
        {"f": "picturePath", "op": "obj", "min": 103},
        {"f": "index", "op": "obj", "min": 103},
        {"f": "varPackageName", "op": "obj", "min": 103},
        {"f": "varChannelId", "op": "obj", "min": 106},
        {"f": "varTitle", "op": "obj", "min": 103},
        {"f": "varMessage", "op": "obj", "min": 103},
        {"f": "varTicker", "op": "obj", "min": 103},
        {"f": "varAdditional", "op": "obj", "min": 103},
        {"f": "varPersonUris", "op": "obj", "min": 103},
        {"f": "varCategory", "op": "obj", "min": 103},
        {"f": "varWhen", "op": "obj", "min": 103},
        {"f": "varExtras", "op": "obj", "min": 103},
        {"f": "varActions", "op": "obj", "min": 103},
        {"f": "varKey", "op": "obj", "min": 103},
        {"f": "varRemoveReason", "op": "obj", "min": 103},
    ],
    "com.llamalab.automate.stmt.VariablesGive": [
        {"op": "super", "cls": "com.llamalab.automate.stmt.Action"},
        {"f": "taker", "op": "obj"},
        {"f": "takerFiberUri", "op": "obj"},
    ],
    "com.llamalab.automate.stmt.VariablesTake": [
        {"op": "super", "cls": "com.llamalab.automate.stmt.Decision", "gate": 32},
        {"f": "continuity", "op": "obj", "min": 32},
        {"f": "varGiverFiberUri", "op": "obj"},
        {"f": "variables", "op": "objarray"},
    ],
    # Extends Action — one port, and no continuity. Reading it as a decision
    # consumed an extra object and desynchronised every flow containing it.
    # (Before v46 the gesture payload was written inline with no type id; that
    # branch is still unmodelled, and no v<46 sample exists to check it against.)
    "com.llamalab.automate.stmt.MotionGesture": [
        {"op": "super", "cls": "com.llamalab.automate.stmt.Action"},
        {"f": "gesture", "op": "obj", "min": 46},
        {"f": "name", "op": "utf_null"},
    ],
    "com.llamalab.automate.stmt.Goto": [
        {"op": "super", "cls": "com.llamalab.automate.stmt.Action"},
        {"f": "labels", "op": "objarray"},
        {"f": "labelValue", "op": "obj"},
    ],
    # fiber-state classes (not flow blocks) — best-effort modern specs
    "com.llamalab.automate.stmt.RunnableC1535o0": [
        {"f": "f14701y0", "op": "svar64"},
        {"f": "f16811y1", "op": "utf_null"},
        {"f": "f16796K1", "op": "utf_null"},
        {"f": "f16797L1", "op": "utf_null", "min": 14},
        {"f": "f16798M1", "op": "utf_null", "min": 9},
        {"f": "f16799N1", "op": "utf_null", "min": 9},
        {"f": "f16800O1", "op": "utf_null", "min": 11},
        {"f": "f16801P1", "op": "utf_null", "min": 11},
        {"f": "f16802Q1", "op": "i32", "min": 11},
        {"f": "f16800O1b", "op": "i16", "max": 10},
        {"f": "f16803R1", "op": "u8"},
        {"f": "f16804S1", "op": "i32", "min": 14},
        {"f": "f16804S1b", "op": "u8", "max": 13},
        {"f": "_skip8", "op": "svar32", "max": 7},
        {"f": "T1", "op": "svar32"},
        {"f": "f16805U1", "op": "utf_null"},
        {"f": "V1", "op": "utf_null", "min": 14},
        {"f": "f16806W1", "op": "utf_null", "min": 8},
        {"f": "f16807X1", "op": "utf_null", "min": 8},
        {"f": "f16808Y1", "op": "f32", "min": 9},
        {"f": "f16808Y1b", "op": "u8", "max": 8},
        {"f": "f16809Z1", "op": "svar64"},
    ],
    "com.llamalab.automate.stmt.N": [
        {"f": "f14701y0", "op": "svar64"},
        {"f": "f16257L1", "op": "svar32"},
        {"f": "f16258M1", "op": "svar32"},
        {"f": "f16259N1", "op": "utf_null"},
        {"f": "f16260O1", "op": "svar32"},
        {"f": "f16261P1", "op": "svar32"},
    ],
    "com.llamalab.automate.stmt.X": "STMT_X",  # custom runtime handler
    "com.llamalab.automate.stmt.DictionaryPut": [
        {"op": "super", "cls": "com.llamalab.automate.stmt.Action"},
        {"f": "key", "op": "obj"},  # verify below
    ],
}

# DictionaryPut: verify actual fields via targeted parse below (drop placeholder if auto works)

# ---------------- run ----------------
schema = OrderedDict()
manual_left = []
FORCE_MANUAL = {
    "com.llamalab.automate.stmt.PlugInCondition",
    "com.llamalab.automate.stmt.PlugInEvent",
    "com.llamalab.automate.stmt.PlugInSetting",
    "com.llamalab.automate.stmt.X",
    "com.llamalab.automate.stmt.RunnableC1535o0",
    "com.llamalab.automate.stmt.N",
    "K3.F",
}


def rebind_unstable():
    """Point the obfuscated entries above at this APK's names for those ids."""
    for tid, was in UNSTABLE.items():
        now = registry.get(tid, {}).get("cls")
        if not now or now == was:
            continue
        if was in MANUAL_SPECS:
            MANUAL_SPECS[now] = MANUAL_SPECS.pop(was)
        if was in FORCE_MANUAL:
            FORCE_MANUAL.discard(was)
            FORCE_MANUAL.add(now)
        print(f"rebound type {tid}: {was} -> {now}", file=sys.stderr)


rebind_unstable()
# Keyed by wire type id, not by class name: the names are obfuscated and move
# between releases, the ids are what the file format stores and cannot.
BUILTIN_BY_ID = {
    28: "array", 29: "dict", 40: "bigint",
    38: "samples_u8", 39: "samples_f32",
    105: "interp_string", 132: "list_expr",
    107: "bigint_literal", 108: "bigint_literal", 109: "bigint_literal",
}
BUILTIN = {registry[i]["cls"]: b for i, b in BUILTIN_BY_ID.items() if i in registry}

# try DictionaryPut with the improved parser first
MANUAL_TRY_AUTO = ["com.llamalab.automate.stmt.DictionaryPut"]
for cls in MANUAL_TRY_AUTO:
    try:
        ops, ht = spec_for(cls)
        MANUAL_SPECS.pop(cls, None)
    except ParseFail:
        pass

def check_manual_superclasses():
    """Refuse a hand-written spec that names a superclass the class does not have.

    MANUAL_SPECS is only a fallback for classes the extractor cannot parse, so a
    wrong entry sits unused — and silently correct-looking — until the day
    extraction fails and it is picked up. That is exactly what happened to
    MotionGesture: it claimed IntermittentDecision, actually extends Action, and
    so read two ports plus a continuity where the file holds one port. Every
    flow containing the block desynchronised from that point on, at every format
    version, and nothing downstream could tell.
    """
    problems = []
    for child, spec in MANUAL_SPECS.items():
        if not isinstance(spec, list):
            continue  # a few entries alias another class by name
        for op in spec:
            if not isinstance(op, dict) or op.get("op") != "super":
                continue
            chain = extends_chain(child)[1:]
            if chain and op["cls"] not in chain:
                short = [c.rsplit(".", 1)[-1] for c in chain[:3]]
                problems.append(
                    f"  {child.rsplit('.', 1)[-1]} claims "
                    f"{op['cls'].rsplit('.', 1)[-1]}, actually {' -> '.join(short)}"
                )
    if problems:
        sys.exit("stale manual specs:\n" + "\n".join(problems))


check_manual_superclasses()


def expand_manual(spec):
    """Expand 'super' pseudo-ops in manual specs."""
    out = []
    for op in spec:
        if op.get("op") == "super":
            cls = op["cls"]
            gate = op.get("gate")
            if cls == "com.llamalab.automate.stmt.IntermittentDecision" and gate:
                sops, _ = spec_for("com.llamalab.automate.stmt.Decision")
                sops = [dict(o) for o in sops]
                sops.append({"f": "continuity", "op": "obj", "min": gate})
                out.extend(sops)
            elif cls == "com.llamalab.automate.stmt.Decision" and gate:
                sops, _ = spec_for("com.llamalab.automate.stmt.AbstractStatement")
                sops = [dict(o) for o in sops]
                sops.append({"f": "onPositive", "op": "obj"})
                sops.append({"f": "onNegative", "op": "obj", "min": gate})
                out.extend(sops)
            elif cls == "com.llamalab.automate.stmt.IntermittentAction" and gate:
                sops, _ = spec_for("com.llamalab.automate.stmt.Action")
                sops = [dict(o) for o in sops]
                sops.append({"f": "continuity", "op": "obj", "min": gate})
                out.extend(sops)
            else:
                sops, _ = spec_for(cls)
                out.extend([dict(o) for o in sops])
        else:
            out.append(dict(op))
    return out

# Cast names come from the app's own type names, which are obfuscated and move
# with every release (the expression interface was InterfaceC1504s0 in 1.51 and
# InterfaceC1700x0 in 1.53). The codec only ever asks which of four kinds a
# field is, so record the kind and let the names change.
STABLE_CASTS = {}


def stable_casts():
    if STABLE_CASTS:
        return STABLE_CASTS
    var = registry.get(102, {}).get("cls")
    delay = load_class("com.llamalab.automate.stmt.Delay")
    expr = qualify_type(delay.fields.get("duration"), delay.raw) if delay else None
    if not var or not expr:
        sys.exit("could not identify the variable and expression types")
    STABLE_CASTS.update({
        STMT_REF(): "statement",
        expr: "expression",
        var: "variable",
        var + "[]": "variable[]",
    })
    print(f"casts: {var}=variable, {expr}=expression, {STMT_REF()}=statement", file=sys.stderr)
    return STABLE_CASTS


def rename_casts(rec):
    for op in rec.get("ops", []):
        if op.get("cast") in stable_casts():
            op["cast"] = stable_casts()[op["cast"]]
        elif op.get("cast") is None:
            # A read the extractor could not type. Leave the key out rather
            # than writing null, so the cast vocabulary stays a closed set.
            op.pop("cast", None)


# jadx prefixes an obfuscated field with a number of its own making, and that
# number changes with every decompile: the variable node's name field was
# f4289X in 1.51 and f4658X in 1.53, for the same Java field `X`. Strip the
# prefix and the names stop moving. What is left is the app's own obfuscated
# name, which is stable within a release and usually across several.
JADX_PREFIX = re.compile(r"^f\d+(?=[A-Za-z_])")


def strip_jadx_prefixes(rec):
    ops = rec.get("ops")
    if not ops:
        return
    renamed = {}
    for op in ops:
        f = op.get("f")
        if not f or not JADX_PREFIX.match(f):
            continue
        short = JADX_PREFIX.sub("", f)
        # A gated pair refers to one Java field under one name, so map, do not
        # rename twice. A genuine clash means two fields would merge into one
        # slot, which would silently drop a value.
        if renamed.get(short, f) != f:
            sys.exit(f"type {rec['id']}: {f} and {renamed[short]} both shorten to {short}")
        renamed[short] = f
        op["f"] = short


# Statement id, grid x and grid y are the first three fields of every
# statement. Their Java names are obfuscated and change with each release
# (f15575X in 1.51, f16218X in 1.53), so they are renamed to something stable
# that the codec, the model and the guide can rely on. The wire layout is
# positional, so nothing in any file depends on the name.
POSITION_FIELDS = ("_id", "_x", "_y")
POSITION_SHAPE = ("svar64", "svar32", "svar32")


def stabilise_positions(rec):
    ops = rec.get("ops")
    if not ops or len(ops) < 3:
        return
    head = ops[:3]
    if any(o.get("min") or o.get("max") for o in head):
        return
    if tuple(o.get("op") for o in head) != POSITION_SHAPE:
        return
    was = [o["f"] for o in head]
    for op, name in zip(head, POSITION_FIELDS):
        op["f"] = name
    # The same obfuscated names appear on inherited copies further down.
    for op in ops[3:]:
        if op.get("f") in was:
            op["f"] = POSITION_FIELDS[was.index(op["f"])]


for tid in sorted(registry):
    ent = registry[tid]
    cls = ent["cls"]
    rec = {"id": tid, "cls": cls, "kind": ent["kind"]}
    if ent["kind"] == "struct":
        if cls in BUILTIN:
            rec["kind"] = "builtin"
            rec["builtin"] = BUILTIN[cls]
        else:
            auto_ok = False
            if cls not in FORCE_MANUAL:
                try:
                    ops, ht = spec_for(cls)
                    rec["ops"] = [dict(o) for o in ops]
                    if ht:
                        rec["transforms"] = True
                    auto_ok = True
                except ParseFail:
                    pass
            if not auto_ok:
                if cls in MANUAL_SPECS:
                    spec = MANUAL_SPECS[cls]
                    if isinstance(spec, str):
                        rec["kind"] = "builtin"
                        rec["builtin"] = spec
                    else:
                        rec["ops"] = expand_manual(spec)
                        rec["manual"] = True
                else:
                    rec["kind"] = "manual"
                    manual_left.append((tid, cls, "unparsed"))
    stabilise_positions(rec)
    strip_jadx_prefixes(rec)
    rename_casts(rec)
    schema[str(tid)] = rec

print(f"total: {len(schema)}, unresolved: {len(manual_left)}")
for tid, cls, err in manual_left:
    print(f"  UNRESOLVED {tid} {cls}: {err[:130]}")

# ---------------- catalog ----------------
def annotation_up(fqcn, key):
    cur = load_class(fqcn)
    while cur is not None:
        v = cur.annotations.get(key)
        if v is not None:
            return v
        cur = load_class(cur.extends) if cur.extends else None
    return None

def conn_fields_up(fqcn):
    """field -> connector view res id, walking up hierarchy (nearest wins)."""
    out = {}
    cur = load_class(fqcn)
    while cur is not None:
        for f, rid in cur.field_conn.items():
            out.setdefault(f, rid)
        cur = load_class(cur.extends) if cur.extends else None
    return out

catalog = OrderedDict()
for tid in sorted(registry):
    if tid < 1000:
        continue
    ent = registry[tid]
    cls = ent["cls"]
    if "$" in cls or cls.split(".")[-1][0].islower() or not cls.startswith("com.llamalab.automate.stmt."):
        # inner/fiber classes and non-stmt: skip catalog (but keep in schema)
        # exceptions: C1558t0 etc. under com.llamalab.automate
        if not cls.startswith("com.llamalab.automate.stmt."):
            continue
        last = cls.split(".")[-1]
        if last[0].islower() or last.startswith("RunnableC") or last in ("N", "X", "G0", "M"):
            continue
    last = cls.split(".")[-1]
    if re.fullmatch(r"[A-Z]\d*|RunnableC\d+\w*|C\d+\w*|G0", last):
        continue
    jc = load_class(cls)
    if jc is None:
        continue
    rec = {"id": tid, "name": last}
    a = annotation_up(cls, "a")   # icon integer res
    i_ = annotation_up(cls, "i")  # title
    h = annotation_up(cls, "h")   # summary
    f_ = annotation_up(cls, "f")  # doc
    b_ = annotation_up(cls, "b")  # block layout
    if a:
        g = res_value(a, "integer")
        if g:
            rec["icon"] = g
    if i_:
        rec["title"] = res_value(i_, "string")
    if h:
        rec["summary"] = res_value(h, "string")
    if f_:
        rec["doc"] = f_.strip('"')
    if b_:
        rec["layout"] = res_value(b_, "name")
    # ports: statement-ref fields from schema ops
    srec = schema.get(str(tid), {})
    ports = []
    conns = conn_fields_up(cls)
    for op in srec.get("ops", []):
        fld = op.get("f")
        if not fld:
            continue
        cast = op.get("cast") or ""
        if cast == STMT_REF() or fld in ("onComplete", "onPositive", "onNegative"):
            vid = conns.get(fld)
            vname = res_value(vid, "name") if vid else None
            ports.append({"field": fld, "conn": vname})
    rec["ports"] = ports
    # editable fields with kinds
    fields = []
    seen = set()
    for op in srec.get("ops", []):
        fld = op.get("f")
        if not fld or fld in seen or fld.startswith("_"):
            continue
        seen.add(fld)
        if any(p["field"] == fld for p in ports):
            continue
        if fld in POSITION_FIELDS:  # id, x, y
            continue
        entry = {"name": fld, "op": op.get("op")}
        cast = op.get("cast")
        if cast:
            entry["cast"] = cast
        fields.append(entry)
    rec["fields"] = fields
    catalog[str(tid)] = rec

json.dump(
    {"version": FORMAT_VERSION, "app": APP_VERSION},
    open(os.path.join(OUT, "format.json"), "w"),
    indent=1,
)
json.dump(schema, open(os.path.join(OUT, "schema.json"), "w"), indent=1)
json.dump(catalog, open(os.path.join(OUT, "catalog.json"), "w"), indent=1)
print(f"catalog blocks: {len(catalog)}")
print("wrote schema.json + catalog.json + format.json")
