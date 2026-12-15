"""Strict dependency-free parser for Australia's official DFAT sanctions XLSX."""
from __future__ import annotations
import json, re, urllib.request, zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

NS={"m":"http://schemas.openxmlformats.org/spreadsheetml/2006/main","r":"http://schemas.openxmlformats.org/officeDocument/2006/relationships","p":"http://schemas.openxmlformats.org/package/2006/relationships"}
SOURCE_URL="https://www.dfat.gov.au/sites/default/files/Australian_Sanctions_Consolidated_List.xlsx"

def _col(ref:str)->int:
    n=0
    for ch in ref:
        if not ch.isalpha(): break
        n=n*26+ord(ch.upper())-64
    return n-1

def read_first_sheet(payload:bytes)->list[list[str]]:
    try: z=zipfile.ZipFile(BytesIO(payload))
    except zipfile.BadZipFile as exc: raise ValueError("DFAT download is not a valid XLSX file.") from exc
    with z:
        names=set(z.namelist())
        if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names: raise ValueError("XLSX workbook metadata missing.")
        wb=ET.fromstring(z.read("xl/workbook.xml")); rel=ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        sheet=wb.find("m:sheets/m:sheet",NS)
        if sheet is None: raise ValueError("XLSX contains no worksheets.")
        rid=sheet.attrib.get("{"+NS["r"]+"}id")
        target=next((x.attrib.get("Target") for x in rel.findall("p:Relationship",NS) if x.attrib.get("Id")==rid),None)
        path=(target.lstrip("/") if target and target.startswith("/") else "xl/"+str(target))
        if not target or path not in names: raise ValueError("Cannot resolve first worksheet.")
        shared=[]
        if "xl/sharedStrings.xml" in names:
            root=ET.fromstring(z.read("xl/sharedStrings.xml"))
            shared=["".join(t.text or "" for t in si.findall(".//m:t",NS)) for si in root.findall("m:si",NS)]
        root=ET.fromstring(z.read(path)); out=[]
        for row in root.findall(".//m:sheetData/m:row",NS):
            vals=[]
            for cell in row.findall("m:c",NS):
                idx=_col(cell.attrib.get("r","A1"))
                while len(vals)<=idx: vals.append("")
                typ=cell.attrib.get("t"); v=cell.find("m:v",NS)
                if typ=="inlineStr": value="".join(t.text or "" for t in cell.findall(".//m:t",NS))
                elif v is None or v.text is None: value=""
                elif typ=="s":
                    si=int(v.text)
                    if si<0 or si>=len(shared): raise ValueError("XLSX shared string index out of range.")
                    value=shared[si]
                else: value=v.text
                vals[idx]=value
            out.append(vals)
        return out

def normalize_rows(rows:list[list[str]],source_url:str=SOURCE_URL,retrieved_at:str|None=None)->list[dict[str,Any]]:
    header_at=None; headers=[]
    required={"reference","type","name of individual or entity","imo number","maritime restriction"}
    for i,row in enumerate(rows[:30]):
        candidate=[str(x).strip() for x in row]
        if required <= {x.casefold() for x in candidate if x}: header_at=i; headers=candidate; break
    if header_at is None: raise ValueError("Unrecognized DFAT workbook schema; required Reference, Type, IMO Number and Maritime Restriction headers missing.")
    pos={h.casefold():i for i,h in enumerate(headers) if h}
    def get(row:list[str],key:str)->str|None:
        i = pos.get(key.casefold())
        if i is None:
            return None
        value = row[i].strip() if i < len(row) else ""
        return value or None
    stamp=retrieved_at or datetime.now(timezone.utc).isoformat(); out=[]
    for rowno,row in enumerate(rows[header_at+1:],header_at+2):
        if not any(str(x).strip() for x in row): continue
        if (get(row,"Type") or "").casefold()!="vessel" or (get(row,"Maritime Restriction") or "").casefold()!="true": continue
        name=get(row,"Name of Individual or Entity")
        if not name: raise ValueError(f"DFAT vessel row {rowno} has no name.")
        imo=get(row,"IMO Number")
        if imo and not re.fullmatch(r"\d{7}",imo): imo=None
        raw={h:(row[i] if i<len(row) else "") for i,h in enumerate(headers) if h}
        out.append({"record_type":"sanctions_designation","source_id":"australia_dfat_consolidated_sanctions","jurisdiction":"AU","source_url":source_url,"retrieved_at":stamp,"subject":{"name":name,"authority_subject_type":"Vessel","imo":imo},"designation":{"reference":get(row,"Reference"),"listing_information":get(row,"Listing Information"),"committees":get(row,"Committees"),"control_date":get(row,"Control Date"),"instrument_of_designation":get(row,"Instrument of Designation"),"targeted_financial_sanction":get(row,"Targeted Financial Sanction"),"maritime_restriction":get(row,"Maritime Restriction"),"designation_basis":"DFAT Maritime Restriction = TRUE"},"raw_source_record":raw,"source_row_number":rowno,"legal_note":"Screening record only; consult the applicable Australian sanctions instrument for legal effect."})
    return out

def ingest_australia_xlsx(url:str,output:Path)->int:
    req=urllib.request.Request(url,headers={"User-Agent":"DarkFleet-AI/0.1 (open-source research)"})
    with urllib.request.urlopen(req,timeout=90) as response: payload=response.read()
    records=normalize_rows(read_first_sheet(payload),source_url=url)
    if not records: raise ValueError("Workbook parsed but contained zero explicit maritime-restriction vessel designations; refusing empty success.")
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open("w",encoding="utf-8") as f:
        for record in records: f.write(json.dumps(record,ensure_ascii=False)+"\n")
    return len(records)
