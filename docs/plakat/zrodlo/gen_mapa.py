"""Generuje ../mapa-sieci-plakat.drawio: kopia schematu sieci z plakatu (mapa_sieci_drawio_v2.png, jednostki = px obrazu / 4).

Użycie: python3 gen_mapa.py ../mapa-sieci-plakat.drawio
"""
import sys
from xml.sax.saxutils import quoteattr

cells = []
nid = [0]


def new_id(p):
    nid[0] += 1
    return f"{p}{nid[0]}"


GRAY = "fontColor=light-dark(#666666,#B3B3B3);"
TXT = "text;html=1;strokeColor=none;fillColor=none;whiteSpace=nowrap;verticalAlign=middle;rounded=0;labelBackgroundColor=light-dark(#FFFFFF,#1D1D1D);fontFamily=Helvetica;"
EDGE = "endArrow=none;html=1;rounded=0;strokeWidth=1.5;"
BLUE = "light-dark(#1B75B4,#4FA9DE)"


def vertex(style, x, y, w, h, value="", id_=None):
    i = id_ or new_id("v")
    cells.append(f'<mxCell id="{i}" value={quoteattr(value)} style={quoteattr(style)} vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
    return i


def text(value, cx, cy, size=10, gray=False, align="center", w=200, bold=False, x=None):
    style = TXT + f"fontSize={size};align={align};" + (GRAY if gray else "") + ("fontStyle=1;" if bold else "")
    h = size + 4
    if x is None:
        x = {"center": cx - w / 2, "right": cx - w, "left": cx}[align]
    return vertex(style, round(x, 2), round(cy - h / 2, 2), w, h, value)


def edge(style, src=None, tgt=None, sp=None, tp=None, pts=(), id_=None):
    i = id_ or new_id("e")
    attrs = (f' source="{src}"' if src else "") + (f' target="{tgt}"' if tgt else "")
    inner = ""
    if sp:
        inner += f'<mxPoint x="{sp[0]}" y="{sp[1]}" as="sourcePoint"/>'
    if tp:
        inner += f'<mxPoint x="{tp[0]}" y="{tp[1]}" as="targetPoint"/>'
    if pts:
        inner += '<Array as="points">' + "".join(f'<mxPoint x="{a}" y="{b}"/>' for a, b in pts) + "</Array>"
    cells.append(f'<mxCell id="{i}" value="" style={quoteattr(style)} edge="1" parent="1"{attrs}>'
                 f'<mxGeometry relative="1" as="geometry">{inner}</mxGeometry></mxCell>')
    return i


# --- urządzenia -------------------------------------------------------------
NODE = ("verticalLabelPosition=bottom;html=1;verticalAlign=top;strokeWidth=1;align=center;outlineConnect=0;"
        "dashed=0;shape=mxgraph.aws3d.dataServer;strokeColor=#5E5E5E;strokeColor2=#292929;")
esp = vertex("sketch=0;pointerEvents=1;shadow=0;dashed=0;html=1;strokeColor=none;fillColor=#434445;aspect=fixed;"
             "labelPosition=center;verticalLabelPosition=bottom;verticalAlign=top;align=center;outlineConnect=0;"
             "shape=mxgraph.vvd.cpu;", 524.5, 45, 31, 31, id_="esp32")
n1 = vertex(NODE, 399, 140, 62, 48, id_="node1")
n2 = vertex(NODE, 619, 140, 62, 48, id_="node2")
qd = vertex("image;html=1;align=center;verticalAlign=top;shadow=0;dashed=0;imageAspect=0;"
            "image=img/lib/cumulus/server_bare_metal.svg;", 202.5, 143.5, 65, 12.5, id_="qdevice")
wan = vertex("image;html=1;align=center;shadow=0;dashed=0;imageAspect=0;perimeter=ellipsePerimeter;"
             "image=img/lib/active_directory/internet_cloud.svg;", 46.5, 339, 115, 52, id_="wan")
rt = vertex("sketch=0;points=[[0.5,0,0],[1,0.5,0],[0.5,1,0],[0,0.5,0],[0.145,0.145,0],[0.8555,0.145,0],"
            "[0.855,0.8555,0],[0.145,0.855,0]];verticalLabelPosition=bottom;html=1;verticalAlign=top;aspect=fixed;"
            "align=center;pointerEvents=1;shape=mxgraph.cisco19.rect;prIcon=router;fillColor=#FAFAFA;strokeColor=#005073;",
            289, 345, 52, 52, id_="er605")
sw = vertex("sketch=0;points=[[0.015,0.015,0],[0.985,0.015,0],[0.985,0.985,0],[0.015,0.985,0],[0.25,0,0],[0.5,0,0],"
            "[0.75,0,0],[1,0.25,0],[1,0.5,0],[1,0.75,0],[0.75,1,0],[0.5,1,0],[0.25,1,0],[0,0.75,0],[0,0.5,0],[0,0.25,0]];"
            "verticalLabelPosition=bottom;html=1;verticalAlign=top;aspect=fixed;align=center;pointerEvents=1;"
            "shape=mxgraph.cisco19.rect;prIcon=l2_switch;fillColor=#FAFAFA;strokeColor=#005073;",
            492.5, 343.5, 55, 55, id_="c1000")
vm = vertex("shadow=0;dashed=0;html=1;strokeColor=none;fillColor=light-dark(#4495D1,#FF0000);labelPosition=center;"
            "verticalLabelPosition=bottom;verticalAlign=top;align=center;outlineConnect=0;"
            "shape=mxgraph.veeam.2d.virtual_machine;", 704, 347, 52, 48, id_="zabbix")

# --- połączenia (pod etykietami) ---------------------------------------------
BUS_Y = 237.5
edge(EDGE, sp=(235, BUS_Y), tp=(860, BUS_Y), id_="lan-bus")
edge(EDGE, src=qd, tp=(235, BUS_Y), id_="lan-qdevice")
edge(EDGE, src=n1, tp=(430, BUS_Y), id_="lan-node1")
edge(EDGE, src=n2, tp=(650, BUS_Y), id_="lan-node2")
edge(EDGE + "exitX=1;exitY=0.5;exitDx=0;exitDy=0;", src=esp, tp=(860, BUS_Y), pts=[(860, 60.5)], id_="lan-esp32")
edge(EDGE + "exitX=0.5;exitY=0;exitDx=0;exitDy=0;exitPerimeter=0;", src=sw, tp=(520, BUS_Y), id_="lan-c1000")
edge(EDGE + "exitX=1;exitY=0.52;exitDx=0;exitDy=0;entryX=0;entryY=0.52;entryDx=0;entryDy=0;", src=n1, tgt=n2,
     id_="kabel-25gbe")
FENCE = EDGE + "dashed=1;exitX=0.5;exitY=1;exitDx=0;exitDy=0;entryX=0.5;entryY=0;entryDx=0;entryDy=0;"
edge(FENCE, src=esp, tgt=n1, pts=[(540, 97.5), (430, 97.5)], id_="k1")
edge(FENCE, src=esp, tgt=n2, pts=[(540, 97.5), (650, 97.5)], id_="k2")
edge(EDGE + "exitX=1;exitY=0.615;exitDx=0;exitDy=0;exitPerimeter=0;entryX=0;entryY=0.5;entryDx=0;entryDy=0;", src=wan, tgt=rt, id_="wireguard")
edge(EDGE, src=rt, tgt=sw, id_="er605-c1000")
edge(EDGE, src=sw, tgt=vm, id_="c1000-zabbix")
vip = vertex(f"rounded=1;whiteSpace=wrap;html=1;dashed=1;fillColor=none;strokeColor={BLUE};fontColor={BLUE};"
             "strokeWidth=1.5;fontStyle=1;fontSize=10;arcSize=20;fontFamily=Helvetica;",
             463.5, 206, 173, 20, "VIP 192.168.0.50: aktywny węzeł", id_="vip")
edge(f"endArrow=block;endFill=1;endSize=4;html=1;rounded=0;dashed=1;strokeWidth=1.5;strokeColor={BLUE};"
     "exitX=0;exitY=0.5;exitDx=0;exitDy=0;entryX=0.79;entryY=0.83;entryDx=0;entryDy=0;entryPerimeter=0;",
     src=vip, tgt=n1, pts=[(448, 216)], id_="vip-node1")

# --- etykiety ---------------------------------------------------------------
text("fencing STONITH (ESP32)", 540, 21, 12)
text("192.168.0.20", 540, 35, 10, gray=True)
text("K1: przycisk zasilania", 424, 115.5, 10, gray=True, align="right", w=130)
text("K2: przycisk zasilania", 656, 115.5, 10, gray=True, align="left", w=130)
text("2,5 GbE: DRBD + Corosync link1", 540, 152.5, 9.5, w=150)
text("VLAN 100", 540, 178.5, 10, gray=True, w=60)
text("HA-node1", 424, 201, 12, align="right", w=70)
text("192.168.0.10", 422, 215, 10, gray=True, align="right", w=70)
text("HA-node2", 658, 201, 12, align="left", w=70)
text("192.168.0.11", 658, 215, 10, gray=True, align="left", w=70)
text("QDevice (Raspberry Pi)", 235, 171, 12, w=130)
text("192.168.0.12", 235, 185, 10, gray=True, w=70)
text("QNetd TCP 5403", 372.5, 229.5, 10, gray=True, w=90)
text("API HTTP", 867.5, 146.5, 10, gray=True, align="left", w=60)
text("LAN 192.168.0.0/24", 526, 296.5, 10, gray=True, align="left", w=110)
text("WireGuard", 210, 361.5, 10, gray=True, w=60)
vertex("text;html=1;strokeColor=none;fillColor=none;align=center;verticalAlign=middle;fontSize=15;"
       "fontColor=light-dark(#000000,#000000);fontFamily=Helvetica;", 75.5, 362, 60, 18, "WAN")
for cx, name, ip in [(315, "TP-Link ER605", "192.168.0.1"), (520, "CISCO C1000 24T", "192.168.0.3, korzeń RSTP"),
                     (730, "Zabbix", "192.168.0.30")]:
    text(name, cx, 411, 12, w=130)
    text(ip, cx, 425, 10, gray=True, w=150)

xml = ('<mxfile host="drawio" type="device"><diagram name="Mapa sieci (plakat)" id="mapa-sieci-plakat">'
       '<mxGraphModel dx="1000" dy="500" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" '
       'fold="1" page="0" pageScale="1" pageWidth="1000" pageHeight="460" math="0" shadow="0" adaptiveColors="auto">'
       '<root><mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>")
open(sys.argv[1], "w", encoding="utf-8").write(xml)
print(len(cells), "komórek")
