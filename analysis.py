"""Pure numerical gait analysis. SI units, x forward, y left, z up.
Research prototype, no diagnosis. No inferred missing values or assumed phase durations.
"""
import numpy as np
import pandas as pd

SIDES = ("left", "right")
PHASES = ("Initial contact","Loading response","Midstance","Terminal stance","Pre-swing","Initial swing","Midswing","Terminal swing")
JOINTS = ("hip","knee","ankle","heel","toe","shoulder")
G = 9.80665

def require(df, cols, name):
    missing = set(cols)-set(df.columns)
    if missing: raise ValueError(f"{name}: missing columns {sorted(missing)}")
    if df.empty: raise ValueError(f"{name}: empty input")

def numbers(df, cols, name):
    for c in cols:
        df[c] = pd.to_numeric(df[c], errors="raise")
        if not np.isfinite(df[c]).all(): raise ValueError(f"{name}: nonfinite {c}")
    return df

def time_table(df, cols, name, offset=0):
    d=df.copy()
    require(d, ["time_s",*cols], name)
    numbers(d,["time_s",*cols],name)
    d.time_s += offset
    d=d.sort_values("time_s")
    if d.time_s.duplicated().any(): raise ValueError(f"{name}: timestamps must be unique")
    return d.reset_index(drop=True)

def integrate(t,v):
    t=np.asarray(t,float); v=np.asarray(v,float)
    if len(t)<2 or not np.isfinite(v).all(): return np.nan
    return float(np.sum(np.diff(t)*(v[1:]+v[:-1])/2))

def sensor_grid(raw, kind, offset=0):
    """Long format, validated per-foot assignment supplied by sensor pipeline.
    Explicit zero frames required for each foot; foot='none' allowed only for zero."""
    value="force_n" if kind=="load" else "pressure_kpa"
    d=raw.copy()
    cols=["time_s","cell_id","foot","x_m","y_m",value]
    if kind=="pressure": cols+=["area_m2","region"]
    require(d,cols,kind)
    numbers(d,["time_s","x_m","y_m",value]+(["area_m2"] if kind=="pressure" else []),kind)
    d.time_s+=offset
    if (d[value]<0).any() or (kind=="pressure" and (d.area_m2<=0).any()): raise ValueError("negative force/pressure or nonpositive area")
    if not d.foot.isin(["left","right","none"]).all(): raise ValueError("foot must be left, right or none")
    if ((d.foot=="none") & (d[value]>0)).any(): raise ValueError("Positive unassigned sensor readings: assign foot or exclude invalid trial")
    if d.duplicated(["time_s","cell_id"]).any(): raise ValueError("duplicate sensor cell in frame")
    if kind=="pressure":
        if not d.region.isin(["heel","midfoot","forefoot","toes","none"]).all(): raise ValueError("invalid pressure region")
        if ((d.region=="none") & (d[value]>0)).any(): raise ValueError("positive pressure requires region")
        d["force_n"]=d.pressure_kpa*1000*d.area_m2
    frames=[]
    for (t,side),g in d[d.foot.isin(SIDES)].groupby(["time_s","foot"],sort=True):
        f=g.force_n.to_numpy(); total=f.sum()
        row={"time_s":t,"foot":side,"force_n":total,"cop_x_m":np.dot(f,g.x_m)/total if total>0 else np.nan,"cop_y_m":np.dot(f,g.y_m)/total if total>0 else np.nan}
        if kind=="pressure":
            row.update(peak_kpa=g.pressure_kpa.max(),contact_area_cm2=g.loc[g.pressure_kpa>0,"area_m2"].sum()*1e4)
            for reg in ("heel","midfoot","forefoot","toes"):
                sub=g[g.region==reg]; row[reg+"_n"]=sub.force_n.sum()
                row[reg+"_peak_kpa"]=sub.pressure_kpa.max() if len(sub) else 0.
        frames.append(row)
    out=pd.DataFrame(frames)
    if out.empty: raise ValueError("no assigned foot frames")
    for side in SIDES:
        if set(out[out.foot==side].time_s)!=set(d.time_s): raise ValueError("Every timestamp needs explicit left and right readings, including zero contact frames")
    return d.sort_values("time_s"),out.sort_values(["time_s","foot"])

def bilateral_force(raw,offset=0):
    d=time_table(raw,["left_n","right_n"],"bilateral force",offset)
    if (d[["left_n","right_n"]]<0).any().any(): raise ValueError("negative force")
    return pd.concat([pd.DataFrame({"time_s":d.time_s,"foot":s,"force_n":d[s+"_n"]}) for s in SIDES],ignore_index=True)

def pose_table(raw,offset=0):
    d=raw.copy()
    require(d,["time_s","foot","joint","x_m","y_m","z_m"],"pose")
    # Missing coordinates must be omitted as rows, not silently filled.
    numbers(d,["time_s","x_m","y_m","z_m"],"pose")
    if not d.foot.isin(SIDES).all() or not d.joint.isin(JOINTS).all(): raise ValueError("invalid pose foot/joint")
    d.time_s+=offset
    if d.duplicated(["time_s","foot","joint"]).any(): raise ValueError("duplicate pose joint")
    return d.sort_values("time_s")

def lidar_table(raw,offset=0):
    d=raw.copy();require(d,["time_s","foot","x_m","y_m"],"LiDAR tracks")
    numbers(d,["time_s","x_m","y_m"],"LiDAR tracks");d.time_s+=offset
    if not d.foot.isin(SIDES).all() or d.duplicated(["time_s","foot"]).any(): raise ValueError("LiDAR: invalid foot or duplicate timestamp")
    return d.sort_values("time_s")

def nearest(df,t,tol):
    if df.empty: return None
    a=df.time_s.to_numpy(); i=np.searchsorted(a,t); candidates=[j for j in (i-1,i) if 0<=j<len(a)]
    if not candidates:return None
    j=min(candidates,key=lambda j:abs(a[j]-t))
    return df.iloc[j] if abs(a[j]-t)<=tol else None

def point(pose,side,joint,t,tol):
    if pose is None:return None
    r=nearest(pose[(pose.foot==side)&(pose.joint==joint)],t,tol)
    return None if r is None else r[["x_m","y_m","z_m"]].to_numpy(float)

def crossing_events(t,v,on,off,max_gap):
    """Hysteretic contact transitions; discontinuities reset state."""
    hits=[];state=None;prev=None
    for time,val in zip(t,v):
        if prev is not None and time-prev>max_gap: state=None
        if not np.isfinite(val):state=None;prev=time;continue
        if state is None: state=bool(val>=on)
        elif not state and val>=on: state=True;hits.append((float(time),"IC"))
        elif state and val<=off: state=False;hits.append((float(time),"TO"))
        prev=time
    return hits

def angle(a,b):
    if a is None or b is None:return np.nan
    # signed sagittal-plane angle, x forward and z up
    a=np.asarray(a)[[0,2]];b=np.asarray(b)[[0,2]]
    if np.linalg.norm(a)*np.linalg.norm(b)<1e-9:return np.nan
    return float(np.degrees(np.arctan2(a[0]*b[1]-a[1]*b[0],np.dot(a,b))))

def angles(pose):
    rows=[]
    if pose is None:return pd.DataFrame()
    for (t,s),df in pose.groupby(["time_s","foot"]):
        p={r.joint:np.array([r.x_m,r.y_m,r.z_m]) for r in df.itertuples()}
        def vec(a,b):return p[a]-p[b] if a in p and b in p else None
        thigh=vec("knee","hip"); shin=vec("ankle","knee"); trunk=vec("hip","shoulder"); foot=vec("toe","heel")
        rows.append({"time_s":t,"foot":s,"hip_flex_deg":angle(trunk,thigh),"knee_flex_deg":angle(shin,thigh),"ankle_dorsi_deg":angle(np.array([-shin[2],0,shin[0]]) if shin is not None else None,foot) if foot is not None else np.nan})
    return pd.DataFrame(rows)

def events_and_cycles(force,pressure,pose,lidar,on=20.,off=10.,tol=.035,max_gap=.15,ground_tol=.025,vertical_tol=8., ankle_tracks=None, force_source="vertical force"):
    ev=[];cycles=[]
    contacts={}
    pose_groups={(s,j):d.sort_values("time_s") for (s,j),d in pose.groupby(["foot","joint"])} if pose is not None else {}
    lidar_groups={s:d.sort_values("time_s") for s,d in lidar.groupby("foot")} if lidar is not None else {}
    def point_at(s,j,t):
        r=nearest(pose_groups.get((s,j),pd.DataFrame()),t,tol)
        return None if r is None else r[["x_m","y_m","z_m"]].to_numpy(float)
    motion_times=np.unique(np.concatenate([pose.time_s.unique() if pose is not None else np.array([]),lidar.time_s.unique() if lidar is not None else np.array([]),ankle_tracks.time_s.unique() if ankle_tracks is not None else np.array([])]))
    def add(s,t,e,source):ev.append({"foot":s,"time_s":float(t),"event":e,"source":source})
    for s in SIDES:
        f=force[force.foot==s].sort_values("time_s") if force is not None else None
        if f is not None and len(f):
            hits=crossing_events(f.time_s,f.force_n,on,off,max_gap);src=force_source
        elif pose is not None:
            v=pose[(pose.foot==s)&pose.joint.isin(["heel","toe"])].pivot(index="time_s",columns="joint",values="z_m").dropna()
            if set(v.columns)=={"heel","toe"}:
                hits=crossing_events(v.index,-v.min(axis=1),-ground_tol,-(ground_tol+.012),max_gap);src="camera height proxy"
            else:hits=[];src="camera"
        else:hits=[];src="unavailable"
        contacts[s]=hits
        for t,e in hits:add(s,t,e,src)
    def first(s,e,a,b):
        return next((t for t,k in contacts[s] if k==e and a<t<b),None)
    def segment_valid(df,a,b):
        if df is None or df.empty:return False
        t=np.sort(df.time_s.unique()); sub=t[(t>=a-tol)&(t<=b+tol)]
        return len(sub)>1 and sub[0]<=a+tol and sub[-1]>=b-tol and np.max(np.diff(sub))<=max_gap
    track_groups={s:d.sort_values("time_s") for s,d in ankle_tracks.groupby("foot")} if ankle_tracks is not None else {}
    def position(s,t):
        if ankle_tracks is not None:
            r=nearest(track_groups.get(s,pd.DataFrame()),t,tol)
            return float(r.x_m) if r is not None and np.isfinite(r.x_m) else None
        if lidar is not None:
            r=nearest(lidar_groups.get(s,pd.DataFrame()),t,tol)
            if r is not None:return float(r.x_m)
        p=point_at(s,"ankle",t)
        return None if p is None else float(p[0])
    for s in SIDES:
        other=SIDES[1-SIDES.index(s)]
        ics=[t for t,e in contacts[s] if e=="IC"]
        for a,b in zip(ics,ics[1:]):
            to=first(s,"TO",a,b); opp_to=first(other,"TO",a,b);opp_ic=first(other,"IC",a,b)
            if to is None:continue
            if force is not None and not all(segment_valid(force[force.foot==f],a,b) for f in SIDES):continue
            if force is None and pose is not None and not segment_valid(pose[pose.foot==s],a,b):continue
            # Require anatomically ordered boundaries; never fill missing phase by percentages.
            heel=None;flat=None;pass_t=None;vert=None
            if pressure is not None:
                p=pressure[(pressure.foot==s)&(pressure.time_s>=a)&(pressure.time_s<=to)]
                if len(p) and segment_valid(p,a,to):
                    hp=p.heel_n.to_numpy();front=(p.forefoot_n+p.toes_n).to_numpy();ts=p.time_s.to_numpy()
                    if len(hp) and max(hp)>on:
                        loaded=False
                        for i in range(len(hp)):
                            if hp[i]>=on:loaded=True
                            if loaded and hp[i]<=off:
                                loaded=False
                                if front[i]>=on and opp_to is not None and opp_ic is not None and opp_to<ts[i]<opp_ic:
                                    heel=float(ts[i]);add(s,heel,"Heel rise","regional pressure");break
                    cand=np.where((hp>=on)&(front>=on))[0]
                    if len(cand):flat=float(ts[cand[0]]);add(s,flat,"Heel + forefoot contact","regional pressure")
            if heel is None and pose is not None and opp_to is not None and opp_ic is not None:
                p=pose[(pose.foot==s)&(pose.joint=="heel")&(pose.time_s>opp_to)&(pose.time_s<opp_ic)]
                low=False
                for r in p.itertuples():
                    if r.z_m<=ground_tol:low=True
                    if low and r.z_m>ground_tol+.015:
                        toe=point_at(s,"toe",r.time_s)
                        if toe is not None and toe[2]<=ground_tol:
                            heel=float(r.time_s);add(s,heel,"Heel rise","camera height proxy");break
            times=motion_times[(motion_times>to)&(motion_times<b)]
            prev=None
            for t in times:
                if not to<t<b:continue
                x1,x2=position(s,t),position(other,t)
                if x1 is None or x2 is None:prev=None;continue
                diff=x1-x2
                if prev is not None and prev[1]<0<=diff and t-prev[0]<=max_gap:
                    pass_t=float(t);add(s,pass_t,"Feet adjacent","verified/selected ankle tracks" if ankle_tracks is not None else "LiDAR/camera ankle tracks");break
                prev=(t,diff)
            if pose is not None and pass_t is not None:
                previous=None
                for t in times:
                    if not pass_t<t<b:continue
                    k=point_at(s,"knee",t);an=point_at(s,"ankle",t)
                    if k is None or an is None:previous=None;continue
                    theta=np.degrees(np.arctan2(an[0]-k[0],k[2]-an[2]))
                    if abs(theta)<=vertical_tol or (previous is not None and t-previous[0]<=max_gap and previous[1]*theta<0):
                        vert=float(t);add(s,vert,"Vertical tibia","camera sagittal angle");break
                    previous=(t,theta)
            boundaries=[a,opp_to,heel,opp_ic,to,pass_t,vert,b]
            row={"foot":s,"start_s":a,"end_s":b,"stride_s":b-a,"stance_s":to-a,"swing_s":b-to,"stance_pct":100*(to-a)/(b-a),"swing_pct":100*(b-to)/(b-a)}
            row["double_support_s"]=(opp_to-a)+(to-opp_ic) if opp_to is not None and opp_ic is not None and a<opp_to<opp_ic<to else np.nan
            row["single_support_s"]=opp_ic-opp_to if opp_to is not None and opp_ic is not None and a<opp_to<opp_ic<to else np.nan
            row["initial_contact_s"]=0.
            for i,label in enumerate(PHASES[1:]):
                lo,hi=boundaries[i:i+2]
                row[label+"_s"]=hi-lo if lo is not None and hi is not None and a<=lo<hi<=b else np.nan
            row["complete_phases"]=all(x is not None for x in boundaries) and all(x<y for x,y in zip(boundaries,boundaries[1:]))
            row["heel_to_forefoot_contact_s"]=flat-a if flat is not None else np.nan
            # Spatial lengths: same anatomical landmark at repeated events.
            pa=point_at(s,"heel",a);pb=point_at(s,"heel",b)
            row["stride_length_m"]=float(pb[0]-pa[0]) if pa is not None and pb is not None else np.nan
            previous_opp=[t for t,e in contacts[other] if e=="IC" and t<a]
            if previous_opp:
                prev_ic=previous_opp[-1]
                p2=point_at(other,"heel",prev_ic)
                row["step_length_m"]=float(pa[0]-p2[0]) if pa is not None and p2 is not None else np.nan
                row["step_time_s"]=a-prev_ic
                row["step_width_m"]=abs(float(p2[1]-pa[1])) if pa is not None and p2 is not None else np.nan
            else:row.update(step_length_m=np.nan,step_time_s=np.nan,step_width_m=np.nan)
            xa,xb=position(s,a),position(s,b)
            row["ankle_stride_displacement_m"]=xb-xa if xa is not None and xb is not None else np.nan
            xp=position(other,previous_opp[-1]) if previous_opp else None
            row["ankle_step_displacement_m"]=xa-xp if xa is not None and xp is not None else np.nan
            row["stride_speed_m_s"]=row["stride_length_m"]/(b-a)
            p=pose[(pose.foot==s)&(pose.joint=="toe")&(pose.time_s>to)&(pose.time_s<b)] if pose is not None else None
            row["min_mid_swing_toe_clearance_m"]=p.loc[(p.time_s>=pass_t)&(p.time_s<=vert),"z_m"].min() if p is not None and pass_t is not None and vert is not None else np.nan
            cycles.append(row)
    return pd.DataFrame(ev,columns=["foot","time_s","event","source"]).sort_values("time_s"),pd.DataFrame(cycles)

def force_summary(force,mass,max_gap=.15):
    rows=[]
    if force is None:return pd.DataFrame()
    for s,d in force.groupby("foot"):
        d=d.sort_values("time_s");f=d.force_n.to_numpy();t=d.time_s.to_numpy()
        ok=len(t)>1 and np.max(np.diff(t))<=max_gap
        r={"foot":s,"peak_force_n":f.max(),"peak_pct_bw":100*f.max()/(mass*G) if mass else np.nan,"impulse_ns":integrate(t,f) if ok else np.nan}
        if "cop_x_m" in d:
            p=d[["cop_x_m","cop_y_m"]].to_numpy(float);dt=np.diff(t)
            valid=np.isfinite(p[:-1]).all(axis=1)&np.isfinite(p[1:]).all(axis=1)&(dt<=max_gap)
            ds=np.linalg.norm(np.diff(p,axis=0),axis=1)
            r["cop_path_m"]=float(ds[valid].sum()) if valid.any() else np.nan
            r["cop_mean_speed_m_s"]=float(ds[valid].sum()/dt[valid].sum()) if valid.any() else np.nan
        if "peak_kpa" in d:
            r["peak_pressure_kpa"]=d.peak_kpa.max();r["max_contact_area_cm2"]=d.contact_area_cm2.max()
            for reg in ("heel","midfoot","forefoot","toes"):
                r[reg+"_peak_kpa"]=d[reg+"_peak_kpa"].max()
                r[reg+"_peak_pressure_time_kpa_s"]=integrate(t,d[reg+"_peak_kpa"]) if ok else np.nan
        rows.append(r)
    out=pd.DataFrame(rows)
    if len(out)==2 and out.impulse_ns.notna().all() and out.impulse_ns.sum()>0:
        out["integrated_load_share_pct"]=100*out.impulse_ns/out.impulse_ns.sum()
    return out

def per_contact_force(force,cycles,mass,max_gap=.15,tol=.035):
    rows=[]
    if force is None or cycles.empty:return pd.DataFrame()
    for r in cycles.itertuples():
        a=r.start_s;b=a+r.stance_s
        d=force[(force.foot==r.foot)&(force.time_s>=a)&(force.time_s<=b)].sort_values("time_s")
        if len(d)<2:continue
        t=d.time_s.to_numpy();f=d.force_n.to_numpy();dt=np.diff(t)
        if max(dt)>max_gap or t[0]>a+tol or t[-1]<b-tol:continue
        peak=np.argmax(f);row={"foot":r.foot,"start_s":a,"peak_n":float(f[peak]),"peak_pct_bw":100*f[peak]/(mass*G) if mass else np.nan,"impulse_ns":integrate(t,f),"mean_loading_rate_n_s":(f[peak]-f[0])/(t[peak]-t[0]) if peak>0 else np.nan}
        rows.append(row)
    return pd.DataFrame(rows)

def summarize_cycles(c):
    if c.empty:return pd.DataFrame()
    cols=[x for x in c.select_dtypes(include="number").columns if x not in ["start_s","end_s"]]
    out=c.groupby("foot")[cols].agg(["mean","std","count"])
    out.columns=[" ".join(x) for x in out.columns]
    return out.reset_index()


def phase_angle_means(cycles,ang):
    rows=[]
    if cycles.empty or ang.empty:return pd.DataFrame()
    for r in cycles.to_dict("records"):
        if not r["complete_phases"]:continue
        lo=r["start_s"]
        for p in PHASES[1:]:
            hi=lo+r[p+"_s"]
            d=ang[(ang.foot==r["foot"])&(ang.time_s>=lo)&(ang.time_s<hi)]
            rows.append(dict(foot=r["foot"],cycle_start_s=r["start_s"],phase=p,**{k:d[k].mean() for k in ("hip_flex_deg","knee_flex_deg","ankle_dorsi_deg")}))
            lo=hi
    return pd.DataFrame(rows)

def data_quality(sources):
    rows=[]
    for label,df in sources.items():
        if df is None or df.empty:continue
        t=np.sort(df.time_s.unique())
        intervals=np.diff(t)
        rows.append({"source":label,"unique_timestamps":len(t),"start_s":t[0],"end_s":t[-1],"median_sample_hz":1/np.median(intervals) if len(intervals) else np.nan,"max_gap_s":max(intervals) if len(intervals) else np.nan})
    return pd.DataFrame(rows)
