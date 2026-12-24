"""Offline, single-walker adaptation of Yoon et al., Sensors 2021, section 2.3."""
from itertools import product
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from scipy.sparse.csgraph import connected_components
from scipy.optimize import linear_sum_assignment

def snapshots(points, cfg):
    if len(points)<3:
        return []
    tree=cKDTree(points)
    graph=tree.sparse_distance_matrix(tree,cfg.get('link_m',.045),output_type='coo_matrix')
    count,labels=connected_components(graph,directed=False)
    found=[]
    for i in range(count):
        p=points[labels==i]
        if len(p)<3:
            continue
        q=p-p.mean(axis=0)
        _,s,v=np.linalg.svd(q,full_matrices=False)
        width=np.ptp(q@v[0])
        if not cfg.get('min_m',.045)<=width<=cfg.get('max_m',.19):
            continue
        if s[1]/s[0]<cfg.get('bend',.055):
            continue
        # Algebraic circle fit in centred coordinates.
        centre=np.linalg.lstsq(2*q,(q*q).sum(axis=1)-np.mean((q*q).sum(axis=1)),rcond=None)[0]
        radii=np.linalg.norm(q-centre,axis=1)
        if .025<=radii.mean()<=.11 and radii.std()<=.015:
            found.append(p.mean(axis=0)+centre)
    return found

def scans(df,cfg):
    x,y,yaw,offset=[float(cfg[k]) for k in ('x_m','y_m','yaw_deg','offset_s')]
    lo,hi,bottom,top=map(float,cfg['roi_m'])
    if not np.isfinite([x,y,yaw,offset,lo,hi,bottom,top]).all() or lo>=hi or bottom>=top:
        raise ValueError('Invalid scanner calibration or walkway limits')
    d=df[['time_s','angle_deg','range_m']].astype(float)
    if not len(d) or not np.isfinite(d.to_numpy()).all() or (d.range_m<0).any():
        raise ValueError('Expected finite polar scans and nonnegative ranges')
    out=[]
    for t,g in d.groupby('time_s'):
        if len(g)>12000:
            raise ValueError('Check scan timestamp grouping')
        a=np.deg2rad(g.angle_deg.to_numpy()+yaw)
        r=g.range_m.to_numpy()
        X=x+r*np.cos(a)
        Y=y+r*np.sin(a)
        mask=(r>0)&(X>=lo)&(X<=hi)&(Y>=bottom)&(Y<=top)
        out.append((t+offset,snapshots(np.column_stack((X[mask],Y[mask])),cfg)))
    return out

def combine(a,b,limit):
    if not a or not b:
        return [(p,'A') for p in a]+[(p,'B') for p in b]
    d=np.linalg.norm(np.array(a)[:,None]-np.array(b),axis=2)
    rows,cols=linear_sum_assignment(np.where(d<=limit,d,1e5))
    pairs=[(i,j) for i,j in zip(rows,cols) if d[i,j]<=limit]
    out=[((a[i]+b[j])/2,'AB') for i,j in pairs]
    for points,label,used in [(a,'A',{i for i,j in pairs}),(b,'B',{j for i,j in pairs})]:
        for i,p in enumerate(points):
            if i not in used:
                out.append((p,label))
    return out

def track(inputs,config):
    cfg=config['scanners']
    if len(cfg)!=len(inputs) or len(cfg) not in (1,2):
        raise ValueError('Provide one calibration per scanner')
    streams=[scans(d,k) for d,k in zip(inputs,cfg)]
    sync=float(config.get('sync_s',.015))
    gate=float(config.get('merge_m',.065))
    gap=float(config.get('hold_s',.3))
    if not (0<=sync<=.1 and 0<gate<=.2 and 0<gap<=1):
        raise ValueError('Invalid time or distance gate')
    second=streams[1] if len(cfg)==2 else []
    j=0
    state={}
    records=[]
    audit=[]
    for t,A in streams[0]:
        while j<len(second) and second[j][0]<t-sync:
            j+=1
        B=[]
        skew=np.nan
        if j<len(second) and abs(second[j][0]-t)<=sync:
            while j+1<len(second) and abs(second[j+1][0]-t)<abs(second[j][0]-t):
                j+=1
            skew=second[j][0]-t
            B=second[j][1]
            j+=1
        points=combine(A,B,gate)
        log=dict(time_s=t,A=len(A),B=len(B),skew_s=skew,accepted=0,status='missing')
        audit.append(log)
        if state and any(t-z[0]>gap for z in state.values()):
            state={}
        if not state:
            if len(points)!=2 or abs(points[0][0][1]-points[1][0][1])<.09:
                log['status']='awaiting separated pair'
                continue
            ids=sorted(range(2),key=lambda i:-points[i][0][1])
            log['status']='lateral initialization'
        else:
            costs=[]
            for side in ('left','right'):
                prev,p,v=state[side]
                dt=t-prev
                options={-1:4.5}
                for i,(pos,src) in enumerate(points):
                    velocity=(pos-p)/dt
                    score=np.linalg.norm(velocity-v)
                    if np.linalg.norm(velocity)<=5 and score*dt<=.08+3.5*dt:
                        options[i]=score
                costs.append(options)
            ranks=sorted((costs[0][i]+costs[1][k],(i,k)) for i,k in product(*costs) if i!=k or i==-1)
            if len(ranks)>1 and ranks[1][0]-ranks[0][0]<.15:
                log['status']='ambiguous'
                continue
            ids=ranks[0][1]
            log['status']='matched' if -1 not in ids else 'partial or missing'
        for side,i in zip(('left','right'),ids):
            if i<0:
                continue
            pos,source=points[i]
            v=np.zeros(2)
            if side in state:
                prev,p,_=state[side]
                v=(pos-p)/(t-prev)
            state[side]=(t,pos,v)
            records.append((t,side,*pos,source))
            log['accepted']+=1
    return pd.DataFrame(records,columns=['time_s','foot','x_m','y_m','scanner']),pd.DataFrame(audit)

def stationary_steps(tracks,gap=.15):
    """Stationary ankle bouts and alternating steps, independent of force events."""
    bouts=[]
    for side,d in tracks.groupby('foot'):
        d=d.sort_values('time_s')
        t=d.time_s.to_numpy()
        xy=d[['x_m','y_m']].to_numpy()
        dt=np.diff(t)
        slow=(dt<=gap)&(np.linalg.norm(np.diff(xy,axis=0),axis=1)<=.22*dt)
        edges=np.diff(np.r_[0,slow,0])
        for i,j in zip(np.where(edges==1)[0],np.where(edges==-1)[0]):
            if t[j]-t[i]>=.12:
                bouts.append((t[i],side,t[j],*np.median(xy[i:j+1],axis=0)))
    out=pd.DataFrame(sorted(bouts),columns=['start_s','foot','end_s','x_m','y_m'])
    if out.empty:
        return out
    out['stationary_s']=out.end_s-out.start_s
    times=[tracks[tracks.foot==side].time_s.to_numpy() for side in ('left','right')]
    for i in range(1,len(out)):
        a,b=out.iloc[i-1],out.iloc[i]
        def covered(start,end):
            return all(np.diff(np.r_[start,u[(u>start)&(u<end)],end]).max()<=gap for u in times)
        if a.foot==b.foot or not covered(a.start_s,b.start_s):
            continue
        out.loc[i,'step_m']=b.x_m-a.x_m
        out.loc[i,'width_m']=abs(b.y_m-a.y_m)
        out.loc[i,'step_s']=b.start_s-a.start_s
        if i>=2:
            z=out.iloc[i-2]
            if z.foot==b.foot and covered(z.start_s,b.start_s):
                duration=b.start_s-z.start_s
                out.loc[i,'stride_s']=duration
                out.loc[i,'stride_m']=b.x_m-z.x_m
                out.loc[i,'speed_m_s']=(b.x_m-z.x_m)/duration
                out.loc[i,'cadence_spm']=120/duration
    return out
