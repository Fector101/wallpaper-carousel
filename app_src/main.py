from kivy.metrics import dp

from kivymd.app import MDApp
from kivymd.uix.button import MDIconButton
from kivymd.uix.screen import MDScreen


def on_press(*_):
    print('[CRASH TEST] cog pressed')


class CrashScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.add_widget(MDIconButton(
            icon='cog',
            style='tonal',
            size_hint=(None, None),
            size=(dp(160), dp(90)),
            pos_hint={'center_x': 0.5, 'center_y': 0.5},
            on_press=on_press,
        ))


class CrashApp(MDApp):
    def build(self):
        return CrashScreen()


if __name__ == '__main__':
    CrashApp().run()