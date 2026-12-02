# KLayout batch renderer:  klayout -zz -r docs/scripts/render_gds.py -rd gds=<file> -rd out=<png>
#   optional: -rd w=2400 -rd h=1600 -rd hide=<comma list of layer/datatype to hide> -rd box=x1,y1,x2,y2
import pya
gds = globals().get("gds"); out = globals().get("out")
W = int(globals().get("w", "2400")); H = int(globals().get("h", "1700"))
hide = [h for h in globals().get("hide", "").split(",") if h]
lv = pya.LayoutView()
lv.set_config("background-color", "#ffffff")
lv.set_config("grid-visible", "false")
lv.set_config("text-visible", "true")
lv.load_layout(gds, 0)
lv.max_hier()
lv.load_layer_props("/root/pdk/sky130A/libs.tech/klayout/tech/sky130A.lyp")
it = lv.begin_layers()
while not it.at_end():
    lp = it.current()
    tag = f"{lp.source_layer}/{lp.source_datatype}"
    if tag in hide or lp.source_layer in (81, 235, 236):   # hide prBoundary/areaid clutter
        lp.visible = False
        lv.set_layer_properties(it, lp)
    it.next()
box = globals().get("box")
if box:
    x1, y1, x2, y2 = map(float, box.split(","))
    lv.zoom_box(pya.DBox(x1, y1, x2, y2))
else:
    lv.zoom_fit()
lv.save_image(out, W, H)
print("wrote", out)
