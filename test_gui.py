from direct.gui.DirectGui import DirectFrame, DirectLabel
from direct.showbase.ShowBase import ShowBase




class NineSlicePanel:
    def __init__(
        self,
        parent,
        width=0.8,
        height=0.5,
        border=0.04,
        pos=(0, 0, 0),
    ):
        self.width = width
        self.height = height
        self.border = border

        # Hintergrund und gemeinsamer Container
        self.frame = DirectFrame(
            parent=parent,
            frameSize=(
                -width / 2,
                width / 2,
                -height / 2,
                height / 2,
            ),
            frameColor=(0, 0, 0, 0),
            relief=None,
            pos=pos,
        )

        # Hier werden die Inhalte relativ zum Panel platziert.
        self.content = DirectFrame(
            parent=self.frame,
            frameSize=(
                -width / 2 + border,
                width / 2 - border,
                -height / 2 + border,
                height / 2 - border,
            ),
            frameColor=(0, 0, 0, 0),
            relief=None,
        )

        self.elements = []

    def add_label(self, text, x, z, scale=0.05):
        label = DirectLabel(
            parent=self.content,
            text=text,
            text_scale=scale,
            text_fg=(1, 1, 1, 1),
            frameColor=(0, 0, 0, 0),
            pos=(x, 0, z),
        )

        self.elements.append(label)
        return label

    def destroy(self):
        self.frame.destroy()
        self.elements.clear()



from direct.showbase.ShowBase import ShowBase
from direct.gui.DirectGui import DirectFrame
from direct.gui import DirectGuiGlobals as DGG


class GameApp(ShowBase):
    def __init__(self):
        super().__init__()

        self.set_background_color(0.015, 0.025, 0.07, 1)

        self.panel = DirectFrame(
            parent=self.aspect2d,
            frameSize=(-0.6, 0.6, -0.35, 0.35),
            image="content/textures/ui/png/Extra/Default/panel_square.png",
            frameColor=(1, 1, 1, 1),
            relief=DGG.FLAT,
            pos=(0, 0, 0),
        )


def main():
    app = GameApp()
    app.run()


if __name__ == "__main__":
    main()
