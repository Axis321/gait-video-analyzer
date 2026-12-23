"""Self-contained local HTML report, no external scripts or network calls."""
from __future__ import annotations
import json
from pathlib import Path
from html import escape

from gait_metrics import METRICS, PHASES, JOINTS, SIDES


def export_report(path, metrics, fps, world_frames, previous=None, force=None, *, image_frames=None, image_size=None, source_video=None, stage_analysis=None, annotated_video=None):
    prior = (previous or {}).get("extended_gait", {})
    baseline = prior.get("overall", {}) if prior.get("schema_version") == 1 else {}
    prior_rom = prior.get("range_of_motion", {}) if baseline else {}
    def fmt(x):
        return "—" if x is None else f"{x:.2f}"
    rows = []
    primary_rows = []
    for key, title in METRICS.items():
        current = metrics["overall"].get(key)
        old = baseline.get(key)
        # Do not compare calibrated distances with uncalibrated ones.
        delta = current-old if current is not None and isinstance(old, (int,float)) else None
        left, right = (metrics["by_side"][s].get(key) for s in SIDES)
        if key in ("walking_speed_m_s", "step_length_m", "stride_length_m", "cadence_steps_min", "stance_percent"):
            primary_rows.append(f"<tr><th>{escape(title)}</th><td>{fmt(old)}</td><td><strong>{fmt(current)}</strong></td><td>{fmt(delta)}</td></tr>")
        rows.append(f"<tr><th>{escape(title)}</th><td>{fmt(left)}</td><td>{fmt(right)}</td><td>{fmt(old)}</td><td>{fmt(current)}</td><td>{fmt(delta)}</td><td>{metrics['sample_counts'][key]}</td></tr>")
    # Illustrative approximate values provided in the project brief, not diagnostic cutoffs.
    refs = (("20–30", "0", "0"), ("20", "15–20", "−10"),
            ("0", "0–5", "5"), ("−10 to −20", "0", "10"),
            ("0 to −10", "35–40", "−15 to −20"), ("10–15", "60", "−5"),
            ("20–30", "25–30", "0"), ("20–30", "0", "0"))
    phase_rows = []
    for phase, ref in zip(PHASES, refs):
        phase_rows.append("<tr><th>"+phase+"</th>"+"".join(
            f'<td><span class="left">{fmt(metrics["phase_angles"]["left"][phase][j])}</span> / <span class="right">{fmt(metrics["phase_angles"]["right"][phase][j])}</span></td>' for j in JOINTS)+"</tr><tr class=reference><td>Example reference</td>"+"".join(f"<td>{v}°</td>" for v in ref)+"</tr>")
    rom_rows = []
    for j in JOINTS:
        current = [metrics["range_of_motion"][s][j] for s in SIDES]
        old = [prior_rom.get(s, {}).get(j) for s in SIDES]
        vals = [x["range"] if x else None for x in current]
        gap = abs(vals[0]-vals[1]) if None not in vals else None
        rom_rows.append(f"<tr><th>{j.title()}</th><td>{fmt(old[0]['range'] if old[0] else None)} / {fmt(vals[0])}</td><td>{fmt(old[1]['range'] if old[1] else None)} / {fmt(vals[1])}</td><td>{fmt(gap)}</td></tr>")
    event_rows = [f'<tr><td>{e["time_s"]:.3f}</td><td class="{e["side"]}">{e["side"].title()}</td><td>{e["event"]}</td><td>{e["cycle_percent"]:.1f}%</td></tr>' for e in metrics["events"]]
    # Subsample the pose display only; full 3D samples are exported separately.
    step = max(1, len(world_frames)//1800)
    world = world_frames[::step]
    payload = {"fps": fps, "world": world, "worldStep": step,
               "angles": metrics["angle_series"], "curves": metrics["mean_cycle_angles"],
               "contacts": metrics["contact_states"], "events": metrics["events"], "phases": metrics["phase_intervals"], "force": force,
               "image": (image_frames or [])[::step], "imageSize": image_size or [1, 1],
               "stageOrder": list(PHASES), "stagePercent": (stage_analysis or {}).get("aggregate_percentages", {}),
               "dominantStage": (stage_analysis or {}).get("dominant_stage"),
               "sourceVideo": Path(source_video).name if source_video else None}
    data = json.dumps(payload, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    force_detail = "No force log supplied. Actual loading and pressure distribution are unavailable."
    if force:
        shares = force["load_share_percent"]
        force_detail = ("Imported vertical forces. Time alignment is user supplied, not independently verified. "
                        + (f"Integrated left/right loading share: {shares[0]:.1f}% / {shares[1]:.1f}%." if shares else "No nonzero force recorded."))
    notes = "".join("<li>"+escape(n)+"</li>" for n in metrics["notes"])
    source_url = Path(source_video).resolve().as_uri() if source_video else ""
    annotation_url = Path(annotated_video).resolve().as_uri() if annotated_video else ""
    html = TEMPLATE.replace("{{PRIMARY}}", "".join(primary_rows)).replace("{{VIDEO_URL}}", escape(source_url, quote=True)).replace("{{ANNOTATED_URL}}", escape(annotation_url, quote=True)).replace("{{METRICS}}", "".join(rows)).replace("{{PHASES}}", "".join(phase_rows)).replace("{{ROM}}", "".join(rom_rows)).replace("{{EVENTS}}", "".join(event_rows) or '<tr><td colspan="4">No supported complete cycles.</td></tr>').replace("{{NOTES}}", notes).replace("{{FORCE}}", escape(force_detail)).replace("{{DATA}}", data).replace("{{CAL}}", str(metrics["calibration_pixels_per_metre"])+" px/m" if metrics["calibration_pixels_per_metre"] else "Not calibrated").replace("{{BASELINE}}", "Previous analysis loaded. Compare only recordings of the same patient and acquisition protocol." if baseline else "No compatible previous analysis selected.")
    Path(path).write_text(html, encoding="utf-8")


TEMPLATE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gait analysis</title>
<style>
:root{font:15px/1.4 Arial, sans-serif;color:#e4eff0;background:#111e23;--panel:#172a30;--line:#33494f;--muted:#9db6bd;--left:#4bced0;--right:#fb9055;--surface:#21363e}
*{box-sizing:border-box}body{margin:0}main{width:80%;max-width:1100px;margin:34px auto 55px}h1{font-size:clamp(20px,2.6vw,29px);line-height:1.13;margin:0 0 2px;letter-spacing:-.55px}h2{font-size:20px;line-height:1.25;margin:14px 0 7px}h3{font-size:17px;margin:19px 0 8px}p{margin:5px 0 10px;color:var(--muted)}strong{color:#e5f1f2}.left{color:var(--left);font-weight:700}.right{color:var(--right);font-weight:700}
.steps{display:flex;gap:6px;flex-wrap:wrap;margin:14px 0}button{font:inherit;font-weight:700;color:#dce9eb;border:1px solid var(--line);background:transparent;border-radius:4px;padding:7px 10px;cursor:pointer;white-space:nowrap}button:hover{background:#274249}button:disabled{opacity:.35;cursor:default}button[aria-selected=true],button.active{background:#e8f4f1;color:#15282e;border-color:#e8f4f1}button:focus-visible,a:focus-visible,input:focus-visible{outline:2px solid var(--left);outline-offset:2px}
.panel{background:var(--panel);border:1px solid var(--line);min-width:0}.pane[hidden]{display:none}.camera-grid{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;aspect-ratio:1.72;min-height:260px}.cam{position:relative;display:flex;align-items:center;justify-content:center;min-height:0;min-width:0;overflow:hidden;border-bottom:1px solid var(--line);border-right:1px solid var(--line)}.cam:nth-child(2n){border-right:0}.cam:nth-child(n+3){border-bottom:0}.cam-label{position:absolute;left:10px;top:8px;color:#d0e1e3;font-weight:700;font-size:12px;z-index:2}.cam small{font-size:12px;color:#78969e}.cam video{width:100%;height:100%;object-fit:contain}.cam canvas{height:100%}.cam .empty{position:absolute;inset:0;display:grid;place-items:center;color:#8ca4ab}.cam video[hidden],.cam .empty[hidden]{display:none}
canvas{width:100%;height:clamp(280px,45vw,475px);display:block}.small-plot{height:105px}.motion-plot{height:clamp(190px,28vw,300px)}.sync-details{padding:14px 18px}.toolbar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:10px 0 14px}.toolbar .clock{margin-left:auto;color:var(--muted);font-variant-numeric:tabular-nums}.timeline{display:flex;align-items:center;gap:10px;color:var(--muted);font-size:12px}.timeline input{flex:1;min-width:0;accent-color:var(--left)}input[type=range],input[type=checkbox]{accent-color:var(--left)}select{background:var(--panel);color:#e4eff0;border:1px solid var(--line);padding:4px 8px;border-radius:3px}.rotate{display:flex;align-items:center;gap:12px;padding:5px 15px 12px;color:var(--muted);font-size:12px}.rotate input{flex:1}
table{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums;text-align:left}th,td{padding:8px 10px;border-bottom:1px solid var(--line)}th{font-weight:600}thead{color:var(--muted)}.result-table th,.result-table td{padding:17px 12px}.result-table tbody tr{height:72px}.reference td{font-size:12px;color:#9fb8be;padding-top:0;padding-bottom:6px}.reference td:first-child{color:#829da4}.table-scroll{overflow:auto}.scroll{max-height:310px;overflow:auto}.source-links{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:10px 0}a{color:var(--left)}.notice{font-size:13px;color:var(--muted)}.phase-strip{display:flex;height:26px;margin:8px 16px 5px;gap:2px}.phase-seg{background:#30474f;min-width:1px}.phase-seg.selected{background:var(--left)}.phase-caption{margin:10px 16px 15px;font-size:15px;font-weight:700}.force-label{padding:9px 16px;color:var(--muted);font-size:12px}.phase-bars{display:grid;grid-template-columns:minmax(100px,140px) 1fr 54px;gap:8px;align-items:center;margin:12px 0}.bar-track{height:15px;background:#30474f}.bar{height:100%;background:#5e8993}.bar.top{background:var(--left)}.low-key{font-size:12px;color:var(--muted)}.legend{display:flex;gap:14px;font-size:13px;align-items:center}.details{margin-top:12px}details summary{cursor:pointer;color:#bfd4d8;padding:10px 0}
@media(max-width:750px){main{width:94%;margin-top:20px}.steps button{font-size:12px;padding:6px}.toolbar button{font-size:12px}.camera-grid{min-height:230px}.result-table th,.result-table td{padding:10px 5px;font-size:12px}.result-table tbody tr{height:55px}}
</style>
<main><header><h1>What happens after the video reaches the Pi</h1><p>Uploaded walking analysis · <span class="left">Left leg</span> and <span class="right">right leg</span> use these colours throughout. Experimental, not a clinical diagnosis.</p></header>
<nav class="steps" aria-label="Analysis steps">
<button data-step="0" aria-selected="true">1. Videos arrive</button><button data-step="1" aria-selected="false">2. Sync</button><button data-step="2" aria-selected="false">3. Find joints</button><button data-step="3" aria-selected="false">4. Build 3D</button><button data-step="4" aria-selected="false">5. Joint angles</button><button data-step="5" aria-selected="false">6. Foot events</button><button data-step="6" aria-selected="false">7. Report</button>
</nav>
<div class="pane" data-pane="0">
<div class="panel camera-grid"><div class="cam"><span class="cam-label">Camera 1</span><video id="video" src="{{VIDEO_URL}}" muted playsinline preload="metadata"></video><div id="video-empty" class="empty" hidden>Video preview unavailable</div></div><div class="cam"><span class="cam-label">Camera 2</span><small>Not supplied</small></div><div class="cam"><span class="cam-label">Camera 3</span><small>Not supplied</small></div><div class="cam"><span class="cam-label">Camera 4</span><small>Not supplied</small></div></div>
</div>
<div class="pane" data-pane="1" hidden><div class="panel"><canvas id="sync" aria-label="Sensor time alignment"></canvas><div class="sync-details" id="sync-detail"></div></div></div>
<div class="pane" data-pane="2" hidden><div class="panel camera-grid"><div class="cam"><span class="cam-label">Camera 1</span><canvas id="joints2d" aria-label="Detected image-plane landmarks"></canvas></div><div class="cam"><span class="cam-label">Camera 2</span><small>No recording</small></div><div class="cam"><span class="cam-label">Camera 3</span><small>No recording</small></div><div class="cam"><span class="cam-label">Camera 4</span><small>No recording</small></div></div></div>
<div class="pane" data-pane="3" hidden><div class="panel"><canvas id="pose" aria-label="Estimated 3D skeleton"></canvas><label class="rotate">Rotate view <input id="rotation" type="range" min="-180" max="180" value="0"></label></div></div>
<div class="pane" data-pane="4" hidden><div class="panel"><canvas id="pose-angles" class="motion-plot" aria-label="Pose at selected time"></canvas><canvas id="hip" class="small-plot"></canvas><canvas id="knee" class="small-plot"></canvas><canvas id="ankle" class="small-plot"></canvas><label class="rotate"><input type="checkbox" id="trace"> Show full recording instead of average cycle</label></div></div>
<div class="pane" data-pane="5" hidden><div class="panel"><div class="force-label" id="force-label"></div><canvas id="force" aria-label="Vertical force or contact curves"></canvas><div class="phase-strip" id="phase-strip"></div><div class="phase-caption" id="phase-now">Phase now: —</div></div></div>
<div class="pane" data-pane="6" hidden><div class="panel table-scroll"><table class="result-table"><thead><tr><th>Measure</th><th>Last visit</th><th>Today</th><th>Change</th></tr></thead><tbody>{{PRIMARY}}</tbody></table><p class="force-label">{{BASELINE}}</p></div></div>
<div class="toolbar"><button id="back">Back</button><button id="next">Next step</button><button id="all">Play all</button><button id="play">Play walking</button><span class="clock" id="clock">0.00 s</span></div>
<label class="timeline">Video time <input id="time" type="range" min="0" max="0" value="0"></label>
<section class="pane" data-detail="0"><h2>Videos arrive</h2><p id="video-info"></p><div class="source-links"><a id="source-link" href="{{VIDEO_URL}}">Open source video</a><a id="annotated-link" href="{{ANNOTATED_URL}}">Open annotated video</a><label>Choose local preview <input type="file" accept="video/*" id="video-file"></label></div><p class="notice">Only one uploaded camera is supported by this software version. The other views remain empty.</p></section>
<section class="pane" data-detail="1" hidden><h2>Sync</h2><p>Video frame times use the recording clock. Optional force timestamps are shifted by the supplied offset. Automatic stamp-event synchronisation and multiple camera clocks are not implemented.</p></section>
<section class="pane" data-detail="2" hidden><h2>Find joints</h2><p>MediaPipe estimates the joints, hips, knees, ankles, heels and toes in each visible frame of the uploaded video. Unobserved landmarks remain missing.</p></section>
<section class="pane" data-detail="3" hidden><h2>Build 3D</h2><p>Rotate the model-inferred skeleton with the slider or by dragging. Coordinates are centred at the hips. Calibrated four-camera triangulation is not available in this version.</p></section>
<section class="pane" data-detail="4" hidden><h2>Joint angles</h2><p>Video-based signed angle estimates. Positive is flexion or dorsiflexion; negative is extension or plantarflexion where applicable.</p><table><thead><tr><th>Angle right now</th><th class="left">Left</th><th class="right">Right</th></tr></thead><tbody id="current"></tbody></table><h3>Angles in each of the eight phases</h3><p>Left / right with approximate project reference values underneath. Phase boundaries may use timing fallbacks; examples are not diagnostic cutoffs.</p><table><thead><tr><th>Phase</th><th>Hip</th><th>Knee</th><th>Ankle</th></tr></thead><tbody>{{PHASES}}</tbody></table></section>
<section class="pane" data-detail="5" hidden><h2>Foot events</h2><p>{{FORCE}}</p><p>Foot events and eight-phase timing are estimated from video; force curves are measured only if an optional sensor log is supplied. Regional pressure and muscle activation are not measured.</p><label>Foot <select id="foot"><option value="left">Left</option><option value="right">Right</option></select></label><div class="scroll table-scroll"><table><thead><tr><th>Time (s)</th><th>Foot</th><th>Event</th><th>Stride %</th></tr></thead><tbody>{{EVENTS}}</tbody></table></div></section>
<section class="pane" data-detail="6" hidden><h2>Report</h2><p>The walking measurements are compared with a previous recording when one is supplied. A clinician interprets the results. {{CAL}}.</p><p>Muscle activity is not measured; no muscle-activation claims are made.</p><h3>Joint range of motion</h3><table><thead><tr><th>Joint</th><th class="left">Left: last, today</th><th class="right">Right: last, today</th><th>Gap today</th></tr></thead><tbody>{{ROM}}</tbody></table><h3>Gait-phase distribution</h3><p id="dominant"></p><div class="phase-bars" id="distribution"></div><details open><summary>All spatiotemporal measurements</summary><div class="table-scroll"><table><thead><tr><th>Measure</th><th>Left</th><th>Right</th><th>Last visit</th><th>Today</th><th>Change</th><th>Samples</th></tr></thead><tbody>{{METRICS}}</tbody></table></div></details><details><summary>Measurement limitations</summary><ul>{{NOTES}}</ul><p>Source: <a href="https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker">MediaPipe Pose Landmarker documentation</a>.</p></details></section>
</main><script type="application/json" id="data">{{DATA}}</script>
<script>
const d=JSON.parse(document.getElementById('data').textContent), el=id=>document.getElementById(id);
const sides=['left','right'], joints=['hip','knee','ankle'], colors=['#4bced0','#fb9055'], n=d.angles.left.hip.length;
const time=el('time'), rot=el('rotation'), video=el('video');
let active=0, playing=false, tour=false, tourElapsed=0, last=0, accumulator=0, localURL=null;
time.max=Math.max(0,n-1);
function canvas(id){let c=el(id), w=c.clientWidth,h=c.clientHeight;if(w<1||h<1)return null;let px=Math.min(devicePixelRatio||1,2);c.width=Math.round(w*px);c.height=Math.round(h*px);let x=c.getContext('2d');x.scale(px,px);return [x,w,h]}
function notice(x,w,h,msg){x.fillStyle='#9db6bd';x.font='14px Arial';x.textAlign='center';x.fillText(msg,w/2,h/2);x.textAlign='left'}
function chart(id,series,title,xLabel,range,markers=[],cursor=null,compact=false){
 let ctx=canvas(id);if(!ctx)return;let [x,w,h]=ctx,pad=compact?43:46,bottom=compact?13:40,top=compact?17:28;
 let p=series.flatMap(s=>s.filter(v=>v!==null)),lo=range?range[0]:p.reduce((a,b)=>Math.min(a,b),0),hi=range?range[1]:p.reduce((a,b)=>Math.max(a,b),1);
 if(!Number.isFinite(lo)||!Number.isFinite(hi)||lo===hi){lo=0;hi=1}
 const xx=t=>pad+(w-pad-18)*t,yy=v=>h-bottom-(h-top-bottom)*(v-lo)/(hi-lo);
 x.font='12px Arial';x.fillStyle='#adbec3';x.fillText(title,12,compact?15:17);
 for(let i=0;i<=(compact?2:4);i++){let count=compact?2:4,v=lo+(hi-lo)*i/count,y=yy(v);x.strokeStyle='#30474f';x.beginPath();x.moveTo(pad,y);x.lineTo(w-18,y);x.stroke();if(!compact){x.fillStyle='#859da4';x.fillText(v.toFixed(hi-lo<10?1:0),4,y+3)}}
 if(!compact){x.fillStyle='#a9bfc5';x.fillText(xLabel,pad,h-5)}
 series.forEach((s,k)=>{x.strokeStyle=colors[k];x.lineWidth=2;x.beginPath();let drawing=false;s.forEach((v,i)=>{if(v===null){drawing=false;return}let px=xx(i/Math.max(1,s.length-1));if(drawing)x.lineTo(px,yy(v));else x.moveTo(px,yy(v));drawing=true});x.stroke()});
 markers.forEach((m,i)=>{if(m.at<0||m.at>1)return;x.strokeStyle='#8da7ad';x.globalAlpha=.65;x.beginPath();x.moveTo(xx(m.at),top);x.lineTo(xx(m.at),h-bottom+5);x.stroke();x.globalAlpha=1;if(m.label){x.font='10px Arial';x.fillStyle='#c6d9dc';x.fillText(m.label,Math.min(w-65,xx(m.at)+2),h-bottom+14+(i%2)*11)}});
 if(cursor!==null&&cursor>=0&&cursor<=1){x.strokeStyle='#e3ecee';x.lineWidth=1;x.beginPath();x.moveTo(xx(cursor),top);x.lineTo(xx(cursor),h-bottom);x.stroke()}
 if(!p.length)notice(x,w,h,'No available measurements');
}
const chains=[[11,13,15],[12,14,16],[11,12],[11,23,24,12],[23,25,27,29,31,27],[24,26,28,30,32,28]];
function skeleton(x,pose,point,thick=3){chains.forEach((chain,k)=>{x.strokeStyle=k===4?colors[0]:k===5?colors[1]:'#96adb3';x.lineWidth=thick;x.lineCap='round';for(let j=1;j<chain.length;j++){let p=pose[chain[j-1]],q=pose[chain[j]];if(!p||!q)continue;x.beginPath();x.moveTo(...point(p));x.lineTo(...point(q));x.stroke()}});
 if(pose[0]){x.fillStyle='#a2b8bd';x.beginPath();x.arc(...point(pose[0]),thick*2.5,0,Math.PI*2);x.fill()}
 [23,25,27,29,31,24,26,28,30,32].forEach(j=>{if(!pose[j])return;x.fillStyle=j%2?colors[0]:colors[1];x.beginPath();x.arc(...point(pose[j]),thick*.8,0,Math.PI*2);x.fill()});
}
function sampled(list,i){return list?.[Math.min(list.length-1,Math.round(i/d.worldStep))]}
function draw2D(i){let ctx=canvas('joints2d');if(!ctx)return;let [x,w,h]=ctx,pose=sampled(d.image,i);if(!pose){notice(x,w,h,'No visible pose');return}let ar=d.imageSize[0]/Math.max(1,d.imageSize[1]), pw=Math.min(w*.94,h*.94*ar),ph=pw/ar;let point=p=>[(w-pw)/2+p[0]*pw,(h-ph)/2+p[1]*ph];skeleton(x,pose,point,3)}
function drawPose(id,i){let ctx=canvas(id);if(!ctx)return;let [x,w,h]=ctx,pose=sampled(d.world,i);if(!pose){notice(x,w,h,'No estimated 3D pose');return}let a=Number(rot.value)*Math.PI/180;
 let factor=Math.min(h*.66,w*.55),point=p=>[w/2+factor*(p[0]*Math.cos(a)+p[2]*Math.sin(a)),h*.43+factor*p[1]];
 x.strokeStyle='#2a4249';x.lineWidth=1;for(let q=-3;q<=3;q++){x.beginPath();x.moveTo(w*.22+q*w*.075,h*.85);x.lineTo(w*.63+q*w*.075,h*.66);x.stroke()}skeleton(x,pose,point,id==='pose'?4:3)}
function syncGraph(){let ctx=canvas('sync');if(!ctx)return;let [x,w,h]=ctx;let labels=['Camera 1','Camera 2','Camera 3','Camera 4','Force plates','Shoe sensors'];x.font='13px Arial';labels.forEach((label,k)=>{let y=(k+1)*h/7;x.fillStyle='#b5c8cd';x.fillText(label,12,y-7);x.strokeStyle='#30474f';x.beginPath();x.moveTo(110,y);x.lineTo(w-20,y);x.stroke();if(k===0){x.strokeStyle=colors[0];x.beginPath();x.moveTo(110,y);x.lineTo(w-20,y);x.stroke()}else if(k===4&&d.force){let a=d.force.coverage_s[0]*d.fps/Math.max(1,n-1),b=d.force.coverage_s[1]*d.fps/Math.max(1,n-1);x.strokeStyle=colors[1];x.beginPath();x.moveTo(110+(w-130)*Math.max(0,a),y);x.lineTo(110+(w-130)*Math.min(1,b),y);x.stroke()}else{x.fillStyle='#78969e';x.fillText('Not supplied',115,y-7)}})}
function currentCycle(i,side){const list=d.phases[side]||[];const k=list.findIndex(p=>p[1]<=i&&i<p[2]);if(k<0)return null;let from=k;while(from>0&&list[from][0]!==d.stageOrder[0])from--;let entries=list.slice(from,from+8);if(entries.length!==8||entries[0][0]!==d.stageOrder[0])return null;return {entries,start:entries[0][1],end:entries.at(-1)[2],phase:list[k][0]}}
function angles(i){let trace=el('trace').checked,cycle=currentCycle(i,'left'),cur=trace?i/Math.max(1,n-1):cycle?(i-cycle.start)/Math.max(1,cycle.end-cycle.start):null;joints.forEach(j=>chart(j,sides.map(s=>trace?d.angles[s][j]:d.curves[s][j]),j[0].toUpperCase()+j.slice(1),trace?'Video time':'Stride %',null,[],cur,true));el('current').innerHTML=joints.map(j=>'<tr><th>'+j+'</th>'+sides.map(s=>'<td class="'+s+'">'+(d.angles[s][j][i]==null?'—':d.angles[s][j][i].toFixed(1)+'°')+'</td>').join('')+'</tr>').join('')}
function forceGraph(i){let side=el('foot').value,cycle=currentCycle(i,side),start=cycle?cycle.start:0,end=cycle?cycle.end:Math.max(1,n-1),duration=Math.max(1,end-start);
 let markers=d.events.filter(e=>e.side===side&&e.frame>=start&&e.frame<end).map(e=>({at:(e.frame-start)/duration,label:e.event==='Initial contact'?'Heel contact':e.event}));
 let f=d.force,series,range=null,units='Force (N)';if(f){let rows=f.samples,k=0;series=[[],[]];for(let a=0;a<=300;a++){let t=(start+duration*a/300)/d.fps;while(k+1<rows.length-1&&rows[k+1][0]<t)k++;let valid=t>=rows[0][0]&&t<=rows.at(-1)[0],q=(t-rows[k][0])/(rows[k+1][0]-rows[k][0]);[1,2].forEach(j=>series[j-1].push(valid?rows[k][j]+q*(rows[k+1][j]-rows[k][j]):null))}}
 else{units='Estimated foot contact (not force)';range=[0,1];series=sides.map(s=>d.contacts[s].slice(start,end+1).map(v=>v===null?null:Number(v)))}
 el('force-label').textContent=units+' · '+side+' foot cycle'+(cycle?'':' unavailable — full recording');
 chart('force',series,'',cycle?'Stride 0% → 100%':'Video start → end',range,markers,(i-start)/duration);
 let strip=el('phase-strip');strip.replaceChildren();if(cycle){cycle.entries.forEach(p=>{let seg=document.createElement('div');seg.className='phase-seg'+(p[0]===cycle.phase?' selected':'');seg.style.flexGrow=p[2]-p[1];seg.title=p[0];strip.append(seg)});el('phase-now').textContent='Phase now: '+cycle.phase+' ('+Math.round(100*(i-start)/duration)+'% of stride)'}else{el('phase-now').textContent='Phase now: unclassified';}}
function reportBars(){let box=el('distribution');box.replaceChildren();el('dominant').textContent=d.dominantStage?'Most observed: '+d.dominantStage:'No complete classified gait cycles';d.stageOrder.forEach(stage=>{let label=document.createElement('span'),track=document.createElement('div'),fill=document.createElement('div'),v=document.createElement('span'),p=d.stagePercent[stage];label.textContent=stage;track.className='bar-track';fill.className='bar'+(stage===d.dominantStage?' top':'');fill.style.width=(p??0)+'%';v.textContent=p==null?'—':p.toFixed(1)+'%';track.append(fill);box.append(label,track,v)})}
function update(){let i=Number(time.value);el('clock').textContent=(i/d.fps).toFixed(2)+' s';if(active===0){if(video.readyState>0&&Math.abs(video.currentTime-i/d.fps)>.18)video.currentTime=i/d.fps}else if(active===1)syncGraph();else if(active===2)draw2D(i);else if(active===3)drawPose('pose',i);else if(active===4){drawPose('pose-angles',i);angles(i)}else if(active===5)forceGraph(i)}
function setStep(step){active=Math.max(0,Math.min(6,step));document.querySelectorAll('[data-pane]').forEach(p=>p.hidden=Number(p.dataset.pane)!==active);document.querySelectorAll('[data-detail]').forEach(p=>p.hidden=Number(p.dataset.detail)!==active);document.querySelectorAll('[data-step]').forEach(b=>b.setAttribute('aria-selected',String(Number(b.dataset.step)===active)));el('back').disabled=active===0;el('next').disabled=active===6;if(active!==0)video.pause();else if(playing)video.play().catch(()=>{});update()}
function setPlaying(value){playing=value;el('play').textContent=playing?'Pause walking':'Play walking';if(active===0&&playing)video.play().catch(()=>{});else video.pause()}
function setTour(value){tour=value;tourElapsed=0;el('all').classList.toggle('active',tour);el('all').textContent=tour?'Stop tour':'Play all'}
function tick(now){const dt=Math.min(200,Math.max(0,now-(last||now)));last=now;if(playing&&n>1){accumulator+=dt*d.fps/1000;let jump=Math.floor(accumulator);if(jump){accumulator-=jump;time.value=(Number(time.value)+jump)%n;update()}}if(tour){tourElapsed+=dt;if(tourElapsed>=6000){tourElapsed=0;if(active<6)setStep(active+1);else{setTour(false);setPlaying(false)}}}requestAnimationFrame(tick)}
document.querySelectorAll('[data-step]').forEach(b=>b.onclick=()=>{setTour(false);setStep(Number(b.dataset.step))});el('back').onclick=()=>{setTour(false);setStep(active-1)};el('next').onclick=()=>{setTour(false);setStep(active+1)};el('all').onclick=()=>{if(tour){setTour(false);return}setStep(0);time.value=0;setPlaying(true);setTour(true);update()};el('play').onclick=()=>setPlaying(!playing);time.oninput=()=>{if(video.readyState>0)video.currentTime=Number(time.value)/d.fps;update()};rot.oninput=update;el('trace').onchange=update;el('foot').onchange=update;
let drag=null;el('pose').onpointerdown=e=>{drag=e.clientX;el('pose').setPointerCapture(e.pointerId)};el('pose').onpointermove=e=>{if(drag===null)return;rot.value=Math.max(-180,Math.min(180,Number(rot.value)+e.clientX-drag));drag=e.clientX;update()};el('pose').onpointerup=el('pose').onpointercancel=()=>{drag=null};
function videoUnavailable(){video.hidden=true;el('video-empty').hidden=false}video.onerror=videoUnavailable;video.onloadedmetadata=()=>{video.hidden=false;el('video-empty').hidden=true;update()};if(!video.getAttribute('src'))videoUnavailable();el('video-file').onchange=e=>{if(!e.target.files[0])return;if(localURL)URL.revokeObjectURL(localURL);localURL=URL.createObjectURL(e.target.files[0]);video.src=localURL;video.load()};
if(!el('source-link').getAttribute('href'))el('source-link').hidden=true;if(!el('annotated-link').getAttribute('href'))el('annotated-link').hidden=true;
el('video-info').textContent=(d.sourceVideo||'Uploaded recording')+' · '+n.toLocaleString()+' frames · '+d.fps.toFixed(1)+' fps';
el('sync-detail').textContent=d.force?'Force log offset: '+d.force.offset_s+' s (manually supplied). Other sensors not supplied.':'Single video clock only. No force or shoe-sensor timestamps supplied.';
reportBars();setStep(0);window.addEventListener('resize',update);requestAnimationFrame(tick);
</script></html>"""
