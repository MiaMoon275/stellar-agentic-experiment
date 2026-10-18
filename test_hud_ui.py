
from panda3d.core import (
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    TransparencyAttrib,
    TextNode,
)
from direct.gui.DirectGui import DirectFrame, DirectLabel, DirectButton
from direct.gui import DirectGuiGlobals as DGG


class NineSlicePanel:
    """9-Slice-Panel mit konstanten Randabständen und Content-Container."""

    def __init__(
        self,
        parent,
        loader,
        image,
        width=0.8,
        height=0.5,
        border=24,
        border_size=0.04,
        padding=0.04,
        pos=(0, 0, 0),
        background_color=(1, 1, 1, 1),
    ):
        self.loader = loader
        self.width = width
        self.height = height
        self.border = border
        self.border_size = border_size
        self.padding = padding
        self.elements = []

        self.texture = self.loader.loadTexture(image)
        if self.texture is None:
            raise FileNotFoundError(
                f"Panel-Textur konnte nicht geladen werden: {image}"
            )

        self.texture.setMinfilter(self.texture.FTLinear)
        self.texture.setMagfilter(self.texture.FTLinear)

        self.frame = DirectFrame(
            parent=parent,
            frameSize=(
                -width / 2, width / 2,
                -height / 2, height / 2,
            ),
            frameColor=(0, 0, 0, 0),
            relief=None,
            pos=pos,
        )

        self.background = None

        self.content = DirectFrame(
            parent=self.frame,
            frameSize=(0, 0, 0, 0),
            frameColor=(0, 0, 0, 0),
            relief=None,
        )

        self._build_background()
        self.set_background_color(background_color)
        self._update_content_area()

    def _build_background(self):
        """Erzeugt neun Texturbereiche mit konstant breiten Rändern."""
        if self.background is not None:
            self.background.removeNode()

        tex_w = self.texture.getXSize()
        tex_h = self.texture.getYSize()

        if tex_w <= 0 or tex_h <= 0:
            raise ValueError("Die Panel-Textur hat ungültige Abmessungen.")

        # Texturränder als UV-Koordinaten.
        bx = min(self.border / tex_w, 0.499)
        bz = min(self.border / tex_h, 0.499)

        # Geometrische Randbreite bleibt unabhängig von der Texturgröße.
        b = min(
            self.border_size,
            self.width / 2,
            self.height / 2,
        )

        xs = [
            -self.width / 2,
            -self.width / 2 + b,
            self.width / 2 - b,
            self.width / 2,
        ]

        zs = [
            -self.height / 2,
            -self.height / 2 + b,
            self.height / 2 - b,
            self.height / 2,
        ]

        us = [0, bx, 1 - bx, 1]
        vs = [0, bz, 1 - bz, 1]

        fmt = GeomVertexFormat.getV3t2()
        data = GeomVertexData(
            "nine_slice",
            fmt,
            Geom.UHStatic,
        )
        data.setNumRows(16)

        vertex = GeomVertexWriter(data, "vertex")
        texcoord = GeomVertexWriter(data, "texcoord")

        for row in range(4):
            for col in range(4):
                vertex.addData3(xs[col], 0, zs[row])
                texcoord.addData2(us[col], vs[row])

        tris = GeomTriangles(Geom.UHStatic)

        for row in range(3):
            for col in range(3):
                a = row * 4 + col
                b_idx = a + 1
                c = a + 4
                d = c + 1

                tris.addVertices(a, b_idx, c)
                tris.addVertices(b_idx, d, c)

        geom = Geom(data)
        geom.addPrimitive(tris)

        node = GeomNode("nine_slice_background")
        node.addGeom(geom)

        self.background = self.frame.attachNewNode(node)
        self.background.setTexture(self.texture, 1)
        self.background.setTransparency(
            TransparencyAttrib.MAlpha
        )
        self.background.setTwoSided(True)

    def _update_content_area(self):
        p = min(
            self.padding,
            self.width / 2,
            self.height / 2,
        )

        self.content["frameSize"] = (
            -self.width / 2 + p,
            self.width / 2 - p,
            -self.height / 2 + p,
            self.height / 2 - p,
        )

    def set_background_color(self, color):
        """Färbt die Textur ein, ohne ihre Alpha-Transparenz zu entfernen."""
        self.background_color = color
        if self.background is not None:
            self.background.setColor(*color)

    def add_element(self, element):
        """Fügt ein vorhandenes DirectGUI-Element hinzu."""
        element.reparentTo(self.content)
        self.elements.append(element)
        return element

    def add_label(
        self,
        text,
        x=0,
        z=0,
        scale=0.05,
        color=(1, 1, 1, 1),
        align=TextNode.ACenter,
    ):
        label = DirectLabel(
            parent=self.content,
            text=text,
            text_scale=scale,
            text_fg=color,
            text_align=align,
            frameColor=(0, 0, 0, 0),
            pos=(x, 0, z),
        )
        self.elements.append(label)
        return label

    def add_button(
        self,
        text,
        command=None,
        x=0,
        z=0,
        scale=0.05,
    ):
        button = DirectButton(
            parent=self.content,
            text=text,
            text_scale=scale,
            command=command,
            pos=(x, 0, z),
        )
        self.elements.append(button)
        return button

    def set_size(self, width, height):
        """Ändert die Größe und baut den Hintergrund neu auf."""
        self.width = width
        self.height = height

        self.frame["frameSize"] = (
            -width / 2,
            width / 2,
            -height / 2,
            height / 2,
        )

        self._build_background()
        self._update_content_area()

    def set_pos(self, x, y, z):
        self.frame.setPos(x, y, z)

    def set_visible(self, visible):
        if visible:
            self.frame.show()
        else:
            self.frame.hide()

    def destroy(self):
        self.frame.destroy()
        self.elements.clear()
        self.background = None
        self.content = None


class HUD:
    """Zentrale Verwaltung der HUD-Panels."""

    def __init__(self, base):
        self.base = base
        self.panels = []

    def add_panel(self, **kwargs):
        panel = NineSlicePanel(
            parent=self.base.aspect2d,
            loader=self.base.loader,
            **kwargs,
        )
        self.panels.append(panel)
        return panel

    def destroy(self):
        for panel in self.panels:
            panel.destroy()
        self.panels.clear()
