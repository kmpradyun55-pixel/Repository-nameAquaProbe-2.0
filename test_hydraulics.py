from hydraulics import simulate, NOMINAL_DEMAND

import pandas as pd
from pathlib import Path

scenarios = {
    "NORMAL": {},

    "BRANCH_A_LEAK": {
        "leaks": {"A": 4.0}
    },

    "BRANCH_B_LEAK": {
        "leaks": {"B": 4.0}
    },

    "BRANCH_C_LEAK": {
        "leaks": {"C": 4.0}
    },

    "BRANCH_D_LEAK": {
        "leaks": {"D": 4.0}
    },

    "HEADER_LEAK": {
        "leaks": {"HEADER": 4.0}
    },

    "DEMAND_INCREASE": {
        "demands": {
            **NOMINAL_DEMAND,
            "B": 10.0
        }
    },

    "LEAK_B_CLOSE_B": {
        "leaks": {"B": 4.0},
        "closed_valves": ["B"]
    },

    "LEAK_B_CLOSE_A": {
        "leaks": {"B": 4.0},
        "closed_valves": ["A"]
    },

    "HEADER_LEAK_CLOSE_B": {
        "leaks": {"HEADER": 4.0},
        "closed_valves": ["B"]
    }
}

records = []
outputs = {}

for name, params in scenarios.items():

    print(f"Running: {name}")

    out = simulate(**params)
    outputs[name] = out

    obs = out["observations"]
    ev = out["evaluation"]

    records.append({
        "Scenario": name,
        **obs,
        "F2_LPM": ev["F2_LPM"],
        "LEAK_LPM": ev["LEAK_LPM"],
        "Mass_Error": ev["MASS_BALANCE_ERROR"]
    })

df = pd.DataFrame(records)

print("\n" + "=" * 80)
print("HYDRAULIC SCENARIO RESULTS")
print("=" * 80)

print(df.round(4).to_string(index=False))

Path("results").mkdir(exist_ok=True)

df.to_csv(
    "results/hydraulic_validation.csv",
    index=False
)

def leak(name):
    return outputs[name]["evaluation"]["LEAK_LPM"]

def inlet(name):
    return outputs[name]["observations"]["F1_LPM"]

checks = {
    "Normal operation has no leak":
        abs(leak("NORMAL")) < 0.01,

    "Branch B leak increases inlet flow":
        inlet("BRANCH_B_LEAK") > inlet("NORMAL"),

    "Closing correct branch stops leak":
        abs(leak("LEAK_B_CLOSE_B")) < 0.01,

    "Closing wrong branch leaves leak active":
        leak("LEAK_B_CLOSE_A") > 0.1,

    "Header leak persists after branch closure":
        leak("HEADER_LEAK_CLOSE_B") > 0.1,

    "Legitimate demand increase is not a leak":
        abs(leak("DEMAND_INCREASE")) < 0.01,

    "Mass balance is consistent":
        df["Mass_Error"].max() < 0.05
}

print("\nVALIDATION CHECKS")

for name, passed in checks.items():
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")

print(f"\nPassed: {sum(checks.values())}/{len(checks)}")

assert all(checks.values()), "Hydraulic validation failed"

print("\nALL HYDRAULIC TESTS PASSED")
print("PART 2 COMPLETE")
