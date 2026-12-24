"""Cross-sensor agreement, provenance and optional ankle-position fusion.

All inputs are processed, metric, foot-labelled streams with clock offsets applied.
No automatic calibration, hardware sync, raw scanner tracking or clinical validation.
"""
import numpy as np
import pandas as pd
import analysis as a


def _valid(df):
    return df is not None and not df.empty


def _side(df, foot):
    return df[df.foot == foot].sort_values("time_s") if _valid(df) else pd.DataFrame()


def _rows(df):
    return df.itertuples(index=False) if _valid(df) else ()


def ankle_tracks(pose, lidar, tolerance, limit, planar=False, camera_sigma=None,
                 lidar_sigma=None):
    """One matched record per LiDAR observation, plus unmatched camera observations.
    Compare x only in planar mode. Weighted fusion is opt-in and assumes independent
    isotropic unbiased errors for equivalent physical landmarks. Conflict -> missing.
    """
    cam = pose[pose.joint == "ankle"] if _valid(pose) else None
    weighted = camera_sigma is not None and lidar_sigma is not None
    if weighted and (not np.isfinite([camera_sigma, lidar_sigma]).all() or
                     min(camera_sigma, lidar_sigma) <= 0):
        raise ValueError("Both position uncertainties must be positive and finite")
    rows = []
    dims = ["x_m"] if planar else ["x_m", "y_m"]
    for foot in a.SIDES:
        c, l = _side(cam, foot), _side(lidar, foot)
        def record(t, lr, cr):
            L = np.array([lr[k] for k in dims]) if lr is not None else None
            C = np.array([cr[k] for k in dims]) if cr is not None else None
            dist = float(np.linalg.norm(L-C)) if L is not None and C is not None else np.nan
            if L is not None and C is not None:
                if dist > limit:
                    out, status, source = None, "disagreement", "none"
                elif weighted:
                    wc, wl = 1/camera_sigma**2, 1/lidar_sigma**2
                    out, status, source = (wc*C+wl*L)/(wc+wl), "agreement", "weighted_camera_lidar"
                else:
                    out, status, source = L, "agreement", "lidar"
            elif L is not None:
                out, status, source = L, "single_source", "lidar"
            else:
                out, status, source = C, "single_source", "camera"
            rows.append(dict(time_s=t, foot=foot, x_m=out[0] if out is not None else np.nan,
                y_m=(out[1] if len(dims)==2 and out is not None else
                     (lr.y_m if planar and lr is not None and out is not None else np.nan)),
                source=source, status=status, difference_m=dist,
                lidar_time_s=lr.time_s if lr is not None else np.nan,
                camera_time_s=cr.time_s if cr is not None else np.nan,
                lidar_x_m=lr.x_m if lr is not None else np.nan,
                camera_x_m=cr.x_m if cr is not None else np.nan,
                lidar_y_m=lr.y_m if lr is not None else np.nan,
                camera_y_m=cr.y_m if cr is not None and not planar else np.nan))
        for _, lr in l.iterrows():
            record(lr.time_s, lr, a.nearest(c, lr.time_s, tolerance))
        for _, cr in c.iterrows():
            if a.nearest(l, cr.time_s, tolerance) is None:
                record(cr.time_s, None, cr)
    columns = ["time_s","foot","x_m","y_m","source","status","difference_m",
               "lidar_time_s","camera_time_s","lidar_x_m","camera_x_m","lidar_y_m","camera_y_m"]
    return pd.DataFrame(rows, columns=columns).sort_values(["time_s","foot"])


def force_checks(load, pressure, tolerance, force_limit, cop_limit):
    """Same vertical load measured twice: compare, never sum or average.
    CoP is only compared when both independently have finite loaded CoP coordinates.
    """
    rows=[]
    if not (_valid(load) and _valid(pressure)):
        return pd.DataFrame()
    for foot in a.SIDES:
        l, p = _side(load, foot), _side(pressure, foot)
        for _, r in l.iterrows():
            q = a.nearest(p, r.time_s, tolerance)
            d = float(r.force_n-q.force_n) if q is not None else np.nan
            cop = np.nan
            if q is not None and all(k in r.index and k in q.index for k in ("cop_x_m","cop_y_m")):
                xy = [r.cop_x_m,r.cop_y_m,q.cop_x_m,q.cop_y_m]
                if r.force_n>0 and q.force_n>0 and np.isfinite(xy).all():
                    cop = float(np.hypot(xy[0]-xy[2],xy[1]-xy[3]))
            rows.append(dict(foot=foot,time_s=r.time_s,pressure_time_s=q.time_s if q is not None else np.nan,
                load_n=r.force_n,pressure_n=q.force_n if q is not None else np.nan,
                difference_n=d,force_status="unmatched" if q is None else ("agreement" if abs(d)<=force_limit else "disagreement"),
                cop_difference_m=cop,cop_status="unavailable" if not np.isfinite(cop) else ("agreement" if cop<=cop_limit else "disagreement")))
    return pd.DataFrame(rows)


def contact_candidates(load, pressure, pose, on, off, gap, ground):
    """Independently detect IC/TO from each modality rather than selected events."""
    rows=[]
    for foot in a.SIDES:
        for source, df in (("load",load),("pressure",pressure)):
            sub=_side(df,foot)
            if not sub.empty:
                rows += [dict(foot=foot,event=e,time_s=t,source=source)
                         for t,e in a.crossing_events(sub.time_s,sub.force_n,on,off,gap)]
        p=_side(pose,foot)
        if not p.empty:
            v=p[p.joint.isin(["heel","toe"])].pivot(index="time_s",columns="joint",values="z_m").dropna()
            if set(v.columns)=={"heel","toe"}:
                rows += [dict(foot=foot,event=e,time_s=t,source="camera_height_proxy")
                         for t,e in a.crossing_events(v.index,-v.min(axis=1),-ground,-(ground+.012),gap)]
    return pd.DataFrame(rows,columns=["foot","event","time_s","source"])


def event_checks(candidates, available_sources, event_limit, pairing_window):
    """One-to-one nearest candidate pairing by foot and event type.
    Pairing window is wider than agreement tolerance; unmatched is not agreement.
    Greedy smallest-time difference pairing prevents reusing a candidate.
    """
    rows=[]
    pairs=[("load","pressure"),("load","camera_height_proxy"),("pressure","camera_height_proxy")]
    for primary, secondary in pairs:
        if not {primary,secondary}.issubset(available_sources):continue
        for foot in a.SIDES:
            for kind in ("IC","TO"):
                s=candidates[(candidates.foot==foot)&(candidates.event==kind)]
                x=s.loc[s.source==primary,"time_s"].to_numpy(); y=s.loc[s.source==secondary,"time_s"].to_numpy()
                edges=[]
                for i,t in enumerate(x):
                    for j in range(np.searchsorted(y,t-pairing_window),np.searchsorted(y,t+pairing_window,side="right")):
                        edges.append((abs(t-y[j]),i,j))
                used_x,used_y=set(),set()
                def row(t,u,status):
                    rows.append(dict(foot=foot,event=kind,primary=primary,secondary=secondary,
                        primary_time_s=t,secondary_time_s=u,delta_s=u-t,status=status))
                for d,i,j in sorted(edges):
                    if i in used_x or j in used_y:continue
                    used_x.add(i);used_y.add(j)
                    row(x[i],y[j],"agreement" if d<=event_limit else "disagreement")
                for i,t in enumerate(x):
                    if i not in used_x:row(t,np.nan,"unmatched")
                for j,t in enumerate(y):
                    if j not in used_y:row(np.nan,t,"unmatched")
    return pd.DataFrame(rows)


def summarize(ankles, forces, events):
    rows=[]
    for label,df,status,delta in [
        ("ankle_position",ankles,"status","difference_m"),
        ("vertical_force",forces,"force_status","difference_n"),
        ("centre_of_pressure",forces,"cop_status","cop_difference_m"),
        ("contact_events",events,"status","delta_s")]:
        if not _valid(df):
            rows.append(dict(check=label,agreement=0,disagreement=0,unverified=0,matched=0,rmse=np.nan))
            continue
        v=df[delta].dropna().to_numpy()
        counts=df[status].value_counts()
        yes=int(counts.get("agreement",0));no=int(counts.get("disagreement",0))
        rows.append(dict(check=label,agreement=yes,disagreement=no,unverified=len(df)-yes-no,
                         matched=len(v),rmse=float(np.sqrt(np.mean(v*v))) if len(v) else np.nan))
    return pd.DataFrame(rows)


def annotate_events(selected, checks):
    """Add verification status to each chosen IC/TO without changing primary timing."""
    d=selected.copy()
    d["verification_status"]="not_cross_checked"
    if not _valid(checks):return d
    for i,r in d.iterrows():
        if r.event not in ("IC","TO"):continue
        source={"load-cell vertical force":"load","pressure-derived vertical force":"pressure",
                "camera height proxy":"camera_height_proxy"}.get(r.source)
        if source is None:continue
        c=checks[(checks.foot==r.foot)&(checks.event==r.event)]
        matched=c[((c.primary==source)&np.isclose(c.primary_time_s,r.time_s,rtol=0,atol=1e-9))|
                  ((c.secondary==source)&np.isclose(c.secondary_time_s,r.time_s,rtol=0,atol=1e-9))]
        statuses=set(matched.status)
        if "disagreement" in statuses:d.at[i,"verification_status"]="disagreement"
        elif "unmatched" in statuses:d.at[i,"verification_status"]="incomplete"
        elif statuses=={"agreement"}:d.at[i,"verification_status"]="agreement"
    return d


def cycle_checks(cycles, events, ankles, forces):
    """Audit the supporting observations in each cycle, not a clinical confidence score."""
    rows=[]
    for r in _rows(cycles):
        def window(df):
            return df[(df.time_s>=r.start_s)&(df.time_s<=r.end_s)] if _valid(df) else pd.DataFrame()
        contact=window(events)
        if not contact.empty:
            contact=contact[contact.event.isin(["IC","TO"])]
        ankle=window(ankles)
        force=window(forces)
        def count(df,col,value):
            return int((df[col]==value).sum()) if _valid(df) else 0
        rows.append(dict(foot=r.foot,start_s=r.start_s,end_s=r.end_s,
            contact_agreements=count(contact,"verification_status","agreement"),
            contact_disagreements=count(contact,"verification_status","disagreement"),
            contact_unverified=count(contact,"verification_status","not_cross_checked")+count(contact,"verification_status","incomplete"),
            ankle_conflicts=count(ankle,"status","disagreement"),
            ankle_single_source=count(ankle,"status","single_source"),
            force_conflicts=count(force,"force_status","disagreement"),
            cop_conflicts=count(force,"cop_status","disagreement")))
    return pd.DataFrame(rows)
