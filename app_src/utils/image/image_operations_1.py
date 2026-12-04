import traceback, threading, time, os.path
from pathlib import Path

from android_notify.config import get_python_activity_context
from utils.image.intents import get_uris_when_image_shared_from_another_app

from utils.logger import app_logger
from utils.helper import appFolder
from utils.config_manager import ConfigManager
from utils.database import ImageDatabase
from utils.platform_compat import LazyJavaClass
from utils.image.image_picker import get_file_name_from_uri

Bitmap = LazyJavaClass("Bitmap", "android.graphics.Bitmap")
BitmapConfig = LazyJavaClass("BitmapConfig", "android.graphics.Bitmap$Config")
BitmapFactory = LazyJavaClass("BitmapFactory", "android.graphics.BitmapFactory")
BufferedInputStream = LazyJavaClass("BufferedInputStream", "java.io.BufferedInputStream")
BufferedOutputStream = LazyJavaClass("BufferedOutputStream", "java.io.BufferedOutputStream")
CompressFormat = LazyJavaClass("CompressFormat", "android.graphics.Bitmap$CompressFormat")
FileOutputStream = LazyJavaClass("FileOutputStream", "java.io.FileOutputStream")
FileUtils = LazyJavaClass("FileUtils", "android.os.FileUtils")
BuildVersion = LazyJavaClass("BuildVersion", "android.os.Build$VERSION")


my_config = ConfigManager()
app_dir = appFolder()
wallpapers_dir = os.path.join(app_dir,"wallpapers")
_ANDROID_THUMBNAIL_LOCK = threading.Lock()


def _try_java_native_copy(input_stream, destination_path):
    """Copy the stream entirely inside Java (one JNI call) on API 29+.
    Returns True when the copy succeeded, False to fall back to Python."""
    output_stream = None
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
                if hasattr(output_stream,"close"): # pycharm
                    output_stream.close()
            except Exception as e1:
                app_logger.exception(e1)
                pass
        return False


def copy_uri_to_internal(destination_name, uri):
    from utils.image.image_picker import get_content_resolver
    if not uri:
        raise Exception("Image not found in MediaStore")


    internal_dir = get_python_activity_context().getFilesDir().getAbsolutePath()
    destination_path = os.path.join(internal_dir, destination_name)

    input_stream = BufferedInputStream(get_content_resolver().openInputStream(uri))
    try:
        if _try_java_native_copy(input_stream, destination_path):
            return destination_path
    finally:
        input_stream.close()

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


def get_unique_path_in_wallpapers_dir(destination_name):
    destination_path = os.path.join(wallpapers_dir, destination_name)
    base, ext = os.path.splitext(destination_name)
    i = 1
    while os.path.exists(destination_path):
        destination_path = os.path.join(wallpapers_dir,f"{base}_{i}{ext}")
        i += 1
    return destination_path


def _add_wallpapers_to_config(new_images):
    data = my_config.read()
    for img in new_images:
        if img not in data["wallpapers"]:
            data["wallpapers"].append(img)
    my_config.write(data)


def add_images_to_app_from_uris(uris, callback):
    # from plus button, other apps, home_widget
    def action():
        new_images = []
        for each_uri in uris:
            file_name = get_file_name_from_uri(each_uri)
            destination_path = get_unique_path_in_wallpapers_dir(file_name)
            copy_uri_to_internal(destination_path, each_uri)
            create_thumbnail(src_path=destination_path, destination_dir=wallpapers_dir)
            new_images.append(str(destination_path))

        _add_wallpapers_to_config(new_images)
        ImageDatabase().insert_images(new_images)
        callback()
    threading.Thread(target=action).start()




# @mainthread
# def callback():
#     gs.initialize_tabs()