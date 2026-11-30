"""Quasi-steady plant adapter, Bayesian diagnosis and episode controller."""
from dataclasses import dataclass, field
from hashlib import sha256
from itertools import combinations
from pathlib import Path
import os

import numpy as np
from scipy.special import logsumexp
import wntr

from hydraulics import BRANCHES, NOMINAL_DEMAND, simulate

ROOT = Path(__file__).resolve().parent
ACTIONS = (None, *BRANCHES)
LABELS = ("Normal", "Demand", *BRANCHES, "Sensor", "Header", "Unknown")
KEYS = ("F1_LPM", "P1_M", "P2_M", "P3_M")
NOISE = np.array([.22, .019, .019, .019, .22])
MODEL_ERROR = np.array([.38, .024, .033, .033, .38])
SIGMA = np.hypot(NOISE, MODEL_ERROR)
PRIORS = np.array([.45, .16, .063, .063, .063, .063, .08, .041, .02])
MAX_PROBES = 3
MAX_SECONDS = 45
MOTION = .85
SETTLE = 1.25
MIN_PRESSURE = 5.
FALSE_COST = 20.
LEAK_COST = 2.
OPERATOR_COST = 1.15
ISOLATE_THRESHOLD = .91


@dataclass
class Scenario:
    label: str
    demands: dict = field(default_factory=lambda: NOMINAL_DEMAND.copy())
    leaks: dict = field(default_factory=dict)
    bias: np.ndarray = field(default_factory=lambda: np.zeros(5))
    drift: np.ndarray = field(default_factory=lambda: np.zeros(5))
    missing: int = -1
    head: float = 10.
    noise: float = 1.


def scenario(index, rng, varied=False, diameter=4.):
    if index == 9:
        index = int(rng.integers(0, 9))
        varied = True
    case = Scenario(("Normal", *BRANCHES, "Header", "Demand", "Sensor", "Unknown")[index])
    if varied:
        case.demands = {b: d + rng.uniform(-.4, .4) for b, d in case.demands.items()}
        case.head += rng.uniform(-.04, .04)
        case.noise = rng.uniform(.65, 1.25)
        diameter = rng.uniform(2.6, 4.8)
    if 1 <= index <= 5:
        case.leaks["HEADER" if index == 5 else BRANCHES[index-1]] = diameter
    elif index == 6:
        branch = rng.choice(BRANCHES) if varied else "B"
        case.demands[branch] += rng.uniform(2.8, 8.) if varied else 5.
        if varied and rng.random() < .25:
            case.demands[rng.choice(BRANCHES)] += 2.
    elif index == 7:
        channel = int(rng.integers(0, 4)) if varied else 2
        kind = int(rng.integers(0, 3)) if varied else 0
        magnitude = (5. if channel == 0 else .45) * rng.choice([-1, 1])
        if kind == 0:
            case.bias[channel] = magnitude
        elif kind == 1:
            case.bias[channel] = magnitude * .65
            case.drift[channel] = magnitude * .025
        else:
            case.missing = channel
    elif index == 8:
        locations = rng.choice(BRANCHES, 2, replace=False) if varied else ("A", "C")
        case.leaks = {b: diameter * scale for b, scale in zip(locations, (.92, .82))}
    return case


def measurements(result):
    return np.array([*(result["observations"][key] for key in KEYS),
                     result["evaluation"]["F2_LPM"]])


class Plant:
    """One settled closure at most. Commit commands only after a successful solve."""
    def __init__(self, case, rng):
        self.case, self.rng = case, rng
        self.cache = {}
        self.closed = None
        self.result = self.solve(None)

    def solve(self, closed):
        if closed not in ACTIONS:
            raise ValueError("Exactly zero or one recognized closure is required")
        if closed not in self.cache:
            result = simulate(self.case.demands, self.case.leaks,
                              () if closed is None else (closed,), self.case.head)
            if result["evaluation"]["MASS_BALANCE_ERROR"] > .02:
                raise RuntimeError("Hydraulic mass-balance check failed")
            pressure = result["results"].node["pressure"].iloc[-1]
            if closed and any(pressure[f"T_{b}"] < MIN_PRESSURE
                              for b in BRANCHES if b != closed):
                raise RuntimeError("Unaffected outlet pressure below modeled minimum")
            self.cache[closed] = result
        return self.cache[closed]

    def command(self, closed):
        result = self.solve(closed)
        self.closed, self.result = closed, result

    def read(self, elapsed, metered):
        reading = (measurements(self.result) + self.case.bias + elapsed * self.case.drift
                   + self.rng.normal(size=5) * NOISE * self.case.noise)
        if self.case.missing >= 0:
            reading[self.case.missing] = np.nan
        if not metered:
            reading[4] = np.nan
        return reading


def build_bank(size=8):
    rng = np.random.default_rng(207)
    means, leaks, service, groups, safety = [], [], [], [], []
    pairs = tuple(combinations(BRANCHES, 2))
    options = {"Demand": 12 * size, "Sensor": max(size, 16), "Unknown": 3 * len(pairs)}
    for group, label in enumerate(LABELS):
        for j in range(options.get(label, size)):
            demands = {b: d + rng.uniform(-.32, .32) for b, d in NOMINAL_DEMAND.items()}
            faults, bias = {}, np.zeros(5)
            if label in BRANCHES or label == "Header":
                faults["HEADER" if label == "Header" else label] = 2.5 + (j % size) * 2.5 / max(1, size-1)
            elif label == "Demand":
                branch = BRANCHES[j % 4]
                increment = (1.6 + (j // 4) * 8.8 / (2 * size - 1)
                             if j < 8 * size else rng.uniform(2.8, 8.))
                demands[branch] += increment
                if j >= 8 * size:
                    other = rng.choice([b for b in BRANCHES if b != branch])
                    demands[other] += rng.uniform(1.4, 2.6)
            elif label == "Sensor":
                channel = j % 4
                bias[channel] = (1, -1)[(j // 4) % 2] * ((3., 6.) if channel == 0 else (.25, .55))[j // 8 % 2]
            elif label == "Unknown":
                for branch, scale in zip(pairs[j % len(pairs)], (.95, .84)):
                    faults[branch] = (3. + j // len(pairs) * .7) * scale
            responses, losses, delivered, safe = [], [], [], []
            head = 10. + rng.uniform(-.035, .035)
            for valve in ACTIONS:
                result = simulate(demands, faults, () if valve is None else (valve,), head)
                responses.append(measurements(result) + bias)
                losses.append(result["evaluation"]["LEAK_LPM"])
                delivered.append(result["evaluation"]["F2_LPM"])
                pressure = result["results"].node["pressure"].iloc[-1]
                safe.append(all(pressure[f"T_{b}"] >= MIN_PRESSURE for b in BRANCHES if b != valve))
            means.append(responses)
            leaks.append(losses)
            service.append(np.maximum(0, delivered[0] - np.array(delivered)))
            groups.append(group)
            safety.append(safe)
    # Broad contamination component provides a reference for model mismatch.
    means.append([[23., 9.75, 9.7 if v != "A" else 0., 9.7 if v != "D" else 0., 18.]
                  for v in ACTIONS])
    leaks.append([0.] * 5)
    service.append([0., *NOMINAL_DEMAND.values()])
    groups.append(8)
    safety.append([True] * 5)
    return dict(means=np.array(means), leaks=np.array(leaks), service=np.array(service),
                groups=np.array(groups), safety=np.array(safety))


def response_bank(size=None):
    size = int(os.getenv("AQUAPROBE_BANK_SIZE", "8")) if size is None else size
    if size < 4:
        raise ValueError("Response bank requires at least four candidates per group")
    signature = sha256(Path(__file__).read_bytes() + (ROOT / "hydraulics.py").read_bytes()
                       + f"{wntr.__version__}/{size}".encode()).hexdigest()[:16]
    cache = ROOT / "data" / f"response_bank_{signature}.npz"
    if cache.exists():
        try:
            with np.load(cache) as saved:
                return dict(saved)
        except (OSError, KeyError, ValueError):
            pass
    bank = build_bank(size)
    cache.parent.mkdir(exist_ok=True)
    temporary = cache.with_name(f"{cache.stem}_{os.getpid()}.npz")
    np.savez_compressed(temporary, **bank)
    temporary.replace(cache)
    return bank


def entropy(p):
    return -np.sum(p * np.log(np.maximum(p, 1e-300)), axis=-1)


class Belief:
    def __init__(self, bank, metered=False):
        self.bank = bank
        self.metered = metered
        self.groups = bank["groups"]
        self.onehot = np.eye(len(LABELS))[self.groups]
        self.logp = np.log(PRIORS[self.groups] / np.bincount(self.groups)[self.groups])
        self.logp -= logsumexp(self.logp)
        self.scales = np.tile(SIGMA, (len(self.groups), 1))
        self.scales[-1] = [10., .6, .85, .85, 9.]
        self.available = np.array([True, True, True, True, metered])
        self.fit = 0.

    @property
    def p(self):
        return np.exp(self.logp)

    @property
    def hypotheses(self):
        return self.p @ self.onehot

    def update(self, valve, reading):
        reading = np.asarray(reading)
        valid = np.isfinite(reading)
        valid[4] &= self.metered
        self.available = valid
        if not np.any(valid):
            self.fit = float("inf")
            return
        mu = self.bank["means"][:, ACTIONS.index(valve), :][:, valid]
        sigma = self.scales[:, valid]
        residual = ((reading[valid] - mu) / sigma) ** 2
        plausible = (self.groups != 8) & (self.p > 1e-5)
        self.fit = float(np.min(residual[plausible].sum(axis=1))) if plausible.any() else float("inf")
        self.logp += -.5 * residual.sum(axis=1) - np.log(sigma).sum(axis=1)
        self.logp -= logsumexp(self.logp)

    def estimate(self, valve=None):
        values = self.bank["leaks"][:, ACTIONS.index(valve)]
        known = np.arange(len(self.groups)) != len(self.groups) - 1
        weights = self.p[known]
        if weights.sum() < 1e-12:
            return (float("nan"),) * 3
        weights /= weights.sum()
        order = np.argsort(values[known])
        sorted_values = values[known][order]
        lo, hi = np.interp([.05, .95], np.cumsum(weights[order]), sorted_values)
        return float(weights @ values[known]), float(lo), float(hi)

    def scores(self, tested, policy, rng):
        mask = self.available
        if mask.sum() < 2:
            return {}
        prior_entropy = entropy(self.hypotheses)
        count = 96
        positions = (np.arange(count) + .5) / count
        candidates = np.searchsorted(np.cumsum(self.p), positions)
        offsets = rng.normal(size=(count, mask.sum()))
        scores = {}
        for index, valve in enumerate(ACTIONS):
            if valve in tested or not np.all(self.bank["safety"][self.p > .001, index]):
                continue
            means = self.bank["means"][:, index, :][:, mask]
            scales = self.scales[:, mask]
            reading = means[candidates] + offsets * scales[candidates]
            residual = (reading[:, None, :] - means[None, :, :]) / scales
            logp = self.logp - .5 * np.sum(residual**2, axis=-1) - np.log(scales).sum(axis=1)
            post = np.exp(logp - logsumexp(logp, axis=1, keepdims=True))
            gain = max(0., float(prior_entropy - entropy(post @ self.onehot).mean()))
            disruption = float(self.p @ self.bank["service"][:, index])
            penalty = 0. if policy == "gain" else .024 * disruption + (.035 if valve else 0.)
            scores[valve] = (gain - penalty, gain, disruption)
        return scores

    def decision(self, probs=None):
        h = self.hypotheses if probs is None else probs
        branch = BRANCHES[int(np.argmax(h[2:6]))]
        index = ACTIONS.index(branch)
        chance = max(h[2:6])
        residual = self.bank["leaks"][:, index]
        isolation = (FALSE_COST * (1 - chance) + .045 * (self.p @ self.bank["service"][:, index])
                     + LEAK_COST * (self.p @ np.minimum(residual / 5., 1.)) + .04)
        leak_risk = LEAK_COST * (self.p @ np.minimum(self.bank["leaks"][:, 0] / 5., 1.)) + h[8]
        if (chance >= ISOLATE_THRESHOLD and isolation < min(leak_risk, OPERATOR_COST)
                and np.all(self.bank["safety"][self.p > .001, index])):
            return "Isolate", branch
        if h[0] + h[1] >= .90 and leak_risk < OPERATOR_COST:
            return "Maintain", None
        return "Abstain", None


class Episode:
    """Clock-driven orchestration. Belief receives only readings and acknowledged valves."""
    TERMINAL = {"NORMAL", "RESOLVED", "ABSTAINED", "SAFE_STOP"}

    def __init__(self, bank, case, seed, policy="risk", metered=False):
        self.belief = Belief(bank, metered)
        self.plant = Plant(case, np.random.default_rng(seed))
        self.rng = np.random.default_rng(seed + 100001)
        self.policy = policy
        self.state, self.detail = "INITIALIZING", "All valves open"
        self.time, self.due = 0., .5
        self.target = None
        self.purpose = "initial"
        self.tested = set()
        self.probes, self.gain = 0, 0.
        self.scores = {}
        self.reading = self.plant.read(0., metered)
        self.final = None
        self.verified = False
        self.loss = self.disrupted = 0.
        self.initial_leak = self.plant.result["evaluation"]["LEAK_LPM"]
        self.history = []
        self.observe_repeat = False

    def transition(self, state, detail, delay=0.):
        self.state, self.detail, self.due = state, detail, self.time + delay
        self.history.append((round(self.time, 3), state, detail, self.plant.closed or "open"))
        self.history = self.history[-128:]

    def move(self, target, purpose):
        self.target, self.purpose = target, purpose
        self.transition("VALVE_ACTUATING", f"{'Close ' + target if target else 'Restore service'}", MOTION)

    def stop(self, reason="Emergency stop"):
        self.final = ("Abstain", None)
        self.target = None
        try:
            self.plant.command(None)
        except Exception as error:
            reason += f" / restoration failed: {error}"
            self.target = self.plant.closed
        self.transition("SAFE_STOP", reason)

    def tick(self, dt):
        evaluation = self.plant.result["evaluation"]
        self.loss += evaluation["LEAK_LPM"] * dt / 60.
        self.disrupted += max(0., sum(self.plant.case.demands.values()) - evaluation["F2_LPM"]) * dt / 60.
        self.time += dt
        if self.state in self.TERMINAL or self.time < self.due:
            return
        try:
            if self.time > MAX_SECONDS:
                self.stop("Diagnostic time limit")
            else:
                self.advance()
        except Exception as error:
            self.stop(f"Hydraulic/controller fault: {error}")

    def advance(self):
        if self.state == "INITIALIZING":
            self.transition("UPDATING_BELIEF", "Initial sensor sample")
        elif self.state == "UPDATING_BELIEF":
            self.reading = self.plant.read(self.time, self.belief.metered)
            self.belief.update(self.plant.closed, self.reading)
            if self.purpose == "initial" and self.belief.hypotheses[0] < .90:
                self.transition("ANOMALY_DETECTED", "Sensor residuals warrant investigation", 1.1)
            else:
                self.transition("INVESTIGATING", "Comparing posterior risk and probe utility", .75)
        elif self.state == "ANOMALY_DETECTED":
            self.transition("INVESTIGATING", "Compare counterfactual valve responses", .65)
        elif self.state == "INVESTIGATING":
            self.plan()
        elif self.state == "PROBE_SELECTED":
            if self.target is None:
                self.purpose = "observe"
                self.transition("UPDATING_BELIEF", "Independent sensor sample")
            else:
                self.move(self.target, "probe")
        elif self.state == "ISOLATING":
            if self.plant.closed == self.target:
                self.purpose = "isolate"
                self.transition("VERIFYING", "Collecting independent verification sample", SETTLE)
            else:
                self.move(self.target, "isolate")
        elif self.state == "VALVE_ACTUATING":
            self.plant.command(self.target)
            self.transition("SETTLING", "Settled hydraulic solution acknowledged", SETTLE)
        elif self.state == "SETTLING":
            if self.purpose == "isolate":
                self.transition("VERIFYING", "Checking isolation response")
            elif self.purpose == "restore":
                self.transition("INVESTIGATING", "Service restored; compare remaining actions")
            elif self.purpose == "rollback":
                self.transition("ABSTAINED", "Verification failed; service restored")
            else:
                self.transition("UPDATING_BELIEF", "Updating with settled sensor readings")
        elif self.state == "VERIFYING":
            self.verify()

    def plan(self):
        decision, branch = self.belief.decision()
        valid = self.belief.available
        if not valid[0] or valid[:4].sum() < 3 or self.belief.fit > 19.:
            decision, branch = "Abstain", None
        if self.plant.closed is not None and (decision != "Isolate" or branch != self.plant.closed):
            self.move(None, "restore")
            return
        self.scores = {}
        if (self.policy != "passive" and self.probes < MAX_PROBES and valid[0]
                and valid[:4].sum() >= 3 and self.belief.fit <= 19.
                and self.belief.hypotheses[0] < .94 and self.plant.closed is None):
            skip = self.tested | ({None} if self.observe_repeat else set())
            self.scores = self.belief.scores(skip, self.policy, self.rng)
            if self.policy == "fixed":
                candidates = [b for b in BRANCHES if b in self.scores]
                choice = candidates[0] if candidates else None
                proceed = bool(candidates) and decision != "Isolate"
            else:
                choice = max(self.scores, key=lambda b: self.scores[b][0], default=None)
                utility = self.scores.get(choice, (0., 0., 0.))[0]
                proceed = utility > (.24 if decision == "Isolate" else .045)
            if proceed:
                self.target = choice
                self.gain = self.scores[choice][1]
                if choice is None:
                    self.observe_repeat = True
                else:
                    self.probes += 1
                    self.tested.add(choice)
                self.transition("PROBE_SELECTED", f"Probe {choice or 'observe'} | IG {self.gain:.3f} nats", 1.45)
                return
        self.final = decision, branch
        if decision == "Isolate":
            self.target = branch
            self.transition("ISOLATING", f"Expected risk supports isolating {branch}", 1.05)
        elif decision == "Maintain":
            self.transition("NORMAL", "Maintain service under the current evidence")
        else:
            self.transition("ABSTAINED", "Operator review required; service open")

    def verify(self):
        self.verified = False
        branch = self.plant.closed
        self.reading = self.plant.read(self.time, self.belief.metered)
        self.belief.update(branch, self.reading)
        decision, target = self.belief.decision()
        if (self.belief.available[0] and self.belief.available[1]
                and self.reading[1] >= MIN_PRESSURE and self.belief.fit < 15.
                and decision == "Isolate" and target == branch):
            self.verified = True
            self.transition("RESOLVED", f"Isolation {branch} verified by sensor response")
        else:
            self.final = ("Abstain", None)
            self.move(None, "rollback")
