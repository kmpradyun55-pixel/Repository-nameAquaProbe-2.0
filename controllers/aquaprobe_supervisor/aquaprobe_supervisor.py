"""Native Webots control and rendering for the AquaProbe test bay."""
import csv
import math
import os
from pathlib import Path
import sys
import traceback
from uuid import uuid4

from controller import Supervisor

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np

from aquaprobe import BRANCHES, Episode, LABELS, MOTION, response_bank, scenario

PALETTE = {
    "white": 0xe3effa, "muted": 0xaac0d0, "blue": 0x4bcaff,
    "amber": 0xffbb57, "green": 0x64efb1, "red": 0xff765d, "purple": 0xc3a6ff,
}
FLOW = [.17, .79, 1.]
AMBER = [1., .57, .12]
INACTIVE = [.30, .35, .39]


class Interface:
    def __init__(self, robot):
        self.robot = robot
        self.step_ms = int(robot.getBasicTimeStep())
        self.keyboard = robot.getKeyboard()
        self.keyboard.enable(self.step_ms)
        self.seed = 410
        self.run_id = uuid4().hex[:12]
        self.last_index = 0
        self.rng = np.random.default_rng(self.seed)
        self.metered = self.blind = self.paused = False
        self.help = True
        self.episode = None
        self.message = ""
        self.demo = None
        self.demo_records = []
        self.last_log = 0
        self.phase = {b: 0. for b in BRANCHES}
        self.inlet_phase = 0.
        self.label(0, "AQUAPROBE 2.0   /   Preparing WNTR response bank", .02, .025, .065, "blue")
        robot.step(self.step_ms)
        self.bank = response_bank()
        self.valves = {b: self.field(f"HANDLE_{b}", "rotation") for b in BRANCHES}
        self.status = {b: self.field(f"STATUS_{b}_MAT", "baseColor") for b in BRANCHES}
        self.arrows = {b: [self.field(f"FLOW_{b}_{i}", "translation") for i in range(7)] for b in BRANCHES}
        self.arrows_color = {b: [self.field(f"FLOW_{b}_{i}_MAT", "baseColor") for i in range(7)] for b in BRANCHES}
        self.main_flow = [self.field(f"MAIN_FLOW_{i}", "translation") for i in range(4)]
        self.spray = [[self.field(f"SPRAY_{i}_{j}", "translation") for j in range(13)] for i in range(5)]
        self.alarms = [self.field(f"ALARM_{i}", "translation") for i in range(5)]
        self.load(0)

    def field(self, name, field):
        node = self.robot.getFromDef(name)
        if node is None:
            raise RuntimeError(f"Missing Webots scene node {name}")
        return node.getField(field)

    def label(self, i, value, x, y, size, color="white"):
        self.robot.setLabel(i, value, x, y, size, PALETTE[color], 0, "Arial")

    def load(self, index, demo=False):
        self.flush_log()
        if not demo:
            self.demo = None
            self.demo_records.clear()
        self.paused = False
        self.blind = index == 9
        self.last_index = index
        self.message = ""
        self.demo_terminal_at = None
        self.episode = None
        try:
            self.seed += 1
            sensor_seed = 412 + self.demo if demo else self.seed
            diameter = 5. if demo and index == 2 else float(os.getenv("AQUAPROBE_LEAK_MM", "4"))
            self.episode = Episode(self.bank, scenario(index, self.rng, diameter=diameter),
                                   sensor_seed, metered=self.metered)
        except Exception as error:
            traceback.print_exc()
            self.message = f"SAFE STOP  /  {error}"
        self.last_log = 0

    def flush_log(self):
        if self.episode is None or self.last_log == len(self.episode.history):
            return
        path = ROOT / "results" / "decision_log.csv"
        path.parent.mkdir(exist_ok=True)
        with path.open("a", newline="", encoding="utf-8") as output:
            writer = csv.writer(output)
            if output.tell() == 0:
                writer.writerow(("episode", "seconds", "state", "detail", "acknowledged_valve"))
            writer.writerows((f"{self.run_id}-{self.seed}", *row)
                             for row in self.episode.history[self.last_log:])
        self.last_log = len(self.episode.history)

    def begin_demo(self):
        self.demo = 0
        self.demo_records.clear()
        self.metered = False
        self.load(0, demo=True)

    def demo_tick(self):
        ep = self.episode
        if self.demo is None or self.demo >= 4 or ep is None or ep.state not in ep.TERMINAL:
            return
        if self.demo_terminal_at is None:
            self.demo_terminal_at = ep.time
        if ep.time - self.demo_terminal_at < (5. if self.demo == 0 else 9.):
            return
        remaining = ep.plant.result["evaluation"]["LEAK_LPM"]
        self.demo_records.append((ep.state, ep.probes, ep.initial_leak, remaining, ep.disrupted, ep.loss))
        self.demo += 1
        if self.demo < 4:
            self.load((0, 2, 6, 5)[self.demo], demo=True)

    def handle_key(self, key):
        if 48 <= key <= 57:
            self.load(key - 48)
        elif key == ord(" "):
            self.paused = not self.paused
        elif key == ord("R"):
            self.load(0)
        elif key == ord("G"):
            if self.last_index != 9 or (self.episode and self.episode.state in Episode.TERMINAL):
                self.blind = not self.blind
        elif key == ord("M"):
            self.metered = not self.metered
            self.load(self.last_index)
        elif key == ord("E") and self.episode:
            self.demo = None
            self.paused = False
            self.episode.stop()
        elif key == ord("D"):
            self.begin_demo()
        elif key == ord("H"):
            self.help = not self.help

    def controls(self):
        key = self.keyboard.getKey()
        while key != -1:
            self.handle_key(key)
            key = self.keyboard.getKey()

    def render(self, ep, dt):
        result, closed = ep.plant.result["results"], ep.plant.closed
        flow = result.link["flowrate"].iloc[-1] * 60000
        t = ep.time
        for i, b in enumerate(BRANCHES):
            y = -4.35 + i*2.9
            target = b == ep.target
            amount = float(b == closed)
            if ep.state == "VALVE_ACTUATING":
                progress = max(0., min(1., 1. - (ep.due - t) / MOTION))
                amount += (float(target) - amount) * progress
            self.valves[b].setSFRotation([0., 0., 1., amount * math.pi / 2])
            color = INACTIVE if closed == b else AMBER if target and ep.state not in ep.TERMINAL else FLOW
            self.status[b].setSFColor(color)
            upstream = max(0., float(flow[f"PIPE_{b}_1"]))
            downstream = max(0., float(flow[f"PIPE_{b}_2"]))
            self.phase[b] = (self.phase[b] + dt * (.15 + .15 * upstream)) % .7
            for j, node in enumerate(self.arrows[b]):
                x = -.95+j*.7+self.phase[b]
                q = upstream if x < 2.65 else downstream
                node.setSFVec3f([x, y, 1.08 if q > .01 and closed != b else -3.])
                self.arrows_color[b][j].setSFColor(color)
        self.inlet_phase = (self.inlet_phase + dt * max(0., float(flow["F1_PIPE"])) * .065) % .4
        for i, field in enumerate(self.main_flow):
            field.setSFVec3f([-4 + i*.4 + self.inlet_phase, 0., 1.17])
        leakage = result.node["leak_demand"].iloc[-1] * 60000
        for i, drops in enumerate(self.spray):
            x, y = (-2.6, .6) if i == 0 else (2.65, -4.35 + (i-1)*2.9)
            q = float(leakage["HEADER" if i == 0 else f"L_{BRANCHES[i-1]}"])
            count = min(13, max(1, int(q*1.65))) if q > .02 and not self.blind else 0
            self.alarms[i].setSFVec3f([x, y, 1.0 if count else -3.])
            for j, node in enumerate(drops):
                p = (t * (1.1 + .055 * q) + j/13.) % 1.
                a = j * 2.39996
                node.setSFVec3f([x+math.cos(a)*p*.56, y+math.sin(a)*p*.56,
                                 .93+(2.4+min(q, 10.)*.13)*p-3.2*p*p if j < count else -3.])

    def hud(self, ep):
        self.label(0, "AQUAPROBE 2.0", .022, .019, .075, "blue")
        self.label(1, "Autonomous Physical AI for Water Distribution Networks", .024, .075, .037, "muted")
        self.label(2, "INVESTIGATE BEFORE ISOLATING", .675, .031, .036, "purple")
        if ep is None:
            self.label(3, self.message, .026, .14, .046, "red")
            return
        tone = ("green" if ep.state in ("NORMAL", "RESOLVED") else
                "red" if ep.state in ("ABSTAINED", "SAFE_STOP") else "amber")
        self.label(3, f"{'PAUSED / ' if self.paused else ''}{ep.state.replace('_', ' ')}", .024, .131, .049, tone)
        self.label(4, ep.detail, .024, .177, .034, tone)
        reading = [f"{v:.2f}" if np.isfinite(v) else "---" for v in ep.reading]
        self.label(5, f"SAMPLE   /   F1 {reading[0]} L/min     P1 {reading[1]} m     P2 {reading[2]} m     P3 {reading[3]} m",
                   .024, .222, .038, "blue")
        mode = f"METERED CALIBRATION   |   F2 {reading[4]} L/min" if self.metered else "UNCERTAIN DEMAND"
        valves = "    ".join(f"{b} {'CLOSED' if ep.plant.closed == b else 'OPEN'}" for b in BRANCHES)
        self.label(6, f"{mode}    /    {valves}", .024, .261, .031, "muted")
        p = ep.belief.hypotheses
        top = "   |   ".join(f"{LABELS[i]} {p[i]:.0%}" for i in np.argsort(p)[-3:][::-1])
        estimate, lo, hi = ep.belief.estimate()
        self.label(7, f"BAYESIAN MODEL   {top}", .024, .742, .043, "purple")
        self.label(8, f"Modeled leak  {estimate:.1f} L/min  [{lo:.1f}, {hi:.1f}]    |    Probes {ep.probes}    |    Selected IG {ep.gain:.3f} nats",
                   .024, .782, .033, "purple")
        state = ep.plant.result["evaluation"]
        if self.blind:
            evaluator = "BLIND MODE  /  Ground truth hidden"
        else:
            reduction = max(0., ep.initial_leak - state["LEAK_LPM"])
            correctness = ("  |  isolation " + ("correct" if ep.plant.closed == ep.plant.case.label else "incorrect")
                           if ep.state == "RESOLVED" else "")
            evaluator = (f"EVALUATION ONLY  /  {ep.plant.case.label}  |  Leak {state['LEAK_LPM']:.1f}  |  "
                         f"Demand {state['F2_LPM']:.1f}  |  Reduced {reduction:.1f} L/min"
                         f"  |  Lost {ep.loss:.2f} L  |  Disrupted {ep.disrupted:.2f} L{correctness}")
        self.label(9, evaluator, .024, .828, .032, "muted")
        score_text = "   ".join(f"{b or 'Observe'} {s[0]:+.2f}" for b, s in ep.scores.items())
        demo_line = ("DEMO / " + ("Monitoring", "Branch leak", "Demand shift", "Header leak", "Summary")[self.demo]
                     if self.demo is not None else "D  Run automated demonstration")
        self.label(10, f"{demo_line}     {score_text}", .024, .876, .034, "amber")
        self.label(11, "0–9 Scenarios   SPACE Pause   R Reset   G Truth   M Metered   E Stop   D Demo   H Help"
                   if self.help else "", .024, .938, .036, "white")
        if self.demo == 4:
            _, probes, before, after, disruption, loss = self.demo_records[1]
            self.label(12, f"DEMO COMPLETE   /   Branch leak {before:.1f} to {after:.1f} L/min   |   {probes} probes   |   {disruption:.2f} L service loss",
                       .024, .327, .040, "green")
            self.label(13, f"Branch episode lost {loss:.2f} L   /   Demand {self.demo_records[2][0]}   /   Header {self.demo_records[3][0]}",
                       .024, .375, .035, "white")
            self.label(14, "SIM TO REAL   /   Flow + pressure sensors  >  Bayesian planner  >  ESP32 valve interface",
                       .024, .423, .033, "purple")
        else:
            for i in range(12, 15):
                self.label(i, "", 0., 0., .03)
        for i, b in enumerate(BRANCHES):
            self.label(20+i, f"BRANCH {b}  /  V{i+1}", .74, .743 - .178*i, .037,
                       "muted" if ep.plant.closed == b else "blue")
        for i, (name, x, y) in enumerate((
                ("F1", .36, .448), ("P1", .385, .535), ("P2", .491, .706), ("P3", .491, .192))):
            self.label(24+i, name, x, y, .028, "green")

    def run(self):
        print("AquaProbe Supervisor initialized", flush=True)
        smoke = os.getenv("AQUAPROBE_SMOKE")
        capture = os.getenv("AQUAPROBE_CAPTURE")
        recording = os.getenv("AQUAPROBE_RECORD")
        capture_index = 0
        captured = False
        if os.getenv("AQUAPROBE_REALTIME"):
            self.robot.simulationSetMode(Supervisor.SIMULATION_MODE_REAL_TIME)
        if smoke or recording:
            self.handle_key(ord("D"))
        frames = 0
        while self.robot.step(self.step_ms) != -1:
            self.controls()
            dt = 0. if self.paused else self.step_ms / 1000.
            if self.episode is not None:
                self.episode.tick(dt)
                self.demo_tick()
                self.render(self.episode, dt)
                if frames % 4 == 0:
                    self.hud(self.episode)
                    self.flush_log()
            else:
                self.hud(None)
            if smoke and (self.demo == 4 or frames >= 4500):
                records = self.demo_records.copy()
                ok = (self.demo == 4 and self.demo_records[0][0] == "NORMAL"
                      and self.demo_records[1][0] == "RESOLVED"
                      and self.demo_records[1][3] < .02
                      and self.demo_records[2][0] in ("NORMAL", "ABSTAINED")
                      and self.demo_records[3][0] == "ABSTAINED")
                self.handle_key(ord("3"))
                ok &= self.episode.plant.case.label == "C"
                self.handle_key(ord("9"))
                self.handle_key(ord("G"))
                ok &= self.blind and self.episode is not None
                self.handle_key(ord("E"))
                ok &= self.episode.state == "SAFE_STOP" and self.episode.plant.closed is None
                self.handle_key(ord("G"))
                ok &= not self.blind
                self.handle_key(ord("R"))
                ok &= self.episode.plant.case.label == "Normal" and self.episode.plant.closed is None
                smoke_report = ROOT / "results" / "webots_smoke.txt"
                smoke_report.write_text(f"{'PASS' if ok else 'FAIL'} / Webots Supervisor demo and control handlers\n"
                                        f"(state, probes, initial L/min, final L/min, disrupted L, lost L)\n{records}\n",
                                        encoding="utf-8")
                self.robot.simulationQuit(0 if ok else 1)
                return
            if capture and not captured and self.demo == 1 and self.episode.time >= 3.:
                self.robot.exportImage(capture, 95)
                captured = True
            if recording:
                if frames % 4 == 0:
                    self.robot.exportImage(str(Path(recording) / f"{capture_index:05d}.jpg"), 92)
                    capture_index += 1
                if self.demo == 4 and self.episode.time - self.demo_terminal_at >= 16.:
                    (Path(recording) / "complete.txt").write_text(str(capture_index), encoding="utf-8")
                    self.robot.simulationQuit(0)
                    return
                if frames >= 4500:
                    self.robot.simulationQuit(1)
                    return
            frames += 1


if __name__ == "__main__":
    robot = Supervisor()
    try:
        Interface(robot).run()
    except Exception as exc:
        traceback.print_exc()
        robot.setLabel(0, f"AQUAPROBE SAFE STOP  /  {exc}", .025, .035, .048, 0xff765d, 0, "Arial")
        if os.getenv("AQUAPROBE_SMOKE") or os.getenv("AQUAPROBE_RECORD"):
            robot.simulationQuit(1)
        while robot.step(int(robot.getBasicTimeStep())) != -1:
            pass
