import unittest
import numpy as np
import pandas as pd
import analysis as a
from video import triangulate, planar

class TestGait(unittest.TestCase):
    def test_grid(self):
        d=pd.DataFrame([
            [0,"a","left",0,0,100],[0,"b","left",.3,.1,300],[0,"r","right",1,0,0],
            [.01,"a","left",0,0,0],[.01,"b","left",.3,.1,0],[.01,"r","right",1,0,100]],
            columns="time_s cell_id foot x_m y_m force_n".split())
        _,f=a.sensor_grid(d,"load")
        l=f[f.foot=="left"].iloc[0]
        self.assertAlmostEqual(l.force_n,400);self.assertAlmostEqual(l.cop_x_m,.225);self.assertAlmostEqual(l.cop_y_m,.075)
        self.assertTrue(np.isnan(f[(f.foot=="left") & (f.time_s==.01)].iloc[0].cop_x_m))
    def test_pressure(self):
        d=pd.DataFrame([[0,"x","left",0,0,100,.002,"heel"],[0,"y","right",1,0,0,.001,"toes"]],columns="time_s cell_id foot x_m y_m pressure_kpa area_m2 region".split())
        _,p=a.sensor_grid(d,"pressure")
        l=p[p.foot=="left"].iloc[0]
        self.assertAlmostEqual(l.force_n,200);self.assertAlmostEqual(l.contact_area_cm2,20)
    def test_reject_unassigned_and_missing(self):
        d=pd.DataFrame([[0,"a","none",0,0,100]],columns="time_s cell_id foot x_m y_m force_n".split())
        with self.assertRaises(ValueError):a.sensor_grid(d,"load")
    def test_contact_hysteresis_and_gap(self):
        hits=a.crossing_events([0,.01,.02,.03,.04,.5,.51],[0,30,15,9,25,0,30],20,10,.1)
        self.assertEqual(hits,[(.01,"IC"),(.03,"TO"),(.04,"IC"),(.51,"IC")])
    def test_phase_logic(self):
        t=np.round(np.arange(0,3,.01),2)
        def F(t,start):return np.where(((t-start)%1)<.6,100.,0.)
        f=a.bilateral_force(pd.DataFrame({"time_s":t,"left_n":F(t,.2),"right_n":F(t,.7)}))
        # force-only still reports stance/swing; unobservable swing subphases must remain missing
        e,c=a.events_and_cycles(f,None,None,None)
        self.assertGreater(len(c),0)
        self.assertTrue(c["Midswing_s"].isna().all())
        self.assertTrue((~c.complete_phases).all())
        self.assertTrue(np.allclose(c.stride_s,1,atol=.02))
    def test_complete_phase(self):
        t=np.round(np.arange(0,3,.01),2)
        def phase(start):return np.round((t-start)%1,4)
        left=phase(.2); right=phase(.7)
        f=a.bilateral_force(pd.DataFrame({"time_s":t,"left_n":np.where(left<.6,100,0),"right_n":np.where(right<.6,100,0)}))
        pressure=[];pose=[];lidar=[]
        for j,ts in enumerate(t):
            for s,ph in (("left",left[j]),("right",right[j])):
                h=100 if ph<.3 else 0
                fr=100 if .1<=ph<.6 else 0
                pressure.append([ts,s,h,fr,0])
                # stance ankle remains at x of preceding contact; moves past other during swing
                stepbase=np.floor(ts-(.2 if s=="left" else .7)) + (0 if s=="left" else .5)
                x=stepbase+(max(0,ph-.6)/.4)
                lidar.append([ts,s,x,0])
                shin_x=.2 if ph<.85 else 0
                for joint,xx,z in [("knee",x-shin_x,.5),("ankle",x,.1),("heel",x,0),("toe",x+.1,0)]:
                    pose.append([ts,s,joint,xx,0,z])
        p=pd.DataFrame(pressure,columns=["time_s","foot","heel_n","forefoot_n","toes_n"])
        sk=pd.DataFrame(pose,columns=["time_s","foot","joint","x_m","y_m","z_m"])
        l=pd.DataFrame(lidar,columns=["time_s","foot","x_m","y_m"])
        e,c=a.events_and_cycles(f,p,sk,l)
        self.assertGreater(len(c),0)
        self.assertIn("Heel rise",e.event.tolist())
        self.assertIn("Feet adjacent",e.event.tolist())
        self.assertTrue(c.complete_phases.any())
        full=c[c.complete_phases]
        self.assertTrue(np.allclose(full[[p+"_s" for p in a.PHASES[1:]]].sum(axis=1),full.stride_s))
    def test_force_integral(self):
        self.assertAlmostEqual(a.integrate([0,.5,1],[0,100,0]),50)
    def test_triangulation(self):
        P1=np.array([[100,0,0,0],[0,100,0,0],[0,0,1,0]],float);P2=P1.copy();P2[0,3]=-100
        X=np.array([.3,.2,2,1.])
        def obs(P):
            q=P@X;return (P,*(q[:2]/q[2]))
        out=triangulate([obs(P1),obs(P2)],.01)
        self.assertTrue(np.allclose(out[0],X[:3]))
        self.assertIsNone(triangulate([obs(P1)],.01))
    def test_planar(self):
        tr=pd.DataFrame([[0,"left","toe",100,180]],columns=["time_s","foot","joint","u","v"])
        p=planar(tr,{"pixels_per_m":100,"floor_v":200,"forward_sign":1})
        self.assertAlmostEqual(p.z_m.iloc[0],.2)
    def test_neutral_angles(self):
        pts={"shoulder":[0,0,2],"hip":[0,0,1],"knee":[0,0,.6],"ankle":[0,0,.2],"heel":[0,0,0],"toe":[.15,0,0]}
        d=pd.DataFrame([[0,"left",j,*xyz] for j,xyz in pts.items()],columns="time_s foot joint x_m y_m z_m".split())
        ang=a.angles(d).iloc[0]
        self.assertTrue(np.allclose(ang[["hip_flex_deg","knee_flex_deg","ankle_dorsi_deg"]].astype(float),0))

if __name__=="__main__":unittest.main()
