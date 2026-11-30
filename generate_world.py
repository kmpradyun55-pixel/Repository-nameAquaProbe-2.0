"""Generate the dependency-free Webots hydraulic test bay."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
nodes = []
BLUE = ".06 .38 .64"
STEEL = ".50 .61 .67"
DARK = ".13 .19 .23"
ORANGE = "1 .48 .055"


def shape(geometry, color, metal=.27, material=""):
    return (f"Shape {{ appearance {material} PBRAppearance {{ baseColor {color} "
            f"roughness .48 metalness {metal} }} geometry {geometry} }}")


def place(x, y, z, children, rotation="", name=""):
    prefix = f"DEF {name} " if name else ""
    return f"{prefix}Pose {{ translation {x} {y} {z} {rotation} children [ {children} ] }}"


def box(x, y, z, size, color=DARK):
    nodes.append(place(x, y, z, shape(f"Box {{ size {size} }}", color)))


def cylinder(x, y, z, diameter, length, color=BLUE, axis="z", metal=.27):
    rotation = {"x": "rotation 0 1 0 1.5708", "y": "rotation 1 0 0 1.5708", "z": ""}[axis]
    nodes.append(place(x, y, z, shape(f"Cylinder {{ radius {diameter/2} height {length} subdivision 24 }}",
                                      color, metal), rotation))


def marker(name, x, y, z, color, radius=.065):
    nodes.append(place(x, y, z, shape(f"Sphere {{ radius {radius} subdivision 2 }}",
                                      color, 0, f"DEF {name}_MAT"), name=name))


def arrow(name, x, y):
    nodes.append(place(x, y, 1.08, shape("Cone { bottomRadius .095 height .23 }",
                                       ".19 .83 1", 0, f"DEF {name}_MAT"),
                       "rotation 0 1 0 1.5708", name))


def main():
    nodes.clear()
    box(0, 0, -.19, "23 20 .36", ".12 .16 .19")
    box(-.3, 0, -.03, "13.7 12 .2", ".21 .26 .29")
    for y in (-6, 6):
        box(-.25, y, .09, "14 .08 .025", ORANGE)
    for x in (-7.2, 6.7):
        box(x, 0, .09, ".08 12 .025", ORANGE)
    for y in range(-8, 9, 2):
        box(-8.6, y, .008, ".06 .65 .025", ".57 .62 .65")
    box(0, 8.5, .8, "19 .16 1.6", DARK)
    for x in range(-8, 9, 2):
        box(x, 8.36, .82, ".14 .24 1.64", STEEL)
    # Source reservoir, plinth, pump and inlet spool.
    box(-6.15, 0, .23, "2.2 2.3 .3", DARK)
    cylinder(-6.2, 0, 1.4, 1.9, 2.2, BLUE)
    for z in (.42, .72, 1.75, 2.46):
        cylinder(-6.2, 0, z, 1.96, .1, STEEL)
    cylinder(-6.2, 0, 2.56, .53, .15, DARK)
    box(-4.62, 0, .29, "1.04 1.12 .32", STEEL)
    cylinder(-4.64, 0, .79, .76, .82, DARK, "x")
    for x in (-4.94, -4.76, -4.58, -4.40):
        cylinder(x, 0, .79, .8, .045, STEEL, "x")
    cylinder(-3.92, 0, .8, .24, 2.8, BLUE, "x")
    cylinder(-3.67, 0, .8, .43, .33, STEEL, "x")
    cylinder(-3.67, 0, 1.045, .30, .20, DARK)
    marker("INLET", -3.67, 0, 1.16, ".2 .95 .92")
    for i in range(4):
        arrow(f"MAIN_FLOW_{i}", -4+i*.4, 0)
    cylinder(-2.6, 0, .8, .29, 9.5, BLUE, "y")
    for y in (-4.78, 4.78):
        cylinder(-2.6, y, .8, .42, .15, STEEL, "y")
    for name, x, y in (("P1", -2.6, -.65), ("P2", .05, -4.35), ("P3", .05, 4.35)):
        cylinder(x, y, 1., .115, .35, STEEL)
        cylinder(x, y, 1.18, .27, .12, DARK)
        marker(name, x, y, 1.28, ".17 1 .73", .08)
    origins = [(-2.6, .6)]
    for i, b in enumerate("ABCD"):
        y = -4.35 + i*2.9
        origins.append((2.65, y))
        for x in (-2.6, 1.3, 4.15):
            box(x, y, .38, ".21 .35 .65", STEEL)
            box(x, y, .12, ".57 .56 .10", DARK)
        cylinder(-1.95, y, .8, .23, 1.25, BLUE, "x")
        cylinder(1.55, y, .8, .22, 5.2, BLUE, "x")
        for x in (-2.44, -1.65, -.97, 2.65, 4.16):
            cylinder(x, y, .8, .36, .10, STEEL, "x")
        cylinder(-1.32, y, .8, .46, .61, DARK, "x")
        cylinder(-1.32, y, 1.09, .16, .39, STEEL)
        handle = shape("Box { size .67 .13 .09 }", ORANGE)
        nodes.append(place(-1.32, y, 1.33, handle, "rotation 0 0 1 0", f"HANDLE_{b}"))
        marker(f"STATUS_{b}", -1.32, y, 1.49, ".2 .9 .96")
        box(5.03, y, .15, "1.65 1.55 .15", DARK)
        cylinder(5.03, y, .55, 1.42, .88, STEEL)
        cylinder(5.03, y, 1.0, 1.48, .09, DARK)
        cylinder(5.03, y, 1.055, 1.23, .032, BLUE, metal=.08)
        cylinder(4.25, y, .98, .23, .35, BLUE)
        cylinder(4.63, y, 1.14, .22, .8, BLUE, "x")
        cylinder(5.03, y, 1.25, .23, .23, STEEL)
        for j in range(7):
            arrow(f"FLOW_{b}_{j}", -.95+j*.7, y)
    for i, (x, y) in enumerate(origins):
        marker(f"ALARM_{i}", x, y, -3, "1 .20 .06", .115)
        for j in range(13):
            marker(f"SPRAY_{i}_{j}", x, y, -3, ".18 .78 1", .044)
    world = ROOT / "worlds" / "aquaprobe.wbt"
    world.parent.mkdir(exist_ok=True)
    header = """#VRML_SIM R2025a utf8
WorldInfo { basicTimeStep 32 title "AquaProbe 2.0" }
Viewpoint {
  position 3 -7 22
  orientation -.447465 .541157 .711986 1.997782
  fieldOfView .98
}
Background { skyColor [ .09 .13 .18 ] }
DirectionalLight { direction -.3 .5 -1 intensity 1.5 ambientIntensity .55 castShadows TRUE }
DirectionalLight { direction .5 -.4 -.75 intensity .65 }
Robot { supervisor TRUE controller "aquaprobe_supervisor" name "AquaProbe 2.0" }
"""
    world.write_text(header + "\n".join(nodes) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
