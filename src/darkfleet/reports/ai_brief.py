"""Evidence-constrained optional AI brief with deterministic no-key fallback."""
from __future__ import annotations
import json, os, urllib.request, urllib.parse
from pathlib import Path
from typing import Any

DISCLAIMER=("Research indicator only. This is not a legal determination, a finding of sanctions evasion, "
            "or legal advice. Human review and verification against the issuing authority are required.")

def deterministic_brief(vessel: dict[str,Any]) -> str:
    name=vessel.get("name") or vessel.get("shipName") or "Unidentified vessel record"
    flags=vessel.get("risk_flags") or []
    links=vessel.get("evidence_links") or []
    evidence="; ".join(str(x) for x in flags) if flags else "no risk flags were supplied in the structured evidence"
    sources=" ".join(str(x) for x in links if str(x).startswith("https://"))
    return f"{name}: {evidence}. Evidence sources: {sources or 'none supplied'}. {DISCLAIMER}"

def generate_brief(vessel: dict[str,Any], *, api_key: str|None=None, api_url: str|None=None,
                   model: str|None=None, opener=urllib.request.urlopen) -> dict[str,Any]:
    key=api_key if api_key is not None else os.getenv("LLM_API_KEY")
    url=api_url or os.getenv("LLM_API_URL")
    model=model or os.getenv("LLM_MODEL","")
    if not key:
        return {"status":"fallback_no_api_key","brief":deterministic_brief(vessel),"provider":"deterministic"}
    if not url:
        return {"status":"fallback_missing_endpoint","brief":deterministic_brief(vessel),"provider":"deterministic",
                "error":"LLM_API_URL is not configured"}
    evidence=json.dumps(vessel,ensure_ascii=False)
    prompt=("Write one concise paragraph using only the JSON evidence below. Do not infer missing facts. "
            "Include source URLs inline. State uncertainty. End with this exact disclaimer: "+DISCLAIMER+
            "\nEvidence JSON:\n"+evidence)
    is_gemini = "generativelanguage.googleapis.com" in url
    if is_gemini:
        if "{model}" in url: url=url.replace("{model}",model)
        if "key=" not in url: url += ("&" if "?" in url else "?")+"key="+urllib.parse.quote(key)
        payload={"system_instruction":{"parts":[{"text":"You are a cautious maritime compliance research assistant. Never make legal determinations."}]},
            "contents":[{"role":"user","parts":[{"text":prompt}]}],"generationConfig":{"temperature":0}}
        headers={"Content-Type":"application/json","Accept":"application/json"}
    else:
        payload={"model":model,"messages":[{"role":"system","content":"You are a cautious maritime compliance research assistant. Never make legal determinations."},
            {"role":"user","content":prompt}],"temperature":0}
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json","Accept":"application/json"}
    req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers=headers)
    try:
        with opener(req,timeout=45) as response: data=json.loads(response.read().decode())
        text=(data.get("candidates",[{}])[0].get("content",{}).get("parts",[{}])[0].get("text")
              if is_gemini else data.get("choices",[{}])[0].get("message",{}).get("content"))
        if not isinstance(text,str) or not text.strip(): raise ValueError("LLM response has no message content")
        if DISCLAIMER not in text: text=text.rstrip()+ " "+DISCLAIMER
        return {"status":"success","provider":"gemini" if is_gemini else "openai_compatible","brief":text}
    except Exception as exc:
        return {"status":"fallback_upstream_error","provider":"deterministic",
                "error":f"{type(exc).__name__}: {exc}","brief":deterministic_brief(vessel)}

def write_briefs(input_path: str|Path, output_path: str|Path) -> dict[str,Any]:
    data=json.loads(Path(input_path).read_text(encoding="utf-8"))
    vessels=data.get("flagged_vessels",[])
    rows=[]
    for vessel in vessels:
        rows.append({"vessel":vessel,"brief":generate_brief(vessel)})
    result={"status":"success","briefs":rows,"notice":DISCLAIMER}
    target=Path(output_path);target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return result
