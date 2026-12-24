import unittest
import numpy as np
import pandas as pd
import fusion as f
import analysis as a

class TestFusion(unittest.TestCase):
    def pose(self,x=.04,y=.03,t=0):
        return pd.DataFrame([[t,"left","ankle",x,y,.2]],columns="time_s foot joint x_m y_m z_m".split())
    def lidar(self,x=0,y=0,t=0):
        return pd.DataFrame([[t,"left",x,y]],columns="time_s foot x_m y_m".split())
    def test_weighted(self):
        r=f.ankle_tracks(self.pose(),self.lidar(),.03,.10,False,.02,.04).iloc[0]
        self.assertAlmostEqual(r.x_m,.032)
        self.assertAlmostEqual(r.y_m,.024)
        self.assertEqual(r.source,"weighted_camera_lidar")
    def test_default_and_conflict(self):
        r=f.ankle_tracks(self.pose(),self.lidar(),.03,.10).iloc[0]
        self.assertEqual(r.source,"lidar")
        r=f.ankle_tracks(self.pose(.3),self.lidar(),.03,.10).iloc[0]
        self.assertEqual(r.status,"disagreement")
        self.assertTrue(np.isnan(r.x_m))
    def test_planar_only_x(self):
        r=f.ankle_tracks(self.pose(.02,100),self.lidar(),.03,.10,True,.02,.02).iloc[0]
        self.assertAlmostEqual(r.difference_m,.02)
        self.assertTrue(np.isnan(r.camera_y_m))
        self.assertEqual(r.y_m,0)
    def test_unmatched(self):
        d=f.ankle_tracks(self.pose(t=1),self.lidar(),.03,.10)
        self.assertEqual(len(d),2)
        self.assertEqual(set(d.status),{"single_source"})
    def test_missing(self):
        self.assertTrue(f.ankle_tracks(None,None,.01,.1).empty)
        self.assertTrue(f.force_checks(None,None,.01,30,.05).empty)
    def test_force_and_cop(self):
        l=pd.DataFrame([[0,"left",100,0,0],[1,"left",100,0,0]],columns="time_s foot force_n cop_x_m cop_y_m".split())
        p=pd.DataFrame([[.01,"left",80,.1,0]],columns=l.columns)
        d=f.force_checks(l,p,.03,30,.05)
        self.assertEqual(d.iloc[0].difference_n,20)
        self.assertEqual(d.iloc[0].force_status,"agreement")
        self.assertEqual(d.iloc[0].cop_status,"disagreement")
        self.assertEqual(d.iloc[1].force_status,"unmatched")
    def test_events_one_to_one(self):
        c=pd.DataFrame([["left","IC",0.1,"load"],["left","IC",.3,"load"],
                        ["left","IC",.12,"pressure"],["left","TO",.6,"pressure"]],
                       columns="foot event time_s source".split())
        checks=f.event_checks(c,{"load","pressure"},.01,.25)
        self.assertEqual((checks.status=="disagreement").sum(),1)
        self.assertEqual((checks.status=="unmatched").sum(),2)
        selected=pd.DataFrame([["left",.1,"IC","load-cell vertical force"]],columns="foot time_s event source".split())
        self.assertEqual(f.annotate_events(selected,checks).iloc[0].verification_status,"disagreement")
    def test_candidate_independent(self):
        l=pd.DataFrame([[0,"left",0],[.1,"left",30],[.2,"left",0]],columns="time_s foot force_n".split())
        p=l.copy();p.time_s+=.03
        c=f.contact_candidates(l,p,None,20,10,.15,.025)
        d=f.event_checks(c,{"load","pressure"},.05,.15)
        self.assertEqual(len(d),2)
        self.assertTrue((d.status=="agreement").all())
    def test_fused_track_conflict_not_fallback(self):
        t=np.round(np.arange(0,3,.01),2)
        force=a.bilateral_force(pd.DataFrame({"time_s":t,"left_n":np.where(((t-.2)%1)<.6,100,0),"right_n":np.where(((t-.7)%1)<.6,100,0)}))
        track=pd.DataFrame([[v,s,np.nan,0] for v in t for s in a.SIDES],columns="time_s foot x_m y_m".split())
        raw=track.copy();raw.x_m=raw.time_s
        e,c=a.events_and_cycles(force,None,None,raw,ankle_tracks=track)
        self.assertGreater(len(c),0)
        self.assertTrue(c.ankle_stride_displacement_m.isna().all())
    def test_cycle_audit(self):
        cycles=pd.DataFrame([["left",0,1]],columns="foot start_s end_s".split())
        selected=pd.DataFrame([["left",.1,"IC","disagreement"]],columns="foot time_s event verification_status".split())
        audit=f.cycle_checks(cycles,selected,None,None)
        self.assertEqual(audit.iloc[0].contact_disagreements,1)

if __name__=="__main__": unittest.main()
