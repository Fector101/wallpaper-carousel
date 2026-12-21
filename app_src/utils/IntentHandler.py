"""Intents come for

    - sharing images from another app
    - tapping a home screen widget
    - tapping the update notification.
"""
from android import activity  # type: ignore

from android_notify.config import get_python_activity_context

from utils.logger import app_logger
from utils.image.image_operations_1 import add_images_to_app_from_uris
from utils.image.intents import get_uris_when_image_shared_from_another_app
from utils.platform_compat import LazyJavaClass, on_android_platform
from utils.update_checker import _navigate_to_update_screen, _apk_size_from_extras
from utils.widget_intent import _open_image_from_widget, remember_widget_pick, _open_file_chooser_from_widget

Intent = LazyJavaClass("Intent", "android.content.Intent")


# Handles
# - share intent from other apps
# - update intent from notification
# - widget intent from home screen widget

class IntentHandler:
    _instance = None
    shared_image_from_another_app_callback = None
    app = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, app, shared_image_from_another_app_callback):
        if not self._initialized:
            self.shared_image_from_another_app_callback = shared_image_from_another_app_callback
            self.app = app
            self.handle_intent() # if app was launched via intent
            activity.bind(on_new_intent=self.handle_intent)
            self._initialized = True

    def handle_intent(self, intent = None):
        if not on_android_platform():
            return

        if intent is None: # if app was launched via intent
            intent = get_python_activity_context().getIntent()

        action = intent.getAction()
        extras = intent.getExtras()
        extras_string =  extras.getString("action") if extras else ""
        print(f"action: {action}, extras: {extras}")
        print(f"extras_string:{extras_string}")

        if action in [Intent.ACTION_SEND, Intent.ACTION_SEND_MULTIPLE]:
            self.handle_image_sharing_from_others_app(intent)
        elif extras_string in ("open_update", "download_update", "install_update"):
            self.handle_update_intent(extras_string=extras_string,extras=extras)
        elif extras_string in ["open_widget_picker", "open_widget_image"]:
            self.handle_widget_intent(extras_string=extras_string,extras=extras,intent=intent)

        intent.replaceExtras(None)

    def handle_image_sharing_from_others_app(self,intent):
        uris = get_uris_when_image_shared_from_another_app(intent)
        add_images_to_app_from_uris(uris, self.shared_image_from_another_app_callback)

    def handle_update_intent(self,extras_string:str,extras):
        """Read activity intent extras and handle update-related navigation."""
        try:
            version = extras.getString("version", "")
            release_notes = extras.getString("release_notes", "")
            apk_size = _apk_size_from_extras(extras)
            app_logger.info(
                f"handle_update_intent: extras_string={extras_string} version={version} apk_size={apk_size}"
            )
            _navigate_to_update_screen(
                self.app,
                version,
                release_notes,
                apk_size,
                next_step={"download_update": "download", "install_update": "install"}.get(extras_string),
            )

        except Exception as handle_update_intent_error:
            app_logger.exception(f"handle_update_intent_error: {handle_update_intent_error}")

    def handle_widget_intent(self,extras_string, extras, intent):
        """Read activity intent extras and react to home-screen widget clicks."""
        try:
            if extras_string == "open_widget_image":
                image_path = extras.getString("image_path", "")
                intent.removeExtra("action")
                intent.removeExtra("image_path")
                app_logger.info(f"handle_widget_intent: open image widget -> {image_path}")
                _open_image_from_widget(self.app, image_path)
            elif extras_string == "open_widget_picker":
                app_widget_id = extras.getInt("app_widget_id", -1)
                widget_provider = extras.getString("widget_provider", "ImageWidgetProvider")
                intent.removeExtra("action")
                intent.removeExtra("app_widget_id")
                intent.removeExtra("widget_provider")
                app_logger.info("handle_widget_intent: open file chooser from widget")
                remember_widget_pick(self.app, app_widget_id, widget_provider)
                _open_file_chooser_from_widget(self.app)
        except Exception as error_handle_widget_intent:
            app_logger.exception(f"handle_widget_intent: {error_handle_widget_intent}")

# TODO - create drag and drop feature when on desktop and maybe rename this AndroidIntentHandler

