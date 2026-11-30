# Record the AquaProbe demonstration

1. Run `Set-ExecutionPolicy -Scope Process Bypass` and `.\run_webots.ps1` from `D:\VSProjects\AquaProbe_2.0`.
2. Use the launcher's full-screen view and a 1920×1080 recording canvas if available.
3. Wait for the initial NORMAL screen, start recording, click the viewport, and press **D** once.
4. Keep the initial camera view. The demo runs normal monitoring, a 5 mm Branch B leak, an increased-demand episode, a header leak, then a measured summary. Stage timing depends on the decisions the controller computes.
5. Stop recording after the summary. The full run should fit comfortably inside five minutes.

To capture the same sequence directly from Webots, run `.\run_webots.ps1 -RecordDemo`. It starts the demo automatically and writes `results/aquaprobe_demo.mp4` at 1920×1080. Add voiceover separately if needed.

In the reference capture, the Branch B leak starts around 0:06, verification completes around 0:15, the demand episode starts around 0:24, the header episode starts around 0:45, and the summary appears around 1:16. The capture runs 1:23.

For individual takes, press **1–4** for branch leaks, **5** for a header leak, **6** for a demand increase, **7** for sensor bias, **8** for simultaneous leaks, or **9** for a randomized blind test. Use **G** to reveal blind ground truth after diagnosis, **Space** to hold a decision frame, **R** to reset, and **E** to stop and reopen service paths. **M** enables metered calibration. Leave uncertain-demand mode enabled for the primary demonstration.

## Suggested narration

- “The system starts with all four outlets open. The inlet measures roughly eighteen litres per minute.”
- “A rise in flow could be consumption or leakage. The controller compares how its hypotheses would respond to each valve closure and weighs that information against interrupted service.”
- “Watch the valve move, the flow respond and the posterior update. A persistent closure needs low expected risk and a second measurement consistent with the prediction.”
- “An increase in legitimate demand also changes flow. With a header leak, the supply side remains connected when a branch closes. The system can reopen service and ask an operator to investigate.”
- “The summary reports measured leak reduction, probes and interrupted delivery. A future lab rig could replace the virtual sensors and valve commands with a calibrated hardware adapter.”

Show the evaluator independently of the estimated leakage. Highlight the held-out sample size and report false isolation together with abstention and coverage. Disclose that the hydraulic model uses settled states and that simulated outcomes provide no physical validation.
