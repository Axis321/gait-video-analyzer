"""Self-contained local HTML report, no external scripts or network calls."""
from __future__ import annotations
import json
from pathlib import Path
from html import escape

from gait_metrics import METRICS, PHASES, JOINTS, SIDES


def export_report(path, metrics, fps, world_frames, previous=None, force=None):
    prior = (previous or {}).get("extended_gait", {})
    baseline = prior.get("overall", {}) if prior.get("schema_version") == 1 else {}
    prior_rom = prior.get("range_of_motion", {}) if baseline else {}
    def fmt(x):
        return "—" if x is None else f"{x:.2f}"
    rows = []
    for key, title in METRICS.items():
        current = metrics["overall"].get(key)
        old = baseline.get(key)
        # Do not compare calibrated distances with uncalibrated ones.
        delta = current-old if current is not None and isinstance(old, (int,float)) else None
        left, right = (metrics["by_side"][s].get(key) for s in SIDES)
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
    # Subsample 3D display only; full sample data is exported separately.
    step = max(1, len(world_frames)//1800)
    world = world_frames[::step]
    payload = {"fps": fps, "world": world, "worldStep": step,
               "angles": metrics["angle_series"], "curves": metrics["mean_cycle_angles"],
               "contacts": metrics["contact_states"], "events": metrics["events"], "phases": metrics["phase_intervals"], "force": force}
    data = json.dumps(payload, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    force_detail = "No force log supplied. Actual loading and pressure distribution are unavailable."
    if force:
        shares = force["load_share_percent"]
        force_detail = ("Imported vertical forces. Time alignment is user supplied, not independently verified. "
                        + (f"Integrated left/right loading share: {shares[0]:.1f}% / {shares[1]:.1f}%." if shares else "No nonzero force recorded."))
    notes = "".join("<li>"+escape(n)+"</li>" for n in metrics["notes"])
    html = TEMPLATE.replace("{{METRICS}}", "".join(rows)).replace("{{PHASES}}", "".join(phase_rows)).replace("{{ROM}}", "".join(rom_rows)).replace("{{EVENTS}}", "".join(event_rows) or '<tr><td colspan="4">No supported complete cycles.</td></tr>').replace("{{NOTES}}", notes).replace("{{FORCE}}", escape(force_detail)).replace("{{DATA}}", data).replace("{{CAL}}", str(metrics["calibration_pixels_per_metre"])+" px/m" if metrics["calibration_pixels_per_metre"] else "Not calibrated").replace("{{BASELINE}}", "Previous analysis loaded. Compare only recordings of the same patient and acquisition protocol." if baseline else "No compatible previous analysis selected.")
    Path(path).write_text(html, encoding="utf-8")


TEMPLATE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gait analysis report</title><style>
:root{font:15px system-ui;color:#183047;background:#edf2f6;--left:#007e8b;--right:#b65b14}body{margin:0}main{max-width:1100px;margin:auto;padding:24px}header{margin-bottom:24px}h1{font-size:32px;margin-bottom:5px}h2{font-size:20px;margin:0 0 12px}section{background:#fff;border:1px solid #d5dfe7;border-radius:12px;padding:20px;margin:16px 0;overflow:auto}p,li{line-height:1.5;color:#526578}.left{color:var(--left);font-weight:600}.right{color:var(--right);font-weight:600}table{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums}th,td{padding:10px 8px;border-bottom:1px solid #e3eaf0}.reference td{font-size:12px;color:#728292;background:#f7f9fb}th:first-child,td:first-child{text-align:left}thead{color:#536c80;background:#f4f7fa}canvas{width:100%;height:220px;background:#f8fbfd;border-radius:8px;display:block}#pose{height:330px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}button,input{accent-color:#007e8b}button{padding:8px 14px;border-radius:6px;border:1px solid #c3d2dc;background:#e7f1f6;color:#183047;cursor:pointer}input[type=range]{width:100%}.scroll{max-height:310px;overflow:auto}@media(max-width:700px){.grid{grid-template-columns:1fr}main{padding:12px}section{padding:12px}}
</style><main><header><h1>Gait analysis report</h1><p>Experimental video-based measurement · {{CAL}} · Not a clinical diagnosis</p><p><span class="left">● Left leg</span> &nbsp; <span class="right">● Right leg</span></p></header>
<section><h2>Motion playback</h2><div class="grid"><div><canvas id="pose" aria-label="Estimated 3D pose"></canvas><label>Rotate view <input id="rotation" type="range" min="-180" max="180" value="0"></label></div><div><p>Model-inferred 3D skeleton, centred at the hips. This is not calibrated multicamera motion capture.</p><p id="clock">0.00 s</p><p id="phase-now"></p><table><thead><tr><th>Current angle</th><th>Left</th><th>Right</th></tr></thead><tbody id="current"></tbody></table><button id="play">Play</button><label>Video time <input id="time" type="range" min="0" max="0" value="0"></label></div></div></section>
<section><h2>Joint angles during the average gait cycle</h2><p>Signed side-view estimates: flexion / dorsiflexion positive. Each curve is resampled to 0–100% of detected complete strides.</p><label><input type="checkbox" id="trace"> Show full recording instead of average cycle</label><canvas id="hip"></canvas><canvas id="knee"></canvas><canvas id="ankle"></canvas></section>
<section><h2>Joint angles by gait phase (degrees)</h2><p>Mean of available phase samples; some phase boundaries may be estimated from conventional timing. Example references are approximate values from the project brief, not validated diagnostic thresholds.</p><table><thead><tr><th>Phase</th><th>Hip L/R</th><th>Knee L/R</th><th>Ankle L/R</th></tr></thead><tbody>{{PHASES}}</tbody></table></section>
<section><h2>Foot contact events</h2><p>Video-estimated contact state (not force). Vertical ticks identify detected events; uncertain events are omitted.</p><canvas id="contact"></canvas><div class="scroll"><table><thead><tr><th>Time (s)</th><th>Foot</th><th>Event</th><th>Stride %</th></tr></thead><tbody>{{EVENTS}}</tbody></table></div></section>
<section><h2>Vertical force and loading share</h2><p>{{FORCE}}</p><canvas id="force"></canvas><p>Regional plantar pressure and muscle activation are not measured by this report.</p></section>
<section><h2>Spatiotemporal measures and previous visit</h2><p>{{BASELINE}}</p><table><thead><tr><th>Measure</th><th>Left</th><th>Right</th><th>Last visit</th><th>Today</th><th>Change</th><th>Samples</th></tr></thead><tbody>{{METRICS}}</tbody></table></section>
<section><h2>Joint range of motion (degrees)</h2><p>Maximum minus minimum over visible video frames. Change is descriptive, not a clinical determination.</p><table><thead><tr><th>Joint</th><th>Left: last / today</th><th>Right: last / today</th><th>Gap today</th></tr></thead><tbody>{{ROM}}</tbody></table></section>
<section><h2>Measurement limitations</h2><ul>{{NOTES}}</ul><p>Source: <a href="https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker">MediaPipe Pose Landmarker documentation</a>.</p></section></main>
<script type="application/json" id="data">{{DATA}}</script><script>
const d=JSON.parse(document.getElementById('data').textContent), sides=['left','right'], joints=['hip','knee','ankle'], colors=['#007e8b','#b65b14'], n=d.angles.left.hip.length, time=document.getElementById('time'), rot=document.getElementById('rotation');
time.max=Math.max(0,n-1);
function canvas(id){let c=document.getElementById(id), w=c.clientWidth, h=c.clientHeight;c.width=w*devicePixelRatio;c.height=h*devicePixelRatio;let x=c.getContext('2d');x.scale(devicePixelRatio,devicePixelRatio);return [x,w,h]}
function chart(id,series,title,xLabel,range,markers=[],cursor=null){
 let [x,w,h]=canvas(id), pad=48, p=series.flatMap(s=>s.filter(v=>v!==null)), lo=range?range[0]:p.reduce((a,b)=>Math.min(a,b),0), hi=range?range[1]:p.reduce((a,b)=>Math.max(a,b),1);
 if(!Number.isFinite(lo)||!Number.isFinite(hi)||lo===hi){lo=0;hi=1}
 const xx=t=>pad+(w-pad-15)*t, yy=v=>h-30-(h-65)*(v-lo)/(hi-lo);
 x.font='13px system-ui';x.fillStyle='#183047';x.fillText(title,pad,18);
 for(let i=0;i<=4;i++){let v=lo+(hi-lo)*i/4,y=yy(v);x.strokeStyle='#dce6ed';x.beginPath();x.moveTo(pad,y);x.lineTo(w-15,y);x.stroke();x.fillStyle='#526578';x.fillText(v.toFixed(hi-lo<10?1:0),3,y+4)}
 x.fillText(xLabel,pad,h-7);
 series.forEach((s,k)=>{x.strokeStyle=colors[k];x.lineWidth=2;x.beginPath();let drawing=false;s.forEach((v,i)=>{if(v===null){drawing=false;return}let px=xx(i/Math.max(1,s.length-1));if(drawing)x.lineTo(px,yy(v));else x.moveTo(px,yy(v));drawing=true});x.stroke()});
 markers.forEach(m=>{x.strokeStyle=colors[m.side==='left'?0:1];x.globalAlpha=.35;x.beginPath();x.moveTo(xx(m.at),25);x.lineTo(xx(m.at),h-30);x.stroke();x.globalAlpha=1});
 if(cursor!==null){x.strokeStyle='#34495e';x.beginPath();x.moveTo(xx(cursor),25);x.lineTo(xx(cursor),h-30);x.stroke()}
 if(!p.length){x.fillStyle='#526578';x.fillText('No available measurements',pad,55)}
}
function drawPose(i){let [x,w,h]=canvas('pose'), pose=d.world[Math.min(d.world.length-1,Math.round(i/d.worldStep))];if(!pose){x.fillStyle='#526578';x.fillText('No 3D pose for this frame',20,30);return}let a=Number(rot.value)*Math.PI/180, factor=Math.min(h*.57,w*.55), point=p=>[w/2+factor*(p[0]*Math.cos(a)+p[2]*Math.sin(a)), h*.48+factor*p[1]];
 const chains=[[11,13,15],[12,14,16],[11,12],[11,23,24,12],[23,25,27,29,31,27],[24,26,28,30,32,28],[0,11]];
 chains.forEach((chain,k)=>{x.strokeStyle=k===4?colors[0]:k===5?colors[1]:'#7890a0';x.lineWidth=4;for(let j=1;j<chain.length;j++){let p=pose[chain[j-1]],q=pose[chain[j]];if(!p||!q)continue;x.beginPath();x.moveTo(...point(p));x.lineTo(...point(q));x.stroke()}});
 pose.forEach(p=>{if(!p)return;x.fillStyle='#526578';x.beginPath();x.arc(...point(p),2.5,0,Math.PI*2);x.fill()})
}
function update(){let i=Number(time.value);if(document.getElementById('trace').checked)angleCharts();drawPose(i);document.getElementById('clock').textContent=(i/d.fps).toFixed(2)+' s';document.getElementById('phase-now').textContent=sides.map(s=>s+': '+(d.phases[s].find(p=>p[1]<=i&&i<p[2])?.[0]||'unclassified')).join(' · ');document.getElementById('current').innerHTML=joints.map(j=>'<tr><th>'+j+'</th>'+sides.map(s=>'<td class="'+s+'">'+(d.angles[s][j][i]==null?'—':d.angles[s][j][i].toFixed(1)+'°')+'</td>').join('')+'</tr>').join('');
 chart('contact',sides.map(s=>d.contacts[s].map(v=>v===null?null:Number(v))), 'Foot contact (1 = estimated contact)', 'Video start → end', [0,1],d.events.map(e=>({side:e.side,at:e.frame/Math.max(1,n-1)})),i/Math.max(1,n-1));}
function angleCharts(){let trace=document.getElementById('trace').checked;joints.forEach(j=>chart(j,sides.map(s=>trace?d.angles[s][j]:d.curves[s][j]),j[0].toUpperCase()+j.slice(1)+' (degrees)',trace?'Video start → end':'0% → 100% stride',null,[],trace?Number(time.value)/Math.max(1,n-1):null));}function staticCharts(){angleCharts();
 let f=d.force;if(f){let rows=f.samples, start=rows[0][0], end=rows[rows.length-1][0];let resampled=[[],[]], k=0;for(let a=0;a<=500;a++){let t=start+(end-start)*a/500;while(k+1<rows.length-1&&rows[k+1][0]<t)k++;let q=(t-rows[k][0])/(rows[k+1][0]-rows[k][0]);[1,2].forEach(j=>resampled[j-1].push(rows[k][j]+q*(rows[k+1][j]-rows[k][j])))}chart('force',resampled,'Measured vertical force (N)',start.toFixed(2)+' s → '+end.toFixed(2)+' s',null)}else chart('force',[[],[]],'Vertical force','No sensor log',[0,1]);}
document.getElementById('trace').onchange=angleCharts;time.oninput=update;rot.oninput=()=>drawPose(Number(time.value));let timer=null;document.getElementById('play').onclick=function(){if(timer){clearInterval(timer);timer=null;this.textContent='Play';return}if(Number(time.value)>=n-1)time.value=0;this.textContent='Pause';let last=performance.now(),acc=0;timer=setInterval(()=>{let now=performance.now();acc+=(now-last)*d.fps/1000;last=now;let jump=Math.floor(acc);if(jump){acc-=jump;time.value=Math.min(n-1,Number(time.value)+jump);update()}if(Number(time.value)>=n-1){clearInterval(timer);timer=null;this.textContent='Play'}},33)};
window.addEventListener('resize',()=>{staticCharts();update()});staticCharts();update();
</script></html>"""
