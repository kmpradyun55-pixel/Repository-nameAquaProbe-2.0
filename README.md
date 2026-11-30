# AquaProbe 2.0

[AquaProbe 2.0 source repository](https://github.com/kmpradyun55-pixel/Repository-nameAquaProbe-2.0)

![AquaProbe Webots demonstration](docs/media/banner.png)

**Investigate Before Isolating.** AquaProbe is a four-branch Physical AI simulation for risk-aware water leak diagnosis under uncertain consumption and imperfect sensing. A rise in inlet flow alone cannot distinguish a leak from increased consumer demand. AquaProbe measures how the network responds to carefully selected temporary valve closures before deciding whether to isolate.

## Launch on Windows

Use the existing project Python 3.12 environment and Webots R2025a. If rebuilding the environment, create a virtual environment at `.venv` and install `requirements.txt`. The simulator runs locally after setup.

```powershell
Set-Location D:\VSProjects\AquaProbe_2.0
Set-ExecutionPolicy -Scope Process Bypass
.\run_webots.ps1
```

The launcher checks dependency imports, detects Webots, and writes the controller-local interpreter configuration. Pass `-WebotsExe` for a custom installation. After first launch, you can open `worlds/aquaprobe.wbt` directly on the same machine. First startup builds the response bank and displays the initialization status. `AQUAPROBE_BANK_SIZE` controls grid density with a default of 8 and minimum of 4. `AQUAPROBE_LEAK_MM` changes the manual scenario diameter from its 4 mm default. The randomized cases and 5 mm Branch B demo injection use their own diameter settings.

Run `.\run_webots.ps1 -RecordDemo` to have Webots capture the automated sequence at 1920×1080 in `results/aquaprobe_demo.mp4`. Wait for Webots to close and finish encoding. For live recording, launch normally and use the controls below.

## Webots controls

| Key | Action |
| --- | --- |
| 0 or R | Restore all valves and reset to normal |
| 1–4 | Inject a leak in A, B, C or D |
| 5 | Inject a common-header leak |
| 6 | Increase consumer demand |
| 7 | Inject a pressure-sensor offset |
| 8 | Inject two branch leaks |
| 9 | Randomized blind episode with hidden evaluator and spray |
| Space | Pause or resume the diagnostic clock |
| G | Toggle evaluator and leak spray visibility. Blind episodes lock ground truth until a final decision. |
| M | Switch between uncertain demand and F2-metered calibration, then restart |
| E | Stop diagnosis and restore open valves in the model |
| D | Start the automated narrative |
| H | Toggle the controls legend |

Click inside the Webots 3D view before pressing keys. The controller advances while Webots is running.

## Architecture

![AquaProbe closed-loop system architecture](docs/media/architecture.png)

**Webots Supervisor → WNTR plant adapter → F1 and P1/P2/P3 readings → Bayesian candidate posterior → information-gain planner → acknowledged valve command → settled WNTR response.**

The existing `hydraulics.py` supplies the source head, Hazen–Williams network, pressure-dependent demands and physical orifice leaks. Source head is nominally 10 m, consumer demand is 18 L/min across the four branches, and the discharge coefficient is 0.75. WNTR computes the pressure-dependent leak discharge using orifice area in square metres and gravitational head. Multiplying cubic metres per second by 60,000 gives litres per minute. The plant solves each new valve configuration once per episode, checks mass balance within 0.02 L/min, checks at least 5 m of predicted pressure at all unaffected consumers, and acknowledges only valid commands. The fixed star topology preserves connectivity to every unaffected branch. Settled state permits zero or one closure.

The animated tank and pump represent the source-head abstraction. Moving arrows and spray are visual proxies driven by steady pipe flow and nodal leak discharge. Each valve animates for 0.85 s and waits a further 1.25 s before observation. The model resolves steady operating points. Transient pump dynamics, surge, and water hammer require a different model and physical validation.

The sensor adapter applies seeded Gaussian noise with standard deviations of 0.22 L/min for flows and 0.019 m for pressures. Scenario settings can vary noise scale, additive bias, elapsed-time drift and availability. F2 is excluded at the observation interface and in the uncertain-demand likelihood. Evaluator truth and rendering use a separate data path. The last assimilated observation is displayed as SAMPLE.

The response bank holds the same candidate demand, leak diameter, head and bias across all five valve configurations. It covers normal operation, unexpected demand, four branch leaks, sensor bias, header leaks, modeled two-branch faults and a broad mismatch component. The cache key includes model and inference source, WNTR version and bank size. The likelihood combines sensor noise with channel-specific model error. Missing readings are masked. The engine uses log-sum-exp normalization and marginalizes candidate weights into fault probabilities. The displayed 90% interval and estimate are conditional on the explicit hydraulic candidates and may be unreliable at high unresolved probability.

The planner estimates expected entropy reduction in nats using 96 weighted predictive samples, then subtracts 0.024 nats per predicted L/min of service affected and 0.035 nats per valve motion. Isolation requires branch posterior at least 0.91, model fit, support from available measurements, feasible service pressure and lower expected cost than continued leak or operator review. Cost weights include false isolation (20), continued leak (up to 2), operator review (1.15), affected service and actuation. A new sensor sample checks isolation and triggers rollback if inconsistent. The controller limits episodes to three temporary closures and 45 simulated seconds.

## Evaluation and reproducibility

```powershell
.\.venv\Scripts\python.exe test_hydraulics.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe evaluate.py --seed 7600
.\run_webots.ps1 -Smoke
```

`results/evaluation_results.csv` contains paired per-episode results. `results/evaluation_summary.csv` and `results/charts/` contain measured aggregates and plots. The default held-out suite uses 45 episodes per policy, five cases of each scenario type, with separate candidate-bank seed 207. The four methods share the sensor interface and final risk logic, with passive observation, fixed-order probing, gain-only scoring and service-aware scoring as policy variants. The fixed horizon is 60 simulated seconds, and the no-intervention baseline keeps all valves open at the same episode's measured initial leak rate. Disrupted service includes temporary and permanent delivery reductions over that horizon. False isolation rates are reported per episode and per persistent isolation. Verification is reported per isolation attempt.

Closed-branch demand increases can closely mimic a leak response. Sparse pressure sensing, finite hypothesis coverage and repeated residual assumptions can produce false isolation or abstention. Posteriors are model-based and the Brier score reflects this small synthetic study. The estimates do not establish field accuracy, eligibility or readiness.

| Method | Correct branch isolation | False isolation / episodes | False isolation / retained isolations | Abstained | Mean probes | Water saved / episode |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Passive | 0/20 | 0/45 | n/a | 39/45 | 0.00 | 0.00 L |
| Fixed sequence | 1/20 | 1/45 | 1/2 | 28/45 | 2.49 | 0.28 L |
| Gain-only | 2/20 | 1/45 | 1/3 | 28/45 | 2.04 | 0.40 L |
| Risk-aware | 2/20 | 1/45 | 1/3 | 27/45 | 1.71 | 0.34 L |

The risk-aware policy covered 18 of 45 cases and classified 7 of those 18 correctly. Its mean diagnostic time was 15.08 simulated seconds, mean leak-flow error was 2.87 L/min and mean disrupted delivery was 0.71 L over the 60-second horizon. Three of five attempted isolations passed model-based verification. The demo features a separate 5 mm leak for a clearly observable intervention. The held-out branch leak diameters range from 2.6 to 4.8 mm. This suite supports an assessment of trade-offs at its tested scale.

The current deliverable includes the native Webots model, all ten episode selections, Bayesian and fixed-order investigation, simulated safety checks, automatic demo, unit tests and held-out evaluation. The Hanoi benchmark, physical hardware or firmware, transient hydraulics and field calibration are outside this implementation.

## Sim-to-real path

Retain the observation and acknowledged single-valve command interface. A laboratory controller could use an ESP32 for valve drivers and sensor acquisition and a Raspberry Pi or laptop for inference. Instrument an independently measured inlet and return, two or three pressure channels, a four-outlet manifold, calibrated leak ports, and a pump bypass or pressure relief. Determine limits with a hardware safety review and test on measured fault and demand responses before enabling autonomous isolation. The current deliverable is a simulation.

## Attribution

Hydraulic calculations use WNTR from the U.S. EPA and Sandia National Laboratories. EPANET, developed by the U.S. EPA, provides the network-model format and hydraulic context. The simulation view and Supervisor API are provided by Cyberbotics Webots.

## Repository layout

| Path | Contents |
| --- | --- |
| `aquaprobe.py`, `hydraulics.py` | Scenarios, observations, Bayesian inference and WNTR plant |
| `controllers/`, `worlds/`, `models/` | Webots Supervisor, scene and nominal hydraulic model |
| `evaluate.py`, `tests/`, `results/` | Paired comparison, regression tests and lightweight results |
| `docs/`, `run_webots.ps1` | Demo guide, architecture and Windows launcher |

The response bank is generated and cached on first launch. To prebuild it, run `.\.venv\Scripts\python.exe -c "from aquaprobe import response_bank; response_bank()"`.
