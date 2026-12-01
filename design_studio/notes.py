"""AI notes layer. AI may only write prose (general notes, scope wording).

* No single vendor: providers are tried in order; if every one fails or no key
  is set, deterministic template notes are used, so drawings always build.
* Isolation: this app reads ONLY its own DS_* environment variables. It never
  reads ANTHROPIC_API_KEY, CLAUDE_*, OPENAI_API_KEY or XAI_API_KEY, so it can't
  borrow (or break) anyone's existing Claude/Grok tooling.
* Guard: AI text is rejected if it adds numbers not in the model, claims a
  stamp/engineering/code guarantee, or calls the designer an architect.
"""
import json, os, re, urllib.request

BANNED = [r"\barchitect(?:ural)? (?:seal|stamp)", r"\bstamped\b", r"\bsealed\b", r"\bengineered\b", r"\blicensed architect\b",
          r"\bguarantee[sd]?\b.*\bcode\b", r"\bfully code[- ]compliant\b", r"\bapproved\b", r"\bwe are architects\b", r"\barchitect\b(?! or)"]

BASE_NOTES = [
    "For 1-, 2- and 3-family residential buildings only, where Ohio law allows non-architects to prepare plans (ORC 4703.18(C), 4733.18(C), 3791.04).",
    "Contractor shall verify all dimensions and existing conditions in the field before ordering or building. Report differences before proceeding.",
    "Structural items marked PE REVIEW must be designed by an Ohio-registered professional engineer before permit.",
    "Work shall comply with the 2019 Residential Code of Ohio and local amendments. Code checks on this set are a design aid, not a code review.",
    "Hidden conditions found during demolition are priced as a change order.",
    "Electrical, plumbing and mechanical work by licensed trades; code compliance, permit and inspection by those trades.",
    "Scales are true only when printed on 11 x 8.5 in at 100%. Use written dimensions; do not scale for construction.",
]

def template_notes(project, checks):
    trade = project.trade
    extra = {
        "kitchen": ["Cabinet runs and counters per the plan; final layout per shop drawings from the cabinet supplier.",
                    "Countertop receptacles: GFCI protected; count and spacing by the electrician."],
        "bath": ["Shower waterproofing membrane continuous to the ceiling line or 6 ft min. per manufacturer.",
                 "Exhaust fan ducted to the outdoors, not into the attic."],
        "deck": ["Ledger fastened and flashed per AWC DCA 6; no attachment to brick veneer or a cantilevered floor.",
                 "All lumber pressure treated for ground contact where within 6in of grade; hot-dip galvanized or stainless hardware."],
        "roof": ["Replace damaged decking as found; priced per sheet.",
                 "Install per the shingle manufacturer's instructions for the wind rating specified."],
        "addition": ["Foundation, framing and roof tie-in to be confirmed by a PE before permit."],
    }.get(trade, [])
    flags = [c["text"] for c in checks if c["level"] in ("flag", "fail")]
    return BASE_NOTES + extra, flags

def allowed_numbers(project, takeoff, checks):
    nums = set()
    blob = json.dumps(project.raw) + json.dumps(takeoff) + json.dumps(checks) + " ".join(BASE_NOTES)
    for m in re.finditer(r"\d+(?:\.\d+)?", blob):
        nums.add(m.group(0).lstrip("0") or "0")
    for m in re.finditer(r"\b\d+x\d+\b", blob):           # lumber sizes, e.g. 2x8
        nums.add("size:" + m.group(0).lower())
    for m in re.finditer(r"\b[RPEMG]\d{3,4}(?:\.\d+)*", blob):   # code sections, e.g. R507.3
        nums.add("ref:" + m.group(0).upper())
    return nums

def guard(text, allowed):
    problems = []
    for pat in BANNED:
        if re.search(pat, text, re.I):
            problems.append(f"banned claim /{pat}/")
    for m in re.finditer(r"\b\d+\s*x\s*\d+\b", text):
        tok = re.sub(r"\s", "", m.group(0).lower())
        if "size:" + tok not in allowed:
            problems.append(f"member size {m.group(0)} not in the model")
    for m in re.finditer(r"\b[RPEMG]\d{3,4}(?:\.\d+)*", text):
        if "ref:" + m.group(0).upper() not in allowed:
            problems.append(f"code section {m.group(0)} not cited by the engine")
    # AI writes prose only: any other number (sizes, days, prices, depths) is rejected outright,
    # even if that number happens to appear somewhere in the model.
    rest = re.sub(r"\b\d+\s*x\s*\d+\b|\b[RPEMG]\d{3,4}(?:\.\d+)*", "", text)
    for m in re.finditer(r"\d+(?:\.\d+)?", rest):
        problems.append(f"number {m.group(0)}: AI notes may not add numbers")
    return problems

class Provider:
    name = "base"
    def available(self):
        return False
    def complete(self, prompt):
        raise RuntimeError("not implemented")

class HTTPProvider(Provider):
    def __init__(self, name, key_env, url, model_env, default_model, style):
        self.name, self.key_env, self.url, self.model_env, self.default_model, self.style = name, key_env, url, model_env, default_model, style
    def available(self):
        return bool(os.environ.get(self.key_env))
    def complete(self, prompt):
        key = os.environ[self.key_env]
        model = os.environ.get(self.model_env, self.default_model)
        if self.style == "anthropic":
            body = {"model": model, "max_tokens": 600, "messages": [{"role": "user", "content": prompt}]}
            headers = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        else:
            body = {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0}
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        req = urllib.request.Request(self.url, json.dumps(body).encode(), headers)
        with urllib.request.urlopen(req, timeout=float(os.environ.get("DS_AI_TIMEOUT", "20"))) as r:
            data = json.loads(r.read())
        if self.style == "anthropic":
            return data["content"][0]["text"]
        return data["choices"][0]["message"]["content"]

def default_providers():
    # Order is set by DS_AI_ORDER (comma list); every key is this app's own DS_* placeholder.
    all_p = {
        "xai": HTTPProvider("xai", "DS_XAI_API_KEY", "https://api.x.ai/v1/chat/completions", "DS_XAI_MODEL", "grok-4", "openai"),
        "openai": HTTPProvider("openai", "DS_OPENAI_API_KEY", "https://api.openai.com/v1/chat/completions", "DS_OPENAI_MODEL", "gpt-4.1-mini", "openai"),
        "anthropic": HTTPProvider("anthropic", "DS_ANTHROPIC_API_KEY", "https://api.anthropic.com/v1/messages", "DS_ANTHROPIC_MODEL", "claude-sonnet-4-5", "anthropic"),
    }
    order = os.environ.get("DS_AI_ORDER", "xai,openai,anthropic").split(",")
    return [all_p[o.strip()] for o in order if o.strip() in all_p]

def build_notes(project, takeoff, checks, providers=None):
    """Return (notes, flags, log). log records which source wrote the notes."""
    notes, flags = template_notes(project, checks)
    log = []
    providers = default_providers() if providers is None else providers
    if os.environ.get("DS_AI_OFF") == "1":
        log.append("AI off (DS_AI_OFF=1): template notes")
        return notes, flags, log
    allowed = allowed_numbers(project, takeoff, checks)
    prompt = ("Rewrite these residential drawing notes as 2-4 short extra job-specific notes for a "
              f"{project.trade} project. Do not add any numbers, sizes, code values or claims of stamping/engineering. "
              "Return one note per line.\n\nScope: " + "; ".join(t["desc"] for t in takeoff[:12]))
    for p in providers:
        if not p.available():
            log.append(f"{p.name}: no key, skipped")
            continue
        try:
            text = p.complete(prompt)
        except Exception as e:  # network, auth, outage, timeout
            log.append(f"{p.name}: failed ({type(e).__name__}); trying next")
            continue
        extra = [ln.strip(" -*\u2022") for ln in text.splitlines() if ln.strip()][:4]
        bad = {ln: guard(ln, allowed) for ln in extra}
        kept = [ln for ln in extra if not bad[ln]]
        for ln, pr in bad.items():
            if pr:
                log.append(f"{p.name}: dropped note ({'; '.join(pr)}): {ln[:60]}")
        log.append(f"{p.name}: {len(kept)} AI note(s) kept")
        return notes + kept, flags, log
    log.append("no AI provider available: template notes only (drawings unaffected)")
    return notes, flags, log
