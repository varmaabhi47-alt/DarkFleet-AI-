const $=id=>document.getElementById(id);let report={},map=null,eventLayer=null,sarLayer=null,showEvents=true,showSar=true;
const pages={overview:["Maritime intelligence overview","A source-backed view of events, identity candidates and satellite review."],events:["Event explorer","Search and filter source event records."],vessels:["Vessel identity candidates","Review identity resolution and sanctions-screening evidence."],satellite:["Satellite review","Inspect optional Sentinel-1 research thumbnails."],sources:["Pipeline health","Inspect source status, timestamps and error details."]};
function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function num(v){return Number(v||0).toLocaleString("en-US")}
function stateClass(s){return s==="permission_denied"?"error":["success","error","skipped_missing_credentials","partial","success_no_candidates"].includes(s)?s:"unknown"}
function statusLabel(s){return ({success:"SUCCESS",error:"ERROR",permission_denied:"PERMISSION DENIED",skipped_missing_credentials:"SKIPPED · NO CREDENTIALS",success_no_candidates:"SUCCESS · NO CANDIDATES",partial:"PARTIAL"})[s]||String(s||"UNKNOWN").replaceAll("_"," ").toUpperCase()}
function validPoint(a,b){a=Number(a);b=Number(b);return Number.isFinite(a)&&Number.isFinite(b)&&a>=-90&&a<=90&&b>=-180&&b<=180}
function go(page){if(!pages[page])return;document.querySelectorAll(".section").forEach(x=>x.classList.toggle("active",x.id==="page-"+page));document.querySelectorAll("[data-page]").forEach(x=>x.classList.toggle("active",x.dataset.page===page));document.querySelectorAll(".mobile-nav [data-go]").forEach(x=>x.classList.toggle("active",x.dataset.go===page));$("page-kicker").textContent=page;$("page-title").textContent=pages[page][0];$("page-desc").textContent=pages[page][1];history.replaceState(null,"","#"+page);if(page==="overview"&&map)setTimeout(()=>map.invalidateSize(),80)}
document.querySelectorAll("[data-page]").forEach(x=>x.addEventListener("click",e=>{e.preventDefault();go(x.dataset.page)}));document.querySelectorAll("[data-go]").forEach(x=>x.addEventListener("click",()=>go(x.dataset.go))); 
function initMap(){if(!window.L)return;map=L.map("map",{worldCopyJump:true,scrollWheelZoom:false}).setView([18,20],2);L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:16,attribution:"© OpenStreetMap"}).addTo(map);eventLayer=L.layerGroup().addTo(map);sarLayer=L.layerGroup().addTo(map)}
function mapPopup(title,detail,url){return "<b>"+esc(title)+"</b><br>"+esc(detail)+(url&&String(url).startsWith("https://")?'<br><a href="'+esc(url)+'" target="_blank" rel="noopener">Open source record</a>':"")}
function drawMap(){if(!map)return;eventLayer.clearLayers();sarLayer.clearLayers();let count=0;for(const e of report.events||[]){const p=e.position||{},lat=e.lat??p.lat,lon=e.lon??p.lon;if(!validPoint(lat,lon))continue;const sar=e.record_type==="sar_unmatched_grid_cell";if(sar&&!showSar||!sar&&!showEvents)continue;const title=sar?"GFW SAR aggregate grid cell":"GFW "+(e.record_type||"event");const detail=sar?num(e.detections)+" aggregated detections · "+(e.date||"date unavailable"):(e.vessel?.name||"Vessel name unavailable")+" · "+(e.start||"time unavailable");L.circleMarker([Number(lat),Number(lon)],{radius:sar?6:5,color:sar?"#f2bd67":"#61d9d0",fillColor:sar?"#f2bd67":"#61d9d0",fillOpacity:.72,weight:1}).bindPopup(mapPopup(title,detail,e.source_url)).addTo(sar?sarLayer:eventLayer);count++}if(showEvents)eventLayer.addTo(map);else map.removeLayer(eventLayer);if(showSar)sarLayer.addTo(map);else map.removeLayer(sarLayer);$("map-count").textContent=count+" mapped records"}
document.querySelectorAll("[data-layer]").forEach(b=>b.addEventListener("click",()=>{if(b.dataset.layer==="events")showEvents=!showEvents;else showSar=!showSar;b.classList.toggle("on",b.dataset.layer==="events"?showEvents:showSar);drawMap()}));
function ageLabel(value){if(!value)return "Timestamp unavailable";const d=Date.parse(value);if(!Number.isFinite(d))return "Timestamp invalid";const mins=Math.max(0,Math.floor((Date.now()-d)/60000));return mins<60?mins+"m ago":mins<1440?Math.floor(mins/60)+"h ago":Math.floor(mins/1440)+"d ago"}
function sourceRows(target,sources){
 const entries=Object.entries(sources||{});
 $(target).innerHTML=entries.length?entries.map(([name,v])=>{
  v=typeof v==="string"?{status:v}:v||{};
  const st=v.status||"unknown";
  const lat=v.latency_seconds!=null?Number(v.latency_seconds).toFixed(2)+"s":"";
  const stamp=v.completed_at||v.retrieved_at||v.checked_at||"";
  const parsedStamp=Date.parse(stamp);
  const age=ageLabel(stamp);
  const freshness=!stamp||!Number.isFinite(parsedStamp)?"unknown":parsedStamp>Date.now()+5*60000?"invalid":Date.now()-parsedStamp>36*3600000?"stale":"fresh";
  const isSuccessful=["success","success_no_candidates"].includes(st);
  const freshnessWarning=isSuccessful&&freshness!=="fresh";
  const displayClass=freshnessWarning?(freshness==="stale"?"stale":freshness==="invalid"?"freshness_invalid":"freshness_unknown"):stateClass(st);
  const displayLabel=freshnessWarning?(freshness==="stale"?"STALE · "+statusLabel(st):freshness==="invalid"?"INVALID TIMESTAMP · "+statusLabel(st):"FRESHNESS UNKNOWN · "+statusLabel(st)):statusLabel(st);
  const detail=v.error?.message||v.error?.reason||v.detail||v.notice||"";
  const freshnessDetail=freshnessWarning?(freshness==="stale"?"Last success is older than 36 hours":freshness==="invalid"?"Source timestamp is in the future":"No valid source timestamp; freshness cannot be confirmed"):"";
  return '<div class="source"><div><div class="source-name">'+esc(name.toUpperCase())+'</div><div class="source-meta">'+esc(lat)+(lat?" · ":"")+esc(age)+(freshnessDetail?" · "+freshnessDetail:"")+(detail?" · "+esc(typeof detail==="string"?detail:JSON.stringify(detail)).slice(0,180):"")+'</div></div><span class="state '+displayClass+'">'+esc(displayLabel)+'</span></div>'
 }).join(""):'<div class="empty-state">No source status was included in this report.</div>';
}
function eventTitle(e){return e.record_type==="sar_unmatched_grid_cell"?"SAR aggregate cell":String(e.record_type||"Event").replaceAll("_"," ")}
function openDetail(title,fields,links=[]){$("detail-content").innerHTML="<h2>"+esc(title)+"</h2><div class='detail-grid'>"+fields.map(([k,v])=>"<div class='detail-field'><small>"+esc(k)+"</small><b>"+esc(v??"Unavailable")+"</b></div>").join("")+"</div>"+(links.length?"<h3>Evidence & provenance</h3>"+links.map(x=>"<div class='evidence'><a class='link' href='"+esc(x)+"' target='_blank' rel='noopener'>"+esc(x)+" ↗</a></div>").join(""):"<div class='evidence'>No source URL was supplied for this record.</div>");$("detail").classList.add("open")}
function maritimeEventFields(e){
 const p=e.position||{},g=e.gap||{},off=g.offPosition||{},on=g.onPosition||{},dist=e.distances||{};
 const regions=Object.entries(e.regions||{}).filter(([k,v])=>Array.isArray(v)&&v.length).map(([k,v])=>k+": "+v.join(", ")).join("; ");
 return [
  ["Record type",e.record_type],["Event ID",e.id],["Vessel name",e.vessel?.name],
  ["IMO",e.vessel?.imo],["MMSI",e.vessel?.ssvid||e.vessel?.mmsi],["Flag",e.vessel?.flag],
  ["Start",e.start],["End",e.end],["Latitude",e.lat??p.lat],["Longitude",e.lon??p.lon],
  ["Region",e.query_region],["Marine-area context",regions||null],
  ["Gap start position",off.lat!=null?String(off.lat)+", "+String(off.lon):null],
  ["Gap end position",on.lat!=null?String(on.lat)+", "+String(on.lon):null],
  ["Gap distance (km)",g.distanceKm],["Gap duration (hours)",g.durationHours],
  ["Implied speed (knots)",g.impliedSpeedKnots],
  ["Provider intentional-disabling indicator",g.intentionalDisabling],
  ["Start distance from shore (km)",dist.startDistanceFromShoreKm],
  ["End distance from shore (km)",dist.endDistanceFromShoreKm],
  ["Start distance from port (km)",dist.startDistanceFromPortKm],
  ["End distance from port (km)",dist.endDistanceFromPortKm],
  ["Detections (aggregate)",e.detections],["Retrieved at",e.retrieved_at]
 ];
}
function eventCard(e){const p=e.position||{};const loc=validPoint(e.lat??p.lat,e.lon??p.lon)?Number(e.lat??p.lat).toFixed(2)+", "+Number(e.lon??p.lon).toFixed(2):"Coordinates unavailable";return '<article class="event-card"><div class="event-top"><span class="event-type">'+esc(eventTitle(e))+'</span><span class="tag">'+esc(e.query_region||"GFW")+'</span></div><div class="event-title">'+esc(e.vessel?.name|| (e.record_type==="sar_unmatched_grid_cell"?"Unmatched SAR grid cell":"Vessel identity unavailable"))+'</div><div class="event-meta">'+esc(e.start||e.date||"Date unavailable")+" · "+esc(loc)+'</div><button class="btn secondary" data-event="'+esc(e.id||"")+'">Inspect record</button></article>'}
function renderEvents(){const q=$("event-search").value.toLowerCase(),t=$("event-type").value;const rows=(report.events||[]).filter(e=>{const hay=JSON.stringify(e).toLowerCase();return hay.includes(q)&&(!t||e.record_type===t)});$("event-count").textContent=num(rows.length)+" records";$("event-list").innerHTML=rows.length?rows.map(eventCard).join(""):'<div class="empty-state">No source records match these filters.</div>';document.querySelectorAll("[data-event]").forEach(b=>b.addEventListener("click",()=>{const e=(report.events||[]).find(x=>String(x.id||"")===b.dataset.event);if(e)openDetail(eventTitle(e),maritimeEventFields(e),[e.source_url].filter(x=>String(x||"").startsWith("https://")))}))}
function tier(v){return v.match_tier||"none"}
function vesselRows(){const q=$("vessel-search").value.toLowerCase(),m=$("match-filter").value,t=$("event-filter").value;const rows=(report.flagged_vessels||[]).filter(v=>[v.name,v.imo,v.mmsi,v.flag,v.event_type].join(" ").toLowerCase().includes(q)&&(!m||tier(v)===m)&&(!t||v.event_type===t));$("vessel-count").textContent=num(rows.length)+" candidates";$("vessel-rows").innerHTML=rows.length?rows.map((v,i)=>'<tr><td><span class="vesselname">'+esc(v.name||"Name unavailable")+'</span><span class="subline">IMO '+esc(v.imo||"—")+' · MMSI '+esc(v.mmsi||"—")+'</span></td><td>'+esc(v.event_type||"—")+'</td><td>'+esc(v.flag||"—")+'</td><td>'+esc(v.sanctions_matches?.length?(v.sanctions_matches[0].match_tier||"candidate"):"No match returned")+'</td><td>'+esc(v.confidence_score==null?"—":Number(v.confidence_score).toFixed(2))+'</td><td><span class="priority">'+esc(v.triage_score??0)+'/100</span><span class="subline">Research priority only</span></td><td><button class="btn secondary" data-vessel="'+i+'">Inspect</button></td></tr>').join(""):'<tr><td colspan="7" class="empty">No candidates match these filters.</td></tr>';document.querySelectorAll("[data-vessel]").forEach(b=>b.addEventListener("click",()=>{const v=rows[Number(b.dataset.vessel)];renderVesselProfile(v);go("vessels");$("vessel-profile").scrollIntoView({behavior:"smooth",block:"start"})}));}

function renderDossierSummary(dossier, dossierPath){
 const field=(label,value)=>'<div class="profile-field"><small>'+esc(label)+'</small><b>'+esc(value??"Not supplied by source")+'</b></div>';
 const localLink=(path,label)=>path?'<a href="'+esc(path)+'" target="_blank" rel="noopener">'+esc(label||"Open JSON")+' ↗</a>':'';
 const safeLink=(url,label)=>String(url||"").startsWith("https://")?'<a href="'+esc(url)+'" target="_blank" rel="noopener">'+esc(label||"Open source")+' ↗</a>':"";
 const evidence=(title,body,url)=>'<div class="profile-evidence"><b>'+esc(title)+'</b><br>'+esc(body||"No additional detail supplied.")+(url?'<br>'+safeLink(url,"View source"):"")+'</div>';
 const identity=dossier.identity||{}, screening=dossier.sanctions_screening||{}, position=dossier.latest_reported_position||{}, track=dossier.track_summary||{}, history=dossier.identity_history_summary||{};
 const exact=Array.isArray(screening.exact_identifier_candidates)?screening.exact_identifier_candidates:[];
 const review=Array.isArray(screening.review_candidates)?screening.review_candidates:[];
 const candidates=[...exact.map(x=>({...x,candidate_label:"Exact identifier candidate"})),...review.map(x=>({...x,candidate_label:"Review candidate"}))];
 const candidateHtml=candidates.map(x=>evidence(
   x.candidate_label||"Sanctions candidate",
   [x.subject_name,x.authority_subject_type,x.jurisdiction,x.designation_reference?"Ref "+x.designation_reference:null,
    x.match_tier,x.matched_fields?.length?"Matched: "+x.matched_fields.join(", "):null]
     .filter(Boolean).join(" · "),
   x.source_url
 )).join("");
 const graph=dossier.owner_operator_company_graph||{}, nodes=Array.isArray(graph.nodes)?graph.nodes:[], edges=Array.isArray(graph.edges)?graph.edges:[];
 const nodeNames=new Map(nodes.map(n=>[n.node_id,n.name||n.identifier||n.node_id]));
 const graphHtml=edges.map(e=>evidence(
   "Reported relationship",
   (nodeNames.get(e.from_node)||e.from_node||"Unknown")+" — "+(e.relationship_type||"relationship")+" → "+(nodeNames.get(e.to_node)||e.to_node||"Unknown"),
   e.source_url
 )).join("");
 const associated=Array.isArray(dossier.associated_party_sanctions_screening)?dossier.associated_party_sanctions_screening:[];
 const associatedHtml=associated.map(x=>evidence(
   "Associated-party candidate",
   [x.reported_party_name,x.relationship_type,x.sanctions_subject_name||x.authority_subject_name,x.match_type,(x.similarity_score??x.name_similarity)!=null?"Similarity "+(x.similarity_score??x.name_similarity):null]
     .filter(Boolean).join(" · "),
   x.source_url||x.sanctions_source_url
 )).join("");
 const conflicts=Array.isArray(dossier.identity_conflicts)?dossier.identity_conflicts:[];
 const conflictHtml=conflicts.map(x=>evidence(
   "Identity conflict · review",
   [x.conflict_type||x.alert_type,x.mmsi,(x.imo_numbers||x.conflicting_imos)?.join(", "),x.explanation].filter(Boolean).join(" · "),
   x.source_url
 )).join("");
 const events=Array.isArray(dossier.maritime_events)?dossier.maritime_events:[];
 const eventHtml=events.slice(0,30).map(x=>evidence(
   x.type||x.record_type||"Maritime event",
   [x.start||x.date,x.end,x.query_region,x.id].filter(Boolean).join(" · "),
   x.source_url
 )).join("");
 const satellite=Array.isArray(dossier.satellite_evidence)?dossier.satellite_evidence:[];
 const satelliteHtml=satellite.map(x=>evidence(
   "Satellite evidence",
   [x.detection_type||x.type||("Candidate "+(x.candidate_id||"")),x.acquired_at||x.acquisition_time||x.timestamp,x.match_status||x.detection_status,x.confidence!=null?"Confidence "+x.confidence:null].filter(Boolean).join(" · "),
   x.source_url
 )).join("");
 const alerts=Array.isArray(dossier.explainable_alerts)?dossier.explainable_alerts:[];
 const alertHtml=alerts.map(x=>evidence(
   (x.severity||"Review")+" · "+(x.alert_type||"Alert"),
   [x.explanation,x.evidence_count!=null?x.evidence_count+" evidence items":null,x.signals_present?.length?"Signals: "+x.signals_present.join(", "):null].filter(Boolean).join(" · "),
   (x.evidence_sources||[])[0]
 )).join("");
 const limitations=Array.isArray(dossier.limitations)?dossier.limitations:[];
 const limitationHtml=limitations.map(x=>'<div class="profile-evidence">'+esc(x)+'</div>').join("");
 const latestPosition=position.latitude!=null&&position.longitude!=null
   ? String(position.latitude)+", "+String(position.longitude)+" · "+String(position.position_timestamp||position.received_at||"time unavailable")
   : "No individual vessel position is supplied in this dossier. Regional AIS presence is not a continuous track.";
 const identityHtml='<div class="profile-grid">'+field("Dossier identity",identity.name||"Name not supplied")+field("IMO",identity.imo)+field("MMSI",identity.mmsi)+field("Call sign",identity.callsign)+field("Flag",identity.flag)+field("Identity basis",dossier.identity_basis)+field("Latest individual position",latestPosition)+field("Track observations",track.observation_count??0)+field("First observed",track.first_observed_at)+field("Last observed",track.last_observed_at)+field("Identity changes requiring review",history.reported_changes_requiring_review??0)+'</div>';
 const screeningStatus=screening.status||"not_screened";
 const screeningHtml='<div class="profile-block"><h3>Sanctions screening · '+esc(screeningStatus)+'</h3>'+field("Snapshot records searched",screening.snapshot_record_count??0)+field("Exact identifier candidates",screening.exact_candidate_count??exact.length)+field("Review candidates",screening.review_candidate_count??review.length)+(candidateHtml||'<div class="empty-state">No candidate match in the supplied sanctions snapshot. This is not legal clearance.</div>')+'<div class="notice">A candidate match requires verification against the issuing authority and vessel identity records. An owner or operator match does not automatically designate the vessel.</div></div>';
 return '<div class="profile-block"><div class="panelhead"><div><h3>Automated vessel dossier summary</h3><p>Source-linked evidence and review indicators; not a legal finding.</p></div><span class="tag">'+(dossier.human_review_required?"Human review required":"No review flag recorded")+'</span></div>'+identityHtml+screeningHtml+
   '<div class="profile-block"><h3>Owner / operator relationship graph</h3>'+(graphHtml||'<div class="empty-state">No source-backed owner/operator relationships supplied.</div>')+'<div class="notice">'+esc(graph.notice||"Reported relationships do not prove beneficial ownership or control.")+'</div></div>'+
   '<div class="profile-block"><h3>Associated-party screening</h3>'+(associatedHtml||'<div class="empty-state">No associated-party sanctions candidates supplied.</div>')+'</div>'+
   '<div class="profile-block"><h3>Identity conflicts</h3>'+(conflictHtml||'<div class="empty-state">No identity conflict recorded in this dossier.</div>')+'</div>'+
   '<div class="profile-block"><h3>Maritime event evidence · '+num(events.length)+' records</h3>'+(eventHtml||'<div class="empty-state">No event records supplied.</div>')+'</div>'+
   '<div class="profile-block"><h3>Satellite evidence</h3>'+(satelliteHtml||'<div class="empty-state">No linked satellite detections supplied. No satellite-to-vessel match is inferred.</div>')+'</div>'+
   '<div class="profile-block"><h3>Explainable alerts</h3>'+(alertHtml||'<div class="empty-state">No explainable alert generated from the supplied evidence.</div>')+'</div>'+
   '<div class="profile-block"><h3>Limitations and review notes</h3>'+(limitationHtml||'<div class="empty-state">No additional limitations supplied.</div>')+'<div class="profile-evidence">'+localLink(dossierPath,"Open dossier JSON")+'</div></div></div>';
}
async function loadDossierSummary(v){
 const container=$("vessel-profile");
 const target=String(v.imo||"")+"|"+String(v.mmsi||"");
 container.dataset.dossierTarget=target;
 const keys=[];
 if(/^\d{7}$/.test(String(v.imo||"")))keys.push("IMO_"+String(v.imo));
 if(/^\d{9}$/.test(String(v.mmsi||"")))keys.push("MMSI_"+String(v.mmsi));
 const panel=$("dossier-panel");
 if(!panel)return;
 if(!keys.length){panel.innerHTML='<div class="empty-state">No stable IMO or MMSI is available to retrieve a vessel dossier.</div>';return;}
 panel.innerHTML='<div class="empty-state">Loading source-linked dossier…</div>';
 for(const key of keys){
  const path="data/dossiers/"+key+".json";
  try{
   const response=await fetch(path+"?ts="+Date.now(),{cache:"no-store"});
   if(!response.ok)continue;
   const dossier=await response.json();
   if(container.dataset.dossierTarget!==target)return;
   const currentPanel=$("dossier-panel");if(currentPanel)currentPanel.innerHTML=renderDossierSummary(dossier,path);
   return;
  }catch(error){
   if(container.dataset.dossierTarget!==target)return;
  }
 }
 if(container.dataset.dossierTarget===target){const currentPanel=$("dossier-panel");if(currentPanel)currentPanel.innerHTML='<div class="empty-state">No published dossier was found for this IMO/MMSI in the current report. This is not evidence that the vessel is absent or risk-free.</div>';}
}

function renderVesselProfile(v){
 const gi=report.gfw_vessel_intelligence||{}, searches=gi.searches||[], allRecords=searches.flatMap(s=>(s.records||[]).map(r=>({...r,search_query:s.query||s.search_query,search_source:s.source})));
 const linked=v.gfw_registry_link||{}, targetId=linked.gfw_vessel_id;
 const registry=allRecords.find(r=>String(r.gfw_vessel_id||r.vessel_id||r.id||"")===String(targetId))||allRecords.find(r=>[r.raw_entry?.selfReportedInfo?.[0]?.imo,r.raw_entry?.registryInfo?.[0]?.imo].includes(v.imo))||null;
 const raw=registry?.raw_entry||{},ais=raw.selfReportedInfo?.[0]||{},reg=raw.registryInfo?.[0]||{},owners=raw.registryOwners||[],auth=raw.registryPublicAuthorizations||raw.registryAuthorizations||[];
 const events=(report.events||[]).filter(e=>String(e.vessel?.imo||"")===String(v.imo||"")||(v.mmsi&&String(e.vessel?.ssvid||e.vessel?.mmsi||"")===String(v.mmsi)));
 const field=(label,value)=>'<div class="profile-field"><small>'+esc(label)+'</small><b>'+esc(value??"Not supplied by source")+'</b></div>';
 const link=(url,label)=>String(url||"").startsWith("https://")?'<a href="'+esc(url)+'" target="_blank" rel="noopener">'+esc(label||"Open source")+' ↗</a>':"";
 const evidence=(title,body,url)=>'<div class="profile-evidence"><b>'+esc(title)+'</b><br>'+esc(body||"No additional detail supplied.")+(url?'<br>'+link(url,"View source"): "")+'</div>';
 const evHtml=events.slice(0,20).map(e=>evidence(eventTitle(e),(e.start||"Time unavailable")+" · "+(e.query_region||"Region unavailable")+" · "+(e.record_type||"event"),e.source_url)).join("");
 const ownerHtml=owners.map(o=>evidence("Reported owner",o.name||o.owner||JSON.stringify(o),o.source_url)).join("");
 const authHtml=auth.map(a=>evidence("Public authorization",a.name||a.authorization||JSON.stringify(a),a.source_url)).join("");
 const urls=[v.source_url,registry?.source_url].filter(x=>String(x||"").startsWith("https://"));
 $("profile-state").textContent="Evidence profile · human review";
 $("vessel-profile").className="";
 $("vessel-profile").innerHTML='<div class="profile-grid">'+field("Vessel name",v.name||ais.shipname||reg.shipname)+field("IMO",v.imo||ais.imo||reg.imo)+field("MMSI / SSVID",v.mmsi||ais.ssvid||reg.ssvid)+field("Reported flag",v.flag||ais.flag||reg.flag)+field("Vessel type",ais.vesselType||reg.vesselType)+field("Identity basis",v.match_tier||"Event candidate")+field("Sanctions match",tier(v))+field("Match confidence",v.confidence_score==null?"Not scored":Number(v.confidence_score).toFixed(2))+field("Research priority",v.triage_score??"Not scored")+field("GFW registry link",linked.status||"No linked registry candidate")+field("GFW vessel ID",targetId)+field("GFW AIS presence",v.gfw_ais_presence?.status||"Not linked")+'</div><div class="profile-block"><h3>Identity and source assessment</h3>'+evidence("Identity match",((v.sanctions_matches||[])[0]?.matched_fields||[]).join(", ")||"No matched fields supplied",null)+evidence("GFW registry match",((linked.match_basis||[]).join(", "))||"No registry match basis supplied",registry?.source_url)+evidence("AIS presence match",(v.gfw_ais_presence?.match_basis||[]).join(", ")||"No AIS-presence link supplied",null)+'</div><div class="profile-block"><h3>Reported ownership and authorizations</h3>'+(ownerHtml||'<div class="empty-state">No owner records supplied by the returned registry response.</div>')+(authHtml||'<div class="empty-state">No authorization records supplied by the returned registry response.</div>')+'</div><div class="profile-block"><h3>Related GFW event evidence · '+num(events.length)+' matched records</h3>'+(evHtml||'<div class="empty-state">No event records in this dashboard sample match the vessel identifiers. This is not proof of no activity.</div>')+'</div><div class="profile-block"><h3>Provenance</h3>'+urls.map(u=>'<div class="profile-evidence">'+link(u,u)+'</div>').join("")+'<div class="notice">This profile combines only evidence present in the published report. Missing registry fields are not inferred. Candidate links are not guaranteed identity matches; aggregated AIS presence is not a continuous track. Human review is required.</div></div><div class="profile-block" id="dossier-panel"><h3>Automated vessel dossier</h3><div class="empty-state">Loading…</div></div>';
 loadDossierSummary(v);
}
function eventFields(v){return [
 ["Event type",v.record_type||v.event_type],["Vessel name",v.vessel?.name||v.name],
 ["IMO",v.vessel?.imo||v.imo],["MMSI",v.vessel?.ssvid||v.vessel?.mmsi||v.mmsi],
 ["Flag",v.vessel?.flag||v.flag],["Identity match",tier(v)],
 ["Match confidence",v.confidence_score],["Research priority",v.triage_score],
 ["Human review required",v.human_review_required],["Event start",v.start||v.event_start],
 ["Latitude",v.position?.lat??v.latitude??v.lat],["Longitude",v.position?.lon??v.longitude??v.lon],
 ["GFW registry link",v.gfw_registry_link?.status],
 ["GFW match basis",(v.gfw_registry_link?.match_basis||[]).join(", ")],
 ["GFW vessel ID",v.gfw_registry_link?.gfw_vessel_id],
 ["GFW registry owners",(v.gfw_registry_link?.registry_owners||[]).map(x=>x.name||x.owner||"").filter(Boolean).join("; ")],
 ["GFW authorization records",(v.gfw_registry_link?.registry_authorizations||[]).length],
 ["GFW AIS presence link",v.gfw_ais_presence?.status],
 ["GFW AIS match basis",(v.gfw_ais_presence?.match_basis||[]).join(", ")],
 ["GFW AIS vessel ID",v.gfw_ais_presence?.gfw_vessel_id],
 ["GFW AIS vessel type",v.gfw_ais_presence?.vessel_type],["GFW AIS flag",v.gfw_ais_presence?.flag],
 ["GFW regional presence hours",v.gfw_ais_presence?.presence_hours],
 ["GFW first AIS transmission",v.gfw_ais_presence?.first_transmission],
 ["GFW last AIS transmission",v.gfw_ais_presence?.last_transmission]
]}
function renderGfwIntel(){
 const gi=report.gfw_vessel_intelligence||{}, records=gi.vessel_records||[], details=gi.vessel_details?.records||[], insight=gi.insights?.data||{}, regions=report.gfw_collection?.regions||{};
 const status=gi.status||"not_run";$("gfw-intel-status").textContent=statusLabel(status);
 const families=Object.keys(insight).filter(k=>k!=="_darkfleet_rate_limit"&&k!=="period");
 const regionRows=Object.entries(regions).map(([name,s])=>{
   const ext=s.extended_events?.status||"not_reported"; const stats=s.event_stats?.data||{};
   const layers=s.fourwings_extra||{};
   const layerText=Object.entries(layers).map(([k,v])=>k+": "+(v.status||"unknown")).join(" · ");
   return '<div class="source"><div><div class="source-name">'+esc(name)+'</div><div class="source-meta">Extended events: '+esc(ext)+' · Stats: '+esc(stats.numEvents??"—")+" events / "+esc(stats.numVessels??"—")+" vessels · "+esc(layerText||"4Wings status unavailable")+'</div></div><span class="state '+stateClass(ext)+'">'+esc(statusLabel(ext))+'</span></div>';
 }).join("");
 const candidates=records.slice(0,30).map((r,i)=>{
   const raw=r.raw_entry||{}, ais=(raw.selfReportedInfo||[])[0]||{}, reg=(raw.registryInfo||[])[0]||{}, owners=raw.registryOwners||[], auth=raw.registryPublicAuthorizations||raw.registryAuthorizations||[];
   return '<article class="evidence"><b>'+esc(ais.shipname||reg.shipname||r.search_query||"GFW registry candidate")+'</b><div class="source-meta">IMO '+esc(ais.imo||reg.imo||"—")+' · MMSI '+esc(ais.ssvid||reg.ssvid||"—")+' · Flag '+esc(ais.flag||reg.flag||"—")+'</div><div class="source-meta">Registry records: '+esc(raw.registryInfoTotalRecords??(raw.registryInfo||[]).length)+' · Owner records: '+owners.length+' · Authorization records: '+auth.length+'</div><div class="source-meta">Search term: '+esc(r.search_query||"—")+' · Candidate only; identity merge not automatic.</div></article>';
 }).join("");
 const insightCounts=families.map(k=>'<div class="source"><div><div class="source-name">'+esc(k)+'</div><div class="source-meta">Provider-returned insight family</div></div><span class="state success">Returned</span></div>').join("");
 $("gfw-intel").innerHTML='<div class="metrics" style="margin:0 0 12px"><div class="metric"><div class="label">Identity searches</div><div class="value">'+num(gi.candidate_search_count||0)+'</div></div><div class="metric"><div class="label">Registry candidates</div><div class="value">'+num(records.length)+'</div></div><div class="metric"><div class="label">Full vessel details</div><div class="value">'+num(details.length)+'</div></div><div class="metric"><div class="label">GFW vessel IDs</div><div class="value">'+num(gi.unique_gfw_vessel_ids||0)+'</div></div><div class="metric"><div class="label">AIS vessel presence rows</div><div class="value">'+num(report.gfw_collection?.ais_presence_vessel_records||0)+'</div></div></div><div class="source-meta">Vessel events screened: '+num(report.gfw_collection?.event_records_received||0)+' total; showing '+num(report.gfw_collection?.event_records_in_dashboard||0)+'. Flagged vessel candidates: '+num(report.flagged_vessels_total||0)+' total; showing '+num(report.flagged_vessels_shown||0)+'. SAR unmatched grid cells: '+num(report.gfw_collection?.sar_unmatched_grid_count||0)+' total; showing '+num(report.gfw_collection?.sar_grid_rows_in_dashboard||0)+'.</div><h3>Regional GFW collection</h3><div class="source-list">'+(regionRows||'<div class="empty-state">No regional source details.</div>')+'</div><h3 style="margin-top:16px">Returned insight families</h3><div class="source-list">'+(insightCounts||'<div class="empty-state">No vessel insight families returned. Check token, identity search results and API status.</div>')+'</div><h3 style="margin-top:16px">Registry candidates</h3><div class="cards">'+(candidates||'<div class="empty-state">No registry search candidates returned.</div>')+'</div><div class="notice">Registry search hits and AIS-presence links are candidates, not automatic identity merges. Vessel-level 4Wings presence is a regional aggregate, not a continuous track or current-position guarantee. Registry records may be incomplete or historical. GFW insight indicators require source and context review; they are not legal determinations. A Vessels API permission error means the GFW_API_TOKEN needs that API permission.</div>';
}
function renderChips(){const rows=report.sar_verifications||[];$("chip-count").textContent=num(rows.length)+" chips";$("m-chips").textContent=num(rows.length);$("chip-grid").innerHTML=rows.length?rows.map(c=>{const src=c.thumbnail_url||c.thumbnail_path||"";const safe=/^(https:\/\/|data\/sar_chips\/[\w.-]+\.png$)/.test(src);return '<article class="chip">'+(safe?'<img loading="lazy" src="'+esc(src)+'" alt="Sentinel-1 review thumbnail">':'<div class="empty-state">Thumbnail unavailable</div>')+'<small>'+esc(c.scene_id||"Scene ID unavailable")+'<br>'+esc(c.acquisition_time||"Time unavailable")+' · '+esc(c.orbit_pass||"Orbit unavailable")+' · '+esc(c.polarization||"Pol unavailable")+'</small></article>'}).join(""):'<div class="empty-state">No GEE review chips in the latest report. This may mean no eligible scenes were found or GEE was skipped.</div>'}
function exportCsv(rows,fields,name){const cell=v=>'"'+String(v??"").replaceAll('"','""')+'"';const csv=[fields.map(x=>cell(x[0])).join(","),...rows.map(r=>fields.map(x=>cell(x[1](r))).join(","))].join("\n");const a=document.createElement("a"),url=URL.createObjectURL(new Blob([csv],{type:"text/csv"}));a.href=url;a.download=name;a.click();URL.revokeObjectURL(url)}
function updateOpsStrip(){const p=report.pipeline_status||{},src=p.sources||{},g=src.gfw||{},a=src.gfw_ais_presence_vessels||{},v=src.gfw_vessel_intelligence||{},sNames=["uk","ofac","un","eu"],sOk=sNames.filter(k=>src[k]?.status==="success").length;const set=(id,val)=>{const n=$(id);if(n)n.textContent=val};set("ops-overall",(p.overall||"unknown").replaceAll("_"," ").toUpperCase());set("ops-gfw-events",num(g.record_count??report.gfw_collection?.event_records_received??0));set("ops-ais",num(a.record_count??report.gfw_collection?.ais_presence_vessel_records??0));set("ops-insights",num(v.insight_records??0));set("ops-sanctions",sOk+"/4 feeds healthy");const denied=(v.errors||[]).flatMap(e=>e.denied_includes||[]);set("ops-note","GFW vessel intelligence: "+(v.status||"not reported")+" · "+(denied.length?denied.length+" insight categories unavailable to this token":"No denied insight categories reported")+" · Earth Engine: "+(src.gee?.status||"not reported")+". Values are source-reported; no synthetic records.");}
function render(){updateOpsStrip();const status=report.pipeline_status||{};const events=report.events||[],vessels=report.flagged_vessels||[],cells=events.filter(x=>x.record_type==="sar_unmatched_grid_cell");$("m-events").textContent=num(events.length);$("m-vessels").textContent=num(vessels.length);$("m-sar").textContent=num(cells.length);const reportStamp=status.completed_at||report.generated_at||report.gfw_collection?.retrieved_at;$("report-time").textContent=reportStamp?new Date(reportStamp).toLocaleString():"Timestamp unavailable";$("report-age").textContent=reportStamp?"Updated "+ageLabel(reportStamp):"";
const overall=status.overall||"unknown";$("connection").textContent="REPORT LOADED · "+overall.toUpperCase();$("overall-status").textContent=statusLabel(overall);const errors=status.errors||[];const banner=$("health-banner");const regionCount=Object.keys(report.gfw_collection?.regions||{}).length;const retrieval=report.gfw_collection?.retrieved_at||"timestamp unavailable";banner.innerHTML="<strong>"+esc(statusLabel(overall))+"</strong><span>Current collection: "+regionCount+" configured maritime regions · daily scheduled run · seven-day query window · GFW AIS presence is delayed by about 96 hours. This is not continuous global live tracking. Retrieved: "+esc(retrieval)+". "+(errors.length?esc(errors.length)+" source issue(s) need attention; see Source health.":"Source-level status is shown below.")+"</span>";sourceRows("source-preview",status.sources);sourceRows("all-sources",status.sources);$("source-errors").innerHTML=errors.length?"<h3>Reported pipeline errors</h3>"+errors.map(e=>'<div class="evidence"><b>'+esc(e.source||"Source")+'</b><br>'+esc(e.reason||e.detail||"No details supplied")+'</div>').join(""):'<div class="empty-state">No pipeline errors were included in the report.</div>';const recent=events.slice(0,4);$("recent-events").innerHTML=recent.length?recent.map(eventCard).join(""):'<div class="empty-state">No event records were returned by the latest query.</div>';renderChips();renderEvents();vesselRows();renderGfwIntel();drawMap();document.querySelectorAll("[data-event]").forEach(b=>b.addEventListener("click",()=>{const e=events.find(x=>String(x.id||"")===b.dataset.event);if(e)openDetail(eventTitle(e),eventFields(e),[e.source_url].filter(x=>String(x||"").startsWith("https://")))}))}
async function load(){ $("connection").textContent="FETCHING REPORT…";try{const r=await fetch("data/latest_report.json?ts="+Date.now(),{cache:"no-store"});if(!r.ok)throw new Error("Report HTTP "+r.status);report=await r.json();try{const g=await fetch("data/gfw_vessel_intelligence.json?ts="+Date.now(),{cache:"no-store"});if(g.ok)report.gfw_vessel_intelligence=await g.json()}catch(e){}render();}catch(e){$("connection").textContent="REPORT UNAVAILABLE";$("health-banner").innerHTML="<strong>REPORT UNAVAILABLE</strong><span>"+esc(e.message)+". Check the GitHub Pages deployment and data/latest_report.json.</span>";$("source-preview").innerHTML='<div class="empty-state">Could not load source status.</div>'}}
["event-search","event-type"].forEach(id=>$(id).addEventListener("input",renderEvents));["vessel-search","match-filter","event-filter"].forEach(id=>$(id).addEventListener("input",vesselRows));$("refresh").addEventListener("click",load);$("close-detail").addEventListener("click",()=>$("detail").classList.remove("open"));$("detail").addEventListener("click",e=>{if(e.target===$("detail"))$("detail").classList.remove("open")});document.addEventListener("keydown",e=>{if(e.key==="Escape")$("detail").classList.remove("open")});
$("export-events").addEventListener("click",()=>{const q=$("event-search").value.toLowerCase(),t=$("event-type").value;const rows=(report.events||[]).filter(e=>JSON.stringify(e).toLowerCase().includes(q)&&(!t||e.record_type===t));exportCsv(rows,[["type",x=>x.record_type],["id",x=>x.id],["name",x=>x.vessel?.name],["IMO",x=>x.vessel?.imo],["MMSI",x=>x.vessel?.ssvid],["flag",x=>x.vessel?.flag],["start",x=>x.start],["latitude",x=>x.position?.lat??x.lat],["longitude",x=>x.position?.lon??x.lon],["source_url",x=>x.source_url]],"darkfleet-events.csv")});
$("export-vessels").addEventListener("click",()=>{const q=$("vessel-search").value.toLowerCase(),m=$("match-filter").value,t=$("event-filter").value;const rows=(report.flagged_vessels||[]).filter(v=>[v.name,v.imo,v.mmsi,v.flag,v.event_type].join(" ").toLowerCase().includes(q)&&(!m||tier(v)===m)&&(!t||v.event_type===t));exportCsv(rows,[["name",x=>x.name],["IMO",x=>x.imo],["MMSI",x=>x.mmsi],["flag",x=>x.flag],["event_type",x=>x.event_type],["match_tier",x=>x.match_tier],["confidence",x=>x.confidence_score],["triage_score",x=>x.triage_score],["source_url",x=>x.source_url]],"darkfleet-vessel-candidates.csv")});
initMap();load();if(location.hash&&pages[location.hash.slice(1)])go(location.hash.slice(1));
