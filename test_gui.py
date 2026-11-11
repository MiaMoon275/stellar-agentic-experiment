
from direct.showbase.ShowBase import ShowBase

from test_hud_ui import HUD


class GameApp(ShowBase):
    def __init__(self):
        super().__init__()

        self.set_background_color(0.015, 0.025, 0.07, 1)

        self.hud = HUD(self)

        self.panel = self.hud.add_panel(
            image=(
                "content/textures/ui/png/"
                "Extra/Default/panel_square.png"
            ),
            width=1.0,
            height=0.6,
            border=24,
            border_size=0.04,
            padding=0.06,
            pos=(0, 0, 0),
        )

        self.panel.add_label(
            "SCHIFFSINFORMATIONEN",
            x=0,
            z=0.18,
            scale=0.05,
        )

        self.panel.add_label(
            "Rumpf: 85 %",
            x=0,
            z=0.05,
            scale=0.04,
        )

        self.panel.add_button(
            "Schließen",
            command=self.close_panel,
            x=0,
            z=-0.15,
            scale=0.04,
        )

    def close_panel(self):
        self.panel.set_visible(False)


def main():
    app = GameApp()
    app.run()


if __name__ == "__main__":
    main()
