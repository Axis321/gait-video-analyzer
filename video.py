"""Offline MediaPipe extraction and calibrated multi-view reconstruction.
All camera matrices must map common world metres to undistorted pixel coordinates.
Constant frame rate recordings only; offsets supplied by the operator.
"""
import numpy as np
import pandas as pd
from analysis import nearest, JOINTS, SIDES
LANDMARKS={"left":{"shoulder":11,"hip":23,"knee":25,"ankle":27,"heel":29,"toe":31},"right":{"shoulder":12,"hip":24,"knee":26,"ankle":28,"heel":30,"toe":32}}

def triangulate(observations,max_error):
    # observations: (3x4 projection, u,v); reject ill-conditioned or high residual.
    if len(observations)<2:return None
    A=np.array([r for P,u,v in observations for r in (u*P[2]-P[0],v*P[2]-P[1])])
    _,s,V=np.linalg.svd(A)
    if s[-2]<1e-9:return None
    X=V[-1]
    if abs(X[3])<1e-9:return None
    X=X/X[3]
    errors=[]
    for P,u,v in observations:
        q=P@X
        if q[2]<=1e-9:return None
        errors.append(np.linalg.norm(q[:2]/q[2]-[u,v]))
    if max(errors)>max_error:return None
    return X[:3],float(np.sqrt(np.mean(np.square(errors))))

def extract(path,model_path,cal,confidence=.5,progress=None):
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import vision
    from mediapipe.tasks import python as tasks
    cap=cv2.VideoCapture(str(path));fps=cap.get(cv2.CAP_PROP_FPS)
    if not cap.isOpened() or not np.isfinite(fps) or fps<=0:raise ValueError("Unreadable video or missing FPS")
    n=cap.get(cv2.CAP_PROP_FRAME_COUNT); rows=[];i=0;last_ms=-1
    opts=vision.PoseLandmarkerOptions(base_options=tasks.BaseOptions(model_asset_path=str(model_path)),running_mode=vision.RunningMode.VIDEO,num_poses=1,min_pose_detection_confidence=confidence,min_pose_presence_confidence=confidence,min_tracking_confidence=confidence)
    try:
        with vision.PoseLandmarker.create_from_options(opts) as lm:
            while True:
                ok,frame=cap.read()
                if not ok:break
                h,w=frame.shape[:2]
                if cal.get("width_px")!=w or cal.get("height_px")!=h:raise ValueError("Video resolution differs from calibration")
                rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
                ms=max(last_ms+1,round(1000*i/fps));last_ms=ms
                res=lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb),ms)
                if res.pose_landmarks:
                    marks=res.pose_landmarks[0]
                    for side,js in LANDMARKS.items():
                        for j,idx in js.items():
                            p=marks[idx]
                            if min(p.visibility,p.presence)<confidence:continue
                            uv=np.array([p.x*w,p.y*h],float)
                            if "K" in cal:
                                K=np.asarray(cal["K"],float);dist=np.asarray(cal.get("distortion",[]),float)
                                uv=cv2.undistortPoints(uv.reshape(1,1,2),K,dist if len(dist) else None,P=K).reshape(2)
                            rows.append((i/fps+float(cal.get("offset_s",0)),side,j,*uv))
                i+=1
                if progress and i%30==0:progress(min(i/max(n,1),1.))
    finally:cap.release()
    return pd.DataFrame(rows,columns=["time_s","foot","joint","u","v"]),fps

def reconstruct(tracks,calibrations,tolerance=.015,max_error=8.):
    if len(tracks)<2:raise ValueError("At least two calibrated views are needed")
    Ps=[np.asarray(c["P"],float) for c in calibrations]
    if any(P.shape!=(3,4) or not np.isfinite(P).all() or np.linalg.matrix_rank(P)<3 for P in Ps):raise ValueError("Invalid camera projection matrix")
    # Use first camera frame times; each joint must appear in >=2 synchronized views.
    times=sorted(tracks[0].time_s.unique())
    subsets=[{(s,j):d[(d.foot==s)&(d.joint==j)].sort_values("time_s") for s in SIDES for j in JOINTS} for d in tracks]
    rows=[]
    for t in times:
        for s in SIDES:
            for j in JOINTS:
                obs=[]
                for P,sub in zip(Ps,subsets):
                    r=nearest(sub[s,j],t,tolerance)
                    if r is not None:obs.append((P,r.u,r.v))
                out=triangulate(obs,max_error)
                if out is not None:
                    xyz,err=out;rows.append((t,s,j,*xyz,err,len(obs)))
    return pd.DataFrame(rows,columns=["time_s","foot","joint","x_m","y_m","z_m","reprojection_px","views"])

def planar(track,cal):
    scale=float(cal["pixels_per_m"]);floor=float(cal["floor_v"]);sign=float(cal["forward_sign"])
    if scale<=0 or sign not in (-1,1):raise ValueError("Invalid single-camera scale or direction")
    out=track.copy();out["x_m"]=sign*(out.u-float(cal.get("origin_u",0)))/scale;out["y_m"]=0.;out["z_m"]=(floor-out.v)/scale
    return out[["time_s","foot","joint","x_m","y_m","z_m"]]
