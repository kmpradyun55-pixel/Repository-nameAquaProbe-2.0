import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import wntr
from hydraulics import simulate

out = simulate(leaks={"B": 4.0})

wn = out["network"]
results = out["results"]

pressure = results.node["pressure"].iloc[-1]

flow = (
    results.link["flowrate"].iloc[-1].abs()
    * 60000
)

fig, ax = plt.subplots(figsize=(14, 8))

wntr.graphics.plot_network(
    wn,
    node_attribute=pressure,
    link_attribute=flow,
    node_size=180,
    link_width=4,
    node_labels=True,
    link_labels=True,
    node_cmap=plt.cm.viridis,
    link_cmap=plt.cm.Blues,
    node_colorbar_label="Pressure (m)",
    link_colorbar_label="Flow (L/min)",
    ax=ax
)

ax.set_title(
    "AquaProbe 2.0 | Branch B Leak Simulation",
    fontsize=16,
    fontweight="bold"
)

x, y = wn.get_node("L_B").coordinates

ax.scatter(
    x, y,
    s=400,
    facecolors="none",
    edgecolors="red",
    linewidths=3,
    zorder=10
)

ax.annotate(
    "Injected leak",
    (x, y),
    xytext=(x + 0.3, y + 0.4),
    color="red",
    fontweight="bold",
    arrowprops=dict(arrowstyle="->", color="red")
)

plt.savefig(
    "results/hydraulic_network.png",
    dpi=200,
    bbox_inches="tight"
)

plt.close()

print("Network visualization generated")
print("results/hydraulic_network.png")
