"""Generate an offline review page from a sanitized notes baseline."""

import argparse
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import secrets
import sys
import time


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}

    def handle_starttag(self, tag, attrs):
        value = dict(attrs).get("data-testid")
        if value:
            if value in self.ids:
                raise ValueError("Duplicate test ID")
            self.ids[value] = tag


def draft(sg, baseline, scope, previous, incident=None):
    parser = Controls()
    parser.feed(baseline.decode("utf-8"))
    fields = [k for k, v in parser.ids.items() if v == "input"]
    buttons = [k for k, v in parser.ids.items() if v == "button"]
    outputs = [k for k, v in parser.ids.items() if v in ("p", "output")]
    sg.require(len(fields) == len(buttons) == len(outputs) == 1, "ambiguous_controls")
    values = ["Read a book", "Plan tomorrow", "Café · 07"]
    if incident:
        sg.require(
            set(incident) == {"reference", "synthetic_value"}
            and all(isinstance(v, str) and v.strip() for v in incident.values()),
            "invalid_incident",
        )
        values.append(incident["synthetic_value"])
    cases = []
    for i, value in enumerate(values):
        case = {"input": fields[0], "button": buttons[0], "output": outputs[0], "value": value}
        cases.append({"id": "save-" + sg.digest(case)[7:19], **case})
    return {
        "scope": scope,
        "baseline": sg.sha(baseline),
        "previous": previous,
        "cases": cases,
        "incident": incident["reference"] if incident else None,
    }


def page(sg, proposal):
    # No source markup, imported JavaScript, external fonts or credentials.
    nonce = secrets.token_hex(16)
    scope = proposal["scope"]

    def safe(value):
        return escape(str(value), quote=True)

    rows = []
    for i, case in enumerate(proposal["cases"]):
        source = ("Incident " + proposal["incident"]) if i == 3 else "Generated"
        rows.append(f"""<label><input type=checkbox value="{i}" checked><span><b>{safe(case["value"])}</b>
        <small>{safe(case["input"])} → {safe(case["button"])} → reload → {safe(case["output"])}</small></span>
        <em>{safe(source)}</em></label>""")
    prior = "".join(f"<li>{safe(c['id'])} · {safe(c['value'])}</li>" for c in proposal["previous"])
    omitted = "".join(f"<li>{safe(k)} · {safe(v)}</li>" for k, v in scope["omitted"].items())
    return f"""<!doctype html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'nonce-{nonce}';base-uri 'none';form-action 'none'">
<title>Review browser checks · SuperQode</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f5f6f3;color:#1b312f;font:16px/1.5 system-ui}}
main{{max-width:820px;margin:auto;padding:36px 20px}}header,footer,label{{display:flex;align-items:center;gap:16px;flex-wrap:wrap}}
header,footer{{justify-content:space-between}}header{{border-bottom:1px solid #cdd7cf;padding-bottom:18px}}
h1{{font-size:clamp(26px,5vw,40px);letter-spacing:-1.3px;margin:30px 0 6px}}p{{margin:0 0 24px}}
small,code{{display:block;color:#526c67;overflow-wrap:anywhere}}span{{flex:1;min-width:160px;overflow-wrap:anywhere}}
section{{border:1px solid #d8dfda;border-radius:15px;overflow:hidden;background:white}}
label,footer{{padding:19px;border-bottom:1px solid #e4e9e6}}label{{cursor:pointer}}label:hover{{background:#f2faf6}}
em{{font:13px system-ui;background:#dcf4e9;padding:5px 10px;border-radius:14px;overflow-wrap:anywhere}}
input{{accent-color:#16634f;width:20px;height:20px}}button{{background:#125b48;color:white;border:none;padding:13px 20px;border-radius:9px;cursor:pointer;font-weight:bold}}
button:disabled{{opacity:.5}}details{{margin:20px 0;overflow-wrap:anywhere}}summary{{cursor:pointer;font-weight:600}}
</style><main><header><strong>SuperQode / Independent acceptance</strong><em>Private draft</em></header>
<h1>Review saved notes</h1><p>{safe(scope["project"])} · {safe(scope["target"])} · Reviewer {safe(scope["owner"])}</p>
<p>Each proposed check starts with an empty browser, saves a note and expects that exact text after reload. Confirm this is intended behavior.</p>
<section>{"".join(rows)}<footer><strong id=count aria-live=polite></strong><button>Export selection</button></footer></section>
<details open><summary>Removed checks</summary><ul id=removed></ul></details>
<details><summary>Scope and reference build</summary><code>{safe(proposal["baseline"])}</code>Author {safe(scope["author"])}<ul>{omitted}</ul></details>
<details><summary>Previous suite</summary><ul>{prior or "<li>No previous checks supplied</li>"}</ul></details>
<small>Exporting leaves the active suite unchanged. Review the final files and sign separately.</small>
<script nonce="{nonce}">
const choices=[...document.querySelectorAll('input')],button=document.querySelector('button');
const prior={json.dumps([c["id"] for c in proposal["previous"]]).replace("<", chr(92) + "u003c")};
const ids={json.dumps([c["id"] for c in proposal["cases"]])};
function update(){{
 const selected=choices.filter(c=>c.checked).map(c=>Number(c.value));
 document.querySelector('#count').textContent=selected.length+' of '+choices.length+' selected';
 button.disabled=!selected.length;
 const removed=prior.filter(id=>!selected.some(i=>ids[i]===id));
 document.querySelector('#removed').replaceChildren(...(removed.length?removed:['None']).map(id=>{{
 const li=document.createElement('li');li.textContent=id;return li}}));
 return selected;
}}
choices.forEach(c=>c.onchange=update);update();
button.onclick=()=>{{const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([JSON.stringify({{draft:'{sg.digest(proposal)}',selected:update()}})],{{type:'application/json'}}));
 a.download='selection.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}};
</script></main></html>"""


def finalize(sg, proposal, selection):
    sg.require(sg.digest(proposal) == selection["draft"], "stale_selection")
    indexes = selection["selected"]
    sg.require(
        indexes
        and all(type(i) is int and 0 <= i < len(proposal["cases"]) for i in indexes)
        and sorted(set(indexes)) == indexes,
        "invalid_selection",
    )
    cases = [proposal["cases"][i] for i in indexes]
    policy = proposal["scope"] | {
        "suite": sg.digest(cases),
        "baseline": proposal["baseline"],
        "layers": ["browser"],
        "review_digest": sg.digest(selection),
    }
    sg.validate_policy(policy, cases, int(time.time()))
    return cases, policy


def qualify(sg, browser, proposal, selection, baseline, regression):
    """Require reference success and a detected fault for every selected case."""
    from .acceptance import run_case

    sg.require(sg.sha(baseline) == proposal["baseline"], "reference_changed")
    cases, policy = finalize(sg, proposal, selection)
    for case in cases:
        control, passed, _ = run_case(browser, baseline, case)
        sg.require(control and passed, "reference_failed")
        control, passed, _ = run_case(browser, regression, case)
        sg.require(control and not passed, "insensitive_case")
    policy["fault_fixture"] = sg.sha(regression)
    return cases, policy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checker", type=Path, required=True)
    parser.add_argument("output", type=Path)
    sub = parser.add_subparsers(dest="mode", required=True)
    gen = sub.add_parser("draft")
    gen.add_argument("baseline", type=Path)
    gen.add_argument("scope", type=Path)
    gen.add_argument("--previous", type=Path)
    gen.add_argument("--incident", type=Path)
    finish = sub.add_parser("finalize")
    finish.add_argument("proposal", type=Path)
    finish.add_argument("selection", type=Path)
    finish.add_argument("baseline", type=Path)
    finish.add_argument("regression", type=Path)
    finish.add_argument("--chromium")
    args = parser.parse_args()
    sys.path.insert(0, str(args.checker.resolve()))
    import independent as sg

    if args.mode == "draft":
        proposal = draft(
            sg,
            args.baseline.read_bytes(),
            sg.read(args.scope),
            sg.read(args.previous) if args.previous else [],
            sg.read(args.incident) if args.incident else None,
        )
        files = {"draft.json": json.dumps(proposal, indent=2), "review.html": page(sg, proposal)}
    else:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=args.chromium, chromium_sandbox=True, env={"LANG": "C.UTF-8"}
            )
            try:
                cases, policy = qualify(
                    sg,
                    browser,
                    sg.read(args.proposal),
                    sg.read(args.selection),
                    args.baseline.read_bytes(),
                    args.regression.read_bytes(),
                )
            finally:
                browser.close()
        files = {
            "suite.json": json.dumps(cases, indent=2),
            "policy.json": json.dumps(policy, indent=2),
        }
    args.output.mkdir(mode=0o700)
    for name, content in files.items():
        (args.output / name).write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
