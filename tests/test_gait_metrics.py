import json
import tempfile
import unittest
from pathlib import Path

from gait_metrics import analyze, signed_angles, read_force_csv, PHASES
from gait_report import export_report


def fixture():
    tracks, stage = {}, {"sides": {}}
    for side, shift in (("left", 0), ("right", 15)):
        frames = []
        for i in range(76):
            cycle = (i-shift)%30
            x = .1 + .004*i + (.06 if side == "right" else 0)
            f = {}
            for joint, dx, y in (("shoulder",0,.2), ("hip",0,.4), ("knee", .02,.6),
                                 ("ankle", .01,.78), ("heel",0,.80), ("toe",.04,.80)):
                if joint == "heel" and 12 <= cycle < 30:
                    y -= .08
                if joint == "toe" and 18 <= cycle < 30:
                    y -= .08
                f.update({joint+"_x":x+dx,joint+"_y":y,joint+"_visibility":1})
            frames.append(f)
        starts = list(range(shift, 76, 30))
        cycles = []
        for a,b in zip(starts, starts[1:]):
            boundaries = [a,a+1,a+3,a+12,a+15,a+18,a+22,a+26,b]
            cycles.append({"start":a,"end":b,"toe_off":a+18,"intervals":list(zip(PHASES,boundaries,boundaries[1:]))})
        tracks[side] = frames
        stage["sides"][side] = {"contact_frames":starts,"cycles":cycles,"floor_y":.8,
                                "contact_states":[(i-shift)%30<18 for i in range(76)]}
    return tracks, stage


class MetricsTest(unittest.TestCase):
    def test_timing_and_distance(self):
        t,s=fixture()
        r=analyze(t,s,30,1000,1000,100,1)
        self.assertAlmostEqual(r["overall"]["stride_length_m"],1.2)
        self.assertAlmostEqual(r["overall"]["walking_speed_m_s"],1.2)
        self.assertAlmostEqual(r["overall"]["stride_time_s"],1)
        self.assertAlmostEqual(r["overall"]["swing_time_s"],.4)
        self.assertAlmostEqual(r["overall"]["stance_percent"],60)
        self.assertAlmostEqual(r["overall"]["cadence_steps_min"],120)
        self.assertEqual(len(r["mean_cycle_angles"]["left"]["hip"]),101)
        self.assertIn("Toe off", [e["event"] for e in r["events"]])
    def test_uncalibrated_and_missing(self):
        t,s=fixture()
        r=analyze(t,s,30,1000,1000)
        self.assertIsNone(r["overall"]["stride_length_m"])
        self.assertIsNone(r["overall"]["walking_speed_m_s"])
        self.assertIsNotNone(r["overall"]["swing_time_s"])
        t["left"]=[None]*76
        t["right"]=[None]*76
        r=analyze(t,s,30,1000,1000)
        self.assertIsNone(r["overall"]["cadence_steps_min"])
        self.assertEqual(r["events"],[])
    def test_angles(self):
        f={}
        for j,x,y in [("hip",0,1),("shoulder",0,0),("knee",0,2),("ankle",0,3),("heel",0,3),("toe",1,3)]:
            f.update({j+"_x":x,j+"_y":y,j+"_visibility":1})
        vals=signed_angles(f,100,100,1)
        self.assertEqual(vals,{"hip":0,"knee":0,"ankle":0})
    def test_force_and_report(self):
        t,s=fixture()
        r=analyze(t,s,30,1000,1000,100,1)
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"force.csv"
            p.write_text("time_s,left_n,right_n\n0,300,100\n1,300,100\n")
            force=read_force_csv(p,2)
            self.assertEqual(force["load_share_percent"],[75,25])
            report=Path(folder)/"report.html"
            export_report(report,r,30,[None]*76,{"extended_gait":r},force)
            html=report.read_text()
            self.assertIn("75.0% / 25.0%",html)
            self.assertIn("Previous analysis loaded",html)
            self.assertNotIn("{{DATA}}",html)
            payload=html.split('<script type="application/json" id="data">')[1].split("</script>")[0]
            parsed = json.loads(payload)
            self.assertEqual(len(parsed["world"]),76)
            for i in range(7):
                self.assertIn(f'data-step="{i}"', html)
                self.assertIn(f'data-pane="{i}"', html)
                self.assertIn(f'data-detail="{i}"', html)
            self.assertIn("Not supplied", html)
            self.assertIn("automatic", html.lower())
            self.assertIn("Phase now:", html)
            self.assertEqual(parsed["stageOrder"], list(PHASES))

    def test_workflow_report_with_source(self):
        t,s=fixture()
        r=analyze(t,s,30,1000,1000,100,1)
        with tempfile.TemporaryDirectory() as folder:
            video=Path(folder)/"walk with spaces.mp4"
            report=Path(folder)/"report.html"
            stage={"aggregate_percentages":{"Mid stance":33.0},"dominant_stage":"Mid stance"}
            export_report(report,r,30,[None]*76,image_frames=[None]*76,
                          image_size=[640,480],source_video=video,stage_analysis=stage)
            html=report.read_text()
            payload=html.split('<script type="application/json" id="data">')[1].split("</script>")[0]
            parsed=json.loads(payload)
            self.assertEqual(parsed["imageSize"],[640,480])
            self.assertEqual(parsed["dominantStage"],"Mid stance")
            self.assertEqual(parsed["sourceVideo"],"walk with spaces.mp4")
            self.assertIn("walk%20with%20spaces.mp4",html)
            self.assertNotIn("{{VIDEO_URL}}",html)

if __name__ == "__main__":
    unittest.main()
