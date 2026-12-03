"""Generuje 05-schemat-logiczny-laboratorium.drawio: minimalistyczny schemat logiczny labu (stan na 22.10.2026),
w stylu mapy sieci z plakatu (tryb ciemny draw.io, te same ikony). Na schemacie: ikony, adresy IP, usługi;
porty usług w tabeli.

Źródła: cluster/config-snapshot/cisco/README.md (20.10.2026), cluster/security/nftables-klaster.nft,
cluster/config-snapshot/klaster/corosync.conf, README.md, docs/dokumentacja-klastra-stonith.tex.
Użycie: python3 gen_05_schemat_logiczny.py 05-schemat-logiczny-laboratorium.drawio
       python3 gen_05_schemat_logiczny.py ../plakat/schemat-logiczny-plakat.drawio plakat
Eksport: drawio -x --theme dark -t -s 4 -b 20 -o 05-schemat-logiczny-laboratorium.png ...
"""
import sys
from xml.sax.saxutils import quoteattr

PLAKAT = len(sys.argv) > 2 and sys.argv[2] == "plakat"  # wariant na plakat: legenda i tabela po prawej, bez tytułu

cells = []
GRAY = "fontColor=light-dark(#666666,#B3B3B3);"
TXT = ("text;html=1;strokeColor=none;fillColor=none;whiteSpace=nowrap;verticalAlign=middle;rounded=0;"
       "labelBackgroundColor=light-dark(#FFFFFF,#1D1D1D);fontFamily=Helvetica;")
BLUE = "light-dark(#1B75B4,#4FA9DE)"


def v(i, style, x, y, w, h, value=""):
    cells.append(f'<mxCell id="{i}" value={quoteattr(value)} style={quoteattr(style)} vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')


def t(i, value, x, y, size=10, gray=False, align="center", w=170, bold=False):
    h = size + 4
    x0 = {"center": x - w / 2, "right": x - w, "left": x}[align]
    v(i, TXT + f"fontSize={size};align={align};" + (GRAY if gray else "") + ("fontStyle=1;" if bold else ""),
      round(x0, 2), round(y - h / 2, 2), w, h, value)


def label3(i, x, y, name, ip, svc, align="center", w=170):
    t(i + "-n", name, x, y, 12, align=align, w=w)
    t(i + "-ip", ip, x, y + 14, 10, gray=True, align=align, w=w)
    if svc:
        t(i + "-s", svc, x, y + 27, 10, gray=True, align=align, w=w)


def e(i, style, src=None, tgt=None, pts=(), sp=None, tp=None):
    a = (f' source="{src}"' if src else "") + (f' target="{tgt}"' if tgt else "")
    inner = ""
    if sp:
        inner += f'<mxPoint x="{sp[0]}" y="{sp[1]}" as="sourcePoint"/>'
    if tp:
        inner += f'<mxPoint x="{tp[0]}" y="{tp[1]}" as="targetPoint"/>'
    if pts:
        inner += '<Array as="points">' + "".join(f'<mxPoint x="{p}" y="{q}"/>' for p, q in pts) + "</Array>"
    cells.append(f'<mxCell id="{i}" value="" style={quoteattr(style)} edge="1" parent="1"{a}>'
                 f'<mxGeometry relative="1" as="geometry">{inner}</mxGeometry></mxCell>')


def pin(x, y, side="exit"):
    return f"{side}X={x};{side}Y={y};{side}Dx=0;{side}Dy=0;{side}Perimeter=0;"


L1G = "endArrow=none;html=1;rounded=0;strokeWidth=1.5;"
L100 = "endArrow=none;html=1;rounded=0;strokeWidth=0.75;"
LDIR = "endArrow=none;html=1;rounded=0;strokeWidth=4;"
LVLAN = "endArrow=none;html=1;rounded=0;strokeWidth=1.5;dashed=1;dashPattern=1 3;"
LFEN = "endArrow=none;html=1;rounded=0;strokeWidth=1.5;dashed=1;dashPattern=6 4;"
LVIP = f"endArrow=none;html=1;rounded=0;strokeWidth=1.5;dashed=1;dashPattern=3 3;strokeColor={BLUE};"
LVM = "endArrow=none;html=1;rounded=0;strokeWidth=1;dashed=1;dashPattern=1 2;strokeColor=light-dark(#999999,#777777);"

# --- ikony (style jak na mapie z plakatu) -----------------------------------------------
NODE = ("html=1;outlineConnect=0;dashed=0;shape=mxgraph.aws3d.dataServer;strokeColor=#5E5E5E;"
        "strokeColor2=#292929;strokeWidth=1;")
C19 = ("sketch=0;html=1;aspect=fixed;pointerEvents=1;shape=mxgraph.cisco19.rect;fillColor=#FAFAFA;"
       "strokeColor=#005073;")
v("esp32", "sketch=0;pointerEvents=1;dashed=0;html=1;strokeColor=none;fillColor=#434445;aspect=fixed;"
  "outlineConnect=0;shape=mxgraph.vvd.cpu;", 504.5, 40, 31, 31)
v("node1", NODE, 379, 140, 62, 48)
v("node2", NODE, 599, 140, 62, 48)
v("qdevice", "image;html=1;imageAspect=0;image=img/lib/cumulus/server_bare_metal.svg;", 167.5, 158, 65, 12.5)
v("internet", "image;html=1;imageAspect=0;image=img/lib/active_directory/internet_cloud.svg;", 70, 329, 115, 52)
v("er605", C19 + "prIcon=router;", 270, 329, 52, 52)
v("s1", C19 + "prIcon=l2_switch;", 494.5, 327.5, 55, 55)
v("stacja", C19 + "prIcon=monitor;", 728, 335, 51.2, 40)
v("vm", "shadow=0;dashed=0;html=1;strokeColor=none;fillColor=light-dark(#4495D1,#FF0000);outlineConnect=0;"
  "shape=mxgraph.veeam.2d.virtual_machine;", 857, 331, 52, 48)
v("wan-txt", "text;html=1;strokeColor=none;fillColor=none;align=center;verticalAlign=middle;fontSize=14;"
  "fontColor=light-dark(#000000,#000000);fontFamily=Helvetica;", 97.5, 348, 60, 18, "WAN")

# --- połączenia (najpierw, pod etykietami) ----------------------------------------------------
# gwiazda przez S1: każdy host osobną linią do przełącznika
e("s1-er605", L1G, "er605", "s1")
e("s1-stacja", L1G + pin(1, 0.5) + pin(0, 0.5, "entry"), "s1", "stacja")
e("s1-qdevice", L1G + "edgeStyle=orthogonalEdgeStyle;" + pin(0.1, 0) + pin(0, 0.5, "entry"), "s1", "qdevice",
  pts=[(500, 312), (120, 312), (120, 164.25)])
e("s1-node1", L1G + "edgeStyle=orthogonalEdgeStyle;" + pin(0.34, 0) + pin(0.5, 1, "entry"), "s1", "node1",
  pts=[(513.2, 295), (410, 295)])
e("s1-node2", L1G + "edgeStyle=orthogonalEdgeStyle;" + pin(0.66, 0) + pin(0.5, 1, "entry"), "s1", "node2",
  pts=[(530.8, 295), (630, 295)])
e("s1-esp32", L100 + "edgeStyle=orthogonalEdgeStyle;" + pin(0.9, 0) + pin(1, 0.5, "entry"), "s1", "esp32",
  pts=[(544, 312), (975, 312), (975, 55.5)])
# WAN
e("wan", L1G + pin(1, 0.5) + pin(0, 0.5, "entry"), "internet", "er605")
# kabel bezpośredni i VLAN 100
e("kabel", LDIR + pin(1, 0.45) + pin(0, 0.45, "entry"), "node1", "node2")
e("vlan100", LVLAN + pin(1, 0.78) + pin(0, 0.78, "entry"), "node1", "node2")
# fencing
e("k1", LFEN + "edgeStyle=orthogonalEdgeStyle;" + pin(0.5, 1) + pin(0.5, 0, "entry"), "esp32", "node1",
  pts=[(520, 100), (410, 100)])
e("k2", LFEN + "edgeStyle=orthogonalEdgeStyle;" + pin(0.5, 1) + pin(0.5, 0, "entry"), "esp32", "node2",
  pts=[(520, 100), (630, 100)])
# VIP
v("vip", f"rounded=1;whiteSpace=wrap;html=1;dashed=1;dashPattern=3 3;fillColor=none;strokeColor={BLUE};"
  f"fontColor={BLUE};strokeWidth=1.5;fontSize=10;arcSize=20;fontFamily=Helvetica;",
  458, 218, 124, 34, "<b>VIP 192.168.0.50</b><br>MQTT, PostgreSQL")
e("vip-n1", LVIP + "edgeStyle=orthogonalEdgeStyle;" + pin(0, 0.5) + pin(0.9, 1, "entry"), "vip", "node1",
  pts=[(434.8, 235)])
e("vip-n2", LVIP + "edgeStyle=orthogonalEdgeStyle;" + pin(1, 0.5) + pin(0.1, 1, "entry"), "vip", "node2",
  pts=[(605.2, 235)])
# VM na stacji
e("stacja-vm", LVM + pin(1, 0.5) + pin(0, 0.5, "entry"), "stacja", "vm")

# --- etykiety: nazwa, IP, usługi ------------------------------------------------------------
label3("l-esp", 498, 41, "STONITH ESP32", "192.168.0.20", "API HTTP", align="right")
t("l-k1", "K1", 404, 120, 10, gray=True, align="right", w=30)
t("l-k2", "K2", 636, 120, 10, gray=True, align="left", w=30)
label3("l-n1", 404, 203, "HA-node1", "192.168.0.10, 10.10.10.1", "Pacemaker, Corosync, DRBD", align="right", w=190)
label3("l-n2", 636, 203, "HA-node2", "192.168.0.11, 10.10.10.2", "Pacemaker, Corosync, DRBD", align="left", w=190)
label3("l-qd", 200, 188, "QDevice (Raspberry Pi)", "192.168.0.12", "corosync-qnetd")
t("l-kabel", "2,5 GbE: DRBD, Corosync", 520, 151, 10, w=130)
t("l-vlan", "VLAN 100", 520, 199, 10, gray=True, w=60)
label3("l-er", 296, 397, "TP-Link ER605", "192.168.0.1", "brama, DHCP, DNS, WireGuard")
label3("l-s1", 522, 397, "Cisco C1000-24T", "192.168.0.3", "RSTP (korzeń)")
label3("l-st", 754, 397, "Stacja administratora", "192.168.0.4", "", w=150)
label3("l-vm", 883, 397, "Zabbix (VM)", "192.168.0.30", "monitoring", w=100)
if not PLAKAT:
    t("tytul", "Schemat logiczny laboratorium, stan na 22.10.2026", 60, 10, 13, align="left", w=360, bold=True)

# --- tabela usługa - port ----------------------------------------------------------------------
porty = [("Corosync, łącze LAN", "UDP 5405"), ("Corosync, kabel 2,5 GbE", "UDP 5406"),
         ("corosync-qnetd (QDevice)", "TCP 5403"), ("DRBD", "TCP 7788"), ("pcsd", "TCP 2224"),
         ("API HTTP (STONITH ESP32)", "TCP 80"), ("MQTT (Mosquitto)", "TCP 1883"), ("PostgreSQL", "TCP 5432"),
         ("Zabbix agent", "TCP 10050"), ("Zabbix serwer, panel WWW", "TCP 10051, 8080"),
         ("WireGuard (wg-lab)", "UDP 51822")]
TX, TY, C1, C2, RH = (1010, 196, 200, 110, 18) if PLAKAT else (620, 450, 200, 110, 18)
CELL = ("shape=partialRectangle;html=1;whiteSpace=wrap;connectable=0;fillColor=none;top=0;left=0;bottom=1;right=0;"
        "strokeColor=light-dark(#CCCCCC,#3A3A3A);fontSize=10;align=left;spacingLeft=6;fontFamily=Helvetica;")
v("tab", "shape=table;startSize=0;container=1;collapsible=0;childLayout=tableLayout;fixedRows=1;rowLines=1;"
  "fontSize=10;html=1;fillColor=none;strokeColor=light-dark(#999999,#555555);", TX, TY, C1 + C2,
  RH * (len(porty) + 1))
for n, (a, b) in enumerate([("<b>Usługa</b>", "<b>Port</b>")] + porty):
    rid = f"tr{n}"
    cells.append(f'<mxCell id="{rid}" value="" style="shape=tableRow;horizontal=0;startSize=0;swimlaneHead=0;'
                 f'swimlaneBody=0;fillColor=none;collapsible=0;dropTarget=0;points=[[0,0.5],[1,0.5]];'
                 f'portConstraint=eastwest;fontSize=10;top=0;left=0;right=0;bottom=0;html=1;" vertex="1" '
                 f'parent="tab"><mxGeometry y="{n * RH}" width="{C1 + C2}" height="{RH}" as="geometry"/></mxCell>')
    for k, (val, w, x) in enumerate([(a, C1, 0), (b, C2, C1)]):
        st = CELL + ("" if n else "fontStyle=1;") + (GRAY if (k == 1 and n) else "")
        cells.append(f'<mxCell id="{rid}c{k}" value={quoteattr(val)} style={quoteattr(st)} vertex="1" parent="{rid}">'
                     f'<mxGeometry x="{x}" width="{w}" height="{RH}" as="geometry"><mxRectangle width="{w}" '
                     f'height="{RH}" as="alternateBounds"/></mxGeometry></mxCell>')

# --- legenda ---------------------------------------------------------------------------------------
LX, LY = (1012, 48) if PLAKAT else (140, 462)
leg = [(L1G, "Ethernet 1 Gb/s"), (L100, "Ethernet 100 Mb/s"), (LDIR, "kabel 2,5 GbE"),
       (LVLAN, "VLAN 100 na kablu 2,5 GbE"), (LFEN, "przewód przycisku zasilania"), (LVIP, "VIP na węźle aktywnym"),
       (LVM, "maszyna wirtualna na stacji administratora")]
for n, (st, txt) in enumerate(leg):
    y = LY + n * 20
    e(f"lg{n}", st, sp=(LX, y), tp=(LX + 50, y))
    t(f"lgt{n}", txt, LX + 60, y, 10, gray=True, align="left", w=200)

xml = ('<mxfile host="drawio" type="device"><diagram name="Schemat logiczny labu" id="schemat-logiczny-lab">'
       '<mxGraphModel dx="1000" dy="700" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" '
       'fold="1" page="0" pageScale="1" pageWidth="1000" pageHeight="700" math="0" shadow="0" adaptiveColors="auto">'
       '<root><mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>")
open(sys.argv[1], "w", encoding="utf-8").write(xml)
ok = set("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ")
print(len(cells), "komórek; znaki spoza klawiatury:", {c for c in xml if ord(c) > 127 and c not in ok} or "brak")
