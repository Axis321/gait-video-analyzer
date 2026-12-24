import unittest
import pandas as pd
import numpy as np
import iota

cfg=dict(x_m=0,y_m=0,yaw_deg=0,offset_s=0,roi_m=[0,6,-1,1])
def scans(flip=False):
    rows=[]
    for k in range(12):
        for y in [.13,-.13]:
            if k==4 and y>0 and not flip:
                continue
            for a in np.linspace(-1,1,9):
                x=2+k*.02-.05*np.cos(a)
                b=y+.05*np.sin(a)
                if flip:
                    x,b=-x,-b
                rows.append((k*.05,np.rad2deg(np.arctan2(b,x)),np.hypot(x,b)))
    return pd.DataFrame(rows,columns=['time_s','angle_deg','range_m'])

class Tracking(unittest.TestCase):
    def test_partial(self):
        d,a=iota.track([scans()],dict(scanners=[cfg]))
        self.assertEqual(len(d),23)
        self.assertEqual(a.accepted.iloc[4],1)
        self.assertTrue((d[d.foot=='left'].y_m>0).all())
        np.testing.assert_allclose(d.x_m,2+.4*d.time_s,atol=1e-7)
    def test_dual(self):
        d,a=iota.track([scans(),scans(True)],dict(scanners=[cfg,dict(cfg,yaw_deg=180)]))
        self.assertEqual(len(d),24)
        self.assertEqual((d.scanner=='B').sum(),1)
    def test_wall(self):
        self.assertFalse(iota.snapshots(np.array([[0.,0],[.03,0],[.06,0]]),cfg))
    def test_clock(self):
        d,a=iota.track([scans(),scans(True)],dict(scanners=[cfg,dict(cfg,yaw_deg=180,offset_s=4)]))
        self.assertEqual(a.B.sum(),0)
    def test_steps(self):
        rows=[]
        for k in range(31):
            for j,side in enumerate(['left','right']):
                x=np.clip((k-4-5*j)/5,0,1)+.5*j+np.clip((k-14-5*j)/5,0,1)
                rows.append([k*.05,side,x,.1*j])
        d=iota.stationary_steps(pd.DataFrame(rows,columns=['time_s','foot','x_m','y_m']))
        self.assertAlmostEqual(d.stride_m.iloc[-1],1)
