import wntr
import numpy as np
import scipy
import pandas as pd
import networkx as nx
import matplotlib
import plotly
import streamlit

print("=" * 50)
print("AQUAPROBE 2.0 - ENVIRONMENT TEST")
print("=" * 50)

print("WNTR:", wntr.__version__)
print("NumPy:", np.__version__)
print("SciPy:", scipy.__version__)
print("Pandas:", pd.__version__)
print("NetworkX:", nx.__version__)
print("Matplotlib:", matplotlib.__version__)
print("Plotly:", plotly.__version__)
print("Streamlit:", streamlit.__version__)

# Create a small hydraulic network
wn = wntr.network.WaterNetworkModel()

# Water source with 10 metres of hydraulic head
wn.add_reservoir("SOURCE", base_head=10.0)

# Consumer junction
wn.add_junction(
    "CONSUMER",
    base_demand=0.0001,
    elevation=0.0
)

# Connect source and consumer
wn.add_pipe(
    "PIPE_1",
    "SOURCE",
    "CONSUMER",
    length=5.0,
    diameter=0.025,
    roughness=130
)

# Pressure-dependent demand
wn.options.hydraulic.demand_model = "PDD"
wn.options.hydraulic.minimum_pressure = 0.0
wn.options.hydraulic.required_pressure = 5.0
wn.options.time.duration = 0

# Execute actual hydraulic simulation
sim = wntr.sim.WNTRSimulator(wn)
results = sim.run_sim()

pressure = results.node["pressure"].loc[0, "CONSUMER"]
flow = results.link["flowrate"].loc[0, "PIPE_1"]

print("\nHYDRAULIC SIMULATION RESULTS")
print(f"Pressure: {pressure:.4f} m of water head")
print(f"Flow rate: {flow * 60000:.4f} L/min")

assert np.isfinite(pressure) and pressure > 0
assert np.isfinite(flow) and flow > 0

print("\nALL TESTS PASSED")
print("AQUAPROBE ENVIRONMENT READY")
