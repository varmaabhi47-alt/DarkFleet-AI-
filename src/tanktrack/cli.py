from __future__ import annotations
import argparse, asyncio, json, logging
from .db import connect, healthcheck
from .config import REGION
from .ais_stream import run_forever
from .service import serve, snapshot

def main():
    p=argparse.ArgumentParser(prog="tanktrack")
    p.add_argument("command",choices=["init-db","db-check","stream","state","serve"])
    args=p.parse_args()
    if args.command=="init-db":
        with connect(): pass
        print("Database initialized")
    elif args.command=="db-check":
        if not healthcheck(): raise SystemExit("Database check failed")
        print("Database OK")
    elif args.command=="stream":
        logging.basicConfig(level=logging.INFO); asyncio.run(run_forever())
    elif args.command=="state":
        print(json.dumps(snapshot(REGION),indent=2))
    elif args.command=="serve": serve()

if __name__=="__main__": main()
