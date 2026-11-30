import wntr
import numpy as np
from pathlib import Path

BRANCHES = ("A", "B", "C", "D")

# Consumer demand in litres per minute
NOMINAL_DEMAND = {
    "A": 4.0,
    "B": 5.0,
    "C": 3.0,
    "D": 6.0
}

BRANCH_LENGTH = {
    "A": 6.0,
    "B": 8.0,
    "C": 10.0,
    "D": 12.0
}


def build_network(
    demands=None,
    leaks=None,
    closed_valves=None,
    source_head=10.0
):
    demands = (
        NOMINAL_DEMAND.copy()
        if demands is None else demands
    )

    leaks = {} if leaks is None else leaks

    closed_valves = (
        set() if closed_valves is None
        else set(closed_valves)
    )

    wn = wntr.network.WaterNetworkModel()

    wn.options.time.duration = 0
    wn.options.hydraulic.demand_model = "PDD"
    wn.options.hydraulic.minimum_pressure = 0.0
    wn.options.hydraulic.required_pressure = 5.0
    wn.options.hydraulic.pressure_exponent = 0.5

    # Water source
    wn.add_reservoir(
        "SOURCE",
        base_head=source_head,
        coordinates=(0, 2.5)
    )

    # Common distribution header
    wn.add_junction(
        "HEADER",
        base_demand=0,
        elevation=0,
        coordinates=(2, 2.5)
    )

    # Inlet flow measurement point
    wn.add_pipe(
        "F1_PIPE",
        "SOURCE",
        "HEADER",
        length=5.0,
        diameter=0.025,
        roughness=130
    )

    # Four consumer branches
    for i, branch in enumerate(BRANCHES):

        y = 4 - i

        wn.add_junction(
            f"P_{branch}",
            base_demand=0,
            elevation=0,
            coordinates=(3, y)
        )

        wn.add_junction(
            f"L_{branch}",
            base_demand=0,
            elevation=0,
            coordinates=(5, y)
        )

        wn.add_junction(
            f"T_{branch}",
            base_demand=demands[branch] / 60000,
            elevation=0,
            coordinates=(7, y)
        )

        # On/off isolation link
        wn.add_pipe(
            f"V_{branch}",
            "HEADER",
            f"P_{branch}",
            length=0.2,
            diameter=0.015,
            roughness=130,
            initial_status=(
                "CLOSED"
                if branch in closed_valves
                else "OPEN"
            )
        )

        # Pipe before leak position
        wn.add_pipe(
            f"PIPE_{branch}_1",
            f"P_{branch}",
            f"L_{branch}",
            length=BRANCH_LENGTH[branch] / 2,
            diameter=0.015,
            roughness=130
        )

        # Pipe after leak position
        wn.add_pipe(
            f"PIPE_{branch}_2",
            f"L_{branch}",
            f"T_{branch}",
            length=BRANCH_LENGTH[branch] / 2,
            diameter=0.015,
            roughness=130
        )

    # Add physical orifice leaks
    # Input leak diameter is in millimetres
    for location, diameter_mm in leaks.items():

        node_name = (
            "HEADER"
            if location == "HEADER"
            else f"L_{location}"
        )

        diameter_m = diameter_mm / 1000.0

        area = np.pi * (diameter_m / 2.0) ** 2

        wn.get_node(node_name).add_leak(
            wn,
            area=area,
            discharge_coeff=0.75,
            start_time=0
        )

    return wn


def simulate(
    demands=None,
    leaks=None,
    closed_valves=None,
    source_head=10.0
):

    wn = build_network(
        demands=demands,
        leaks=leaks,
        closed_valves=closed_valves,
        source_head=source_head
    )

    sim = wntr.sim.WNTRSimulator(wn)
    results = sim.run_sim(convergence_error=True)

    pressure = results.node["pressure"].iloc[-1]
    demand = results.node["demand"].iloc[-1]
    leak_flow = results.node["leak_demand"].iloc[-1]
    flow = results.link["flowrate"].iloc[-1]

    inlet_lpm = float(flow["F1_PIPE"] * 60000)

    consumer_lpm = {
        b: float(demand[f"T_{b}"] * 60000)
        for b in BRANCHES
    }

    return_lpm = sum(consumer_lpm.values())

    total_leak_lpm = float(leak_flow.sum() * 60000)

    # Measurements available to AI
    observations = {
        "F1_LPM": inlet_lpm,
        "P1_M": float(pressure["HEADER"]),
        "P2_M": float(pressure["P_A"]),
        "P3_M": float(pressure["P_D"])
    }

    # Hidden measurements for evaluation only
    evaluation = {
        "F2_LPM": return_lpm,
        "LEAK_LPM": total_leak_lpm,
        "MASS_BALANCE_ERROR": abs(
            inlet_lpm - return_lpm - total_leak_lpm
        ),
        "CONSUMER_LPM": consumer_lpm
    }

    if not all(
        np.isfinite(v) for v in observations.values()
    ):
        raise RuntimeError("Invalid hydraulic readings")

    return {
        "observations": observations,
        "evaluation": evaluation,
        "network": wn,
        "results": results
    }


if __name__ == "__main__":

    output = simulate()

    print("=" * 55)
    print("AQUAPROBE 2.0 - FOUR BRANCH NETWORK")
    print("=" * 55)

    print("\nAI SENSOR MEASUREMENTS")

    for key, value in output["observations"].items():
        print(f"{key:25s}: {value:.4f}")

    print("\nEVALUATOR MEASUREMENTS")

    for key, value in output["evaluation"].items():
        print(f"{key}: {value}")

    Path("models").mkdir(exist_ok=True)

    wntr.network.write_inpfile(
        output["network"],
        "models/aquaprobe_nominal.inp"
    )

    print("\nNetwork saved successfully")
    print("HYDRAULIC ENGINE READY")
