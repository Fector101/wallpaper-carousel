import os, time
from datetime import datetime
from pathlib import Path

from android_notify.config import on_android_platform
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.properties import StringProperty, NumericProperty, ListProperty, BooleanProperty, ObjectProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.widget import Widget
from kivy.uix.image import Image
from kivy.utils import get_color_from_hex

from kivymd.app import MDApp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonIcon, MDButtonText, MDIconButton
from kivymd.uix.floatlayout import MDFloatLayout
from kivymd.uix.gridlayout import MDGridLayout
from kivymd.uix.label import MDLabel, MDIcon
from kivymd.uix.relativelayout import MDRelativeLayout


from ui.widgets.dropdown_menu import DropdownMenu, MenuItem
from ui.widgets.layouts import MyMDScreen, Column, Row, get_nav_bar_height, get_status_bar_height, \
    PlaceOnMainScreen, GenericStatusBarSpacer  # used in .kv file
from utils.config_manager import ConfigManager
from utils.helper import appFolder, load_kv_file, remove_images_from_app  # type
#from utils.boot_log import boot_log
from utils.image_operations import get_or_create_thumbnail, get_image_info, is_loadable_image, share_image_to_other_app, share_images_to_other_app
from ui.widgets.modals import DialogScreen, MyTextButton
from utils.logger import app_logger
from utils.model import get_app, GalleryTabs
from ui.theming import theme_colors
from utils.permissions import ask_permission_to_images, has_permission_to_images, ACCESS_GRANTED, ACCESS_PARTIAL

my_config = ConfigManager()
gs=None # hot reload
load_kv_file(py_file_absolute_path=__file__)


min_box_size = dp(80)
spacing = dp(2)

def format_file_date(path):
    if not os.path.exists(path):
        app_logger.warning(f"File does not exist to get date format: {path}")
        return None

    timestamp = os.stat(path).st_mtime
    file_date = datetime.fromtimestamp(timestamp).date()
    today = datetime.now().date()

    delta_days = (today - file_date).days

    if delta_days == 0:
        return "Today"
    elif delta_days == 1:
        return "Yesterday"
    elif 2 <= delta_days <= 7:
        return f"{delta_days} days ago"
    else:
        return file_date.strftime("%d %b")


def get_cols_with_math(available_width):
    return max(1, int(
        (available_width + spacing) // (min_box_size + spacing)
    ))

    # resize_grid


def get_number_of_cols():
    app = MDApp.get_running_app()
    # my_config = ConfigManager()
    cols = my_config.get_cols()

    # p("get_number_of_cols", type(cols), cols)
    return cols



class IconTextButton(MDButton):
    def __init__(self, icon:str, text:str, **kwargs):
        super().__init__(**kwargs)
        self.style="text"
        self.text = text
        self.icon = icon
        app = get_app()
        is_dark = app.device_theme == "dark" if hasattr(app, "device_theme") else True
        ic = [.3, .3, .3, 1] if not is_dark else [.8, .8, .8, 1]
        self.icon_widget = MDButtonIcon(icon=icon, theme_icon_color="Custom", icon_color=ic,icon_color_disabled = [.5,.5,.5,1])
        self.text_widget = MDButtonText(text=text, theme_text_color="Custom", text_color=ic)
        self.icon_widget.theme_bg_color="Custom"
        self.add_widget(self.icon_widget)
        self.add_widget(self.text_widget)
        self.theme_bg_color="Custom"
        app.bind(device_theme=self._set_theme)
        self._set_theme(None, app.device_theme)  # prime with current theme
        Clock.schedule_once(self.adjust_width,5)
        Clock.schedule_once(lambda _: self._apply_disabled_color(), 0)  # after widget tree is built

    def _set_theme(self, _, theme):
        ic = [.3, .3, .3, 1] if theme == "light" else [.8, .8, .8, 1]
        self.icon_widget.icon_color = ic
        self.text_widget.text_color = ic

    def _apply_disabled_color(self):
        self.text_widget.disabled_color = [.5,.5,.5,1]

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos) and self.disabled:
            return True
        return super().on_touch_down(touch)


class LowResDisplayerWithLoader(Image):
    low_res_abs_path=StringProperty("")
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.proxy = None
        # Dark placeholder background to avoid white flash before image loads
        from kivy.graphics import Color, Rectangle
        with self.canvas.after:
            Color(0.07, 0.07, 0.07, 1)
            self._bg_rect = Rectangle(size=self.size, pos=self.pos)
        self.bind(size=self._update_bg, pos=self._update_bg)
        
        self.load_low_res_image()
        self.bind(low_res_abs_path=self.load_low_res_image)

    def _update_bg(self, *_):
        if hasattr(self, '_bg_rect'):
            self._bg_rect.pos = self.pos
            self._bg_rect.size = self.size

    def load_low_res_image(self, _=None,source=None):
        if not self.low_res_abs_path:
            return
        low_res_abs_path = str(self.low_res_abs_path)  # could be POSTINX TODO Remove path module for app so path is always str v1.0.12
        
        if not is_loadable_image(low_res_abs_path):
            return

        from kivy.loader import Loader
        self.proxy = Loader.image(low_res_abs_path)
        if self.proxy.loaded:
            self.apply_proxy_image_texture(self.proxy)
        self.proxy.bind(
            on_load=self.apply_proxy_image_texture
        )

    def apply_proxy_image_texture(self, proxy_image):
        if proxy_image.image.texture:
            self.texture = proxy_image.image.texture
            self.source = self.low_res_abs_path
            # Remove placeholder graphics and unbind size updates
            self.canvas.after.clear()
            self.unbind(size=self._update_bg, pos=self._update_bg)


class PreviewImage(ButtonBehavior, MDRelativeLayout):
    __events__ = ("on_long_press",)

    high_resolution_path = StringProperty()
    selected = BooleanProperty(False)
    selection_mode = BooleanProperty(False)
    source = StringProperty()

    def __init__(self, **kwargs):
        source = kwargs.get("source")
        super().__init__(**kwargs)
        self._long_press = None
        self._long_press_triggered = False
        self._normal_image_pos = None
        self._normal_image_size = None
        self.checkmark_widget = None
        self.image_widget = LowResDisplayerWithLoader(
            low_res_abs_path=source,
            fit_mode="cover",
            mipmap=True,
            # allow_stretch=True,
        )
        self.image_widget.size_hint=(None,None)
        self.add_widget(self.image_widget)
        self.bind(
            selected=self.on_selected, selection_mode=self.on_selection_mode_changed,
            size=self.fix_image_size)
        self.checkmark_widget = MDIcon(
            icon="checkbox-blank-circle-outline",
            theme_icon_color="Custom",
            icon_color=[0.7, 0.7, 0.7, 1],
            # icon_color=get_color_from_hex("#98F1DD"),
            size_hint=(None, None),
            size=(dp(28), dp(28)),
            pos_hint={"right": 1, "top": 1},
        )
        self.checkmark_widget.opacity = 0
        self.checkmark_widget.disabled = True
        self.add_widget(self.checkmark_widget)

    def on_selected(self, instance, value):
        """Update visual feedback when selected state changes."""
        self._update_selection_display()

    def on_selection_mode_changed(self, instance, value:bool):
        """Update when selection mode is toggled."""
        self.checkmark_widget.opacity = int(value) # bool(True) == 1
        self.checkmark_widget.disabled = not value
        self._update_selection_display()

    def _update_selection_display(self):
        """Show/hide checkmark based on selection state."""
        if self.selected:
            self.checkmark_widget.icon = "check-circle"
            self.checkmark_widget.icon_color=theme_colors.CHECKBOX_SELECTED
        else:
            self.checkmark_widget.icon = "checkbox-blank-circle-outline"
            self.checkmark_widget.icon_color=[0.7, 0.7, 0.7, 1]

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return False
        self._play_press_down_effect()#on_complete=self._play_press_up_effect)
        self._long_press_triggered = False

        # Own this touch sequence so ButtonBehavior does not dispatch a
        # normal release after a long press has already been handled.
        touch.grab(self)
        # NOTE: dispatched without the touch on purpose. Kivy 3.0 dispatches
        # on_press/on_release with a touch, so our handlers (on_press below and
        # the release_function lambdas built in generate_tab_widgets) are
        # written to tolerate 0 or 1 extra arg. Keep both sides in sync if you
        # ever pass `touch` here.
        self.dispatch("on_press")
        return True

    def on_touch_up(self, touch):
        self._play_press_up_effect()
        if touch.grab_current is self:
            touch.ungrab(self)
            if self._long_press_triggered:
                # Long press already ran. Swallow the finger-up so it does not
                # also open the image through the normal on_release callback.
                self._long_press_triggered = False
                self._cancel_long_press()
            if self.selection_mode:
                self.selected = not self.selected
                return True

            # Released before the long-press timer finished: treat as a tap.
            self._cancel_long_press()
            self._play_press_up_effect(lambda: self.dispatch("on_release"))
            return True

        if not self.collide_point(*touch.pos):
            self._cancel_long_press()
            return False

        return super().on_touch_up(touch)

    def fix_image_size(self, i,v):
        """Ensure the image widget fills the parent layout."""
        if self.image_widget:
            Animation.cancel_all(self.image_widget, "pos", "size", "opacity")
            self._normal_image_pos = None
            self._normal_image_size = None
            self.image_widget.pos = (0, 0)
            self.image_widget.size = v#[100.5, 100.5]
            self.image_widget.opacity = 1
            # p("fix_image_size:", v)

    def on_press(self):
        self._cancel_long_press()
        # self._play_press_down_effect()
        self._long_press = Clock.schedule_once(self._dispatch_long_press, 0.6)

    def on_release(self,*args):
        self._cancel_long_press()
        return True

    def _cancel_long_press(self):
        if self._long_press:
            self._long_press.cancel()
            self._long_press = None

    def _dispatch_long_press(self, dt):
        # Mark this touch as handled before dispatching the public event.
        # on_touch_up will use this flag to suppress the normal tap release.
        self._long_press_triggered = True
        self._finish_long_press()
        # self._play_press_up_effect(self._finish_long_press)

    def _play_press_down_effect(self,on_complete=None):
        Animation.cancel_all(self.image_widget, "pos", "size", "opacity")
        self._normal_image_pos = self.image_widget.pos[:]
        self._normal_image_size = self.image_widget.size[:]
        inset = dp(3)
        pressed_pos = [self._normal_image_pos[0] + inset, self._normal_image_pos[1] + inset]
        pressed_size = [
            max(0, self._normal_image_size[0] - (inset * 2)),
            max(0, self._normal_image_size[1] - (inset * 2)),
        ]

        effect = Animation(pos=pressed_pos, size=pressed_size, opacity=.75, duration=.06)
        if on_complete:
            effect.bind(on_complete=lambda *_: on_complete())
        effect.start(self.image_widget)

    def _play_press_up_effect(self, on_complete=None):
        Animation.cancel_all(self.image_widget, "pos", "size", "opacity")
        normal_pos = self._normal_image_pos or [0, 0]
        normal_size = self._normal_image_size or self.size[:]
        effect = Animation(pos=normal_pos, size=normal_size, opacity=1, duration=.08)
        if on_complete:
            effect.bind(on_complete=lambda *_: on_complete())
        effect.start(self.image_widget)

    def _finish_long_press(self):
        self.dispatch("on_long_press")

    def on_long_press(self):
        pass


class MyMDGridLayout(MDGridLayout):
    icon_active = StringProperty()
    icon_inactive_color = StringProperty()
    minimum_height = NumericProperty()
    switch_opacity_value_disabled_icon = NumericProperty()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint_y = None


class ScrollViewMainColumn(Column):
    pass
    # wallpapers_on_display = ListProperty()


class DateGroupLayout(Column):
    batch = ListProperty()
    title = StringProperty("None")
    # scroll_view_main_column = ObjectProperty()
    is_collapsed = BooleanProperty(False)

    images_container = ObjectProperty()
    cols = NumericProperty(0)
    doing_cols_change = BooleanProperty(False)
    are_all_selected=BooleanProperty(False)
    count_of_items_not_selected=NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.app = get_app()
        # self.md_bg_color=[1,0,0,1]
        self.title_text_widget = None
        self.rect = None
        self.spacing = dp(10)
        self.padding = [dp(10), 0, dp(20), dp(1)]

        self.toggle_drop_btn = None
        self.adaptive_height = 1
        self.size_hint_x = 1

        Clock.schedule_once(self.build_grid)
        self.image_elements = []

        self.bind(cols=self.change_preview_img_size)

        # self.md_bg_color=[.1,1,.3,1]

    def build_grid(self, *args):
        # app_logger.info(f"DGL_BUILD: starting batch_len={len(self.batch)} parent={self.parent}")
        header_layout = MDRelativeLayout(
            adaptive_height=1,
            size_hint_x=1,
        )
        header_content_color = (.65, .65, .65, 1)

        self.title_text_widget = MDLabel(
            text=self.title,
            adaptive_size=True,
            theme_text_color="Custom",
            theme_font_size="Custom",
            font_size=sp(14),
            text_color=header_content_color,
            pos_hint={"center_y": .5}
        )

        self.toggle_drop_btn = MDIconButton(
            icon="triangle",
            theme_icon_color="Custom",
            icon_color=header_content_color,
            theme_font_size="Custom",
            font_size="14sp",
            pos_hint={"center_y": .5, "right": 1}
        )


        self.toggle_select_group_btn = MyTextButton(
                text="Select all",
                theme_font_size="Custom",
                pos_hint={"center_y": .5, "right": 1},
                theme_bg_color = "Custom",
                md_bg_color = get_color_from_hex("#3e41407d"),
                bold=False,
                text_color = theme_colors.TEXT_PRIMARY,
                adaptive_size = True,
                radius=[20],
                size_padding = dp(10),
                font_size=sp(13),
                adaptive_text_size=True,
                disabled=True,
                opacity=0
        )
        self.toggle_select_group_btn.theme_height="Custom"
        self.toggle_select_group_btn.height=dp(28)

        self.toggle_drop_btn.bind(on_release=self.toggle_dropdown)
        self.toggle_select_group_btn.bind(on_release=self._toggle_select_all_group)

        header_layout.add_widget(self.title_text_widget)
        header_layout.add_widget(self.toggle_drop_btn)
        header_layout.add_widget(self.toggle_select_group_btn)
        self.add_widget(header_layout)

        self.images_container = MyMDGridLayout(
            adaptive_width = True
        )

        self.images_container.size_hint_y = None
        self.images_container.bind(minimum_height=self.images_container.setter("height"))

        window_width_minus_padding = self.width - 50

        self.images_container.spacing = spacing
        available_width = window_width_minus_padding - spacing

        self.cols = my_config.get_cols() or get_cols_with_math(available_width)

        total_spacing = spacing * (self.cols - 1)
        box_size = (available_width - total_spacing) / self.cols

        self.images_container.cols = self.cols
        for each_data in self.batch:
            if isinstance(each_data, dict):
                thumbnailWidget = PreviewImage(
                    on_release=each_data["release_function"],
                    high_resolution_path=each_data["high_resolution_path"],
                    source=each_data["thumbnail_path"],
                    on_long_press=self.app.sm.gallery_screen.enter_select_mode
                )
                self._bind_selection_callback(thumbnailWidget)
            elif isinstance(each_data, PreviewImage):
                thumbnailWidget = each_data
                app_logger.debug(f"Found: {each_data}")
                self._bind_selection_callback(thumbnailWidget)
            else:
                app_logger.error(f"Error getting PreviewImage Class or Init Data, got: {each_data}")
                return None
            thumbnailWidget.size_hint = (None, None)
            thumbnailWidget.size = (box_size, box_size)
            self.images_container.add_widget(thumbnailWidget)
            if not thumbnailWidget.selected:
                self.count_of_items_not_selected += 1

        self.add_widget(self.images_container)
        sep_color = [.3, .3, .3, .8]
        line = MDBoxLayout(size_hint=[1, None], height=dp(0.5), md_bg_color=sep_color)

        self.add_widget(line)
        self.app.bind(device_theme=self._set_theme)
        # app_logger.info(f"DGL_BUILD: done self.children={len(self.children)} parent={self.parent}")
        return None

    def _set_theme(self, _, theme):
        is_dark = theme == "dark"
        hc = (.65, .65, .65, 1) if is_dark else (.35, .35, .35, 1)
        self.title_text_widget.text_color = hc
        self.toggle_drop_btn.icon_color = hc
        sep_color = [.3, .3, .3, .8] if is_dark else [.7, .7, .7, .8]
        for child in self.children:
            if isinstance(child, MDBoxLayout) and child.size_hint_y is not None and child.height < dp(1):
                child.md_bg_color = sep_color


    def on_size(self,_,size):
        if self.cols == 1:
            if not self.images_container:
                return None
            window_width_minus_padding = self.width - 50
            available_width = window_width_minus_padding - spacing
            self.cols = cols = get_cols_with_math(available_width)
            self.images_container.cols = cols
            total_spacing = spacing * (cols - 1)
            thumb_size = (available_width - total_spacing) / cols
            for each_child in self.images_container.children:
                if isinstance(each_child, PreviewImage):
                    each_child.size=(thumb_size, thumb_size)
        else:
            self.change_preview_img_size(None,self.cols)

        return None

    def remove_wallpaper_from_badge_display(self, image_absolute_path):
        images_container_widget = self.images_container
        if images_container_widget is None:
            app_logger.info(f"DGL_REMOVE: images_container is None! parent={self.parent} self={self}")
            return None
        image_widget=None
        for each_image_widget in list(images_container_widget.children):
            if not isinstance(each_image_widget, PreviewImage):
                app_logger.error(f"Error Getting only PreviewImage Class, got: {each_image_widget}")
                continue

            if image_absolute_path == each_image_widget.high_resolution_path:
                self._unbind_selection_callback(each_image_widget)
                images_container_widget.remove_widget(each_image_widget)
                image_widget = each_image_widget
                if not each_image_widget.selected:
                    self.count_of_items_not_selected -= 1
                break
        new_children = images_container_widget.children
        app_logger.info(f"DGL_REMOVE: found={image_widget is not None} new_children_count={len(new_children)} self.parent={self.parent}")
        if not new_children:
            if self.parent:
                app_logger.info(f"DGL_REMOVE: removing self from parent ({self.parent})")
                self.parent.remove_widget(self)
            else:
                app_logger.info(f"DGL_REMOVE: no parent to remove from")
                pass
        else:
            self.__update_title(len(new_children))
        return image_widget

    def add_wallpaper_to_badge_display(self, image_widget):
        images_container_widget = self.images_container
        children = images_container_widget.children

        if not isinstance(image_widget, PreviewImage):
            app_logger.error(f"Error Getting only PreviewImage Class, got: {image_widget}")
            return
        self._bind_selection_callback(image_widget)
        images_container_widget.add_widget(image_widget,index=len(children))
        if not image_widget.selected:
            self.count_of_items_not_selected+=1
        self.__update_title(len(children))

    def _bind_selection_callback(self, widget):
        self._unbind_selection_callback(widget)
        widget._selection_callback = self._on_image_selection_changed
        widget.bind(selected=self._on_image_selection_changed)

    @staticmethod
    def _unbind_selection_callback(widget):
        callback = getattr(widget, "_selection_callback", None)
        if callback:
            widget.unbind(selected=callback)
            widget._selection_callback = None

    def __update_title(self,count:int):
        batch_title = self.title.split("|")[0].strip()
        self.title_text_widget.text = f"{batch_title}  |  {count} item{'s' if count != 1 else ''}"

    def toggle_dropdown(self, *args):
        if self.is_collapsed:
            self.images_container.height = self.images_container.minimum_height
            self.images_container.opacity = 1
            self.images_container.disabled = False
            self.toggle_drop_btn.icon = "triangle"
            self.is_collapsed = False
        else:
            self.images_container.height = 0
            self.images_container.opacity = 0
            self.images_container.disabled = True
            self.toggle_drop_btn.icon = "triangle-down"
            self.is_collapsed = True

    def change_preview_img_size(self,widget,number_of_cols):
        if not self.cols:
            return None

        self.doing_cols_change = True
        self.images_container.cols = number_of_cols
        self.cols = number_of_cols

        window_width_minus_padding = self.width - 50
        available_width = window_width_minus_padding - spacing
        total_spacing = spacing * (self.cols - 1)
        thumb_size = (available_width - total_spacing) / number_of_cols
        for each_child in self.images_container.children:
            each_child.size = (thumb_size, thumb_size)

        if self.is_collapsed:
            self.images_container.height = 0
            self.images_container.opacity = 0
            self.images_container.disabled = True

        return None

    def set_selection_mode(self,state):
        """Toggles selection mode for all preview images in this group."""
        if self.is_collapsed:
            self.toggle_dropdown()

        if state:
            self.toggle_drop_btn.opacity=0
            self.toggle_drop_btn.disabled = True

            self.toggle_select_group_btn.opacity = 1
            self.toggle_select_group_btn.disabled = False
            self._update_group_select_all_button()
        else:
            self.toggle_drop_btn.opacity = 1
            self.toggle_drop_btn.disabled = False

            self.toggle_select_group_btn.opacity = 0
            self.toggle_select_group_btn.disabled = True

        if self.images_container and self.images_container.children:
            for child in self.images_container.children:
                if isinstance(child, PreviewImage):
                    child.selection_mode = state

    def _on_image_selection_changed(self, instance, value):
        """Called when any preview image's selection state changes."""

        if value: # if selected
            self.count_of_items_not_selected -= 1
        else:
            self.count_of_items_not_selected += 1
        self._update_group_select_all_button()
        if hasattr(self.app,"sm"):
            gallery_screen =self.app.sm.gallery_screen
        else:
            app_logger.warning("This only calls when on hot reload")
            gallery_screen = gs
        gallery_screen.multi_select_manager.update_selection_count()

    def _toggle_select_all_group(self, *args):
        self.toggle_select_group_btn.text="Select all" if self.count_of_items_not_selected else "Deselect all"
        children = self.images_container.children
        if not children:
            return
        state = bool(self.count_of_items_not_selected)
        # if amount that exists is not equal to amount not selected then select all
        for child in children:

            if not isinstance(child, PreviewImage):
                app_logger.error("Stray widget, Only add PreviewImage len is been used for logic")
            else:
                child.selected = state
    def _update_group_select_all_button(self):
        self.toggle_select_group_btn.text="Select all" if self.count_of_items_not_selected else "Deselect all"


    def get_selected_images(self):
        """Return list of selected PreviewImage widgets in this group."""
        selected = []
        for child in self.images_container.children:
            if isinstance(child, PreviewImage) and child.selected:
                selected.append(child)
        return selected
    
    def clear_selection(self):
        """Deselect all images in this group."""

        for child in self.images_container.children:
            if isinstance(child, PreviewImage):
                child.selected = False


class MultiSelectManager(MDFloatLayout,PlaceOnMainScreen):
    gallery_screen = ObjectProperty()
    are_items_selected=BooleanProperty(False)
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.app = get_app()
        self.multi_select_top=MultiselectTop(gallery_screen=self.gallery_screen,hide=self.hide)
        self.multi_select_bottom=MultiselectBottom(gallery_screen=self.gallery_screen,hide=self.hide,are_items_selected_state=self.are_items_selected)
        self.add_widget(self.multi_select_top)
        self.add_widget(self.multi_select_bottom)
        self.bind(are_items_selected=self.multi_select_bottom.setter("are_items_selected_state"))

    def show(self, *_):
        if not self.parent:
            self.gallery_screen.add_widget(self)
        super().show()

        self.gallery_screen.ids.head_section.disabled = True
        if self.gallery_screen.ids.chooser_btn:
            self.gallery_screen.ids.chooser_btn.opacity = 0
            self.gallery_screen.ids.chooser_btn.disabled = True

        if hasattr(self.app, "bottom_bar") and self.app.bottom_bar:
            self.app.bottom_bar.hide(animation=False,hidden_by=self)

        current_tab = self.gallery_screen.current_tab
        tab_data = self.gallery_screen.tab_instances.get(current_tab)

        if tab_data:
            for key, value in tab_data.items():
                if isinstance(value, DateGroupLayout):
                    value.set_selection_mode(1)

        self.multi_select_top.refresh_select_all_state()

    def hide(self, *_):
        super().hide()
        self.multi_select_top.deselect_all()
        if hasattr(self.gallery_screen.ids,"head_section"):
            self.gallery_screen.ids.head_section.disabled = False
        else:
            app_logger.warning("Users can click through multiselect top")
        if self.gallery_screen and hasattr(self.gallery_screen.ids, "chooser_btn"):
            self.gallery_screen.ids.chooser_btn.opacity = 1
            self.gallery_screen.ids.chooser_btn.disabled = False

        if hasattr(self.app, "bottom_bar") and self.app.bottom_bar:
            self.app.bottom_bar.show(animation=False,hidden_by=self)

        current_tab = self.gallery_screen.current_tab
        tab_data = self.gallery_screen.tab_instances.get(current_tab)

        if tab_data:
            for key, value in tab_data.items():
                if isinstance(value, DateGroupLayout):
                    value.set_selection_mode(0)

    def update_selection_count(self):
        count = self.multi_select_top.update_selection_count()
        self.are_items_selected = bool(count)


class MultiselectTop(MDFloatLayout):
    status_bar_height = NumericProperty(get_status_bar_height())
    gallery_screen = ObjectProperty()  # will be set by GalleryScreen when creating this manager
    hide = ObjectProperty()
    all_selected = BooleanProperty(False)
    inactive_icon_color = ListProperty()
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        app = get_app()
        is_dark = app.device_theme == "dark" if hasattr(app, "device_theme") else True
        bg = [.1, .1, .1, 1] if is_dark else [.9, .9, .9, 1]
        tc = [.8, .8, .8, 1] if is_dark else [.2, .2, .2, 1]
        self.md_bg_color = bg
        self.size_hint_y = None
        self.pos_hint={"top":1}
        x_padding=15
        self.root_layout = Column(adaptive_height=True,pos_hint={"top":1}, padding=[x_padding,0,x_padding,10],spacing=dp(10))
        self.generic_status_bar_spacer = GenericStatusBarSpacer(
            status_bar_height=self.status_bar_height,
            md_bg_color=bg)
        self.root_layout.add_widget(self.generic_status_bar_spacer)
        btn_box = Row(orientation="horizontal", pos_hint={"top":1}, adaptive_height=True)
        self.cancel_selection_mode_btn = MDIconButton(icon="close", theme_icon_color="Custom", icon_color=tc)
        self.toggle_select_all_btn = MDIconButton(icon="playlist-check", theme_icon_color="Custom", icon_color=tc)
        self.inactive_icon_color = tc
        self.cancel_selection_mode_btn.bind(on_release=self.hide)
        self.toggle_select_all_btn.bind(on_release=self.toggle_select_all)
        btn_box.add_widget(self.cancel_selection_mode_btn)
        btn_box.add_widget(Widget())
        btn_box.add_widget(self.toggle_select_all_btn)
        self.root_layout.add_widget(btn_box)
        self.title_widget = MDLabel(
            text="0 items selected",
            theme_text_color="Custom",
            text_color=tc, adaptive_size=True,
            font_size=sp(24),
            theme_font_size="Custom", bold=1,
            theme_font_name="Custom", font_name="RobotoMono"
            )
        self.title_widget.padding=[20,0,0,0]
        self.root_layout.add_widget(self.title_widget)
        self.add_widget(self.root_layout)
        app.bind(device_theme=self._set_theme)
        Clock.schedule_once(self._bind_head_height, 0)

    def _set_theme(self, _, theme):
        is_dark = theme == "dark"
        bg = [.1, .1, .1, 1] if is_dark else [.9, .9, .9, 1]
        tc = [.8, .8, .8, 1] if is_dark else [.2, .2, .2, 1]
        self.md_bg_color = bg
        self.generic_status_bar_spacer.md_bg_color = bg
        self.cancel_selection_mode_btn.icon_color = tc
        self.title_widget.text_color = tc
        self.inactive_icon_color = tc
        self.refresh_select_all_state()
        # self.gallery_screen = get_app().sm.get_screen("thumbs")
    # def cancel_selection_mode_btn(self, *args):
    def _bind_head_height(self, *args):
        if self.gallery_screen and 'head_section' in self.gallery_screen.ids:
            head = self.gallery_screen.ids.head_section
            parent_spacing=10
            self.height = head.height + parent_spacing
            head.bind(height=lambda _, h: setattr(self, 'height', h + parent_spacing))

    def _current_tab_selection(self):
        """(selected, total) PreviewImage counts for the tab on screen.

        Tab scoped on purpose: select_all() only selects the visible tab, so a
        total taken across every tab could never be reached and the button would
        never report all selected. Stray non-PreviewImage children are skipped
        so they cannot skew the comparison."""
        gallery_screen = self.gallery_screen
        if not gallery_screen:
            return 0, 0
        tab_instances = getattr(gallery_screen, "tab_instances", None) or {}
        tab_data = tab_instances.get(gallery_screen.current_tab) or {}
        selected = 0
        total = 0
        for value in tab_data.values():
            if not isinstance(value, DateGroupLayout):
                continue
            for child in value.images_container.children:
                if not isinstance(child, PreviewImage):
                    continue
                total += 1
                if child.selected:
                    selected += 1
        return selected, total

    def refresh_select_all_state(self, *_):
        """Derive the button state from the real selection instead of a stored flag.

        A stored flag desyncs the moment anything is selected by hand or by a
        group's own "Select all", which made the next tap do the opposite of
        what the user expected. Safe to call at any time: nothing here changes a
        selection, so it cannot recurse back into select_all/deselect_all.

        The icon stays playlist-check either way; only the colour carries the
        state, going to the accent when the tab is fully selected."""
        selected, total = self._current_tab_selection()
        self.all_selected = bool(total) and selected == total
        self.toggle_select_all_btn.icon_color = (
            theme_colors.CHECKBOX_SELECTED if self.all_selected else self.inactive_icon_color
        )

    def toggle_select_all(self, *_):
        """Select the rest of the visible tab, or clear everything when it is full."""
        self.refresh_select_all_state()
        if self.all_selected:
            self.deselect_all()
        else:
            self.select_all()
    
    def update_selection_count(self) -> int:
        """Update the displayed selection count."""
        count_selected = self.get_selected_items_count()
        txt = "item" if count_selected == 1 else "items"
        self.title_widget.text = f"{count_selected} {txt} selected"
        self.refresh_select_all_state()
        return count_selected
    
    def select_all(self, *args):
        """Select all images in current tab."""
        if not self.gallery_screen:
            return
        
        current_tab = self.gallery_screen.current_tab
        tab_data = self.gallery_screen.tab_instances.get(current_tab)

        # f=0
        if tab_data:
            for key, value in tab_data.items():
                if isinstance(value, DateGroupLayout):
                    # p(f"\nDateGroupLayout key='{key}' id={id(value)}")
                    # p(f"  images_container.children ({len(value.images_container.children)}):")
                    # for c in value.images_container.children:
                        # p(f"{id(c)} -> {c.high_resolution_path}")
                    # p(f"walk() PreviewImages:")
                    # Don't use .walk() a weird ghost widget is created even just on app start up
                    for child in value.images_container.children:
                        if isinstance(child, PreviewImage):
                            # f+=1
                            # p(f"id={id(child)} parent={type(child.parent).__name__}.{id(child.parent)} path={child.high_resolution_path}")
                            child.selected = True
        # p('f',f)
        if not self.gallery_screen:
            return 0
        self.update_selection_count()
        return None
    def get_selected_items_count(self):
        total_not_selected_count = 0
        total_imgs = 0
        for tab_name, tab_data in self.gallery_screen.tab_instances.items():
            for key, value in tab_data.items():
                if isinstance(value, DateGroupLayout):
                    total_imgs += len(value.images_container.children)
                    total_not_selected_count = total_not_selected_count + value.count_of_items_not_selected
        return total_imgs-total_not_selected_count

    def deselect_all(self, *args):
        """Deselect all images."""
        if not self.gallery_screen:
            return
        
        for tab_name, tab_data in self.gallery_screen.tab_instances.items():
            for key, value in tab_data.items():
                if isinstance(value, DateGroupLayout):
                    value.clear_selection()
        
        self.update_selection_count()


class MultiselectBottom(Row):
    nav_bar_height = NumericProperty(get_nav_bar_height())
    gallery_screen = ObjectProperty()
    hide = ObjectProperty()
    are_items_selected_state = BooleanProperty(False)
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        app = get_app()
        is_dark = app.device_theme == "dark" if hasattr(app, "device_theme") else True
        self.md_bg_color = [.11, .11, .11, 1] if is_dark else [.88, .88, .88, 1]
        self.padding = [10,dp(10),10,self.nav_bar_height+dp(10)]
        self.adaptive_height=True
        self.pos_hint={"bottom":1}
        self.dialog = DialogScreen(icon_name="trash-can-outline")
        self.info_dialog = DialogScreen(icon_name="information-outline", show_ok_button=False)
        app.bind(device_theme=self._set_theme)

        self.delete_btn = IconTextButton(icon="delete", text="Delete")
        self.share_btn = IconTextButton(icon="share", text="Share")
        self.info_btn = IconTextButton(icon="information", text="Info")

        self.delete_btn.bind(on_release=self._delete_selected)
        self.share_btn.bind(on_release=self._share_selected)
        self.info_btn.bind(on_release=self._info_selected)

        self.add_widget(Widget())
        self.add_widget(self.delete_btn)
        self.add_widget(Widget())
        self.add_widget(self.share_btn)
        self.add_widget(Widget())
        self.add_widget(self.info_btn)
        self.add_widget(Widget())
        self.bind(are_items_selected_state = self.handle_selected_state)
        self.handle_selected_state(None, self.are_items_selected_state)
        # self.gallery_screen.add_widget(self.dialog)# hot reload
        # self.handle_selected_state(None,0) # hot reload
    def handle_selected_state(self, _, is_any_selected):
        self.delete_btn.disabled= not is_any_selected
        self.share_btn.disabled= not is_any_selected
        self.info_btn.disabled= not is_any_selected

    def _set_theme(self, _, theme):
        is_dark = theme == "dark"
        self.md_bg_color = [.11, .11, .11, 1] if is_dark else [.88, .88, .88, 1]

    def _get_selected_images(self):
        """Return list of unique selected PreviewImage widgets from the current tab."""
        if not self.gallery_screen:
            return []
        current_tab = self.gallery_screen.current_tab
        tab_data = self.gallery_screen.tab_instances.get(current_tab, {})
        seen = set()
        selected = []
        for key, value in tab_data.items():
            if isinstance(value, DateGroupLayout):
                for img in value.get_selected_images():
                    p = img.high_resolution_path
                    if p and p not in seen:
                        seen.add(p)
                        selected.append(img)
        return selected

    def _delete_selected(self, *args):
        selected = self._get_selected_images()
        if not selected:
            return
        paths = [img.high_resolution_path for img in selected]
        count = len(paths)
        self.dialog.ok_callback=lambda: self._do_delete(paths)
        self.dialog.header_text=f"Remove {count} {"Image" if count == 1 else "Images"}?"
        self.dialog.subtitle_text="This wallpapers will be permanently removed from App Storage"
        self.dialog.show(img_texture=None)

    def _do_delete(self, paths):
        gallery_screen = self.gallery_screen
        if not gallery_screen:
            return

        for path in paths:
            if not path:
                continue

            # for tab_name in [GalleryTabs.BOTH.value, GalleryTabs.DAY.value, GalleryTabs.NOON.value]:
            tab_name = gallery_screen.current_tab
            gallery_screen.remove_wallpaper_from_thumbnails(path, tab=tab_name)

        remove_images_from_app(paths)
        
        if self.hide:
            self.hide()

    def _share_selected(self, *args):
        selected = self._get_selected_images()
        if not selected:
            return
        paths = [img.high_resolution_path for img in selected]
        if len(paths) == 1:
            share_image_to_other_app(paths[0])
        else:
            share_images_to_other_app(paths)

    def _info_selected(self, *args):
        selected = self._get_selected_images()
        if not selected:
            return
        paths = [img.high_resolution_path for img in selected
                 if img.high_resolution_path and os.path.exists(img.high_resolution_path)]
        count = len(paths)

        total_bytes = sum(os.path.getsize(p) for p in paths)
        total_mp = 0.0
        mime_types = set()
        for p in paths:
            info = get_image_info(p)
            mp_str = info.get("Megapixels", "0 MP").rstrip(" MP")
            try:
                total_mp += float(mp_str)
            except ValueError:
                pass
            mime_types.add(info.get("MIME", "").split("/")[-1].upper())

        if total_bytes < 1024:
            size_str = f"{total_bytes} B"
        elif total_bytes < 1024 * 1024:
            size_str = f"{total_bytes / 1024:.1f} KB"
        else:
            size_str = f"{total_bytes / (1024 * 1024):.2f} MB"

        mime_str = ", ".join(sorted(mime_types)) if mime_types else "Various"

        self.info_dialog.header_text = f"{count} {"Image" if count == 1 else "Images"} Selected"
        self.info_dialog.subtitle_text = (
            f"Total Size: {size_str}\n"
            f"Total MP: {total_mp:.1f} MP\n"
            f"Types: {mime_str}"
        )
        self.info_dialog.show(img_texture=None)

    def on_touch_down(self, touch):
        # Let children (buttons) receive the touch first
        if self.collide_point(*touch.pos):
            super().on_touch_down(touch)
            # Consume the touch so it never reaches widgets behind us
            return True
        # Touch is outside our bounds, pass it through to the rest of the widget tree
        return super().on_touch_down(touch)

import traceback, threading
from kivy.uix.button import Button
app_dir = Path(appFolder())
wallpapers_dir = app_dir / "wallpapers"

DEV=1
dev_object = {}
from utils.image_picker import ImagePicker, get_file_name_from_uri, LazyJavaClass
from utils.database import ImageDatabase

FileOutputStream = LazyJavaClass("FileOutputStream", "java.io.FileOutputStream")
FileUtils = LazyJavaClass("FileUtils", "android.os.FileUtils")
Bitmap = LazyJavaClass("Bitmap", "android.graphics.Bitmap")
BitmapConfig = LazyJavaClass("BitmapConfig", "android.graphics.Bitmap$Config")
BitmapFactory = LazyJavaClass("BitmapFactory", "android.graphics.BitmapFactory")
CompressFormat = LazyJavaClass("CompressFormat", "android.graphics.Bitmap$CompressFormat")


def _try_java_native_copy(input_stream, destination_path):
    """Copy the stream entirely inside Java (one JNI call) on API 29+.
    Returns True when the copy succeeded, False to fall back to Python."""
    output_stream = None
    BuildVersion = LazyJavaClass("BuildVersion", "android.os.Build$VERSION")
    try:
        if BuildVersion.SDK_INT < 29:
            return False
        output_stream = FileOutputStream(destination_path)
        FileUtils.copy(input_stream, output_stream)
        output_stream.close()
        output_stream = None
        current_time = time.time()
        os.utime(destination_path, (current_time, current_time))
        return True
    except Exception as e:
        app_logger.exception(f"Java native copy failed, falling back to streaming: {e}")
        if output_stream:
            try:
                output_stream.close()
            except Exception as e1:
                app_logger.exception(e1)
                pass
        return False

def copy_uri_to_internal(destination_name, uri):
    from utils.image_picker import get_content_resolver, LazyJavaClass
    if not uri:
        raise Exception("Image not found in MediaStore")
    from android_notify.config import get_python_activity_context, on_android_platform, on_pydroid_app, get_package_name
    BufferedInputStream = LazyJavaClass("BufferedInputStream", "java.io.BufferedInputStream")
    BufferedOutputStream = LazyJavaClass("BufferedOutputStream", "java.io.BufferedOutputStream")

    internal_dir = get_python_activity_context().getFilesDir().getAbsolutePath()
    destination_path = os.path.join(internal_dir, destination_name)

    input_stream = BufferedInputStream(get_content_resolver().openInputStream(uri))
    try:
        if _try_java_native_copy(input_stream, destination_path):
            return destination_path
    finally:
        input_stream.close()

    print("native copy failed....")

    # Fresh stream for the Python fallback (java copy may have consumed it).
    input_stream = BufferedInputStream(get_content_resolver().openInputStream(uri))
    try:
        output_stream = BufferedOutputStream(FileOutputStream(destination_path))
        try:
            buffer = bytearray(1024 * 64)
            while True:
                count = input_stream.read(buffer)
                if count == -1:
                    break
                output_stream.write(buffer, 0, count)
            output_stream.flush()
        finally:
            output_stream.close()
    finally:
        input_stream.close()

    current_time = time.time()
    os.utime(destination_path, (current_time, current_time))

    return destination_path

_ANDROID_THUMBNAIL_LOCK = threading.Lock()


def thumbnail_path_for(src, destination_dir=None):
    """Return a consistent thumbnail Path for a source image.
    Thumbnails are stored in a subfolder named 'thumbs' under destination_dir (or source folder by default).
    """
    p = Path(src)
    if destination_dir:
        destination_dir = Path(destination_dir)
    else:
        destination_dir = p.parent
    thumb_dir = destination_dir / "thumbs"
    thumb_dir.mkdir(parents=True, exist_ok=True)
    return thumb_dir / f"{p.stem}_thumb.jpg"

def create_thumbnail(src_path, destination_dir=None, size=(320, 320), quality=60):
    """Create a low-resolution JPEG thumbnail for src and return its path.
    If Pillow is not available or creation fails, returns the original path string.
    """
    # _thumb_t0 = time.time()
    # print(f"image_operations: create_thumbnail start {os.path.basename(str(src_path))}")
    def use_android_classes_to_create_thumbnail(src_path_, destination_path):
        max_width, max_height = size

        # 1. Load image
        bitmap = BitmapFactory.decodeFile(src_path_)
        if bitmap is None:
            raise Exception("Failed to decode image")

        # 2. Convert to RGB (ARGB_8888 ≈ RGB)
        bitmap = bitmap.copy(BitmapConfig.ARGB_8888, False)

        # 3. Compute thumbnail size (keep aspect ratio)
        width = bitmap.getWidth()
        height = bitmap.getHeight()

        scale = min(max_width / float(width), max_height / float(height))

        new_w = round(width * scale)
        new_h = round(height * scale)

        # High-quality resize (Android internal filter)
        resized = Bitmap.createScaledBitmap(bitmap, new_w, new_h, True)

        # 4. Save as JPEG
        out = FileOutputStream(destination_path)
        resized.compress(CompressFormat.JPEG, quality, out)
        out.close()

        # Cleanup
        bitmap.recycle()
        resized.recycle()

    if str(src_path).endswith(".webp"):
        return str(src_path)
    try:
        src_path = Path(src_path)
        destination = thumbnail_path_for(src_path, destination_dir)
        if destination.exists() and destination.stat().st_mtime >= src_path.stat().st_mtime:
            return str(destination)

        # BitmapFactory/decodeFile + the JNI round-trips below are not safe to
        # run from multiple threads at once: concurrent first-use class
        # resolution made decodeFile return another thread's image, so
        # thumbnails ended up as copies of a different wallpaper. Serialize it.
        with _ANDROID_THUMBNAIL_LOCK:
            try:
                use_android_classes_to_create_thumbnail(str(src_path), str(destination))
            except Exception as error_using_android_classes_to_create_thumbnail:
                print("error_using_android_classes_to_create_thumbnail",error_using_android_classes_to_create_thumbnail)
                traceback.print_exc()
        return str(destination) # TODO: Stop Returning caller already knows path format, well aspect there is an error then the format is the original path

    except OSError as os_error:
        app_logger.exception(f"OSError creating thumbnail for: {src_path}, os_error:{os_error}")
        return str(src_path)
    except Exception as error_making_thumbnail:
        print(f"Error creating thumbnail for: {error_making_thumbnail} src_path:{src_path}")
        traceback.print_exc()
        return str(src_path)

def unique(destination_name):
    destination_path = wallpapers_dir / destination_name
    base, ext = os.path.splitext(destination_name)
    i = 1
    while destination_path.exists():
        destination_path = wallpapers_dir / f"{base}_{i}{ext}"
        i += 1
    return destination_path


def _add_wallpapers_to_config(new_images):
    data = my_config.read()
    for img in new_images:
        if img not in data["wallpapers"]:
            data["wallpapers"].append(img)
    my_config.write(data)

def process_images(uris):
    print(f"Processing {len(uris)} images...")
    new_images = []
    for each_uri in uris:
        file_name = get_file_name_from_uri(each_uri)
        destination_path = unique(file_name)
        copy_uri_to_internal(destination_path,each_uri)
        create_thumbnail(src_path=destination_path, destination_dir=wallpapers_dir)
        new_images.append(str(destination_path))

    _add_wallpapers_to_config(new_images)
    ImageDatabase().insert_images(new_images)
    gs.initialize_tabs()
if DEV:
    dev_object = {
        "test chooser": lambda widget,t=None: ImagePicker().open_file(process_images)
    }
class GalleryScreen(MyMDScreen):
    current_tab = StringProperty(GalleryTabs.BOTH.value)
    wallpapers = ListProperty([])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        global gs
        gs=self
        self.app = get_app()
        # self.do_not_leave_app=False # not back btn feature from class MyMDScreen
        self.name = "thumbs"
        self.app_dir = Path(appFolder())
        self.wallpapers_dir = self.app_dir / "wallpapers"

        self.tab_instances = {}
        if DEV:
            for each in dev_object:
                self.add_widget(Button(text=f"test {each}", on_release=dev_object[each], size_hint_y=None, height=dp(50)))
        # p("hot reload stuff in gallery screen")
        # from ui.widgets.buttons import BottomNavigationBar
        #
        # self.bottom_bar = BottomNavigationBar(
        #     on_camera=None,
        #     on_settings=None,
        #     width=dp(120),
        #     height=dp(500),
        # )
        # self.bottom_bar = Button(
        #     on_release=self.dev1,
        #     text="triangle",
        #     size_hint=[None, None],
        #     size=[100,100],
        #     # theme_font_size="Custom",
        #     # font_size="14sp",
        #     pos_hint={"center_x": .5,"center_y": .5}
        # )
        #
        # self.add_widget(self.bottom_bar)
        #boot_log("gallery: initialize_tabs start")
        # self.initialize_tabs(no_clock=True)
        #boot_log("gallery: initialize_tabs done")
        # self.btm_sheet = MyBtmSheet()
        # self.add_widget(self.btm_sheet)
        # self.load_saved()
        self.multi_select_manager =None
        self.select_menu = None

        # Clock.schedule_once(self.enter_select_mode, 0) # hot reload

    def _update_menu_theme(self, _, theme):
        is_dark = theme == "dark"
        text_color = [1,1,1,1] if is_dark else [0,0,0,1]
        bg_color = [.15,.15,.15,1] if is_dark else [1,1,1,1]

        # No dicts to rebuild any more: apply_theme() recolours the rows that already exist.
        header_bg = [.1, .1, .1, 1] if is_dark else [.9, .9, .9, 1]
        self.select_menu.apply_theme(bg_color, text_color, header_bg_color=header_bg, theme=theme)

    def open_select_mode_menu(self, *args):
        self.ensure_select_menu()
        self.select_menu.open()

    def ensure_select_menu(self):
        if self.select_menu:
            return
        self._menu_items = [
                    MenuItem(
                        text="Enter select mode",
                        on_release=self.enter_select_mode,
                        icon="check-all",
                    ),
        ]
        self.select_menu = DropdownMenu(
                    caller=self.ids.select_mode_button,
                    items=self._menu_items,
        )

        self._update_menu_theme(None, self.app.device_theme)
        self.app.bind(device_theme=self._update_menu_theme)
        
    def ensure_multi_select_widget(self):
        if self.multi_select_manager:
            return
        self.multi_select_manager = MultiSelectManager(gallery_screen=self)
    
    def enter_select_mode(self, *args):
        self.ensure_multi_select_widget()
        # selected_image = args[0] if args and isinstance(args[0], PreviewImage) else None
        self.multi_select_manager.show()
        # if selected_image:
        #     selected_image.selected = True
        #     self.multi_select_manager.update_selection_count()
        if self.select_menu: # the menu isn't created if user does not click on it
            self.select_menu.dismiss()

    def initialize_tabs(self, no_clock=False, has_files=True):
        if hasattr(self.app, "bottom_bar") and self.app.bottom_bar:
            self.app.bottom_bar.show(animation=False,hidden_by="pic") #'pic' tag is used by share from other apps and file chooser
        if not has_files:
            return

        def run_widgets_creation( *args):
            self.generate_tab_widgets(tab_name=GalleryTabs.BOTH.value, wallpapers=self._filter_existing_paths(my_config.get_wallpapers()))
            self.generate_tab_widgets(tab_name=GalleryTabs.DAY.value, wallpapers=self._filter_existing_paths(my_config.get_day_wallpapers()))
            self.generate_tab_widgets(tab_name=GalleryTabs.NOON.value, wallpapers=self._filter_existing_paths(my_config.get_noon_wallpapers()))
            self.current_tab = GalleryTabs.BOTH.value
            self.on_current_tab(None, self.current_tab)

        if no_clock:  # using clock in init breaks DateGroupLayout height
            run_widgets_creation()
        else:
            Clock.schedule_once(run_widgets_creation)

    def open_file_chooser(self, *_):
        if not self.app.image_operation_ready:
            app_logger.warning("[DBG] open_file_chooser: ignored - image operation not ready yet")
            return
        # file_operation = FileOperation(self.update_thumbnails_method)
        # if platform == 'android':
        #     from android import activity # type: ignore
        #     def test(activity_id,some_int,intent):
        #         try:
        #             p('must be before chooser callback')
        #             p('see intent', intent,bool(intent))
        #             if intent:
        #                 file_operation.intent = intent
        #                 # try:
        #                 #     p("intent data", intent.getData()) # crashes app when no files are picked
        #                 #     p("intent data str", intent.getData().toString())
        #                 # except Exception as weird_thing:
        #                 #     p("weird_thing",weird_thing)
        #         except Exception as error_getting_path:
        #             p("error_getting_path",error_getting_path)
        #
        #     activity.bind(on_activity_result=test) # handling image with no permission
        self.app.file_operation.show_spinner()
        self.app.file_operation._file_picker_active = True
        self.app.bottom_bar.hide(animation=False, hidden_by="pic")

        def show_chooser(dt=None):
            app_logger.debug("[DBG] open_file_chooser: launching custom file picker")
            self.app.file_operation.launch_file_picker()

        if not on_android_platform():
            import threading
            from plyer import filechooser
            def desktop_chooser():
                filechooser.open_file(
                    on_selection=self.app.file_operation.import_images_from_plyer,
                    filters=["image"],
                    multiple=True
                )
            # desktop_chooser()
            threading.Thread(target=desktop_chooser).start()
            return

        if has_permission_to_images():
            Clock.schedule_once(show_chooser)
        else:
            def on_permission_result(status):
                if status == ACCESS_GRANTED:
                    if self.app.file_operation.processing_intent:
                        print("open_file_chooser: permission granted, import_from_intent already running")
                    elif self.app.file_operation.has_pending_intent():
                        app_logger.debug("open_file_chooser: permission granted, processing pending intent")
                        self.app.file_operation.import_images_from_android()
                    else:
                        app_logger.debug("open_file_chooser: full access granted, opening file chooser")
                        Clock.schedule_once(show_chooser)
                elif status == ACCESS_PARTIAL:
                    # READ_MEDIA_VISUAL_USER_SELECTED only → system already showed picker
                    app_logger.debug("open_file_chooser: limited access granted, querying MediaStore directly")
                    self.app.file_operation.import_images_from_android(only_limited_access=True)
                else:
                    app_logger.debug("open_file_chooser: permission denied by user")
                    self.app.file_operation._file_picker_active = False
                    self.app.file_operation.hide_spinner()
                    self.app.bottom_bar.show(animation=False, hidden_by="pic")
            ask_permission_to_images(callback=on_permission_result)

    def generate_tab_widgets(self, tab_name, wallpapers, dt=None):
        #boot_log(f"generate_tab: {tab_name} start n={len(wallpapers)}")
        sorted_wallpapers = sorted(
            wallpapers,
            key=lambda image_path: os.stat(image_path).st_mtime,
            reverse=True  # newest first
        )
        self.wallpapers = sorted_wallpapers
        tab_title = f"{len(sorted_wallpapers)} images found"

        data_of_batch_dict_of_lists = {}
        # group batches and use index's from self.wallpaper to appoint indexes from fullscreen widget
        for index, each_image_path in enumerate(sorted_wallpapers):
            if not each_image_path or not os.path.exists(each_image_path):
                continue
            date_label = format_file_date(each_image_path)

            if date_label not in data_of_batch_dict_of_lists:
                data_of_batch_dict_of_lists[date_label] = []

            thumb = get_or_create_thumbnail(each_image_path, destination_dir=self.wallpapers_dir)

            data_of_batch_dict_of_lists[date_label].append({
                "thumbnail_path": str(thumb) if thumb else str(each_image_path),
                "high_resolution_path": each_image_path,
                "release_function": lambda instance, p=each_image_path, idx=index: self.open_fullscreen_for_image(p, idx)
            })


        tab_container = Column(size_hint=[1,None])
        tab_container.bind(minimum_height=tab_container.setter("height"))
        self.tab_instances[tab_name] = {}
        for batch_title, list_of_sorted_paths_by_date in data_of_batch_dict_of_lists.items():
            group_title = f"{batch_title}  |  {len(list_of_sorted_paths_by_date)} items"
            date_batch_layout = DateGroupLayout(
                    batch=list_of_sorted_paths_by_date,
                    title=group_title,
            )
            self.tab_instances[tab_name][batch_title] = date_batch_layout
            tab_container.add_widget(date_batch_layout)
        self.tab_instances[tab_name]["title"] = tab_title
        self.tab_instances[tab_name]["wallpapers"] = sorted_wallpapers
        self.tab_instances[tab_name]["widget"] = tab_container
        #boot_log(f"generate_tab: {tab_name} done")
        app_logger.debug(f"GENERATE_TAB: tab={tab_name} wallpapers={len(sorted_wallpapers)} list_id={id(sorted_wallpapers)} swp_id={id(self.wallpapers)} batches={list(data_of_batch_dict_of_lists.keys())} widget_children={len(tab_container.children)}")

    def open_fullscreen_for_image(self, wallpaper_path = None, wallpaper_index = -1):
        try:
            index = self.wallpapers.index(wallpaper_path)
        except Exception as error_getting_index:
            # p("self.wallpapers", self.wallpapers)
            # for each in self.wallpapers:
            #     p(each)
            app_logger.error(f"error_getting_index: {error_getting_index}")

            return
        self.manager.open_image_in_full_screen(index)

    def on_current_tab(self,widget, tab_name):
        scrollView_container = self.ids.wallpapers_container
        tab_data = self.tab_instances[tab_name]

        scrollView_container.clear_widgets()

        self.ids.header_info_label.text = tab_data["title"]
        scrollView_container.add_widget(tab_data["widget"])
        self.wallpapers = tab_data["wallpapers"]
        # the select all button is scoped to the tab on screen, so it has to be
        # re-derived after a tab switch, not only after a selection change
        multi_select_manager = getattr(self, "multi_select_manager", None)
        if multi_select_manager and multi_select_manager.parent:
            multi_select_manager.multi_select_top.refresh_select_all_state()
        # app_logger.info(f"on_tab {tab_name} wp_len={len(self.wallpapers)} wp_list_id={id(tab_data['wallpapers'])} swp_id={id(self.wallpapers)} wallpapers={tab_data['wallpapers']} widget_children={tab_data['widget'].children}")

    def load_day_wallpapers(self):
        self.current_tab = GalleryTabs.DAY.value

        # wallpapers = my_config.get_day_wallpapers()
        # self.wallpapers = self._filter_existing_paths(wallpapers)
        # self.update_thumbnails_method()

    def load_noon_wallpapers(self):
        self.current_tab = GalleryTabs.NOON.value

        # wallpapers = my_config.get_noon_wallpapers()
        # self.wallpapers = self._filter_existing_paths(wallpapers)
        # self.update_thumbnails_method()

    def load_saved(self):
        self.current_tab = GalleryTabs.BOTH.value
        # ---------------------------------
        # peek = [str(p) for p in self.wallpapers_dir.glob("*") if True]
        # p("Peek:", peek,self.wallpapers_dir)

        # self.wallpapers = [
        #     str(p) for p in self.wallpapers_dir.glob("*")
        #     if p.suffix.lower() in [".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"]
        # ]
        # p("Loaded wallpapers:", len(self.wallpapers))
        # -------------------------------
        # wallpapers = my_config.get_wallpapers()
        # self.wallpapers = self._filter_existing_paths(wallpapers)
        # Clock.schedule_once(self.update_thumbnails_method)

    @staticmethod
    def _filter_existing_paths(paths):
        """Return only paths that actually exist on disk."""
        if not paths:
            return []
        return [p for p in paths if p and os.path.exists(p)]

    def refresh_gallery_screen(self):
        """
        Used when coming from FullScreen to refresh displayed images.
        :return:
        """
        # return
        # if self.current_tab == "Day":
        #     wallpapers = self._filter_existing_paths(my_config.get_day_wallpapers())
        # elif self.current_tab == "Noon":
        #     wallpapers = self._filter_existing_paths(my_config.get_noon_wallpapers())
        # else:
        #     wallpapers = self._filter_existing_paths(my_config.get_wallpapers())
        #
        # scroll_view_main_column = self.ids.wallpapers_container
        # wallpapers_on_display = scroll_view_main_column.wallpapers_on_display
        #
        # p("wallpapers",wallpapers)
        # for each_img in wallpapers_on_display:
        #     p(each_img.high_resolution_path)
        #     if each_img.high_resolution_path not in wallpapers:
        #         p("removed:",each_img.high_resolution_path)
        #         wallpapers_on_display.remove(each_img)
        #         each_img.parent.remove_widget(each_img)
        #         # scroll_view_main_column.remove_widget(each_img)
        #
        # return
        if self.current_tab == GalleryTabs.DAY.value:
            self.load_day_wallpapers()
        elif self.current_tab == GalleryTabs.NOON.value:
            self.load_noon_wallpapers()
        else:
            self.load_saved()

    def remove_wallpaper_from_thumbnails(self, wallpaper_path, tab=None):
        available_tab_key = tab or self.current_tab
        batch_title = format_file_date(wallpaper_path)
        a_tab_data = self.tab_instances.get(available_tab_key)
        app_logger.info(f"REMOVE: tab={available_tab_key} path={wallpaper_path} batch_title={batch_title} a_tab_data_keys={list(a_tab_data.keys()) if a_tab_data else None}")

        if not a_tab_data or not isinstance(a_tab_data, dict):
            app_logger.error(f"Error getting tab Dict to remove item from thumbnails: {a_tab_data}")
            return None

        # Properly remove from the tab's wallpaper list
        was_in_wallpapers = wallpaper_path in a_tab_data["wallpapers"]
        if was_in_wallpapers:
            a_tab_data["wallpapers"].remove(wallpaper_path)
            app_logger.info(f"REMOVE: removed from wallpapers list, remaining={len(a_tab_data['wallpapers'])}")
            if available_tab_key == self.current_tab:
                # Refresh UI element bound to self.wallpapers
                self.wallpapers = a_tab_data["wallpapers"]

        a_batch_in_a_tab = a_tab_data.get(batch_title)
        app_logger.info(f"REMOVE: batch={a_batch_in_a_tab} is_DGL={isinstance(a_batch_in_a_tab, DateGroupLayout)}")
        widget = None
        if isinstance(a_batch_in_a_tab, DateGroupLayout):
            widget = a_batch_in_a_tab.remove_wallpaper_from_badge_display(wallpaper_path)
            app_logger.info(f"REMOVE: after remove_wallpaper_from_badge_display widget={widget} images_container_children={len(a_batch_in_a_tab.images_container.children) if a_batch_in_a_tab.images_container else 'NO_CONTAINER'} parent={a_batch_in_a_tab.parent}")

            if not a_batch_in_a_tab.images_container.children:
                app_logger.info(f"REMOVE: DateGroupLayout empty, removing from widget parent and deleting from tab_data")
                del a_tab_data[batch_title]

        app_logger.info(f"REMOVE: returning widget={widget}")
        return widget

    def add_wallpaper_to_thumbnails(self, image_widget, tab=None):
        if not image_widget or not isinstance(image_widget, PreviewImage):
            app_logger.error(f"Didn't get PreviewImage Widget: {image_widget}")
            return None

        wallpaper_path = image_widget.high_resolution_path
        try:
            current_time = time.time()
            os.utime(wallpaper_path, (current_time, current_time))
        except Exception as error_changing_timestamp:
            app_logger.error(f"Error Changing Time Stamp For - {wallpaper_path}, Error: {error_changing_timestamp}")

        available_tab_key = tab or self.current_tab
        a_tab_data = self.tab_instances.get(available_tab_key)
        app_logger.info(f"ADD: tab={available_tab_key} path={wallpaper_path} a_tab_data_keys={list(a_tab_data.keys()) if a_tab_data else None} wallpapers_len={len(a_tab_data['wallpapers']) if a_tab_data else None} wp_list_id={id(a_tab_data['wallpapers']) if a_tab_data else None} widget_children={len(a_tab_data['widget'].children) if a_tab_data and a_tab_data.get('widget') else None}")

        if not a_tab_data or not isinstance(a_tab_data, dict):
            app_logger.error(f"Error getting tab Dict to add item to thumbnails: {a_tab_data}")
            return None

        batch_title = "Today"
        date_batch_layout = a_tab_data.get(batch_title)
        app_logger.info(f"ADD: batch_title={batch_title} found_existing={isinstance(date_batch_layout, DateGroupLayout)}")

        if isinstance(date_batch_layout, DateGroupLayout):
            date_batch_layout.add_wallpaper_to_badge_display(image_widget)
            app_logger.info(f"ADD: added to existing DateGroupLayout, children={len(date_batch_layout.images_container.children) if date_batch_layout.images_container else 'NO_CONTAINER'}")
        else:
            app_logger.info(f"ADD: creating new DateGroupLayout")
            date_batch_layout = DateGroupLayout(
                batch=[image_widget],
                title=f"{batch_title}  |  1 item"
            )
            a_tab_data[batch_title] = date_batch_layout
            a_tab_data["widget"].add_widget(date_batch_layout, index=len(a_tab_data["widget"].children))
            app_logger.info(f"ADD: created and added to widget, widget_children_now={len(a_tab_data['widget'].children)}")


        if wallpaper_path in a_tab_data["wallpapers"]:
            app_logger.error(f"Broken feature wallpaper_path in a_tab_data['wallpapers']")
        a_tab_data["wallpapers"].insert(0, wallpaper_path)
        app_logger.info(f"ADD: wallpapers_now={len(a_tab_data['wallpapers'])} widget_children={len(a_tab_data['widget'].children)}")
        if available_tab_key == self.current_tab:
            self.wallpapers = a_tab_data["wallpapers"]

        return None

    def on_wallpapers(self, widget, value):
        size = len(value)
        txt = "image" if size == 1 else "images"
        self.ids.header_info_label.text = f"{size} {txt} found"

    def set_widget_left_and_right_padding(self,left_padding, right_padding,rotation):

        root_container = self.ids.main_container
        if not isinstance(root_container, MDBoxLayout):
            app_logger.error(f"Didn't get Right widget MDBoxLayout got: {root_container}")
            return
        if rotation in ["LEFT", 'RIGHT', "landscape"]:
            root_container.padding=[left_padding+10, left_padding+10, right_padding+10, 10]
            root_container.orientation="horizontal"
            self.ids.tab_buttons_box.orientation="vertical"
            self.ids.head_section.adaptive_width=1
            self.ids.head_section.size_hint_x=None
            self.ids.head_section.width=self.ids.head_section.minimum_width
            self.ids.head_section.padding= [dp(0), 0, dp(10), dp(0)]

        else:
            root_container.padding=[left_padding+10, 10, right_padding+10, 10]
            root_container.orientation="vertical"
            self.ids.tab_buttons_box.orientation="horizontal"
            self.ids.head_section.size_hint_x=1
            self.ids.head_section.padding= [0, self.status_bar_height, 10, 0]

    def change_amount_of_columns(self,chosen_cols):
        for each_tab,data in self.tab_instances.items():
            tab_container = data["widget"]

            for each in tab_container.walk():
                if isinstance(each, DateGroupLayout):
                    each.change_preview_img_size(None, chosen_cols)

    def handle_going_back(self, *_):
        if hasattr(self.app, 'btm_sheet') and self.app.btm_sheet and self.app.btm_sheet.status == "opened":
            self.app.btm_sheet.set_state("close")
            return
        if on_android_platform():
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            PythonActivity.mActivity.moveTaskToBack(True)
        else:
            self.app.stop()


if __name__ == "__main__":
    class WallpaperCarouselApp(MDApp):
        interval = 2

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.sm = None

        def build(self):
            self.sm = GalleryScreen()
            # self.sm.load_saved()  # uncomment to load saved images
            return self.sm


    WallpaperCarouselApp().run()
