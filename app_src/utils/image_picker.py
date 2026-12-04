"""
A self-contained Android Image Picker
returns a list or URI's to provided callback
provides a function to get the display name from URI "if needed"

The image path on the phone doesn't matter to Waller, because all it needs is to copy over to the app storage, which can be done with the URI provided by Android.
"""

# Reasons for a custom picker
# Fixes permission error when choosing from "Internal Storage" section in Android FileExplorer
# Fixes no callback issues in half screen file picker when no img is chosen

# Notes
# Without any permissions I could get URI's on Android 15
# URI's - Can be thought of as 'Paths', There are provided by android when query


import threading, os
from jnius import cast
from android import activity  # type: ignore
from android_notify.config import get_python_activity_context, on_android_platform, on_pydroid_app, get_package_name

from utils.logger import app_logger
from utils.platform_compat import LazyJavaClass


Intent = LazyJavaClass("Intent", "android.content.Intent")
String = LazyJavaClass("String", "java.lang.String")
ImagesMedia = LazyJavaClass("ImagesMedia", "android.provider.MediaStore$Images$Media")
Uri = LazyJavaClass("Uri", "android.net.Uri")
OpenableColumns = LazyJavaClass("OpenableColumns", "android.provider.OpenableColumns")



class ImagePicker:
    opened = False
    _activity_id = 1010
    _instance = None
    callback = None
    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if not self._initialized:
            # activity.bind(on_new_intent=self.on_intent_handler)
            activity.bind(on_activity_result=self.on_activity_handler)
            self._initialized = True

    def open_file(self, callback):
        """Open a file chooser."""
        if self.opened:
            app_logger.warning("Android file picker Already Opened.")
            return
        self.opened = True
        self.callback = callback
        _open_android_file_picker(self._activity_id)


    # def on_intent_handler(self,intent):
    #     print("on_intent_handler",intent)
    #     if intent is None:
    #         return

    def on_activity_handler(self,activity_id, response_int, intent):
        print(f"on_activity_handler: {activity_id}, {response_int}, intent")

        if on_android_platform() and not on_pydroid_app():
            if response_int == 0:
                # Reacting to "response_int = 0" Fixes Half Screen Popup Picker When no file is picked.
                self._run_callback(uris = [])
                return
            if intent:
                # Fixes for permission Error when choosing from "Internal Storage" section in Android FileExplorer
                # Process URIs in background immediately, bypassing plyer's main-thread "path" resolution.
                # The black screen right before returning to the app after picking alot of images
                threading.Thread(target=self._parse_picker_intent, args=([intent]), daemon=True).start()


    def _parse_picker_intent(self,intent):
        try:
            uris = get_selected_uris_from_intent(intent=intent)  # 100 items - 0.08s
            grant_uri_permissions(uris)  # 100 items - 0.905s
            self._run_callback(uris)
        except Exception as error_getting_source_from_intent:
            app_logger.exception(f"error_getting_source_from_intent: {error_getting_source_from_intent}")

    def _run_callback(self,uris):
        self.opened = False
        self.callback(uris)



def _open_android_file_picker(activity_id):
    intent = Intent(Intent.ACTION_GET_CONTENT)
    intent.setType(String("image/*"))
    intent.addCategory(Intent.CATEGORY_OPENABLE)
    intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, True)
    get_python_activity_context().startActivityForResult(
        Intent.createChooser(intent, cast('java.lang.CharSequence', String("Select Images"))),
        activity_id
    )


def get_selected_uris_from_intent(intent):
    """
    This returns the URI's from android file picker intent
    :param intent: object returned from file picker
    :return: List of URI's
    """

    uris = []
    if not intent:
        return uris

    clip = intent.getClipData()
    if clip:
        count = clip.getItemCount()
        for i in range(count):
            uri = clip.getItemAt(i).getUri()
            if uri:
                uris.append(uri)
        return uris

    uri = intent.getData()
    if uri:
        uris.append(uri)
    else:
        pass
    return uris


def grant_uri_permissions(uris):
    for _uri in uris:
        try:
            get_python_activity_context().grantUriPermission(
                get_package_name(), _uri,
                Intent.FLAG_GRANT_READ_URI_PERMISSION
            )
        except Exception as error_grant_uri_permissions:
            app_logger.exception(error_grant_uri_permissions)


_content_resolver = None
def get_content_resolver():
    global _content_resolver
    if _content_resolver is None:
        _content_resolver = get_python_activity_context().getContentResolver()
    return _content_resolver


def get_file_name_from_uri(uri):
    """Return the display name for a file:// or content:// URI."""
    try:
        scheme = uri.getScheme().lower() if hasattr(uri, "getScheme") else "content"

        if scheme == "file":
            p = uri.getPath()
            return os.path.basename(p) if p else None
        
        elif scheme == "content":
            cursor = None
            try:
                cursor = get_content_resolver().query(
                    uri, [OpenableColumns.DISPLAY_NAME], None, None, None
                )
                if cursor and cursor.moveToFirst():
                    name_idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if name_idx != -1:
                        return cursor.getString(name_idx)
            finally:
                cursor.close()
    except Exception as get_file_name_from_uri_error:
        app_logger.exception(f"get_file_name_from_uri error: {get_file_name_from_uri_error}")
    return None


#     return name, path
# def get_uri_name_and_path(uri):
# """
# supports two URI types:
# file://...: Android gives it the path directly.
# content://...: Android gives it a content URI, so the app queries it for the name and possibly the filesystem path.
# """
#     name = None
#     path = None
#     try:
#         scheme = uri.getScheme().lower() if hasattr(uri, "getScheme") else "content"
#         if scheme == "file":
#             p = uri.getPath()
#             if p and os.path.exists(p):
#                 path = p
#                 name = os.path.basename(p)
#             return name, path
#         if scheme != "content":
#             return name, path
#
#         cursor = None
#         try:
#             cursor = _get_content_resolver().query(
#                 uri, ["_data", OpenableColumns.DISPLAY_NAME], None, None, None
#             )
#             if cursor and cursor.moveToFirst():
#                 # path
#                 data_idx = cursor.getColumnIndex(String("_data"))
#                 if data_idx != -1:
#                     p = cursor.getString(data_idx)
#                     if p and os.path.exists(p):
#                         path = p
#                 # name
#                 name_idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
#                 if name_idx != -1:
#                     name = cursor.getString(name_idx)
#         finally:
#             if hasattr(cursor,"close"):
#                 cursor.close()
#     except Exception as e2:
#         app_logger.exception(f"get_uri_name_and_path error: {e2}")
#     return name, path



# def get_selected_uris_from_cursor():
#     collection = ImagesMedia.EXTERNAL_CONTENT_URI
#     cursor = _get_content_resolver().query(
#         collection, None, None, None, None
#     )
#     if cursor is None or cursor.getCount() == 0:
#         return []
#
#     uris = []
#     id_column = cursor.getColumnIndexOrThrow(ImagesMedia._ID)
#     while cursor.moveToNext():
#         id_val = cursor.getLong(id_column)
#         item_uri = Uri.withAppendedPath(
#             ImagesMedia.EXTERNAL_CONTENT_URI,
#             String(str(id_val))
#         )
#         uris.append(item_uri)
#     cursor.close()
#     return uris

# t = time.time()
# print(f"time: {time.time() - t}")
