"""Run one bounded GFW region in an isolated process."""
from __future__ import annotations
import argparse, json
from pathlib import Path
from darkfleet.satellite.gfw import fetch_all

def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument("--name",required=True)
    parser.add_argument("--bbox",required=True)
    parser.add_argument("--days",type=int,default=7)
    parser.add_argument("--page-size",type=int,default=500)
    parser.add_argument("--max-pages",type=int,default=1)
    parser.add_argument("--output",required=True)
    args=parser.parse_args()
    result=fetch_all(json.loads(args.bbox),args.days,page_size=args.page_size,max_pages=args.max_pages)
    result["region"]=args.name
    target=Path(args.output)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\\n",encoding="utf-8")
    print(json.dumps({"region":args.name,"status":result.get("status"),"record_count":result.get("record_count")}),flush=True)
    return 0

if __name__=="__main__":
    raise SystemExit(main())
