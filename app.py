"""Local research dashboard. Launch: streamlit run app.py."""
import io
import json
import tempfile
from pathlib import Path
import numpy as np
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import analysis as a
import fusion
import iota
import video

st.set_page_config(page_title="GaitLab | Research workstation",page_icon="🦶",layout="wide")
st.markdown("""<style>
.block-container{max-width:1450px;padding-top:2rem}
[data-testid="stMetric"]{background:white;padding:12px;border:1px solid #dbe3ec;border-radius:10px}
[data-testid="stSidebar"]{border-right:1px solid #dbe3ec}
</style>""",unsafe_allow_html=True)
st.title("GaitLab")
st.caption("Clinical research workstation · multimodal gait analysis")
st.info("Research prototype — not clinically validated. Use de-identified, consented data locally. No automatic disease staging or treatment recommendations.")

def read(file):return pd.read_csv(io.BytesIO(file.getvalue())) if file is not None else None
def download(df,name,label):
    if df is not None and not df.empty:st.download_button(label,df.to_csv(index=False).encode(),name+".csv","text/csv",key="dl-"+name)
def plot_line(df,x,y,color=None,title=None):
    if df is not None and not df.empty and set([x]+([y] if isinstance(y,str) else y)).issubset(df.columns):
        st.plotly_chart(px.line(df,x=x,y=y,color=color,title=title),use_container_width=True)
def show_table(d,name):
    if d is None or d.empty:st.caption("Unavailable — required measurements or complete events were not provided.");return
    st.dataframe(d,use_container_width=True,hide_index=True);download(d,name,"Export "+name.replace("_"," "))

with st.sidebar:
    st.header("Session settings")
    session=st.text_input("De-identified session ID","trial-001")
    mass=st.number_input("Measured body mass (kg; 0 = unknown)",min_value=0.,value=0.,step=1.)
    on=st.number_input("Contact onset threshold (N)",min_value=1.,value=20.)
    off=st.number_input("Contact release threshold (N)",min_value=0.,value=10.)
    tol=st.number_input("Cross-stream matching tolerance (s)",min_value=.001,value=.035,format="%.3f")
    max_gap=st.number_input("Maximum accepted sample gap (s)",min_value=.01,value=.15,format="%.3f")
    ground=st.number_input("Camera contact height tolerance (m)",min_value=.001,value=.025,format="%.3f")
    vert=st.number_input("Vertical tibia tolerance (degrees)",min_value=1.,value=8.)
    st.subheader("Sensor verification")
    force_limit=st.number_input("Force disagreement limit (N)",min_value=0.1,value=30.)
    cop_limit=st.number_input("CoP disagreement limit (m)",min_value=.001,value=.05,format="%.3f")
    ankle_limit=st.number_input("Ankle disagreement limit (m)",min_value=.001,value=.08,format="%.3f")
    event_limit=st.number_input("Event disagreement limit (s)",min_value=.001,value=.05,format="%.3f")
    event_window=st.number_input("Event pairing window (s)",min_value=.001,value=.15,format="%.3f")
    weighted=st.checkbox("Enable calibrated uncertainty-weighted ankle fusion",help="Only for equivalent physical landmarks, calibrated uncertainties, and approximately independent unbiased errors.")
    camera_sigma=st.number_input("Camera position standard uncertainty (m)",min_value=.001,value=.03,format="%.3f",disabled=not weighted)
    lidar_sigma=st.number_input("LiDAR position standard uncertainty (m)",min_value=.001,value=.03,format="%.3f",disabled=not weighted)
    st.caption("Thresholds are initial research settings requiring validation, not clinical standards.")

tabs=st.tabs(["1 · Recordings & inputs","2 · Gait overview","3 · Force & pressure","4 · Motion & joints","5 · Events & comparison","6 · Methods & considerations","7 · Sensor verification"])
with tabs[0]:
    st.subheader("Video recordings")
    st.caption("Upload up to four synchronized, fixed, constant-frame-rate views. Use calibrated geometry for physical measurements.")
    cams=[]
    for i,col in enumerate(st.columns(4)):
        with col:
            v=st.file_uploader(f"Camera {i+1}",type=["mp4","avi","mov"],key=f"cam{i}")
            cams.append(v)
            if v is not None:st.video(v)
            else:st.caption("No recording")
    mode=st.radio("Motion source",["Calibrated pose CSV","Calibrated multi-camera reconstruction","Calibrated side-view video","No motion data"],horizontal=True)
    pose_file=st.file_uploader("Pose coordinates CSV",type="csv",disabled=mode!="Calibrated pose CSV",help="time_s,foot,joint,x_m,y_m,z_m; common metric coordinate frame")
    cal_file=st.file_uploader("Camera calibration JSON",type="json",disabled="video" not in mode.lower() and "multi-camera" not in mode.lower())
    model=st.file_uploader("MediaPipe Pose Landmarker .task model",type=["task"],disabled=mode not in ("Calibrated multi-camera reconstruction","Calibrated side-view video"))
    geometry=st.selectbox("Imported pose geometry",["3D calibrated","2D sagittal plane"],disabled=mode!="Calibrated pose CSV")
    reproj=st.number_input("Maximum accepted multi-view reprojection error (pixels)",min_value=1.,value=8.)
    cam_tol=st.number_input("Camera frame matching tolerance (s)",min_value=.001,value=.015,format="%.3f")
    st.divider()
    st.subheader("Instrumented walkway & LiDAR")
    c1,c2=st.columns(2)
    with c1:
        load_file=st.file_uploader("Load-cell checkerboard CSV",type="csv",help="time_s,cell_id,foot,x_m,y_m,force_n")
        bilateral=st.file_uploader("Alternative bilateral vertical-force CSV",type="csv",help="time_s,left_n,right_n; used only without checkerboard")
        load_offset=st.number_input("Force time offset (s)",value=0.,format="%.3f")
        pressure_file=st.file_uploader("Thin-film pressure mat CSV",type="csv",help="time_s,cell_id,foot,x_m,y_m,pressure_kpa,area_m2,region")
        pressure_offset=st.number_input("Pressure time offset (s)",value=0.,format="%.3f")
    with c2:
        raw_mode=st.checkbox("Process raw LiDAR scans with IOTA")
        lidar_file=st.file_uploader("Scanner A polar CSV" if raw_mode else "Tracked ankle CSV",type="csv")
        lidar_offset=0.
        scanner_b=None
        calibration=None
        if raw_mode:
            scanner_b=st.file_uploader("Optional scanner B polar CSV",type="csv")
            st.caption("time_s,angle_deg,range_m · one common time per sweep. Enter measured scanner poses and clock offsets. Duplicate the scanner entry for B.")
            calibration=st.text_area("LiDAR calibration JSON",json.dumps({"scanners":[{"x_m":0,"y_m":0,"yaw_deg":0,"offset_s":0,"roi_m":[0,8,-.6,.6]}]},indent=2))
            confirmed=st.checkbox("I verified the calibration and +x walking direction, with +y to the walker's left")
        else:
            lidar_offset=st.number_input("LiDAR time offset (s)",value=0.,format="%.3f")
        pose_offset=st.number_input("Imported pose time offset (s)",value=0.,format="%.3f")
        previous=st.file_uploader("Previous session gait cycles CSV",type="csv",help="Exported gait_cycles.csv from the same protocol")
    st.caption("Positive offset is added to the source clock. All streams must use the same floor-aligned metric coordinate system. Foot and region labels must be verified before upload; no automatic raw point-cloud clustering or tile assignment yet.")
    with st.expander("CSV templates and calibration format"):
        templates={
          "pose":"time_s,foot,joint,x_m,y_m,z_m\n",
          "polar":"time_s,angle_deg,range_m\n",
          "lidar":"time_s,foot,x_m,y_m\n",
          "load_cells":"time_s,cell_id,foot,x_m,y_m,force_n\n",
          "pressure":"time_s,cell_id,foot,x_m,y_m,pressure_kpa,area_m2,region\n",
          "bilateral_force":"time_s,left_n,right_n\n"}
        for k,v in templates.items():st.download_button("Download "+k+" template",v,k+".csv","text/csv",key=k)
        st.code('{"cameras": [{"width_px": 1920, "height_px": 1080, "offset_s": 0, "P": [[...],[...],[...]]}]}',language="json")
        st.caption("Multi-view P is a calibrated 3×4 camera projection matrix. Optional K and distortion are supported for undistortion. Single-view JSON camera entry requires pixels_per_m, floor_v, forward_sign (+1 or -1), width_px and height_px. Entries correspond to occupied camera slots in order. Example is a schema, not usable calibration.")
    if st.button("Analyze session",type="primary",use_container_width=True):
        st.session_state.pop("result",None)
        try:
            if off>=on:raise ValueError("Release threshold must be below onset threshold.")
            if mode=="Calibrated pose CSV" and pose_file is None and not any((load_file,bilateral,pressure_file,lidar_file)):
                raise ValueError("Upload at least one measurement source.")
            pose=None;planar=False
            if mode=="Calibrated pose CSV" and pose_file is not None:
                pose=a.pose_table(read(pose_file),pose_offset);planar=geometry=="2D sagittal plane"
            elif mode in ("Calibrated multi-camera reconstruction","Calibrated side-view video"):
                selected=[v for v in cams if v is not None]
                if cal_file is None or model is None or len(selected)< (2 if mode=="Calibrated multi-camera reconstruction" else 1):raise ValueError("Video analysis requires videos, calibration and .task model.")
                cal=json.loads(cal_file.getvalue())["cameras"]
                if len(cal)!=len(selected):raise ValueError("Calibration count does not match uploaded videos.")
                if mode=="Calibrated side-view video" and len(selected)!=1:raise ValueError("Side-view mode requires exactly one video.")
                tracks=[]
                with tempfile.TemporaryDirectory() as folder:
                    m=Path(folder)/"pose.task";m.write_bytes(model.getvalue())
                    for i,(v,c) in enumerate(zip(selected,cal)):
                        p=Path(folder)/f"camera{i}{Path(v.name).suffix.lower()}";p.write_bytes(v.getvalue())
                        bar=st.progress(0.,text=f"Extracting landmarks from camera {i+1}")
                        tr,fps=video.extract(p,m,c,progress=bar.progress);tracks.append(tr);bar.progress(1.)
                if mode=="Calibrated side-view video":pose=video.planar(tracks[0],cal[0]);planar=True
                else:pose=video.reconstruct(tracks,cal,cam_tol,reproj)
                if pose.empty:raise ValueError("No reliable reconstructed landmarks. Check recording and calibration.")
            raw_load=load=raw_pressure=pressure=lidar=None
            if load_file:raw_load,load=a.sensor_grid(read(load_file),"load",load_offset)
            elif bilateral:load=a.bilateral_force(read(bilateral),load_offset)
            if pressure_file:raw_pressure,pressure=a.sensor_grid(read(pressure_file),"pressure",pressure_offset)
            audit=None
            if raw_mode:
                if not confirmed or lidar_file is None:
                    raise ValueError("Verify scanner geometry and supply A before tracking.")
                inputs=[read(lidar_file)]
                if scanner_b is not None:
                    inputs.append(read(scanner_b))
                lidar,audit=iota.track(inputs,json.loads(calibration))
                if lidar.empty:
                    st.dataframe(audit)
                    raise ValueError("No separated ankle pair. Review ROI, scan density and calibration.")
            elif lidar_file:
                lidar=a.lidar_table(read(lidar_file),lidar_offset)
            proxies=iota.stationary_steps(lidar,max_gap) if lidar is not None else None
            force=load if load is not None else pressure
            if all(x is None for x in (pose,force,lidar)):raise ValueError("No usable measurement source supplied.")
            if event_window<event_limit:raise ValueError("Event pairing window must be at least the event disagreement limit.")
            settings=dict(match_tolerance_s=tol,force_limit_n=force_limit,cop_limit_m=cop_limit,ankle_limit_m=ankle_limit,
                          event_limit_s=event_limit,event_pairing_window_s=event_window,weighted=weighted,
                          camera_sigma_m=camera_sigma if weighted else None,lidar_sigma_m=lidar_sigma if weighted else None,
                          force_offset_s=load_offset,pressure_offset_s=pressure_offset,lidar_offset_s=lidar_offset,pose_offset_s=pose_offset,
                          contact_on_n=on,contact_off_n=off,max_gap_s=max_gap,ground_m=ground,vertical_degrees=vert)
            settings["scanner_config"]=json.loads(calibration) if raw_mode else None
            ankles=fusion.ankle_tracks(pose,lidar,tol,ankle_limit,planar,settings["camera_sigma_m"],settings["lidar_sigma_m"])
            force_checks=fusion.force_checks(load,pressure,tol,force_limit,cop_limit)
            candidates=fusion.contact_candidates(load,pressure,pose,on,off,max_gap,ground)
            available={name for name,df in (("load",load),("pressure",pressure),("camera_height_proxy",pose)) if df is not None and not df.empty}
            event_checks=fusion.event_checks(candidates,available,event_limit,event_window)
            quality=fusion.summarize(ankles,force_checks,event_checks)
            events,cycles=a.events_and_cycles(force,pressure,pose,lidar,on,off,tol,max_gap,ground,vert,
                ankle_tracks=ankles,force_source="load-cell vertical force" if load is not None else "pressure-derived vertical force")
            events=fusion.annotate_events(events,event_checks)
            cycle_verification=fusion.cycle_checks(cycles,events,ankles,force_checks)
            if planar and not cycles.empty:cycles["step_width_m"]=np.nan
            angles=a.angles(pose)
            st.session_state.result=dict(scan_audit=audit,proxies=proxies,pose=pose,planar=planar,load=load,pressure=pressure,raw_load=raw_load,raw_pressure=raw_pressure,lidar=lidar,events=events,cycles=cycles,angles=angles,mass=mass,gap=max_gap,tol=tol,session=session,prior=read(previous),ankles=ankles,force_checks=force_checks,candidates=candidates,event_checks=event_checks,verification=quality,verification_settings=settings,cycle_verification=cycle_verification)
            st.success("Analysis complete. Open the result tabs.")
        except Exception as e:st.error(f"Analysis stopped: {e}")

r=st.session_state.get("result")
if r is not None:
    c=r["cycles"];ev=r["events"];pose=r["pose"];load=r["load"];pr=r["pressure"];ang=r["angles"];ld=r["lidar"]
    with tabs[1]:
        if r["verification"].disagreement.sum():
            st.warning("Sensor disagreements detected. Review Sensor verification before interpreting results; primary force events are retained as unverified and conflicting ankle samples are withheld.")
        st.subheader("Session overview · "+r["session"])
        show_table(a.data_quality({"pose":pose,"load":load,"pressure":pr,"LiDAR":ld}),"data_quality")
        if c.empty:st.warning("No complete gait cycles detected. Check sensor coverage, thresholds and alignment.")
        else:
            cols=st.columns(4)
            cols[0].metric("Complete strides",len(c))
            mean=c.stride_speed_m_s.mean();cols[1].metric("Mean stride speed",f"{mean:.2f} m/s" if np.isfinite(mean) else "Unavailable")
            cadence=120/c.stride_s.mean();cols[2].metric("Estimated cadence",f"{cadence:.1f} steps/min")
            cols[3].metric("All eight boundaries",f"{int(c.complete_phases.sum())}/{len(c)}")
            st.subheader("Bilateral phase duration")
            full=c[c.complete_phases]
            if not full.empty:
                pct=full.copy()
                for p in a.PHASES[1:]:pct[p]=100*pct[p+"_s"]/pct.stride_s
                chart=pct.groupby("foot")[list(a.PHASES[1:])].mean().reset_index().melt("foot",var_name="Phase",value_name="% of cycle")
                st.plotly_chart(px.bar(chart,x="foot",y="% of cycle",color="Phase",barmode="stack"),use_container_width=True)
                for s,d in chart.groupby("foot"):
                    peak=d.loc[d["% of cycle"].idxmax()];st.write(f"**{s.title()} longest phase:** {peak.Phase} ({peak['% of cycle']:.1f}%). Initial contact is an event of zero duration.")
            else:st.caption("No fully observed eight-phase cycles; partial times remain in the table without artificial percentages.")
            st.subheader("Step and stride measurements")
            show_table(c,"gait_cycles")
            st.subheader("Mean, variability and valid counts")
            show_table(a.summarize_cycles(c),"cycle_statistics")
            if set(c.foot)==set(a.SIDES):
                m=c.groupby("foot").mean(numeric_only=True); rows=[]
                for k in ("stride_s","stance_s","swing_s","stride_length_m","step_length_m"):
                    l,rr=m.loc["left",k],m.loc["right",k];den=(abs(l)+abs(rr))/2
                    rows.append({"metric":k,"left":l,"right":rr,"absolute_symmetry_index_pct":100*abs(l-rr)/den if den>0 else np.nan})
                show_table(pd.DataFrame(rows),"asymmetry")
    with tabs[2]:
        st.subheader("Vertical ground reaction force")
        f=load if load is not None else pr
        plot_line(f,"time_s","force_n","foot","Vertical force (N)")
        show_table(a.force_summary(load,r["mass"],r["gap"]),"load_summary")
        show_table(a.per_contact_force(f,c,r["mass"],r["gap"],r["tol"]),"contact_force")
        if f is not None:
            wide=f.pivot(index="time_s",columns="foot",values="force_n").dropna();total=wide.sum(axis=1).replace(0,np.nan)
            if set(wide.columns)==set(a.SIDES):plot_line((100*wide.div(total,axis=0)).reset_index(),"time_s",["left","right"],title="Instantaneous load share (%)")
        for label,df in (("Checkerboard",load),("Pressure mat",pr)):
            if df is not None and "cop_x_m" in df:
                st.subheader(label+" centre of pressure")
                st.plotly_chart(px.line(df.sort_values("time_s"),x="cop_x_m",y="cop_y_m",color="foot",hover_data=["time_s"],title="CoP trajectory (m)"),use_container_width=True)
                download(df,label.lower().replace(" ","_")+"_frames","Export "+label+" frame data")
        st.subheader("Plantar pressure and foot regions")
        show_table(a.force_summary(pr,r["mass"],r["gap"]),"pressure_summary")
        if r["raw_pressure"] is not None:
            raw=r["raw_pressure"];ts=raw.time_s.unique();i=st.slider("Pressure frame",0,len(ts)-1,0) if len(ts)>1 else 0
            d=raw[raw.time_s==ts[i]]
            st.plotly_chart(px.scatter(d,x="x_m",y="y_m",color="pressure_kpa",symbol="foot",hover_data=["region","cell_id"],color_continuous_scale="Turbo",title=f"Pressure samples at {ts[i]:.3f} s").update_traces(marker_size=12).update_yaxes(scaleanchor="x",scaleratio=1),use_container_width=True)
            # Per-foot regional lines avoid connecting simultaneous sides.
            for s in a.SIDES:plot_line(pr[pr.foot==s],"time_s",["heel_n","midfoot_n","forefoot_n","toes_n"],title=s.title()+" regional loading (N)")
        if load is not None and pr is not None:
            plot_line(r["force_checks"],"time_s","difference_n","foot","Load-cell minus pressure-derived force (N)")
    with tabs[3]:
        st.subheader("Joint motion")
        st.caption("Sagittal-plane signed estimates; not anatomical 3D joint rotations. Model-based muscle forces are deferred.")
        for j in ["hip_flex_deg","knee_flex_deg","ankle_dorsi_deg"]:plot_line(ang,"time_s",j,"foot",j.replace("_"," "))
        if not ang.empty:
            ranges=ang.groupby("foot")[["hip_flex_deg","knee_flex_deg","ankle_dorsi_deg"]].agg(lambda x:x.max()-x.min()).reset_index()
            show_table(ranges,"joint_range_of_motion");download(ang,"joint_angles","Export joint angles")
            st.subheader("Joint angles by observed gait phase")
            show_table(a.phase_angle_means(c,ang),"phase_joint_angles")
            if not c.empty:
                curves=[]
                for row in c.itertuples():
                    d=ang[(ang.foot==row.foot)&(ang.time_s>=row.start_s)&(ang.time_s<=row.end_s)].copy()
                    if len(d)<3:continue
                    d["cycle_pct"]=100*(d.time_s-row.start_s)/row.stride_s;curves.append(d)
                if curves:
                    df=pd.concat(curves);df["cycle_bin_pct"]=df.cycle_pct.round().astype(int)
                    ave=df.groupby(["foot","cycle_bin_pct"])[["hip_flex_deg","knee_flex_deg","ankle_dorsi_deg"]].mean().reset_index()
                    for j in ["hip_flex_deg","knee_flex_deg","ankle_dorsi_deg"]:plot_line(ave,"cycle_bin_pct",j,"foot","Average cycle · "+j)
        if pose is not None:
            st.subheader("Motion capture preview")
            ts=pose.time_s.unique();i=st.slider("Pose frame",0,len(ts)-1,0) if len(ts)>1 else 0
            f=pose[pose.time_s==ts[i]]
            fig=go.Figure()
            for s,col in (("left","#087F83"),("right","#D97706")):
                p=f[f.foot==s].set_index("joint")
                for chain in (("shoulder","hip","knee","ankle","heel","toe"),("ankle","toe")):
                    pts=p.reindex(chain)
                    fig.add_trace(go.Scatter3d(x=pts.x_m,y=pts.y_m,z=pts.z_m,mode="lines+markers",name=s,line=dict(color=col,width=5),connectgaps=False,showlegend=chain[0]=="shoulder",text=chain))
            fig.update_layout(scene=dict(aspectmode="data",xaxis_title="Forward (m)",yaxis_title="Left (m)",zaxis_title="Up (m)"),title="Planar preview, not 3D" if r["planar"] else "Calibrated 3D landmarks")
            st.plotly_chart(fig,use_container_width=True);download(pose,"pose_coordinates","Export motion coordinates")
        if ld is not None:
            st.subheader("LiDAR ankle tracks")
            download(ld,"tracked_ankles","Export ankle coordinates")
            if r["scan_audit"] is not None:
                st.warning("Check lateral initialization and reinitializations against video. Crossing or occlusion can swap foot labels.")
                show_table(r["scan_audit"],"scan_audit")
            st.caption("Stationary ankle estimates only. These timing proxies are separate from measured foot contacts.")
            show_table(r["proxies"],"ankle_step_proxies")
            st.plotly_chart(px.line(ld,x="x_m",y="y_m",color="foot",hover_data=["time_s"]),use_container_width=True)
    with tabs[4]:
        st.subheader("Event timeline")
        show_table(ev,"gait_events")
        if not ev.empty:st.plotly_chart(px.scatter(ev,x="time_s",y="foot",color="event",hover_data=["source"]),use_container_width=True)
        st.subheader("Previous visit comparison")
        p=r["prior"]
        if p is not None and not c.empty and "foot" in p:
            current=c.groupby("foot").mean(numeric_only=True);past=p.groupby("foot").mean(numeric_only=True)
            common=[x for x in current if x in past and x not in ("start_s","end_s")]
            rows=[{"foot":s,"metric":k,"previous":past.loc[s,k],"current":current.loc[s,k],"change":current.loc[s,k]-past.loc[s,k]} for s in current.index.intersection(past.index) for k in common]
            show_table(pd.DataFrame(rows),"visit_comparison")
        else:st.caption("Upload a prior exported gait-cycle CSV recorded under the same protocol.")
        st.subheader("Export analysis")
        def csv_records(df):return json.loads(df.to_json(orient="records")) if df is not None else None
        payload={"scan_audit":csv_records(r["scan_audit"]),"ankle_proxies":csv_records(r["proxies"]),"session":r["session"],"research_only":True,"mass_kg":r["mass"] or None,"planar":r["planar"],"cycles":csv_records(c),"events":csv_records(ev),"angles":csv_records(ang),"load":csv_records(load),"pressure":csv_records(pr),"pose":csv_records(pose),"lidar":csv_records(ld),"ankle_tracks":csv_records(r["ankles"]),"force_checks":csv_records(r["force_checks"]),"contact_candidates":csv_records(r["candidates"]),"contact_event_checks":csv_records(r["event_checks"]),"verification_summary":csv_records(r["verification"]),"cycle_verification":csv_records(r["cycle_verification"]),"verification_settings":r["verification_settings"]}
        st.download_button("Download session JSON",json.dumps(payload,indent=2),"session.json","application/json")
    with tabs[6]:
        st.subheader("Cross-sensor verification")
        st.caption("Agreement under configurable research thresholds is not clinical accuracy or validation. Unmatched and single-source readings are not verified. Conflicting ankle samples are withheld, and force events remain primary.")
        show_table(r["verification"],"verification_summary")
        show_table(r["cycle_verification"],"cycle_verification")
        show_table(r["ankles"],"selected_ankle_tracks")
        plot_line(r["ankles"],"time_s","difference_m","foot","Camera–LiDAR ankle difference (m)")
        show_table(r["force_checks"],"force_pressure_checks")
        show_table(r["candidates"],"independent_contact_candidates")
        show_table(r["event_checks"],"contact_event_checks")
        st.json(r["verification_settings"])
else:
    for tab in [*tabs[1:5],tabs[6]]:
        with tab:st.caption("Upload data and analyze a session to view results.")

with tabs[5]:
    st.subheader("Calculation methods and limitations")
    st.markdown(Path(__file__).with_name("METHODS.md").read_text(encoding="utf-8"))

